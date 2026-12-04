"""Unit test for scripts/apply_review.py (fixture sheet, no shared sheet touched). Run from udb-param-yaml/:
    python tests/test_review.py"""
import os, subprocess, sys, tempfile
from pathlib import Path
import openpyxl, yaml

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "apply_review.py"


def test_apply_review():
    d = tempfile.mkdtemp()
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Master list pointer", "Assessment", "Name", "Legal Values", "Conditions"])
    ws.append(["U005m", "Yes", "MCOUNTINHIBIT_MASK", "{0,1}", "bit 1 must be 0"])
    ws.append(["U006", "Yes", "OTHER", "boolean", ""])
    src = os.path.join(d, "s.xlsx"); wb.save(src)
    rev = os.path.join(d, "r.yaml")
    yaml.safe_dump({"edits": [{"row": "U005m", "column": "Legal Values", "mode": "replace", "value": "array of 32 booleans; bit 1 is false", "source": "test"},
                              {"row": "U005m", "column": "Conditions", "mode": "prepend", "value": "Sm supported", "source": "test"}],
                    "questions": ["q1"]}, open(rev, "w"))
    out = os.path.join(d, "s_DO_NOT_SEND.xlsx")
    r = subprocess.run([sys.executable, str(SCRIPT), "--xlsx", src, "--review", rev, "-o", out], capture_output=True, text=True)
    assert r.returncode == 0 and "REVIEW APPLIED: 2 cells changed" in r.stdout and "? q1" in r.stdout, r.stdout + r.stderr
    rows = list(openpyxl.load_workbook(out)["Parms"].iter_rows(values_only=True))
    assert rows[1][3] == "array of 32 booleans; bit 1 is false" and rows[1][4] == "Sm supported; bit 1 must be 0" and rows[2][3] == "boolean", rows
    assert list(openpyxl.load_workbook(src)["Parms"].iter_rows(values_only=True))[1][3] == "{0,1}"          # source untouched
    bad = subprocess.run([sys.executable, str(SCRIPT), "--xlsx", src, "--review", rev, "-o", src], capture_output=True, text=True)
    assert bad.returncode != 0                                                                                # never overwrite the sheet
    sneaky = subprocess.run([sys.executable, str(SCRIPT), "--xlsx", src, "--review", rev, "-o", os.path.join(d, "x_DO_NOT_SEND", "..", "s.xlsx")],
                            capture_output=True, text=True)
    same = os.path.join(d, "x_DO_NOT_SEND.xlsx"); import shutil; shutil.copy(src, same)
    via = subprocess.run([sys.executable, str(SCRIPT), "--xlsx", same, "--review", rev, "-o", os.path.join(d, "sub", "..", "x_DO_NOT_SEND.xlsx")],
                         capture_output=True, text=True)
    assert via.returncode != 0, via.stdout                                          # same file by another path: refused by the resolved-path check
    assert sneaky.returncode != 0 and list(openpyxl.load_workbook(src)["Parms"].iter_rows(values_only=True))[1][3] == "{0,1}"   # same file by another path


def test_apply_review_refuses_a_repeated_row_id():
    d = tempfile.mkdtemp()
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Master list pointer", "Assessment", "Name", "Legal Values", "Conditions"])
    ws.append(["U007", "Yes", "FIRST", "boolean", ""])
    ws.append(["U007", "Yes", "SECOND", "boolean", ""])
    src = os.path.join(d, "s.xlsx"); wb.save(src)
    rev = os.path.join(d, "r.yaml")
    yaml.safe_dump({"edits": [{"row": "U007", "column": "Legal Values", "mode": "replace", "value": "{0,1}", "source": "test"}]}, open(rev, "w"))
    out = os.path.join(d, "s_DO_NOT_SEND.xlsx")
    r = subprocess.run([sys.executable, str(SCRIPT), "--xlsx", src, "--review", rev, "-o", out], capture_output=True, text=True)
    assert r.returncode != 0 and "more than once" in (r.stdout + r.stderr) and not os.path.exists(out), r.stdout + r.stderr


if __name__ == "__main__":
    tests = [test_apply_review, test_apply_review_refuses_a_repeated_row_id]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")
