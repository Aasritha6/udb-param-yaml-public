"""UNIT TESTS ONLY, not a result. The AI agent writer (scripts/agent_writer.py) on fixtures, with a stand-in backend that returns scripted
replies: no network, no API call, no real answer. The stand-in is for these tests only, never for a reported number.
Checks: the prompt hides the name and holds no UDB file content; every guard rejects what it must; the repair loop stops at 3 tries;
the rules' answer is never silently overwritten; saved answers replay only for identical cells; --writer rules files are unchanged.
Run: python tests/test_agent_writer.py"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
os.environ.pop("ANTHROPIC_API_KEY", None)          # nothing here may reach the API
import agent_writer as A                           # noqa: E402

EXTS = {"Sm", "S", "H", "U", "Zicbom", "Zicboz", "Zcmt", "Ssstateen", "V"}
PARAMS = {"SXLEN", "MXLEN", "OTHER_PARAM", "ASID_WIDTH", "FAKE_FEATURE_WIDTH"}


class Fake:
    """Scripted replies, chosen by the turn within the conversation (so every row gets the same script); records what it was sent."""
    label = "fake"

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def __call__(self, system, msgs):
        self.sent.append((system, [dict(m) for m in msgs]))
        r = self.replies[min((len(msgs) - 1) // 2, len(self.replies) - 1)]
        return (r if isinstance(r, str) else json.dumps(r)), {"model": "fake", "tokens": {"input": 10, "output": 5}, "cost_usd": 0.001}


def raw(name="TEST_P", desc="d", legal="boolean", cond="Sm supported", tag=None):
    return {"name": name, "description": desc, "legal_values": legal, "conditions": cond, "tag": tag}


def ctx(r, udb_name=None, tag_exts=(), version=A.PROMPT_VERSION):
    return A.make_context(r, 1, udb_name, set(tag_exts), EXTS, PARAMS, None, version=version)


def ans(schema=None, defined_by=None, es=None, ed=None, unsure=()):
    return {"schema": schema, "definedBy": defined_by, "evidence": {"schema": es, "definedBy": ed}, "unsure": list(unsure), "notes": ""}


def errs(a, C):
    E = A.check_answer(a, C)
    return E["schema"] + E["_"], E["definedBy"] + E["_"]


SM = {"extension": {"name": "Sm"}}


def test_prompt_hides_the_name_and_the_udb_name():
    r = raw("ASIDLEN", desc="ASIDLEN holds the asidlen bits (UDB calls it ASID_WIDTH)", legal="range(0,16)", cond="S supported",
            tag="norm:asidlen_op")
    C = ctx(r, udb_name="ASID_WIDTH")
    cells = A.tool_result("read_cell", {"names": list(C["cells"])}, C)                 # everything the agent can read about the row
    text = (C["system"] + C["user"] + json.dumps(cells)).lower()
    assert "asidlen" not in text and "asid_width" not in text, text
    assert cells["Description"].startswith("PARAM_1 holds the PARAM_1 bits") and cells["Normative Rule Tag"] == "norm:PARAM_1_op", cells
    C1 = ctx(r, udb_name="ASID_WIDTH", version="agent_v1")                                  # v1 puts the cells in the prompt: same masking
    assert "asidlen" not in (C1["system"] + C1["user"]).lower() and "PARAM_1 holds the PARAM_1 bits" in C1["user"]
    assert "ASID_WIDTH" not in C["params"] and "SXLEN" in C["params"]


def test_no_udb_file_content_in_the_prompt():
    """A whole sheet round on a fixture UDB tree: the names of its parameters may be sent, never their file content."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        udb, sheet, saved = make_udb(d), d / "s.xlsx", d / "saved"
        make_sheet(sheet)
        import generate_udb_yaml_from_sheet as g
        entries, skipped = g.read_sheet(sheet, "Parms", {}, "Yes", g.load_known_extensions(str(udb / "spec/schemas")),
                                        g.load_known_params(str(udb / "spec/schemas")))
        prepared = g.prepare_entries(entries, list(skipped))
        fake = Fake([{"tool": "read_cell", "args": {"names": ["Description", "Legal Values", "Conditions"]}},
                     {"tool": "find_params", "args": {"text": "FAKE"}}, {"tool": "submit", "args": {"answer": ans({"type": "boolean"}, SM, "boolean", "Sm")}}])
        old, A.make_backend = A.make_backend, lambda *a, **k: fake
        try:
            rnd = A.sheet_round(entries, prepared, udb, "api", saved, None, None, 0, True, workers=1)
        finally:
            A.make_backend = old
        sent = " ".join(s + " ".join(m["content"] for m in ms) for s, ms in fake.sent)
        assert "FAKE_FEATURE_WIDTH" in sent                                    # a name from the find_params tool is allowed ...
        assert "UNIQUE-DESC-4242" not in sent and "4242" not in sent           # ... the file's content never
        assert "PARAM_1 is a flag" in sent                                     # the cell was read, with the name masked
        for system, msgs in fake.sent:                                          # each conversation hides its own row's name (case ignored)
            own = "known_param" if "PARAM_1" in msgs[0]["content"] else "new_one"
            assert own not in (system + " ".join(m["content"] for m in msgs)).lower(), own
        assert len(list(saved.glob("*.json"))) == len(prepared) == len(rnd["results"])


def test_evidence_names_and_values_are_checked():
    C = ctx(raw(legal="{0, 16, 64}", cond="Sm and OTHER_PARAM = 3"))
    ok = ans({"type": "integer", "enum": [0, 16, 64]}, {"allOf": [SM, {"param": {"name": "OTHER_PARAM", "equal": 3}}]},
             "{0, 16, 64}", "Sm and OTHER_PARAM = 3")
    assert errs(ok, C) == ([], []), errs(ok, C)
    s, _ = errs(dict(ok, evidence={"schema": "{0, 16, 32, 64}", "definedBy": "Sm"}), C)
    assert any(e.startswith("[evidence]") for e in s), s                                       # evidence not in the cells
    _, dd = errs(dict(ok, definedBy={"extension": {"name": "Smfoo"}}), C)
    assert any(e.startswith("[names]") for e in dd), dd                                       # invented extension
    _, dd = errs(dict(ok, definedBy={"allOf": [SM, {"param": {"name": "MADE_UP_PARAM", "equal": 3}}]}), C)
    assert any(e.startswith("[names]") for e in dd), dd                                       # invented parameter
    s, _ = errs(dict(ok, schema={"type": "integer", "enum": [0, 16, 32, 64]}), C)
    assert any("32 is not in the schema evidence" in e for e in s), s                         # a value not in the evidence
    s, _ = errs(ans({"type": "boolean"}, None, "Sm and OTHER_PARAM = 3"), ctx(raw(legal=None, cond="Sm and OTHER_PARAM = 3")))
    assert any("boolean" in e for e in s), s                                                  # a type with no evidence (MHARTID-like)
    _, dd = errs(ans(None, {"extension": {"name": "Sm", "version": ">= 1.12.0"}}, None, "Sm supported"), ctx(raw(cond="Sm supported")))
    assert any("version" in e for e in dd), dd                                                # a version from memory (MCONFIGPTR)


def test_or_and_not_next_to_a_param_condition_are_not_allof():
    good = {"allOf": [{"extension": {"name": "H"}}, {"param": {"name": "SXLEN", "includes": 64}}]}
    _, dd = errs(ans(None, good, None, "H implemented and HSXLEN = 64"), ctx(raw(cond="H implemented and HSXLEN = 64")))
    assert dd == [], dd                                                                       # HSXLEN -> SXLEN, 'includes'
    _, dd = errs(ans(None, good, None, "H implemented and SXLEN = 64 or MXLEN = 32"), ctx(raw(cond="H implemented and SXLEN = 64 or MXLEN = 32")))
    assert any(e.startswith("[logic]") for e in dd), dd
    _, dd = errs(ans(None, good, None, "H implemented unless SXLEN = 64"), ctx(raw(cond="H implemented unless SXLEN = 64")))
    assert any(e.startswith("[logic]") for e in dd), dd
    _, dd = errs(ans(None, {"extension": {"allOf": [{"name": "S"}, {"name": "H"}]}}, None, "S but not H"), ctx(raw(cond="S but not H")))
    assert any("excludes 'H'" in e for e in dd), dd                                           # 'S but not H': H dropped
    _, dd = errs(ans(None, {"extension": {"name": "S"}}, None, "S but not H"), ctx(raw(cond="S but not H")))
    assert dd == [], dd
    c = "If U-mode unimplemented then ro0 else if S-mode is implemented then X else Y"
    _, dd = errs(ans(None, {"extension": {"allOf": [{"name": "U"}, {"name": "S"}]}}, None, "If U-mode unimplemented"), ctx(raw(cond=c)))
    assert any("only picks the value" in e for e in dd), dd
    _, dd = errs(ans(None, {"extension": {"name": "U"}}, None, "If U-mode unimplemented"), ctx(raw(cond=c)))
    assert dd == [], dd
    _, dd = errs(ans(None, {"extension": {"anyOf": [{"name": "Zicbom"}, {"name": "S"}]}}, None, "Zicbom and S supported"),
                 ctx(raw(cond="Zicbom and S supported")))
    assert any("anyOf" in e for e in dd), dd                                                  # 'and' is not anyOf


def test_keep_or_flag_cases():
    C = ctx(raw(legal="{ro1, ro2}"))
    s, _ = errs(ans({"type": "string", "enum": ["read-only-1", "read-only-2"]}, None, "{ro1, ro2}"), C)
    assert any(e.startswith("[keep]") for e in s), s                                          # never map the WARL codes
    s, _ = errs(ans({"type": "integer", "enum": [32, 64]}, None, "{ro1, ro2}"), C)
    assert s, s
    s, _ = errs(ans({"type": "string", "enum": ["ro1", "ro2"]}, None, "{ro1, ro2}"), C)
    assert s == [], s                                                                         # kept as written
    C = ctx(raw(legal="2, 4, 8, ..."))
    s, _ = errs(ans({"type": "integer", "enum": [2, 4, 8]}, None, "2, 4, 8"), C)
    assert any("ends with '...'" in e for e in s), s                                         # not truncated
    assert errs(ans(None, None), C) == ([], [])                                                # null is fine
    s, _ = errs(ans({"type": "string", "enum": ["RO0", "RW"]}, None, "subset of MENVCFG_CBIE_LEGAL"), ctx(raw(legal="subset of MENVCFG_CBIE_LEGAL")))
    assert any("subset of" in e for e in s), s
    C = ctx(raw(legal="- Read only 1 - Writable - Copy (of mstateen.JVT)"))
    s, _ = errs(ans({"type": "string", "enum": ["read-only-1", "rw"]}, None, "- Read only 1 - Writable"), C)
    assert any("Copy" in e for e in s), s                                                     # the copy option is not dropped
    s, _ = errs(ans({"type": "string", "enum": ["read-only-1", "rw", "Copy (of mstateen.JVT)"]}, None,
                    "- Read only 1 - Writable - Copy (of mstateen.JVT)"), C)
    assert s == [], s                                                                         # the rules' own code mapping is allowed


def test_tag_extension_cannot_be_replaced():
    C = ctx(raw(cond="S-mode supported"), tag_exts={"Sm"})
    _, dd = errs(ans(None, {"extension": {"name": "S"}}, None, "S-mode supported"), C)
    assert any(e.startswith("[tag]") for e in dd), dd
    _, dd = errs(ans(None, SM, None, "Sm"), C)
    assert dd == [], dd


def test_repair_loop_stops_at_three_tries_and_flags_the_field():
    for v in ("agent_v1", "agent_v2"):                                                    # one prompt + repair, and the tool loop
        _repair_loop(v)


def _repair_loop(v):
    ctx_ = lambda r: ctx(r, version=v)
    with tempfile.TemporaryDirectory() as d:
        r = raw(legal="boolean", cond="Sm supported")
        bad = ans({"type": "boolean"}, SM, "a boolean flag", "Sm supported")              # schema evidence not in the cells
        fake = Fake([bad])
        R = A.run_agent(r, ctx_(r), "api", fake, d, version=v)
        assert len(fake.sent) == 3 and R["tries"] == 3, len(fake.sent)
        assert R["status"] == {"schema": "rejected", "definedBy": "ok"}, R["status"]
        assert "is not in the row's cells" in fake.sent[1][1][-1]["content"]                   # the exact errors are sent back
        assert any(A.NO_ANSWER in f and "[schema]" in f for f in A.agent_flags(R)), A.agent_flags(R)
        fake2 = Fake([bad, ans({"type": "boolean"}, SM, "boolean", "Sm supported")])          # a repair that works
        R2 = A.run_agent(r, ctx_(r), "api", fake2, d, version=v)
        assert R2["tries"] == 2 and R2["status"] == {"schema": "ok", "definedBy": "ok"}, R2
        budget = A.Budget(0.0000001, "claude-sonnet-5-5")                                     # --max-cost: refused before the call
        fake3 = Fake([bad])
        R3 = A.run_agent(r, ctx_(r), "api", fake3, d, budget=budget, version=v)
        assert fake3.sent == [] and R3.get("stopped_by_budget"), R3


def test_rules_field_is_never_silently_overwritten():
    e = {"name": "P", "long-name": "P", "description": "d", "json-schema": {"type": "boolean"},
         "impl-defs": [{"kind": "extension", "instances": ["Sm"]}], "_param_conds": [], "_ext_versions": {}, "_requirements": None}
    R = {"status": {"schema": "ok", "definedBy": "ok"}, "values": {"schema": {"type": "integer", "enum": [1]}, "definedBy": SM},
         "evidence": {"schema": "1", "definedBy": "Sm"}, "tries": 1, "unsure": [], "errors": {}}
    ce, flags, c = A.cross_check(e, ["x"], False, R)
    assert not ce.get("_override") and c == {"agree": 1, "disagree": 1, "agent_kept": 0}, (ce, c)
    assert any(f.startswith("AI AGENT vs RULES [schema]") and "written: RULES" in f for f in flags), flags
    assert any("agrees with rules" in f for f in flags)
    gap = dict(e, **{"json-schema": {}})                                                     # the rules gave nothing: the agent's value is used
    ce, flags, c = A.cross_check(gap, ["x"], False, R)
    assert ce["_override"] == {"schema": {"type": "integer", "enum": [1]}} and c["agent_kept"] == 1, ce
    assert any("written: AGENT" in f for f in flags)
    fallback = dict(e, **{"impl-defs": [{"kind": "extension", "instances": ["I"]}]})
    R_d = dict(R, values={"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "S"}}})
    ce, _, _ = A.cross_check(fallback, ["conditions [missing]: empty"], True, R_d)          # a tag-resolved definedBy is never replaced
    assert not ce.get("_override"), ce


def test_saved_answer_replays_only_for_identical_cells():
    with tempfile.TemporaryDirectory() as d:
        r = raw(legal="boolean", cond="Sm supported")
        fake = Fake([ans({"type": "boolean"}, SM, "boolean", "Sm supported")])
        R = A.run_agent(r, ctx(r), "api", fake, d)
        assert R["status"]["schema"] == "ok" and len(list(Path(d).glob("*.json"))) == 1
        rec = json.loads(next(Path(d).glob("*.json")).read_text())
        assert rec["cells_sha"] == A.cells_sha(r) and rec["prompt_version"] == A.PROMPT_VERSION and rec["tries"][0]["reply"]
        Rc = A.run_agent(r, ctx(r), "cached", None, d)
        assert Rc["values"] == R["values"] and Rc["tries"] == 1, Rc                              # same cells: replayed, no backend
        r2 = dict(r, legal_values="range(0,7)")
        Rs = A.run_agent(r2, ctx(r2), "cached", None, d)
        assert Rs["tries"] == 0 and "stale" in Rs["note"], Rs                                  # changed cells: never replayed
        Rd = A.run_agent(dict(r, name="OTHER"), ctx(dict(r, name="OTHER")), "api", Fake([ans()]), d, save=False)
        assert Rd["tries"] == 1 and len(list(Path(d).glob("*.json"))) == 1                     # a dry run saves nothing


def test_writer_rules_is_byte_identical_and_agent_without_answers_changes_no_file():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        udb, sheet = make_udb(d), d / "s.xlsx"
        make_sheet(sheet)
        outs = {}
        for tag, extra in (("default", []), ("rules", ["--writer", "rules"]),
                           ("agent", ["--writer", "agent", "--llm", "cached", "--agent-saved", str(d / "none")])):
            r = subprocess.run([sys.executable, str(SCRIPTS / "pipeline.py"), "--xlsx", str(sheet), "--udb", str(udb), "-o", str(d / tag)] + extra,
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr
            outs[tag] = {p.name: p.read_bytes() for p in (d / tag / "yaml").glob("*.yaml")}
        assert outs["default"] and outs["default"] == outs["rules"] == outs["agent"]
        assert "AI AGENT [schema]: not run" in (d / "agent" / "yaml" / "REVIEW_NEEDED.txt").read_text()
        stages = lambda t: sorted(x.name for x in (d / t / "stages").glob("*.json"))
        assert stages("default") == stages("rules") and "05_evaluator.json" in stages("rules")          # rules: roles unchanged
        assert "03_ai_writer.json" in stages("agent") and "04_writer.json" in stages("agent")           # agent: the AI writer role
        assert "AI AGENT" not in (d / "rules" / "yaml" / "REVIEW_NEEDED.txt").read_text()


def test_tool_loop_uses_tools_then_submits():
    with tempfile.TemporaryDirectory() as d:
        r = raw("SXLEN_MODE_X", desc="a flag", legal="boolean", cond="H implemented and HSXLEN = 64")
        C = ctx(r)
        assert "UDB parameter names you may use" not in C["user"] and "Extension names in UDB" not in C["system"]   # no lists: tools
        assert "HSXLEN" not in C["user"] and "Conditions (" in C["user"]                       # the cells are read with read_cell
        good = ans({"type": "boolean"}, {"allOf": [{"extension": {"name": "H"}}, {"param": {"name": "SXLEN", "includes": 64}}]},
                   "boolean", "H implemented and HSXLEN = 64")
        fake = Fake([{"tool": "read_cell", "args": {"names": ["Legal Values", "Conditions"]}},
                     {"tool": "is_extension", "args": {"name": "H"}}, {"tool": "find_params", "args": {"text": "XLEN"}},
                     {"tool": "check", "args": {"answer": good}}, {"tool": "submit", "args": {"answer": good}}])
        R = A.run_agent(r, C, "api", fake, d)
        assert R["status"] == {"schema": "ok", "definedBy": "ok"} and R["tries"] == 1 and R["turns"] == 5, R
        assert R["tool_calls"] == {"read_cell": 1, "is_extension": 1, "find_params": 1, "check": 1, "submit": 1}, R["tool_calls"]
        msgs = fake.sent[-1][1]
        assert "H implemented and HSXLEN = 64" in msgs[2]["content"] and '"real_udb_extension": true' in msgs[4]["content"]
        assert '"SXLEN"' in msgs[6]["content"] and '"errors": []' in msgs[8]["content"]
        Rc = A.run_agent(r, ctx(r), "cached", None, d)                                       # the saved turns replay to the same answer
        assert Rc["values"] == R["values"] and Rc["turns"] == 5, Rc


def test_tool_results_are_names_only_and_hide_the_family():
    C = A.make_context(raw("ASIDLEN"), 1, "ASID_WIDTH", set(), EXTS, PARAMS | {"VMID_WIDTH"}, None)
    assert A.tool_result("find_params", {"text": "WIDTH"}, C) == {"matches": ["FAKE_FEATURE_WIDTH"]}   # not its UDB name, not the sibling VMID_WIDTH
    assert A.tool_result("is_extension", {"name": "Zfoo"}, C)["real_udb_extension"] is False
    assert A.tool_result("find_extensions", {"text": "zic"}, C) == {"matches": ["Zicbom", "Zicboz"]}
    assert A.tool_result("check", {"answer": ans({"type": "boolean"}, None, "nope")}, C)["errors"]
    assert "unknown tool" in A.tool_result("read_udb_file", {"name": "ASID_WIDTH"}, C)["error"]       # there is no file tool
    assert A.tool_result("read_cell", {"names": ["Name"]}, C)["unknown"] == ["Name"]                  # the Name cell is not readable
    assert A.tool_result("read_cell", {"names": ["Legal Values"]}, C) == {"Legal Values": "boolean"}


def test_tool_loop_stops_after_max_turns_without_a_submit():
    with tempfile.TemporaryDirectory() as d:
        r = raw()
        fake = Fake([{"tool": "is_extension", "args": {"name": "Sm"}}])
        R = A.run_agent(r, ctx(r), "api", fake, d)
        assert len(fake.sent) == A.MAX_TURNS and R["status"] == {"schema": "rejected", "definedBy": "rejected"}, R
        assert any(A.NO_ANSWER in f for f in A.agent_flags(R))


def test_resume_replays_saved_rows_and_calls_only_the_rest():
    with tempfile.TemporaryDirectory() as d:
        r1, r2 = raw("ROW_ONE"), raw("ROW_TWO")
        good = {"tool": "submit", "args": {"answer": ans({"type": "boolean"}, SM, "boolean", "Sm supported")}}
        A.run_agent(r1, ctx(r1), "api", Fake([good]), d)                                    # saved by an earlier, stopped run
        fake = Fake([good])
        R1 = A.run_agent(r1, ctx(r1), "cli", fake, d, resume=True)
        R2 = A.run_agent(r2, ctx(r2), "cli", fake, d, resume=True)
        assert len(fake.sent) == 1 and R1["src"] == "cached" and R2["src"] == "cli", (R1["src"], R2["src"])
        assert R1["status"] == R2["status"] == {"schema": "ok", "definedBy": "ok"}


def test_memory_sample_is_spread_and_the_same_for_both_runs():
    names = [f"N{i}" for i in range(85)]
    assert A.pick_every(names, 2) == names[::2] and len(A.pick_every(names, 2)) == 43 and A.pick_every(names, 1) == names


# ------------------------------------------------------------------ fixtures

def make_udb(d):
    u = d / "udb"
    (u / "spec/schemas").mkdir(parents=True)
    (u / "spec/schemas/param_schema.json").write_text(json.dumps({"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}))
    (u / "spec/std/isa/param").mkdir(parents=True)
    (u / "spec/std/isa/ext").mkdir(parents=True)
    for e in ("Sm", "S", "H"):
        (u / f"spec/std/isa/ext/{e}.yaml").write_text(f"name: {e}\nkind: extension\n")
    (u / "spec/std/isa/param/FAKE_FEATURE_WIDTH.yaml").write_text(
        "name: FAKE_FEATURE_WIDTH\nkind: parameter\nlong_name: x\ndescription: UNIQUE-DESC-4242\nschema: {type: integer, enum: [4242]}\n"
        "definedBy: {extension: {name: Sm}}\n")
    (u / "spec/std/isa/param/KNOWN_PARAM.yaml").write_text(
        "name: KNOWN_PARAM\nkind: parameter\nlong_name: x\ndescription: x\nschema: {type: boolean}\ndefinedBy: {extension: {name: Sm}}\n")
    return u


def make_sheet(path):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"])
    ws.append(["Yes", "KNOWN_PARAM", "known_param is a flag", None, "boolean", "Sm extension implemented", "KNOWN_PARAM"])
    ws.append(["Yes", "NEW_ONE", "new_one", None, None, None, None])
    wb.save(path)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
