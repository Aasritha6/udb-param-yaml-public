"""Unit tests for the deterministic generator (no network, no API). Run from udb-param-yaml/:
    python tests/test_generator.py
Each test pins one behaviour that used to be wrong. They test code paths; they are not a score."""
import sys, tempfile, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import generate_udb_yaml_from_sheet as g
import llm_structurer as L

HDR = ["Master list pointer", "Assessment", "Name", "Description/Concept", "Normative Rule Tag",
       "Legal Values", "Conditions", "Current UDB name"]

def sheet(rows):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"; ws.append(HDR)
    for r in rows: ws.append(r)
    f = os.path.join(tempfile.mkdtemp(), "s.xlsx"); wb.save(f); return f

def read(rows, by_tag=None):
    return g.read_sheet(sheet(rows), "Parms", by_tag or {}, "Yes")

def row(name, legal="boolean", cond="Sm supported", tag=None, cur=None):
    return ["p", "Yes", name, "d", tag, legal, cond, cur]

def test_long_name_is_the_name():
    e, _ = read([row("FOO")])
    assert e[0]["long-name"] == "FOO"
    assert g.build_udb_yaml(e[0])["long_name"] == "FOO"

def test_and_means_allof():
    e, _ = read([row("FOO", cond="Only when Zcmt and Ssstateen implemented")])
    d = g.build_udb_yaml(e[0])["definedBy"]
    assert d == {"extension": {"allOf": [{"name": "Zcmt"}, {"name": "Ssstateen"}]}}, d

KNOWN = {"I", "S", "U", "Sm", "H", "Zicbom", "Zcmt", "Ssstateen"}

def test_when_unsure_policy_keeps_the_rules_where_they_were_confident():
    ov = {"schema": {"type": "integer"}, "definedBy": {"extension": {"name": "X"}}}
    # rules confident about definedBy (only a "param condition added" note), guessed the schema -> Claude's schema only
    new, kept = g.restrict_to_unsure_fields(ov, ["conditions [param condition added]: [...]", "legal_values [guess]: x"])
    assert new == {"schema": {"type": "integer"}} and kept == ["definedBy"]
    # rules guessed definedBy (no tag, free text) but were sure of the schema -> Claude's definedBy only
    new, kept = g.restrict_to_unsure_fields(ov, ["conditions [medium, no tag -- free text only]: x"])
    assert new == {"definedBy": {"extension": {"name": "X"}}} and kept == ["schema"]
    # "tag found but not usable" only explains why free text was used: not a doubt by itself
    assert g.restrict_to_unsure_fields(ov, ["conditions [tag found but not usable]: x"]) == (None, ["schema", "definedBy"]) or \
        g.restrict_to_unsure_fields(ov, ["conditions [tag found but not usable]: x"])[0] is None
    # rules sure about both -> nothing from Claude
    assert g.restrict_to_unsure_fields(ov, []) == (None, ["schema", "definedBy"])

def test_set_notation_legal_values():
    assert g.parse_legal_values("{32, 64}") == ({"type": "integer", "enum": [32, 64]}, "high", "")
    sch, conf, note = g.parse_legal_values("{32, 64}, subject to MXLEN and implementation support")
    assert sch == {"type": "integer", "enum": [32, 64]} and conf == "medium" and "not encoded" in note
    assert g.parse_legal_values("{a, b}")[0] == {}            # only integer sets; anything else is still a flagged guess
    # found by the independent review: text around the numbers must not be read as a plain list
    for bad in ("not in {0, 1}", "except {0, 1}", "{- 1, 2}", "{{32, 64}}", "except 0, 1"):
        sch, conf, _ = g.parse_legal_values(bad)
        assert conf != "high", (bad, sch, conf)
    assert g.parse_legal_values("0, 16, 64") == ({"type": "integer", "enum": [0, 16, 64]}, "high", "")
    sch, conf, note = g.parse_legal_values("{32, 32}")
    assert sch == {"type": "integer", "enum": [32]} and conf == "medium" and "repeats" in note


def test_prepare_entries_does_not_change_its_input():
    e, sk = read([row("FOO", legal="boolean"), row("FOO", legal="range(0,4)")])
    first = g.prepare_entries(e, list(sk))
    second = g.prepare_entries(e, list(sk))               # used to raise KeyError: '_flags'
    assert [x[0]["name"] for x in first] == [x[0]["name"] for x in second] == ["FOO"]
    assert all("_flags" in x for x in e)

def test_tag_with_stray_whitespace_still_resolves():
    e, _ = g.read_sheet(sheet([row("FOO", cond="Sm", tag="\tnorm:foo_rule \n")]), "Parms", {}, "Yes", KNOWN)
    assert any("'norm:foo_rule'" in f and "was not found" in f for f in e[0]["_flags"]), e[0]["_flags"]   # the tag text is clean (no tab, no space)

def test_prose_words_are_not_extension_names():
    e, _ = g.read_sheet(sheet([row("FOO", cond="Applies to the hart's machine-mode base ISA width"), row("BAR", cond="Pointer-masking extension implemented")]),
                        "Parms", {}, "Yes", KNOWN)
    for x in e:
        assert g.build_udb_yaml(x)["definedBy"] == {"extension": {"name": "I"}}      # fallback, not "Applies" or "Pointer-masking"
        assert any("ignored words" in f for f in x["_flags"]) and any("no extension found" in f for f in x["_flags"])

def test_prose_privilege_levels_map_to_real_extensions():
    e, _ = g.read_sheet(sheet([row("FOO", cond="U-mode implemented; S-mode implemented")]), "Parms", {}, "Yes", KNOWN)
    assert g.build_udb_yaml(e[0])["definedBy"] == {"extension": {"anyOf": [{"name": "U"}, {"name": "S"}]}}
    assert any("prose mapped" in f for f in e[0]["_flags"])

def test_real_extension_names_are_kept_and_unchecked_when_no_list():
    e, _ = g.read_sheet(sheet([row("FOO", cond="Zicbom and Sm implemented")]), "Parms", {}, "Yes", KNOWN)
    assert g.build_udb_yaml(e[0])["definedBy"] == {"extension": {"allOf": [{"name": "Zicbom"}, {"name": "Sm"}]}}
    e, _ = g.read_sheet(sheet([row("FOO", cond="Applies")]), "Parms", {}, "Yes", None)       # no list: old behaviour
    assert g.build_udb_yaml(e[0])["definedBy"]["extension"]["name"] == "Applies"

def test_rows_holding_several_names_are_split_not_skipped():
    e, sk = read([row("A_ONE, A_TWO", legal="boolean"), row("B_ONE;B_TWO"), row("C_ONE/C_TWO"), row("D_ONE\nD_TWO")])
    assert not sk and [x["name"] for x in e] == ["A_ONE", "A_TWO", "B_ONE", "B_TWO", "C_ONE", "C_TWO", "D_ONE", "D_TWO"]
    assert all(any("name [split]" in f for f in x["_flags"]) for x in e)
    assert e[0]["json-schema"] == e[1]["json-schema"] == {"type": "boolean"}      # shared text is given to each name

def test_parameter_names_are_not_extensions():
    e, _ = read([row("FOO", cond="MCOUNTINHIBIT_IMPLEMENTED == True")])
    exts = e[0]["impl-defs"][0]["instances"]
    assert "True" not in exts and "MCOUNTINHIBIT_IMPLEMENTED" not in exts, exts
    assert any("NOT ENCODED" in f and "MCOUNTINHIBIT_IMPLEMENTED" in f for f in e[0]["_flags"])

def test_base_rule_tag_is_not_written_as_an_extension_name():
    by = {"norm:x": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "base", "instance": "RV32I"}]}
    e, _ = read([row("FOO", cond=None, tag="norm:x")], by)
    assert e[0]["impl-defs"][0]["instances"] == ["I"]
    assert any("base-ISA" in f for f in e[0]["_flags"])

def test_extension_rule_tag_still_works():
    by = {"norm:x": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "extension", "instance": "Sm"}]}
    e, _ = read([row("FOO", cond=None, tag="norm:x")], by)
    assert e[0]["impl-defs"][0]["instances"] == ["Sm"] and e[0]["_tag_used"]

def test_tag_without_instance_falls_back_to_text():
    by = {"norm:x": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "extension"}]}
    e, _ = read([row("FOO", cond="Zicbom supported", tag="norm:x")], by)
    assert e[0]["impl-defs"][0]["instances"] == ["Zicbom"], "must not write SOME_PARAM as an extension"

def test_unknown_tag_says_not_found():
    e, _ = read([row("FOO", tag="norm:nope")], {})
    assert any("was not found" in f for f in e[0]["_flags"])

def test_duplicate_names_do_not_overwrite():
    out = tempfile.mkdtemp()
    no_rules = tempfile.mkdtemp()     # an existing but EMPTY rule folder = "no rules"; a missing folder is now an error
    f = sheet([row("FOO", legal="boolean"), row("FOO", legal="range(0,4)")])
    rc = os.system(f"{sys.executable} {Path(g.__file__)} --xlsx {f} --rule-defs {no_rules} -o {out} --assessment Yes > /dev/null")
    assert rc == 0 and sorted(os.listdir(out)) == ["FOO.yaml", "REVIEW_NEEDED.txt"]
    assert "duplicate name" in open(os.path.join(out, "REVIEW_NEEDED.txt")).read()
    assert "boolean" in open(os.path.join(out, "FOO.yaml")).read()

def test_if_clauses_are_value_rules_not_definedby():
    # 'if MXLEN = 32, FOO = 32' limits FOO's values; it must not become 'MXLEN includes 32 AND MXLEN includes 64'
    e, flags = read([row("SXLEN", cond="S-mode implemented; if MXLEN = 32, SXLEN = 32; if MXLEN = 64, SXLEN may be 32 or 64")])
    d = g.build_udb_yaml(e[0])["definedBy"]
    assert "param" not in str(d), d
    assert "value rule" in str(e[0]) + str(flags)
    # a plain condition is still written
    e, _ = read([row("FOO", cond="H extension implemented AND HSXLEN = 64")])
    d = g.build_udb_yaml(e[0])["definedBy"]
    assert {"param": {"name": "SXLEN", "includes": 64}} in d["allOf"], d

def test_several_supported_values_become_an_array():
    # items stay untyped: typing them as integer (B7, tried 2026-11-03) left dev both unchanged and dropped the sheet 9 -> 7 of 20
    arr = {"type": "array", "items": {"enum": [32, 64]}, "minItems": 1, "maxItems": 2, "uniqueItems": True}
    # phrase in Legal Values
    e, _ = read([row("FOO", legal="{32, 64}, subject to MXLEN and implementation support", cond="S-mode implemented")])
    assert e[0]["json-schema"] == arr, e[0]["json-schema"]
    # phrase only in Conditions
    e, _ = read([row("BAR", legal="{32, 64}", cond="H extension implemented, subject to HSXLEN and implementation support")])
    assert e[0]["json-schema"] == arr, e[0]["json-schema"]
    # no phrase: one value, stays an integer enum (as MXLEN); the name plays no part
    e, _ = read([row("SXLEN", legal="{32, 64} for the standard RV32/RV64 configurations", cond="S-mode implemented")])
    assert e[0]["json-schema"] == {"type": "integer", "enum": [32, 64]}, e[0]["json-schema"]
    # 'subset of <other parameter>' is not this phrase
    e, _ = read([row("BAZ", legal="Enum of [00, 01, 11], subset of MENVCFG_CBIE_LEGAL")])
    assert e[0]["json-schema"].get("type") != "array"

def test_param_conditions_on_real_udb_parameters():
    P = {"JVT_BASE_TYPE", "MARCHID_IMPLEMENTED", "MCOUNTINHIBIT_IMPLEMENTED"}
    rd = lambda cond, params=P: g.read_sheet(sheet([row("FOO", cond=cond)]), "Parms", {}, "Yes", KNOWN, params)[0][0]
    d = g.build_udb_yaml(rd("Zcmt and JVT_BASE_TYPE = mask"))["definedBy"]
    assert d == {"allOf": [{"extension": {"name": "Zcmt"}}, {"param": {"name": "JVT_BASE_TYPE", "equal": "mask"}}]}, d
    d = g.build_udb_yaml(rd("Sm and MARCHID_IMPLEMENTED == True"))["definedBy"]
    assert {"param": {"name": "MARCHID_IMPLEMENTED", "equal": True}} in d["allOf"], d
    d = g.build_udb_yaml(rd("H and SXLEN includes 64"))["definedBy"]
    assert {"param": {"name": "SXLEN", "includes": 64}} in d["allOf"], d
    # never written: a name UDB does not have (the sheet's MCOUNTINIBIT typo), no parameter list, or conditions joined by 'or'
    for cond, params in (("MCOUNTINIBIT_IMPLEMENTED == True", P), ("Sm and JVT_BASE_TYPE = mask", None),
                         ("Sm and JVT_BASE_TYPE = mask or MARCHID_IMPLEMENTED = true", P)):
        e = rd(cond, params)
        assert "param" not in str(g.build_udb_yaml(e)["definedBy"]), cond
        assert "NOT ENCODED" in str(e["_flags"]), cond

def test_extension_versions_from_conditions():
    rd = lambda cond: g.read_sheet(sheet([row("FOO", cond=cond)]), "Parms", {}, "Yes", KNOWN | {"Smstateen"})[0][0]
    assert g.build_udb_yaml(rd("Sm >= 1.12.0 supported"))["definedBy"] == {"extension": {"name": "Sm", "version": ">= 1.12.0"}}
    d = g.build_udb_yaml(rd("Zcmt and Smstateen ~>1.0 supported"))["definedBy"]
    assert d == {"extension": {"allOf": [{"name": "Zcmt"}, {"name": "Smstateen", "version": "~> 1.0"}]}}, d
    # no dot: an XLEN value, not a version
    d = g.build_udb_yaml(rd("H extension implemented AND HSXLEN = 64"))["definedBy"]
    assert "version" not in str(d), d
    # a version on a name that is not written as an extension is flagged, not attached
    e = rd("Sm and Foo >= 1.0 supported")
    assert "version" not in str(g.build_udb_yaml(e)["definedBy"]) and "NOT ENCODED" in str(e["_flags"])

def test_any_of_and_none_of_inside_and_are_nested():
    e, _ = read([row("FOO", cond="Sm and any of F, S supported"), row("BAR", cond="S and none of Sv32, Sv39 supported"),
                 row("BAZ", cond="Any of Zicbom, Zicboz are supported")])
    dby = {x["name"]: g.build_udb_yaml(x)["definedBy"] for x in e}
    assert dby["FOO"] == {"extension": {"allOf": [{"name": "Sm"}, {"anyOf": [{"name": "F"}, {"name": "S"}]}]}}, dby["FOO"]
    assert dby["BAR"] == {"extension": {"allOf": [{"name": "S"}, {"noneOf": [{"name": "Sv32"}, {"name": "Sv39"}]}]}}, dby["BAR"]
    assert dby["BAZ"] == {"extension": {"anyOf": [{"name": "Zicbom"}, {"name": "Zicboz"}]}}, dby["BAZ"]   # top-level 'any of' unchanged


def test_long_name_column_is_optional():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"; ws.append(HDR + ["Long Name"])
    ws.append(["p", "Yes", "FOO", "d", None, "boolean", "Sm supported", None, "  Whether   foo\n is on "])
    ws.append(["p", "Yes", "BAR", "d", None, "boolean", "Sm supported", None, None])
    ws.append(["p", "Yes", "A_X\nB_X", "d", None, "boolean", "Sm supported", None, "One long name for two"])
    f = os.path.join(tempfile.mkdtemp(), "s.xlsx"); wb.save(f)
    e, _ = g.read_sheet(f, "Parms", {}, "Yes")
    ln = {x["name"]: g.build_udb_yaml(x)["long_name"] for x in e}
    assert ln == {"FOO": "Whether foo is on", "BAR": "BAR", "A_X": "A_X", "B_X": "B_X"}, ln
    fl = {x["name"]: " ".join(x["_flags"]) for x in e}
    assert "from the Long name column" in fl["FOO"] and "set to the parameter name" in fl["BAR"] and "NOT USED" in fl["A_X"]
    # no column at all: unchanged behaviour (long_name = name, same flag)
    e, _ = read([row("BAZ")])
    assert g.build_udb_yaml(e[0])["long_name"] == "BAZ" and any("set to the parameter name" in f for f in e[0]["_flags"])


def test_examples_exclude_scored_files():
    d = tempfile.mkdtemp()
    import yaml
    for n in ("AAA", "BBB"):
        yaml.safe_dump({"name": n, "schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}},
                       open(os.path.join(d, n + ".yaml"), "w"))
    blk = L._example_block(d, exclude={"AAA"})
    assert "AAA" not in blk and "BBB" in blk


def test_standard_enum_codes():
    """Sheet wording for UDB's standard code sets (rw/read-only-0/read-only-1, little/big/dynamic) becomes the code, flagged;
    other options stay as written and are flagged; text already in codes is unchanged and not flagged."""
    s, c, note = g.parse_legal_values("- Read only 1\n- Writable\n- Copy (of mstateen.JVT)")
    assert s["enum"] == ["read-only-1", "rw", "Copy (of mstateen.JVT)"], s
    assert "'Writable' -> rw" in note and "kept as written: 'Copy (of mstateen.JVT)'" in note, note
    s, _, _ = g.parse_legal_values("- RO0\n- read-only zero\n- READ-WRITE\n- ro1")
    assert s["enum"] == ["read-only-0", "rw", "read-only-1"], s              # two wordings of one code: written once (was a duplicate, invalid)
    s, _, note = g.parse_legal_values("Enum of [rw, read-only-0, read-only-1]")
    assert s["enum"] == ["rw", "read-only-0", "read-only-1"] and "Mapped" not in note, note
    s, _, note = g.parse_legal_values("- Little-endian\n- Big endian\n- dynamic")
    assert s["enum"] == ["little", "big", "dynamic"] and "'Little-endian' -> little" in note, (s, note)
    s, _, note = g.parse_legal_values("- Retain\n- Custom")
    assert s["enum"] == ["Retain", "Custom"] and "Mapped" not in note


def test_v3_sheet_examples_never_include_scored_files():
    """prompts/v3_sheet: retrieved examples never include a 'Current UDB name' of the sheet or the row's own name, even when they are
    the most similar files; the assert in llm_structurer fires if retrieval ever returns one."""
    import yaml
    d = Path(tempfile.mkdtemp()) / "param"; d.mkdir(); (d.parent / "ext").mkdir()
    (d.parent / "ext" / "Sm.yaml").write_text("name: Sm\n")
    for n, desc in (("SCORED_TYPE", "behavior of the jvt bit"), ("ROW_TYPE", "behavior of the jvt bit"),
                    ("OTHER_TYPE", "behavior of the jvt bit too"), ("UNRELATED_JVT_KIND", "behavior of the jvt bit three"),
                    ("FAR_AWAY", "cache block size")):
        yaml.safe_dump({"name": n, "description": desc, "schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}},
                       open(d / f"{n}.yaml", "w"))
    examples, exts = L._retrieval(str(d), {"SCORED_TYPE"}, k=6)
    top = [n for n, _, _ in examples({"name": "ROW_TYPE", "description": "behavior of the jvt bit", "legal_values": "", "conditions": ""})]
    assert top[0] == "UNRELATED_JVT_KIND" and "SCORED_TYPE" not in top and "ROW_TYPE" not in top and exts == "Sm", top
    assert "OTHER_TYPE" not in top, top           # a sibling of a scored file is not an example either (outside review 2026-12-01)
    # the system prompt Claude would see holds no scored file
    seen = []
    class Stand:
        label = "stand-in"
        def __call__(self, system, msgs):
            seen.append(system); return '{"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}}', {}
    real = L.make_backend
    L.make_backend = lambda mode, effort=None: Stand()
    try:
        L.use_prompt_version("v3_sheet")
        f = L.make_structurer("api", str(d), tempfile.mkdtemp(), None, exclude={"SCORED_TYPE"})
        f({"name": "ROW_TYPE", "description": "behavior of the jvt bit", "legal_values": "", "conditions": "", "tag": None}, {})
    finally:
        L.make_backend = real; L.use_prompt_version("v1")
    assert seen and "UNRELATED_JVT_KIND" in seen[0] and "OTHER_TYPE" not in seen[0] and "SCORED_TYPE" not in seen[0] and '"name": "ROW_TYPE"' not in seen[0], seen
    # the assert in code: a retriever that returns a banned file stops the run
    import benchmark_description_only as B
    real_top = B.Retriever.top
    B.Retriever.top = lambda self, name, desc, k, exclude: [("SCORED_TYPE", {}, 1.0)]
    try:
        examples, _ = L._retrieval(str(d), {"SCORED_TYPE"})
        examples({"name": "ROW_TYPE", "description": "x"})
    except AssertionError:
        pass
    else:
        raise AssertionError("a scored file in the examples must stop the run")
    finally:
        B.Retriever.top = real_top


def test_unusable_tag_gives_no_authoritative_hint():
    """The Claude prompt says 'resolves to ... (authoritative)' only when the tag really resolved to a rule, never for the I fallback."""
    rows = [("Yes", "GOOD_TAG_PARAM", "d", "norm:fake_impl", "boolean", None),
            ("Yes", "BAD_TAG_PARAM", "d", "norm:not_a_real_tag", "boolean", None),
            ("Yes", "NO_TAG_PARAM", "d", None, "boolean", "Sm supported")]
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions"])
    for r in rows:
        ws.append(list(r))
    f = os.path.join(tempfile.mkdtemp(), "s.xlsx"); wb.save(f)
    by_tag = {"norm:fake_impl": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "extension", "instance": "Sm"}]}
    e, _ = g.read_sheet(f, "Parms", by_tag, "Yes")
    hints = {x["name"]: L._user_prompt(x["_raw"], x) for x in e}
    assert "(authoritative)" not in hints["BAD_TAG_PARAM"] and "(authoritative)" not in hints["NO_TAG_PARAM"], hints
    assert any("I" in d.get("instances", []) for d in next(x for x in e if x["name"] == "BAD_TAG_PARAM")["impl-defs"])   # the fallback is there
    if next(x for x in e if x["name"] == "GOOD_TAG_PARAM")["_tag_used"]:
        assert "resolves to extension(s): ['Sm']  (authoritative)" in hints["GOOD_TAG_PARAM"], hints["GOOD_TAG_PARAM"]
    else:
        raise AssertionError("the fixture tag should resolve: " + str(next(x for x in e if x["name"] == "GOOD_TAG_PARAM")["_flags"]))


def test_boolean_arrays_and_requirements():
    """The reviewer's U005 form (2026-11-07): 'array of N booleans' -> UDB's boolean array (as MCOUNTENABLE_EN); stated bit rules -> requirements
    idl() + reason; anything else flagged, never guessed."""
    s, c, note, req = g.parse_bool_array("MCOUNTINHIBIT_MASK", "array of 32 booleans; bit 1 is false")
    assert s == {"type": "array", "items": {"type": "boolean"}, "minItems": 32, "maxItems": 32} and c == "medium"
    assert req["idl()"] == "-> !MCOUNTINHIBIT_MASK[1];\n" and "bit 1 is always false" in req["reason"], req
    s, c, note, req = g.parse_bool_array("MCOUNTINHIBIT_VALUE", "array of 32 booleans; bit 1 is false; bit i cannot be true where "
                                         "MCOUNTINHIBIT_MASK bit i is true", known_params={"OTHER"})
    assert "MCOUNTINHIBIT_MASK[i] -> !MCOUNTINHIBIT_VALUE[i];" in req["idl()"] and "i < 32" in req["idl()"], req
    assert "not a UDB parameter" in note                                     # a name the requirement uses but UDB does not have: flagged
    s, c, note, req = g.parse_bool_array("X", "Array of 64 booleans")
    assert s["maxItems"] == 64 and req is None and c == "high"
    s, c, note, req = g.parse_bool_array("X", "array of 8 booleans; bit 9 is true; bits 2-3 are false")
    assert req is None and note.count("NOT ENCODED") == 2                     # bit out of range, a range form: not guessed
    assert g.parse_bool_array("X", "mask-value, copy not allowed") is None
    assert g.parse_bool_array("X", "boolean") is None
    y = g.build_udb_yaml({"name": "X", "long-name": "X", "json-schema": s, "impl-defs": [], "_requirements": {"idl()": "-> !X[1];\n", "reason": "r"}})
    assert y["requirements"] == {"idl()": "-> !X[1];\n", "reason": "r"}
    assert "requirements" not in g.build_udb_yaml({"name": "X", "long-name": "X", "json-schema": s, "impl-defs": []})


def test_split_row_gives_each_name_its_own_labelled_text():
    names = ["MCOUNTINHIBIT_MASK", "MCOUNTINHIBIT_VALUE"]
    cell = "MCOUNTINHIBIT_MASK: array of 32 booleans; bit 1 is false\nMCOUNTINHIBIT_VALUE: array of 32 booleans"
    assert g.per_name_text(cell, "MCOUNTINHIBIT_MASK", names) == ("array of 32 booleans; bit 1 is false", True)
    assert g.per_name_text(cell, "MCOUNTINHIBIT_VALUE", names) == ("array of 32 booleans", True)
    assert g.per_name_text("MASK: a; VALUE: b", "MCOUNTINHIBIT_VALUE", names) == ("b", True)            # short labels
    assert g.per_name_text("MASK: a only", "MCOUNTINHIBIT_VALUE", names) == ("MASK: a only", False)    # not every name labelled: shared
    assert g.per_name_text("mask-value, copy not allowed", "MCOUNTINHIBIT_MASK", names)[1] is False
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions"])
    ws.append(["Yes", "A_MASK\nA_VALUE", "A_MASK: which bits are writable\nA_VALUE: the reset value", None,
               "A_MASK: array of 4 booleans; bit 0 is true\nA_VALUE: boolean", "Sm"])
    ws.append(["Yes", "B_X / B_Y", "d", None, "boolean", "Sm"])                   # unlabelled: shared text, same note as before
    f = os.path.join(tempfile.mkdtemp(), "s.xlsx"); wb.save(f)
    e, _ = g.read_sheet(f, "Parms", {}, "Yes")
    y = {x["name"]: g.build_udb_yaml(x) for x in e}
    assert y["A_MASK"]["schema"]["type"] == "array" and y["A_MASK"]["requirements"]["idl()"] == "-> A_MASK[0];\n"
    assert y["A_VALUE"]["schema"] == {"type": "boolean"} and "requirements" not in y["A_VALUE"]
    assert y["A_MASK"]["description"] == "which bits are writable" and y["A_VALUE"]["description"] == "the reset value"   # own descriptions
    assert y["B_X"]["description"] == y["B_Y"]["description"] == "d"
    assert y["B_X"]["schema"] == y["B_Y"]["schema"] == {"type": "boolean"}
    note = next(f for f in next(x for x in e if x["name"] == "B_X")["_flags"] if f.startswith("name [split]"))
    assert "shared Description, Legal Values and Conditions. Confirm" in note, note

def test_review_fixes_2026_11_10():
    """Bugs found by the independent review of 2026-11-10, each with the input that failed."""
    # 1. a tagged row with a definedBy doubt and a confident schema: when-unsure keeps only Claude's definedBy -> used to raise KeyError 'schema'
    by = {"norm:x": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "base", "instance": "RV32I"}]}
    e, sk = read([row("FOO", cond=None, tag="norm:x")], by)
    llm = lambda raw, x: ({"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}}, "note")
    p = g.prepare_entries(e, sk, llm, "when-unsure")
    assert g.build_udb_yaml(p[0][0])["definedBy"] == {"extension": {"name": "I"}}
    # 2. two wordings of one standard code gave a repeated enum value (fails param_schema.json); an empty option is dropped
    s, _, note = g.parse_legal_values("- RO0\n- read-only zero\n- rw")
    assert s["enum"] == ["read-only-0", "rw"] and "written once" in note, (s, note)
    assert g.parse_legal_values("Enum of [rw,]")[0]["enum"] == ["rw"]
    # 5. 'where the bit i is true': 'the' is a word, not a parameter name
    s, c, note, req = g.parse_bool_array("X_MASK", "array of 32 booleans; bit i cannot be true where the bit i is true")
    assert req is None and "NOT ENCODED" in note, (req, note)
    # contradictory clauses are not both written
    s, c, note, req = g.parse_bool_array("X", "array of 4 booleans; bit 0 is false; bit 0 is true")
    assert req["idl()"] == "-> !X[0];\n" and "contradicts" in note, (req, note)
    # text before the first label belongs to every name of a split row (it used to be dropped)
    names = ["MCOUNTINHIBIT_MASK", "MCOUNTINHIBIT_VALUE"]
    assert g.per_name_text("Both are WARL.\nMASK: a\nVALUE: b", "MCOUNTINHIBIT_MASK", names) == ("Both are WARL.\na", True)
    # Claude replacing a schema that has requirements: the requirements (written for the old schema) are dropped and flagged
    e, sk = read([row("X_MASK", legal="array of 4 booleans; bit 1 is false", cond="Sm supported")])
    llm = lambda raw, x: ({"schema": {"type": "integer"}, "definedBy": {"extension": {"name": "Sm"}}}, "note")
    p = g.prepare_entries(e, sk, llm, "always")
    y = g.build_udb_yaml(p[0][0])
    assert y["schema"] == {"type": "integer"} and "requirements" not in y and any("requirements dropped" in f for f in p[0][1])

def test_nov_sheet_cells_markup_brackets_tags_and_row_ids():
    """Patterns in the 2026-11 sheet (the reviewer's edits): '**' marks, '{0,1]', several tags in one cell, rows that share a Name
    and differ only by the number in their row id, WARL codes, '>' on XLEN, and a per-bit rule in Conditions."""
    assert g.strip_markup(" **mseccfg_pmm") == ("mseccfg_pmm", True)
    assert g.strip_markup("a ** b") == ("a ** b", False) and g.strip_markup(None) == (None, False)
    assert g.fix_set_brackets("{0,1]") == ("{0,1}", True) and g.fix_set_brackets("{0,1}") == ("{0,1}", False)
    assert g.fix_set_brackets("Enum of [RO0, RO1]")[1] is False
    by_tag = {"norm:good": [{"name": "SOME_PARAM", "impl-def-behavior": True, "kind": "extension", "instance": "Sm"}]}
    assert g.pick_tag("norm:bad, norm:good", by_tag)[0] == "norm:good"
    assert g.pick_tag("norm:good, norm:good", by_tag) == ("norm:good", None)
    assert g.row_id_suffix("U099.7") == "7" and g.row_id_suffix("U099s16") == "16" and g.row_id_suffix("p") is None
    rows = [["U099.7", "Yes", "**pmm", "**d", "**norm:good", "{0,1}", "Sm supported; if MXLEN>32 then {0,1} else {0}", None],
            ["U099.16", "Yes", "**pmm", "d", "norm:good", "{0,1]", "Sm supported", None],
            ["U093", "Yes", "MXLEN_X", "d", None, "{ro1,ro2}", "Sm supported", None],
            ["U005m", "Yes", "MASKY", "d", None, "{0,1}", "bit 1 must be 0; Sm supported", None]]
    e, skipped = g.read_sheet(sheet(rows), "Parms", by_tag, "Yes")
    by = {x["name"]: x for x in e}
    assert set(by) == {"PMM_7", "PMM_16", "MXLEN_X", "MASKY"} and not skipped, (set(by), skipped)
    f7 = " ".join(by["PMM_7"]["_flags"])
    assert "made unique from the row id" in f7 and "markup removed" in f7 and "XLEN" in f7 and "value rule" in f7
    assert by["PMM_7"]["_tag_used"] and by["PMM_7"]["description"] == "d"
    assert by["PMM_16"]["json-schema"] == {"type": "integer", "enum": [0, 1]}
    assert "bracket typo fixed" in " ".join(by["PMM_16"]["_flags"])
    assert by["MXLEN_X"]["json-schema"] == {"type": "string", "enum": ["ro1", "ro2"]} and "kept as written" in " ".join(by["MXLEN_X"]["_flags"])
    assert g.parse_legal_values("{ro1, ro2, rw}")[0] == {"type": "string", "enum": ["ro1", "ro2", "rw"]}   # not read-only-1
    assert "one value per bit" in " ".join(by["MASKY"]["_flags"])
    e, _ = read([row("SAME"), row("SAME")])                 # same Name, no numbered row ids: names unchanged, still a duplicate
    assert [x["name"] for x in e] == ["SAME", "SAME"]
    skipped = []
    assert len(g.prepare_entries(e, skipped)) == 1 and skipped


def test_review_2026_11_24_or_not_and_mxlen():
    """Independent review 2026-11-24: 'or' / '|' / 'unless' / 'not' never become an 'and'; MXLEN (one integer) uses equal."""
    known = {"FOO_A", "FOO_B", "MCOUNTINHIBIT_IMPLEMENTED"}
    for text in ("Sm and (FOO_A = 1 || FOO_B = 1)", "Sm unless FOO_A = 1"):
        conds, ne = g.parse_param_conditions(text, "SELF", known)
        assert conds == [] and ne, (text, conds)
    # second review: only the clause holding the condition counts; an 'or' / '|' in a bracketed note does not block it
    conds, ne = g.parse_param_conditions("FOO_A == True (derived from FOO_B!=0 | X_Y!=0)", "SELF", known)
    assert conds == [{"name": "FOO_A", "equal": True}] and any("FOO_B" in x for x in ne), (conds, ne)
    c, _, _, _ = g.parse_xlen_conditions("H extension implemented AND HSXLEN = 64 (not for RV32)")
    assert c == [{"name": "SXLEN", "includes": 64}], c
    c, _, _, vr = g.parse_xlen_conditions("Sm and MXLEN = 32")
    assert c == [{"name": "MXLEN", "equal": 32}], c
    c, _, _, vr = g.parse_xlen_conditions("Sm and SXLEN = 64")
    assert c == [{"name": "SXLEN", "includes": 64}], c
    c, _, _, vr = g.parse_xlen_conditions("S or SXLEN = 64")
    assert c == [] and vr, (c, vr)


def test_review_2026_11_24_free_text_and_legal_values():
    d, conf, _ = g.parse_conditions_freetext("S supported but not H")
    assert d == [{"kind": "extension", "instances": ["S"]}] and conf == "low", d          # H is excluded, not "any of S, H"
    s, conf, note = g.parse_legal_values("Boolean, but must be false if S is absent")
    assert s == {"type": "boolean"} and conf == "medium" and "not encoded" in note       # the constraint is flagged, not dropped
    assert g.parse_legal_values("boolean")[1] == "high"
    s, conf, _ = g.parse_legal_values("0, 1, 2 ... 31")
    assert s == {"type": "integer", "minimum": 0, "maximum": 31}, s                       # not the enum [0, 1, 2, 31]
    s, _, _ = g.parse_legal_values("8, 16, 32 ... 256")
    assert s == {"type": "integer", "enum": [8, 16, 32, 64, 128, 256]}, s
    s, conf, _ = g.parse_legal_values("1, 3, 4 ... 9")
    assert s == {} and conf == "guess"                                                    # unclear series: nothing written
    assert "no stated stopping point" not in g.parse_legal_values("values fetched: 4, 8")[2]                # 'fetched' is not 'etc'
    assert g.parse_legal_values("etc: 4, 8")[2].startswith("List has no stated stopping point")             # ... but 'etc' is
    for t in ("0, 1, 2 ... 31.", "0, 1, 2, ..., 31 (inclusive)"):
        assert g.parse_legal_values(t)[0] == {"type": "integer", "minimum": 0, "maximum": 31}, t
    assert g.parse_legal_values("Boolean (true/false)")[1] == "high"                                       # synonyms are not extra text
    for text, gone, kept in (("S supported and H not implemented", "H", "S"), ("U-mode implemented, not S-mode", "S-mode", "U-mode"),
                             ("Unless H is implemented, S", "H", "S")):
        d, conf, _ = g.parse_conditions_freetext(text)
        assert d and gone not in d[0]["instances"] and kept in d[0]["instances"] and conf == "low", (text, d)
    d, _, _ = g.parse_conditions_freetext("Sm and any of Zicbom, Zicboz but not Zicbop")
    assert "Zicbop" not in str(d), d
    d, conf, _ = g.parse_conditions_freetext("If S-mode unimplemented then ro0 else S-mode")      # an 'if' value rule is not an exclusion
    assert d and "S-mode" in d[0]["instances"], d


def test_review_2026_11_24_writer_clears_old_files_and_scorer_uses_generator_names():
    d = tempfile.mkdtemp()
    Path(d, "STALE_FROM_OLD_SHEET.yaml").write_text("---\n"); Path(d, "REVIEW_NEEDED.txt").write_text("from an earlier run\n")
    f = sheet([["U1", "Yes", "**NEW_ONE**", "d", None, "boolean", "Sm", "REAL_ONE"],
               ["U2.7", "Yes", "PMM", "d", None, "boolean", "Sm", None], ["U2.16", "Yes", "PMM", "d", None, "boolean", "Sm", None],
               ["U3", "Yes", "DUP", "d", None, "boolean", "Sm", "REAL_DUP"], ["U4", "Yes", "DUP", "d", None, "boolean", "Sm", "OTHER"]])
    e, _ = g.read_sheet(f, "Parms", {}, "Yes")
    skipped = []
    written, _, _ = g.write_yaml_files(g.prepare_entries(e, skipped), skipped, d)
    assert not Path(d, "STALE_FROM_OLD_SHEET.yaml").exists() and "NEW_ONE.yaml" in written
    assert g.scored_rows(f, "Parms", "Yes") == [("NEW_ONE", "REAL_ONE"), ("PMM_7", None), ("PMM_16", None), ("DUP", "REAL_DUP")]
    assert [g.row_id_suffix(x) for x in ("U099.7", "U099m.16", "U099s16", "U3", "U003", None)] == ["7", "16", "16", None, None, None]
    f2 = sheet([["U5", "Yes", "ASIDLEN_A\nASIDLEN_B", "d", None, "boolean", "Sm", "ASID_WIDTH"]])
    assert g.scored_rows(f2, "Parms", "Yes") == [("ASIDLEN_A", None), ("ASIDLEN_B", None)]       # one UDB file is not scored twice
    hand = tempfile.mkdtemp(); Path(hand, "HAND_WRITTEN.yaml").write_text("---\n")
    try:
        g.write_yaml_files([], [], hand); raise AssertionError("must refuse")
    except SystemExit:
        assert Path(hand, "HAND_WRITTEN.yaml").exists()                                          # a folder it did not write is never cleared


def test_if_unimplemented_then_names_the_condition():
    """'If U-mode unimplemented then ro0 else if S-mode is implemented then ...' (row U196): the field exists with U; S only picks the value."""
    d, c, note = g.parse_conditions_freetext("If U-mode unimplemented then ro0 else if S-mode is implemented then UXLEN ≤ SXLEN else UXLEN ≤ MXLEN")
    assert d == [{"kind": "extension", "instances": ["U-mode"]}] and c == "medium" and "value rules" in note, (d, note)
    d, _, _ = g.parse_conditions_freetext("If S-mode unimplemented then ro0 else SXLEN ≤ MXLEN")
    assert d[0]["instances"] == ["S-mode"]
    d, _, _ = g.parse_conditions_freetext("Zicbom and S supported")       # unchanged
    assert d[0]["instances"] == ["Zicbom", "S"] and d[0]["op"] == "allOf"


def test_fill_gaps_policy_never_replaces_a_rule_answer():
    """--llm-policy fill-gaps (2026-12-01): Claude may fill only an empty schema or a fallback definedBy; a rule's answer stays."""
    e = {"name": "X", "json-schema": {"type": "boolean"}, "impl-defs": [{"kind": "extension", "instances": ["Sm"]}], "description": "d",
         "_flags": ["legal_values [medium]: guessed"], "_tag_used": None, "_raw": {}}
    llm = lambda raw, entry: ({"schema": {"type": "integer"}, "definedBy": {"extension": {"name": "S"}}}, "llm [test]")
    out = g.prepare_entries([dict(e)], [], llm, "fill-gaps")
    assert "_override" not in out[0][0], out[0][0]                      # schema was filled by the rules (even if doubtful): kept
    gap = dict(e, **{"json-schema": {}, "_flags": ["conditions [missing, no tag -- free text only]: empty"]})
    out = g.prepare_entries([gap], [], llm, "fill-gaps")
    assert out[0][0]["_override"] == {"schema": {"type": "integer"}, "definedBy": {"extension": {"name": "S"}}}
    assert any("AI DRAFT" in f for f in out[0][1])
    assert g.gap_fields({"json-schema": {"type": "boolean"}}, ["conditions [medium, free-text fallback]: x"]) == set()
    for f in ("conditions [guess, no tag -- free text only]: x", "conditions [no extension found]: x", "conditions [missing, x]: y"):
        assert g.gap_fields({"json-schema": {"type": "boolean"}}, [f]) == {"definedBy"}, f     # every extension-I fallback is a gap
    # the label names only the fields that really differ from the rules' file (outside review 2026-12-01: MHARTID said definedBy too)
    only_schema = lambda raw, entry: ({"schema": {"type": "integer"}}, "llm [test]")
    out = g.prepare_entries([dict(gap)], [], only_schema, "fill-gaps")
    assert any(f.startswith("llm: AI DRAFT for schema ") for f in out[0][1]), out[0][1]
    same_as_rules = lambda raw, entry: ({"definedBy": {"extension": {"name": "Sm"}}}, "llm [test]")
    fb = dict(e, **{"_flags": ["conditions [missing, no tag -- free text only]: empty"]})
    out = g.prepare_entries([fb], [], same_as_rules, "fill-gaps")
    assert any("equals the rules'" in f for f in out[0][1]), out[0][1]


def test_fill_gaps_is_the_default_everywhere():
    """prepare_entries, the generator's --llm-policy, pipeline.py's --llm-policy and the pipeline context all default to fill-gaps."""
    import inspect, re as _re
    from pathlib import Path as _P
    import sys as _sys
    assert inspect.signature(g.prepare_entries).parameters["policy"].default == "fill-gaps"
    root = _P(__file__).resolve().parent.parent / "scripts"
    for f in ("generate_udb_yaml_from_sheet.py", "pipeline.py"):
        src = (root / f).read_text(encoding="utf-8")
        assert _re.search(r'"--llm-policy".*?default="fill-gaps"', src, _re.S), f
    _sys.path.insert(0, str(root / "agents")); _sys.path.insert(0, str(root))
    from agents.base import Context
    assert Context.__dataclass_fields__["llm_policy"].default == "fill-gaps"


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")

