"""Unit tests for scripts/benchmark_description_only.py (fixtures only, no Claude call). Run from udb-param-yaml/:
    python tests/test_desc_only.py
They test code paths (retrieval never shows the answer or a held-out file); they are not a score."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import benchmark_description_only as B


def _files():
    mk = lambda n, d: (n, {"name": n, "description": d, "schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}})
    return [mk("MUTABLE_MISA_A", "Whether misa.A is writable"), mk("MUTABLE_MISA_B", "Whether misa.B is writable"),
            mk("MUTABLE_MISA_C", "Whether misa.C is writable"), mk("MTVAL_WIDTH", "Width of the mtval CSR")]


def test_retrieval_ranks_siblings_and_never_returns_excluded():
    r = B.Retriever(_files())
    top = [n for n, _, _ in r.top("MUTABLE_MISA_D", "Whether misa.D is writable", 3, exclude=set())]
    assert set(top) == {"MUTABLE_MISA_A", "MUTABLE_MISA_B", "MUTABLE_MISA_C"}, top
    top = [n for n, _, _ in r.top("MUTABLE_MISA_A", "Whether misa.A is writable", 4, exclude={"MUTABLE_MISA_A", "MUTABLE_MISA_B"})]
    assert "MUTABLE_MISA_A" not in top and "MUTABLE_MISA_B" not in top and len(top) == 2, top


def test_examples_never_self_heldout_or_family():
    mk = lambda n: (n, {"name": n, "description": "counter width bits", "schema": {}, "definedBy": {}})
    names = ["HPM_COUNTER3_WIDTH", "HPM_COUNTER4_WIDTH", "HPM_COUNTER5_WIDTH", "MUTABLE_MISA_A", "MUTABLE_MISA_B", "OTHER_WIDTH", "COUNTER_BITS"]
    held = {"HPM_COUNTER5_WIDTH", "OTHER_WIDTH"}
    pool = B.retrieval_pool([mk(n) for n in names], held)
    assert not ({n for n, _ in pool} & held)
    r = B.Retriever(pool)
    for n in names:
        for mode in ("none", "digits", "sibling"):
            top, _ = B.examples_for(r, pool, n, "counter width bits", 10, held, mode)
            got = {x for x, _, _ in top}
            assert n not in got and not (got & held), (n, mode, got)
            if mode == "digits":
                assert not any(B.family(x) == B.family(n) for x in got), (n, got)
            if mode == "sibling":
                assert not any(B.sibling(x, n) for x in got), (n, got)
    assert B.sibling("MUTABLE_MISA_A", "MUTABLE_MISA_B") and B.family("MUTABLE_MISA_A") != B.family("MUTABLE_MISA_B")
    # one-part names are siblings only by digit-family (step L1): VLEN / MXLEN are not, SV39 / SV48 are
    assert not B.sibling("VLEN", "MXLEN") and not B.sibling("VLEN", "VUXLEN") and B.sibling("SV39", "SV48")
    assert B.sibling("SXLEN_A", "SXLEN_B") and not B.sibling("A_B", "C_D")
    assert B.family("SV39_TRANSLATION") == B.family("SV48_TRANSLATION") == "SV_TRANSLATION"


def test_sample_is_dev_only_and_spread():
    names = [f"P{i:03d}" for i in range(30)]
    held = {n for i, n in enumerate(names) if i % 3 == 2}
    s = B._sample_dev(names, held, 5)
    assert len(s) == 5 and not (set(s) & held) and s == sorted(s) and s[0] == "P000", s


def test_tokens_use_name_parts_and_description_words():
    assert B._tokens("HPM_COUNTER_EN", "Which counters exist") == ["hpm", "counter", "en", "which", "counters", "exist"]


def test_v4_context_never_names_banned_parameters():
    """context_v4 on a tiny UDB tree: CSR fields of the SIMILAR parameters only; a field (or extension text) that also names this parameter,
    a held-out or an unseen name is dropped; the rule text is used only for an impl-def rule naming this parameter; the assert fires on a leak."""
    import json, tempfile, yaml
    import context_v4
    d = Path(tempfile.mkdtemp()); u = d / "udb"
    (u / "spec/std/isa/csr").mkdir(parents=True); (u / "spec/std/isa/ext").mkdir(parents=True); (d / "rules").mkdir()
    csr = {"kind": "csr", "name": "mfoo", "long_name": "Foo", "definedBy": {"extension": {"name": "Sm"}}, "fields": {
        "A": {"location": 0, "type()": "return SIMILAR_A ? RW : RO;", "reset_value()": "0"},
        "B": {"location": 1, "type()": "return SIMILAR_A && TARGET_X ? RW : RO;", "reset_value()": "0"},     # names the target: dropped
        "C": {"location": 2, "type()": "return SIMILAR_A && HELD_Y ? RW : RO;", "reset_value()": "0"},       # names a held-out: dropped
        "D": {"location": 3, "type()": "return UNSEEN_Z;", "reset_value()": "0"}}}                         # uses no example: not shown
    yaml.safe_dump(csr, open(u / "spec/std/isa/csr/mfoo.yaml", "w"))
    yaml.safe_dump({"name": "Sm", "long_name": "Machine", "versions": [{"version": "1.12.0"}], "description": "machine mode"},
                   open(u / "spec/std/isa/ext/Sm.yaml", "w"))
    yaml.safe_dump({"normative_rule_definitions": [{"name": "TARGET_X", "impl-def-behavior": True, "tag": "norm:x", "instance": "Sm"},
                                                   {"name": "OTHER", "impl-def-behavior": True, "tag": "norm:o", "instance": "Sm"}]},
                   open(d / "rules" / "r.yaml", "w"))
    (d / "norm.json").write_text(json.dumps({"rules": [{"name": "norm:x", "text": "The target is implementation-defined."},
                                                      {"name": "norm:o", "text": "Other rule."}]}))
    c = context_v4.Context(u, rule_dir=d / "rules", james=d / "norm.json")
    text, found = c.block("TARGET_X", ["SIMILAR_A"], {"HELD_Y", "UNSEEN_Z"})
    assert "field A" in text and "field B" not in text and "field C" not in text and "field D" not in text, text
    assert "norm:x" in text and "norm:o" not in text and "extension Sm" in text and found == {"rule": True, "csr": 1, "ext": 1}, (text, found)
    text, found = c.block("NO_RULE", ["SIMILAR_A"], set())
    assert "Normative rule" not in text and found["rule"] is False
    # a leak in the CSR or extension part stops the run
    c.fields.append(("mbar", "", "{}", "E", 0, "return SIMILAR_A;", "0", '"SIMILAR_A"'))
    c.ext_part = lambda exts: ["- extension Sm: mentions HELD_Y"]
    try:
        c.block("TARGET_X", ["SIMILAR_A"], {"HELD_Y"})
    except AssertionError:
        raise AssertionError("an extension line naming a banned parameter must be dropped, not passed on")
    c.csr_part = lambda ex, banned: (["- CSR leak names HELD_Y"], [])
    try:
        c.block("TARGET_X", ["SIMILAR_A"], {"HELD_Y"})
    except AssertionError:
        pass
    else:
        raise AssertionError("a banned name in the context must stop the run")


def test_v4_requires_pool_exclude_and_never_shows_unseen():
    """benchmark_description_only refuses v4 without --pool-exclude; with it, no unseen or held-out file is an example (checked on the real
    retrieval code with a fixture pool)."""
    import subprocess
    r = subprocess.run([sys.executable, str(Path(B.__file__)), "--gt", "x", "--udb", "y", "--methods", "v4", "--llm", "cached", "-o", str(Path(__file__).resolve().parent / "_never_written")],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "--pool-exclude" in r.stderr, r.stderr
    # a test set (--param-names) without --pool-exclude would show other test-set files as examples (review 2026-11-10): refused
    r = subprocess.run([sys.executable, str(Path(B.__file__)), "--gt", "x", "--udb", "y", "--methods", "v3", "--llm", "cached", "--param-names",
                        "data/unseen_names.txt", "-o", str(Path(__file__).resolve().parent / "_never_written")], capture_output=True, text=True)
    assert r.returncode != 0 and "--pool-exclude" in r.stderr, r.stderr
    mk = lambda n: (n, {"name": n, "description": "counter width bits", "schema": {}, "definedBy": {}})
    names = ["A_WIDTH", "B_WIDTH", "C_WIDTH", "UNSEEN_WIDTH", "HELD_WIDTH"]
    pool = B.retrieval_pool([mk(n) for n in names], {"HELD_WIDTH", "UNSEEN_WIDTH"})
    top, _ = B.examples_for(B.Retriever(pool), pool, "A_WIDTH", "counter width bits", 10, {"HELD_WIDTH", "UNSEEN_WIDTH"}, "none")
    assert {x for x, _, _ in top} == {"B_WIDTH", "C_WIDTH"}, top


def test_csr_hint_rule():
    """csr_hint (D8): CSR names as whole lower-case words; the extension part of the CSR's definedBy (xlen / param dropped); no hint when the
    named CSRs disagree or a name is a stop word; v3csr's user turn gets the hint only when there is one."""
    import csr_hint as H
    idx = {"mstatus": {"extension": {"name": "Sm"}}, "hgatp": {"allOf": [{"xlen": 64}, {"extension": {"name": "H"}}]},
           "sstatus": {"extension": {"name": "S"}}, "time": {"extension": {"name": "Zicntr"}},
           "mhpm": {"allOf": [{"extension": {"name": "Sm"}}, {"param": {"name": "X", "equal": True}}]}}
    assert H.mentioned("Whether `mstatus.FS` and hgatp are set; Mstatus is not a CSR name", idx) == ["mstatus", "hgatp"]
    assert H.hint("Value of hgatp.MODE", idx) == ({"extension": {"name": "H"}}, ["hgatp"])
    assert H.hint("mhpm counters", idx)[0] == {"extension": {"name": "Sm"}}
    assert H.hint("mstatus and sstatus", idx)[0] is None                       # disagree: no hint, never a guess
    assert H.hint("at the same time", idx)[0] is None                          # stop word
    assert H.extension_part({"anyOf": [{"extension": {"name": "A"}}]}) is None
    line = B.csr_hint_line({"extension": {"name": "H"}}, ["hgatp"])
    assert "hgatp" in line and '"H"' in line and line.endswith("\n")


def test_long_name_scoring_and_check():
    """long_name_proposals: exact ignores case, spacing and a final period; token F1 is word overlap; TODO is never scored; an answer
    that is empty, multi-line or the name itself is rejected (and retried)."""
    import long_name_proposals as LN
    assert LN.norm_ln("Number of  PMP entries.") == LN.norm_ln("number of pmp entries")
    assert LN.token_f1("XLEN of machine mode", "machine mode XLEN of") == 1.0 and LN.token_f1("a b", "c") == 0.0
    assert LN.is_todo("TODO") and LN.is_todo("") and not LN.is_todo("Width of HPM counter 3")
    assert LN.check("X", {"long_name": "X"}) and LN.check("X", {"long_name": "a\nb"}) and LN.check("X", {}) and LN.check("X", {"long_name": "X width"}) is None


def test_triage_agreement_rule():
    """candidates_triage: 'all 3 agree' compares definedBy and schema after norm (order inside allOf ignored); a missing run never agrees."""
    import candidates_triage as T
    a = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"allOf": [{"name": "A"}, {"name": "B"}]}}}
    b = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"allOf": [{"name": "B"}, {"name": "A"}]}}}
    c = {"schema": {"type": "integer"}, "definedBy": a["definedBy"]}
    assert T.agree([a, b, a]) and not T.agree([a, b, c]) and not T.agree([a, a, None])


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")
