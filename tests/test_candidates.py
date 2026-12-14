"""Candidates adapter behaviour on a tiny synthetic workbook (test fixture, not data): duplicates are not drafted, rows without a name are listed,
the default slice is the expert-confirmed rows, and every drafted name gets a file. Run: python tests/test_candidates.py"""
import subprocess, sys, tempfile
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parent.parent / "scripts"          # the scripts live in udb-param-yaml/scripts
HDR = ["id", "review_status", "concept", "ishaan_domain", "ishaan_name", "james_name"]
EXPERT = "expert-confirmed (reviewers)"   # the sheet adds the reviewers after the prefix


def book(path):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Candidates"; ws.append(HDR)
    ws.append(["U1", EXPERT, "first thing", "boolean", "ALPHA_ONE", None])
    ws.append(["U2", EXPERT, "second thing", "range(0,8)", None, "BETA_TWO"])         # name from the james column
    ws.append(["U3", EXPERT, "dup a", "boolean", "DUP_NAME", None])
    ws.append(["U4", EXPERT, "dup b", "boolean", "DUP_NAME", None])                    # same name twice: neither may be drafted
    ws.append(["U5", EXPERT, "nameless", "boolean", None, None])                        # no name: listed, not drafted
    ws.append(["U6", "unreviewed (his individual draft)", "other slice", "boolean", "OTHER_ONE", None])
    wb.save(path)


def test_default_slice_duplicates_and_no_name():
    with tempfile.TemporaryDirectory() as d:
        b = Path(d) / "c.xlsx"; book(b)
        r = subprocess.run([sys.executable, str(ROOT / "candidates_to_draft_yaml.py"), "--xlsx", str(b), "-o", str(Path(d) / "o")],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        files = sorted(p.name for p in (Path(d) / "o").glob("*.yaml"))
        assert files == ["ALPHA_ONE.yaml", "BETA_TWO.yaml"], files                     # default = expert rows only; DUP_NAME and nameless excluded
        assert "DUP_NAME" in (Path(d) / "o" / "DUPLICATES_NEED_DEDUP.txt").read_text()
        assert "U5" in (Path(d) / "o" / "NO_NAME_NOT_DRAFTED.txt").read_text()


def test_status_all_includes_other_slices():
    with tempfile.TemporaryDirectory() as d:
        b = Path(d) / "c.xlsx"; book(b)
        subprocess.run([sys.executable, str(ROOT / "candidates_to_draft_yaml.py"), "--xlsx", str(b), "--status", "all", "-o", str(Path(d) / "o")],
                       capture_output=True, text=True, check=True)
        assert "OTHER_ONE.yaml" in [p.name for p in (Path(d) / "o").glob("*.yaml")]


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
