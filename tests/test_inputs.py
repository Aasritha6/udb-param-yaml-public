"""Bad-input behaviour: the scripts must stop with a clear message (no traceback) and must not silently produce wrong output.
Uses small synthetic workbooks as test fixtures only. Run: python tests/test_inputs.py
(The sync script's bad-input test is in udb-param-sheet-sync.)"""
import subprocess, sys, tempfile
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parent.parent / "scripts"          # the scripts live in udb-param-yaml/scripts


def make_book(path, parms_header=None, with_parms=True, with_candidates=True):
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    if with_parms:
        ws = wb.create_sheet("Parms")
        ws.append(parms_header or ["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"])
        ws.append(["Yes", "SOME_PARAM", "d", None, "boolean", "Sm extension implemented", None])
    if with_candidates:
        ws = wb.create_sheet("Candidates"); ws.append(["id", "udb_param", "concept"])
    wb.save(path)


def run(args):
    r = subprocess.run([sys.executable] + [str(x) for x in args], cwd=ROOT, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def clean_failure(code, text, must_mention):
    assert code != 0, "should have stopped"
    assert "Traceback" not in text, "raw traceback shown:\n" + text[-300:]
    assert must_mention in text, f"message should mention {must_mention!r}:\n{text[-300:]}"


def test_generator_stops_without_assessment_column():
    with tempfile.TemporaryDirectory() as d:
        book = Path(d) / "a.xlsx"; make_book(book, ["Name", "Description/Concept", "Legal Values", "Conditions"])
        clean_failure(*run(["generate_udb_yaml_from_sheet.py", "--xlsx", book, "--assessment", "Yes", "-o", Path(d) / "o"]), "Assessment")


def test_generator_stops_without_parms_tab():
    with tempfile.TemporaryDirectory() as d:
        book = Path(d) / "a.xlsx"; make_book(book, with_parms=False)
        clean_failure(*run(["generate_udb_yaml_from_sheet.py", "--xlsx", book, "-o", Path(d) / "o"]), "no tab called 'Parms'")


def test_generator_stops_on_missing_rule_defs_folder():
    with tempfile.TemporaryDirectory() as d:
        book = Path(d) / "a.xlsx"; make_book(book)
        clean_failure(*run(["generate_udb_yaml_from_sheet.py", "--xlsx", book, "--rule-defs", Path(d) / "nope", "-o", Path(d) / "o"]), "--rule-defs folder not found")


def test_generator_stops_on_bad_schema_dir():
    with tempfile.TemporaryDirectory() as d:
        book = Path(d) / "a.xlsx"; make_book(book)
        clean_failure(*run(["generate_udb_yaml_from_sheet.py", "--xlsx", book, "--schema-dir", Path(d), "-o", Path(d) / "o"]), "param_schema.json")


def test_scorer_stops_when_nothing_was_generated():
    with tempfile.TemporaryDirectory() as d:
        book = Path(d) / "a.xlsx"; make_book(book); (Path(d) / "empty").mkdir()
        clean_failure(*run(["score_vs_udb.py", "--xlsx", book, "--generated", Path(d) / "empty", "--udb-params", d]), "nothing to score")


def test_relative_paths_become_absolute():
    """run_everything runs every step with cwd scripts/, so a relative --udb (or --udb-full ...) from the repo must be made absolute first."""
    import argparse, os
    sys.path.insert(0, str(ROOT))
    import run_everything as R
    d = tempfile.mkdtemp(); old = os.getcwd(); os.chdir(d)
    try:
        a = R.resolve_paths(argparse.Namespace(**{k: "../x_" + k for k in R.PATH_ARGS}))
    finally:
        os.chdir(old)
    for k in R.PATH_ARGS:
        v = getattr(a, k)
        assert Path(v).is_absolute() and v == str((Path(d) / ".." / ("x_" + k)).resolve()), (k, v)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
