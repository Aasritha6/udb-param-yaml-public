"""Unit tests for scripts/benchmark_groundtruth.py (fixtures only: a tiny fake UDB folder, never the real one)."""
import json, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import yaml
import benchmark_groundtruth as b


def test_render_legal_values():
    assert b.render_legal({"type": "boolean", "default": True}) == ("boolean", "readable")
    assert b.render_legal({"type": "integer", "minimum": 0, "maximum": 16}) == ("range(0,16)", "readable")
    assert b.render_legal({"type": "integer", "enum": [32, 64]}) == ("32, 64", "readable")
    assert b.render_legal({"enum": [8]}) == ("{8}", "readable")
    assert b.render_legal({"type": "string", "enum": ["rw", "read-only-0"]}) == ("Enum of [rw, read-only-0]", "readable")
    assert b.render_legal({"type": "array", "items": {"enum": [32, 64]}})[0].startswith("{32, 64}")
    assert b.render_legal({"$ref": "schema_defs.json#/$defs/uint64"}) == ("64-bit unsigned integer", "plain")
    assert b.render_legal({"allOf": [{"$ref": "x"}, {"not": {"const": 0}}]}) == ("", "empty")


def test_render_conditions():
    assert b.render_conditions({"extension": {"name": "Sm"}}) == "Sm supported"
    assert b.render_conditions({"extension": {"allOf": [{"name": "Zicbom"}, {"name": "Sm"}]}}) == "Zicbom and Sm supported"
    assert b.render_conditions({"extension": {"anyOf": [{"name": "A"}, {"name": "B"}]}}) == "any of A, B supported"
    assert b.render_conditions({"extension": {"name": "Sm", "version": ">= 1.12.0"}}) == "Sm >= 1.12.0 supported"
    assert b.render_conditions({"allOf": [{"extension": {"name": "S"}}, {"param": {"name": "SXLEN", "includes": 64}}]}) == "S and SXLEN includes 64"
    nested = {"param": {"allOf": [{"name": "P", "includes": 0}, {"name": "Q", "equal": "rw"}]}}
    assert b.render_conditions(nested) == "P includes 0 and Q = rw"


def test_held_out_is_every_third_by_sorted_name():
    names = [f"P{i:02d}" for i in range(9, 0, -1)]          # given unsorted
    assert b.held_out(names) == {"P03", "P06", "P09"}
    assert b.held_out(reversed(names)) == b.held_out(names)

def test_failure_types_name_kinds_not_parameters():
    real = {"schema": {"type": "boolean", "default": True}, "definedBy": {"param": {"name": "N", "greaterThan": 0}}}
    ours = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "I"}}}
    assert b.failure_types(real, ours) == ["schema boolean: keys differ (default)",
                                           "definedBy: ours fell back to extension I (real param-cond)"]


def _fake_udb(d):
    (d / "spec/schemas").mkdir(parents=True)
    (d / "spec/schemas/param_schema.json").write_text(json.dumps({"$schema": "http://json-schema.org/draft-07/schema#", "type": "object", "required": ["name", "schema", "definedBy"]}))
    (d / "spec/std/isa/ext").mkdir(parents=True)
    for e in ("Sm", "Zicbom"):
        (d / f"spec/std/isa/ext/{e}.yaml").write_text(yaml.safe_dump({"name": e}))
    p = d / "spec/std/isa/param"; p.mkdir(parents=True)
    files = {"A_IMPLEMENTED": ({"type": "boolean"}, {"extension": {"name": "Sm"}}),
             "B_WIDTH": ({"type": "integer", "minimum": 0, "maximum": 7}, {"extension": {"allOf": [{"name": "Zicbom"}, {"name": "Sm"}]}}),
             "C_ADDR": ({"$ref": "schema_defs.json#/$defs/uint64"}, {"extension": {"name": "Sm", "version": ">= 1.12.0"}})}
    for n, (s, dby) in files.items():
        (p / f"{n}.yaml").write_text(yaml.safe_dump({"name": n, "schema": s, "definedBy": dby}))


def test_end_to_end_on_fixture():
    d = Path(tempfile.mkdtemp())
    _fake_udb(d / "udb")
    gt = d / "gt.json"
    gt.write_text(json.dumps({"parameters": [{"name": n, "description": "d"} for n in ("A_IMPLEMENTED", "B_WIDTH", "C_ADDR", "GONE")]}))
    s = b.run(gt, d / "udb", d / "out", heldout_file=None)   # fixture names: use the rule, not the saved list
    t = s["totals"]
    assert (t["ground_truth_entries"], t["still_in_udb"], t["files_written"], t["valid"]) == (4, 3, 3, 3), t
    # A and B are read correctly; C's version is read (step 16), its uint64 is beyond the reader (counted as a failure, not hidden)
    assert (t["definedBy"], t["schema"], t["both"]) == (3, 2, 2), t
    # C_ADDR is held out, so its failure (uint64 beyond the reader) is counted in the totals but never listed
    assert s["top_failures"] == [], s["top_failures"]
    assert "tests the READER, not the sheet" in (d / "out/BENCHMARK.md").read_text()
    # the split is by sorted name only: of A_IMPLEMENTED, B_WIDTH, C_ADDR the third is held out
    assert {p["name"]: p["split"] for p in s["parameters"]} == {"A_IMPLEMENTED": "dev", "B_WIDTH": "dev", "C_ADDR": "held-out"}
    assert {k: s["split"]["held-out"][k] for k in ("n", "valid", "definedBy", "schema", "both")} == {"n": 1, "valid": 1, "definedBy": 1, "schema": 0, "both": 0}, s["split"]
    assert s["split"]["held-out"]["identical"] == 0 and s["split"]["dev"]["real_has_requirements"] == 0
    assert s["split"]["dev"]["n"] == 2 and s["split"]["dev"]["both"] == 2
    # held-out entries carry the name only: no rendered text, no match, no failure types
    assert [p for p in s["parameters"] if p["split"] == "held-out"] == [{"name": "C_ADDR", "split": "held-out"}]
    assert s["by_schema_kind"] and sum(v["n"] for v in s["by_schema_kind"].values()) == 2
    assert "C_ADDR" not in (d / "out/BENCHMARK.md").read_text()




def test_extra_checks_requirements_description_identical():
    from score_vs_udb import extra_checks
    real = {"name": "X", "long_name": "Long X", "description": "Two\n  lines.", "schema": {"type": "boolean"},
            "definedBy": {"extension": {"allOf": [{"name": "A"}, {"name": "B"}]}}, "requirements": {"idl()": "X -> Y;"}}
    same = {"definedBy": {"extension": {"allOf": [{"name": "B"}, {"name": "A"}]}}, "requirements": {"idl()": "X  ->  Y;"},
            "schema": {"type": "boolean"}, "description": "Two lines.", "long_name": "Long X", "name": "X"}   # key order, list order, spaces
    e = extra_checks(same, real)
    assert e == {"requirements": "match", "real_has_requirements": True, "requirements_match": True, "description_match": True, "identical": True}, e
    e = extra_checks(dict(same, long_name="X", requirements=None, description="Other"), real)
    assert (e["requirements"], e["requirements_match"], e["description_match"], e["identical"]) == ("real only", False, False, False), e
    e = extra_checks({"name": "X"}, {"name": "X"})
    assert e["requirements"] == "both absent" and e["requirements_match"] and e["identical"]


def test_saved_heldout_list_decides_the_split():
    d = Path(tempfile.mkdtemp())
    names = ["P01", "P02", "P03", "P04", "P05", "P06"]
    assert b.write_heldout(names, d / "h.txt", "abc1234") == ["P03", "P06"]
    assert b.load_heldout(d / "h.txt") == {"P03", "P06"}            # comment lines skipped
    assert b.load_heldout(d / "missing.txt") is None
    # the saved list wins over the rule: a name added later does not shift the split
    _fake_udb(d / "udb")
    gt = d / "gt.json"
    gt.write_text(json.dumps({"parameters": [{"name": n, "description": "d"} for n in ("A_IMPLEMENTED", "B_WIDTH", "C_ADDR")]}))
    (d / "h2.txt").write_text("# comment\nA_IMPLEMENTED\n")
    s = b.run(gt, d / "udb", d / "out", heldout_file=d / "h2.txt")
    assert {p["name"]: p["split"] for p in s["parameters"]} == {"A_IMPLEMENTED": "held-out", "B_WIDTH": "dev", "C_ADDR": "dev"}


def test_repo_heldout_list_is_the_rule_applied_once():
    """data/heldout_names.txt: 75 clean names (written once by --write-heldout on UDB cadd46e; do not edit by hand)."""
    from paths import HELDOUT_NAMES
    held = b.load_heldout(HELDOUT_NAMES)
    assert held is not None and len(held) == 75, len(held or ())
    assert all(n == n.strip() and n.upper() == n for n in held)


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")
