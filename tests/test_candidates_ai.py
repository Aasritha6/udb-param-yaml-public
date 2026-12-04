"""Unit test for scripts/candidates_ai_drafts.py row selection (fixture sheet, no Claude call). Run from udb-param-yaml/:
    python tests/test_candidates_ai.py"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import candidates_ai_drafts as C


def test_select_rows():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Candidates"
    ws.append(["id", "concept", "review_status", "ishaan_name", "james_name"])
    ok = C.STATUS
    ws.append(["P1", "Whether  x\n is shared", ok, " mcycle_shared ", None])     # cleaned to MCYCLE_SHARED
    ws.append(["P2", "dup a", ok, "DUP_NAME", None]); ws.append(["P3", "dup b", ok, None, "DUP_NAME"])
    ws.append(["P4", "bad", ok, "1BAD-NAME", None]); ws.append(["P5", "", ok, "NO_CONCEPT", None])
    ws.append(["P6", "not confirmed", "draft", "OTHER", None])
    f = os.path.join(tempfile.mkdtemp(), "c.xlsx"); wb.save(f)
    picked, rows, skipped = C.select_rows(f)
    assert len(picked) == 5 and [r["name"] for r in rows] == ["MCYCLE_SHARED"] and rows[0]["concept"] == "Whether x is shared", rows
    assert {s[0] for s in skipped} == {"DUP_NAME", "1BAD-NAME", "NO_CONCEPT"}, skipped


if __name__ == "__main__":
    test_select_rows(); print("ok  test_select_rows"); print("PASS: 1 tests")
