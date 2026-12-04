"""Tests of the James route (code paths, not results): the vendored originals are untouched, the patch is only what PATCH.diff says,
and it changes NOTHING for input that does not use the two new optional fields.  Run: python tests/test_james_route.py"""
import filecmp, hashlib, json, subprocess, sys, tempfile
from pathlib import Path
import yaml

ROUTE = Path(__file__).resolve().parent.parent / "scripts" / "james_route"
# Rows that use nothing new: single extension, several extensions (anyOf), base kind, no instances (falls back to I), a note, a def_filename, requirements.
PLAIN = [
    {"name": "ONE_EXT", "long-name": "One", "description": "d", "json-schema": {"type": "boolean"}, "impl-defs": [{"kind": "extension", "instances": ["Sm"]}]},
    {"name": "TWO_EXT", "long-name": "Two", "description": "d", "note": "n", "json-schema": {"type": "integer"},
     "impl-defs": [{"kind": "extension", "instances": ["Zcmt", "Ssstateen"]}]},
    {"name": "BASE_KIND", "long-name": "Base", "description": "d", "json-schema": {}, "impl-defs": [{"kind": "base", "instances": ["RV64"]}]},
    {"name": "NO_IMPLDEF", "long-name": "None", "json-schema": {"type": "boolean"}, "def_filename": "x.yaml", "requirements": {"a": 1}},
]
NEW = [
    {"name": "TWO_EXT_AND", "long-name": "Two, both needed", "description": "d1", "json-schema": {"type": "boolean"},
     "impl-defs": [{"kind": "extension", "instances": ["Zcmt", "Ssstateen"], "op": "allOf"}]},
    {"name": "WITH_PARAM_COND", "long-name": "Needs another parameter", "description": "d2", "json-schema": {"type": "boolean"},
     "impl-defs": [{"kind": "extension", "instances": ["H"]}], "x-param-conditions": [{"name": "SXLEN", "includes": 64}]},
]


def run(script, cwd, params, out):
    out = Path(out); pj = out / "params.json"; pj.write_text(json.dumps({"parameters": params}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(script), "-i", str(pj), "-o", str(out / "y")], cwd=cwd, capture_output=True, text=True)
    return r, out / "y"


def both(params):
    d = tempfile.mkdtemp()
    (Path(d) / "a").mkdir(); (Path(d) / "b").mkdir()
    ra, ya = run(ROUTE / "original" / "export_params_to_udb.py", ROUTE / "original", params, Path(d) / "a")
    rb, yb = run(ROUTE / "export_params_to_udb_patched.py", ROUTE, params, Path(d) / "b")
    return ra, ya, rb, yb


def test_originals_are_untouched():
    for line in (ROUTE / "original" / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        assert hashlib.sha256((ROUTE / "original" / name).read_bytes()).hexdigest() == digest, f"{name} was edited"


def test_patch_is_one_small_hunk():
    diff = (ROUTE / "PATCH.diff").read_text().splitlines()
    assert sum(1 for l in diff if l.startswith("@@")) == 1, "the patch must stay a single hunk"
    changed = [l for l in diff if l[:1] in "+-" and l[:3] not in ("+++", "---")]
    assert len(changed) <= 12, f"patch grew to {len(changed)} changed lines"


def test_patched_output_is_byte_identical_when_new_fields_are_not_used():
    ra, ya, rb, yb = both(PLAIN)
    assert ra.returncode == 0 and rb.returncode == 0
    names = sorted(p.name for p in ya.glob("*.yaml"))
    assert names == sorted(p.name for p in yb.glob("*.yaml")) and len(names) == len(PLAIN)
    assert not filecmp.cmpfiles(ya, yb, names, shallow=False)[1], "a file differs from James's original output"


def test_patched_writes_allof_and_param_condition():
    ra, ya, rb, yb = both(NEW)
    f = {p.stem: yaml.safe_load(open(p, encoding="utf-8")) for p in yb.glob("*.yaml")}
    assert f["TWO_EXT_AND"]["definedBy"] == {"extension": {"allOf": [{"name": "Zcmt"}, {"name": "Ssstateen"}]}}
    assert f["WITH_PARAM_COND"]["definedBy"] == {"allOf": [{"extension": {"name": "H"}}, {"param": {"name": "SXLEN", "includes": 64}}]}


def test_original_loses_what_the_patch_keeps():
    ra, ya, rb, yb = both(NEW)
    f = {p.stem: yaml.safe_load(open(p, encoding="utf-8")) for p in ya.glob("*.yaml")}
    assert f["TWO_EXT_AND"]["definedBy"] == {"extension": {"anyOf": [{"name": "Zcmt"}, {"name": "Ssstateen"}]}}     # "A and B" became "A or B"
    assert f["WITH_PARAM_COND"]["definedBy"] == {"extension": {"name": "H"}}                                       # condition dropped


def test_missing_long_name_still_stops_the_run_exactly_as_in_the_original():
    bad = [{"name": "NO_LONG_NAME", "description": "d", "json-schema": {}, "impl-defs": []}]
    ra, ya, rb, yb = both(bad)
    assert ra.returncode != 0 and rb.returncode != 0 and not list(ya.glob("*.yaml")) and not list(yb.glob("*.yaml"))


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
