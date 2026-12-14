#!/usr/bin/env python3
"""
A pipeline run as one spreadsheet, for reviewers who would rather read a sheet than YAML files (the reviewer, 2026-11-11).

    python scripts/results_to_xlsx.py --run out/pipeline --udb ../riscv-unified-db -o out/pipeline/RESULTS.xlsx

One row per generated file: the reviewer's verdict, our schema / definedBy / requirements, the real UDB file the sheet
points to with its schema / definedBy, whether each matches (same comparison as score_vs_udb.py), and every note the
generator wrote for that file (REVIEW_NEEDED.txt). Reads only the run folder and the UDB checkout; writes one .xlsx.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

import openpyxl
import yaml
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_vs_udb import norm  # noqa: E402

HEAD = ["file", "reviewer", "our schema", "our definedBy", "our requirements", "real UDB file", "real schema", "real definedBy",
        "definedBy match", "schema match", "reviewer reasons", "generator notes (REVIEW_NEEDED.txt)"]


def notes_by_file(review_needed):
    """REVIEW_NEEDED.txt -> {file name: [notes]}. A block starts with 'NAME:' (optionally followed by a bracket note)."""
    out, cur = {}, None
    for line in Path(review_needed).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*):(.*)$", line)
        if m:
            cur = m.group(1)
            out.setdefault(cur, [])
            if m.group(2).strip():
                out[cur].append(m.group(2).strip())
        elif cur and line.strip().startswith("- "):
            out[cur].append(line.strip()[2:])
    return out


def dump(x):
    return "" if x in (None, {}, []) else json.dumps(x, sort_keys=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="a pipeline output folder (has yaml/ and REVIEW_VERDICTS.csv)")
    ap.add_argument("--udb", required=True, help="riscv-unified-db checkout")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    run, param_dir = Path(a.run), Path(a.udb) / "spec/std/isa/param"
    verdicts = list(csv.DictReader(open(run / "REVIEW_VERDICTS.csv", newline="", encoding="utf-8")))
    notes = notes_by_file(run / "yaml" / "REVIEW_NEEDED.txt")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Results"
    ws.append(HEAD)
    for c in ws[1]:
        c.font = Font(bold=True)
    fills = {"accept": "C6EFCE", "review": "FFEB9C", "reject": "FFC7CE"}
    for v in verdicts:
        ours = yaml.safe_load(open(run / "yaml" / f"{v['file']}.yaml", encoding="utf-8"))
        real_name = (v.get("real_udb_file") or "").strip()
        real = None
        if real_name and (param_dir / f"{real_name}.yaml").is_file():
            real = yaml.safe_load(open(param_dir / f"{real_name}.yaml", encoding="utf-8"))
        same = (lambda k: ("yes" if norm(ours.get(k)) == norm(real.get(k)) else "no")) if real else (lambda k: "-")
        ws.append([v["file"], v["verdict"], dump(ours.get("schema")), dump(ours.get("definedBy")), dump(ours.get("requirements")),
                   real_name if real else (f"{real_name} (not in UDB)" if real_name else ""),
                   dump(real.get("schema")) if real else "", dump(real.get("definedBy")) if real else "",
                   same("definedBy"), same("schema"), v.get("reasons", ""),
                   "\n".join(n for n in notes.get(v["file"], []) if not n.startswith("long_name [set to the parameter name]"))])
        ws.cell(ws.max_row, 2).fill = PatternFill("solid", fgColor=fills.get(v["verdict"], "FFFFFF"))
    widths = [26, 9, 40, 40, 30, 26, 40, 40, 9, 9, 50, 90]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(a.out)
    print(f"RESULTS XLSX: {len(verdicts)} files -> {a.out}")


if __name__ == "__main__":
    main()
