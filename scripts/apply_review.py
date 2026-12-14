#!/usr/bin/env python3
"""
Apply a reviewer's written answers (data/reviews/<who>.yaml) to a LOCAL COPY of the Parm SIG sheet, so the pipeline can build the
YAML "as the sheet would be with the review written in". The shared sheet is never changed; the copy is named *_DO_NOT_SEND.xlsx.

    python scripts/apply_review.py --xlsx ../SHEET.xlsx --review data/reviews/review.yaml -o ../SHEET_reviewed_DO_NOT_SEND.xlsx

Each edit names the row (Master list pointer), the column, replace or prepend, the value and its source. Prints every change; stops
if a row or column is not found. The review's open questions are printed too (and are not applied).
"""
import argparse, sys
from pathlib import Path
import openpyxl, yaml


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True); ap.add_argument("--review", required=True); ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--sheet", default="Parms")
    a = ap.parse_args()
    src, dst = Path(a.xlsx).resolve(), Path(a.out).resolve()
    if dst == src or "DO_NOT_SEND" not in dst.name:
        sys.exit("write to a new file whose name contains DO_NOT_SEND (the shared sheet is never changed)")
    rev = yaml.safe_load(open(a.review, encoding="utf-8"))
    wb = openpyxl.load_workbook(a.xlsx)
    ws = wb[a.sheet]
    head = [c.value for c in ws[1]]
    col = {h: i + 1 for i, h in enumerate(head) if h}
    rows, twice = {}, set()
    for r in range(2, ws.max_row + 1):
        rid = str(ws.cell(r, 1).value or "").strip()
        if rid in rows:
            twice.add(rid)
        rows[rid] = r
    for e in rev.get("edits", []):
        if e["row"] in twice:          # an edit must land on one known row, never on whichever repeat comes last
            sys.exit(f"row id {e['row']} appears more than once in the {a.sheet} tab: nothing was written. Say which row is meant.")
    n = 0
    for e in rev.get("edits", []):
        if e["row"] not in rows or e["column"] not in col:
            sys.exit(f"not found: row {e['row']} / column {e['column']}")
        c = ws.cell(rows[e["row"]], col[e["column"]])
        old = "" if c.value is None else str(c.value)
        new = e["value"] if e.get("mode", "replace") == "replace" else (e["value"] + ("; " + old if old.strip() else ""))
        if old != new:
            c.value = new; n += 1
            print(f"{e['row']} / {e['column']}: {old!r} -> {new!r}  [{e['source'][:90]}]")
    wb.save(a.out)
    qs = rev.get("questions", [])
    print(f"REVIEW APPLIED: {n} cells changed in {a.out}; {len(qs)} open questions (not applied)")
    for q in qs:
        print("  ? " + q)


if __name__ == "__main__":
    main()
