"""Unit tests for scripts/udb_native_validate.py with stand-in `ruby`/`bundle` commands (no Ruby, no UDB tools). Run from udb-param-yaml/:
    python tests/test_udb_native.py
They test code paths (skip when tools are missing, report parsing, the real checkout untouched); they are not a result."""
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import udb_native_validate as U


def _fake_udb(d):
    (d / "spec/std/isa/param").mkdir(parents=True)
    (d / "spec/std/isa/param/REAL_ONE.yaml").write_text("name: REAL_ONE\n")
    for f in ("Gemfile", "Rakefile"):
        (d / f).write_text("")
    (d / ".mise.toml").write_text('[tools]\nruby = "9.9.9"\n')
    return d


def _fake_bin(d, rc=0):
    """bundle: `check` succeeds; `exec ruby driver ROOT NAMES...` prints one JSON line per name (REAL_ONE's own file fails idl)."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "ruby").write_text("#!/bin/sh\n"); (d / "ruby").chmod(0o755)
    (d / "bundle").write_text(f"""#!{sys.executable}
import sys, json
a = sys.argv[1:]
if a[0] == "check":
    sys.exit(0)
root, names = a[3], a[4:]
for n in names:
    bad = n == "EMPTY_ONE"
    print(json.dumps({{"name": n, "schema_check": "OK", "idl_type": "FAILED: RuntimeError: unhandled scalar schema" if bad else "OK: Boolean",
                      "condition": "OK: satisfiable"}}))
sys.exit({rc})
""")
    (d / "bundle").chmod(0o755)
    return d


def test_skipped_when_ruby_missing():
    d = _fake_udb(Path(tempfile.mkdtemp()))
    os.environ["UDB_RUBY_BIN"] = str(d / "nowhere")
    env, why = U.find_tools(d)
    assert env is None and "Ruby not installed" in why, why
    env, why = U.find_tools(d / "missing")
    assert env is None and "no UDB tree" in why, why


def test_report_and_checkout_untouched():
    t = Path(tempfile.mkdtemp())
    udb = _fake_udb(t / "udb")
    os.environ["UDB_RUBY_BIN"] = str(_fake_bin(t / "bin"))
    env, why = U.find_tools(udb)
    assert env is not None, why
    ydir = t / "ours"; ydir.mkdir()
    for n in ("REAL_ONE", "EMPTY_ONE"):
        (ydir / f"{n}.yaml").write_text(f"name: {n}\n")
    before = sorted(p.name for p in (udb / "spec/std/isa/param").iterdir())
    s = U.run(udb, ydir, t / "out", env)
    assert (s["files"], s["schema_ok"], s["idl_ok"], s["condition_ok"]) == (2, 2, 1, 2), s
    assert s["idl_fail_shared_with_udb_file"] == 0
    rows = {r["name"]: r for r in s["rows"]}
    assert rows["REAL_ONE"]["replaces_real_file"] and rows["REAL_ONE"]["udb_own_file"]["schema_check"] == "OK"
    assert rows["EMPTY_ONE"]["udb_own_file"] is None
    assert sorted(p.name for p in (udb / "spec/std/isa/param").iterdir()) == before, "the real checkout must not change"
    assert "28/28" not in (t / "out/UDB_NATIVE_CHECK.md").read_text() and "**2/2 accepted**" in (t / "out/UDB_NATIVE_CHECK.md").read_text()


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")
