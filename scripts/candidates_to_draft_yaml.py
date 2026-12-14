#!/usr/bin/env python3
"""
Draft YAML from the Candidates tab -- vetted rows only.

IMPORTANT, read before trusting any output of this script:

Candidates has no Legal Values column and no Conditions column -- the two
fields a parameter YAML's `schema` and `definedBy` actually come from. The
closest substitutes are `ishaan_domain` (a free-text legal-values guess)
and `concept` (a free-text description). There is nothing in Candidates
that plays the role of Conditions, so every single row processed by this
script will have its `definedBy` flagged by the underlying engine as a
guess, or left as the weakest possible fallback ("extension: I"). This is
not a bug -- it's an accurate reflection of what Candidates actually
contains.

By design this only processes rows where review_status is
review_status starting "expert-confirmed" (37 rows as of the Sep 30 sheet).
The other ~310 rows are either already real UDB files (converting them
would just reinvent what already exists) or unreviewed/flagged drafts
(drafting YAML from content nobody has vetted yet is a worse idea than
not drafting it at all). Use --status to override if you really want a
different slice, and --list-statuses to see what's available.

This script does NOT reimplement any parsing or YAML-writing logic. It
only remaps Candidates columns onto the column names
generate_udb_yaml_from_sheet.py already expects (Name, Description/
Concept, Legal Values, Conditions), writes that as a temporary
"Parms"-shaped sheet, and calls the existing, already-tested script
against it unchanged.

Provenance: written in an earlier working session (it ran on the Oct 7 sheet: 349 rows, 93 rows in duplicate-name groups, 21 without a name, 234
files drafted, 232 with an empty schema, 51 failing the schema, many of them CSR/register names that are not parameters). Changes made when it was
added to this repo: the default --status now matches this docstring (the expert-confirmed rows; the old default was every row), and --engine /
--rule-defs default to the copies next to this file.

Usage:
    python scripts/candidates_to_draft_yaml.py --xlsx ../SHEET.xlsx -o out_candidates \
        --schema-dir ../riscv-unified-db/spec/schemas            # the expert-confirmed rows
    python scripts/candidates_to_draft_yaml.py --xlsx ../SHEET.xlsx --status all -o out_candidates_all ...   # every row
"""
import argparse
import subprocess
import sys
from collections import Counter
from pathlib import Path

import openpyxl

DEFAULT_STATUS = "expert-confirmed"   # matched as a prefix of the sheet's review_status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--candidates-sheet", default="Candidates")
    ap.add_argument("--status", default=DEFAULT_STATUS,
                     help=f"review_status value to draft, or 'all' for every row (default: {DEFAULT_STATUS!r})")
    ap.add_argument("--list-statuses", action="store_true",
                     help="print review_status values found and exit")
    ap.add_argument("-o", "--out", default="draft_out")
    ap.add_argument("--engine", default=str(Path(__file__).resolve().parent / "generate_udb_yaml_from_sheet.py"))
    ap.add_argument("--rule-defs", default=str(Path(__file__).resolve().parent.parent / "data" / "normative_rule_defs"))
    ap.add_argument("--schema-dir")
    args = ap.parse_args()

    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    ws = wb[args.candidates_sheet]
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[0]
    col = {h: i for i, h in enumerate(hdr) if h}

    needed = ["review_status", "concept", "ishaan_domain", "ishaan_name", "james_name", "id"]
    missing = [c for c in needed if c not in col]
    if missing:
        sys.exit(f"Candidates sheet is missing expected column(s): {missing}")

    data = [r for r in rows[1:] if any(c not in (None, "") for c in r)]

    if args.list_statuses:
        print(Counter(r[col["review_status"]] for r in data))
        return

    if args.status == "all":
        picked = data
    else:
        picked = [r for r in data if str(r[col["review_status"]] or "").startswith(args.status)]
    print(f"Candidates rows selected (status={args.status!r}): {len(picked)}")
    if not picked:
        sys.exit("Nothing to draft for that status -- check --list-statuses.")

    # Group by resolved name FIRST. Candidates is raw intake, not deduped --
    # the same concept can show up many times (different sources, different
    # m-mode/RVA23 angles). Feeding duplicate names straight to the engine
    # would silently overwrite earlier files with later ones. Instead: only
    # names that are unique in the selected set get drafted; every duplicate
    # group gets listed, untouched, in DUPLICATES_NEED_DEDUP.txt so a human
    # merges them first rather than losing rows silently.
    by_name = {}
    no_name = []
    for r in picked:
        name = r[col["ishaan_name"]] or r[col["james_name"]]
        if not name:
            no_name.append(r)
            continue
        by_name.setdefault(name, []).append(r)

    unique = {n: rs[0] for n, rs in by_name.items() if len(rs) == 1}
    dups = {n: rs for n, rs in by_name.items() if len(rs) > 1}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if dups:
        with open(out_dir / "DUPLICATES_NEED_DEDUP.txt", "w") as f:
            f.write(f"{len(dups)} name(s) appear more than once in the selected "
                    f"{len(picked)} rows -- NOT drafted, to avoid one silently "
                    f"overwriting another. A human needs to merge these Candidates "
                    f"rows (or pick the right one) before they can be drafted.\n\n")
            for name, rs in sorted(dups.items(), key=lambda kv: -len(kv[1])):
                f.write(f"{name}  ({len(rs)} rows: ids {[r[col['id']] for r in rs]})\n")
        print(f"  {len(dups)} duplicate name group(s) ({sum(len(v) for v in dups.values())} rows) "
              f"written to DUPLICATES_NEED_DEDUP.txt, NOT drafted")

    out_rows = [["Name", "Description/Concept", "Legal Values", "Conditions"]]
    for name, r in unique.items():
        desc = r[col["concept"]] or ""
        legal = r[col["ishaan_domain"]] or ""
        out_rows.append([name, desc, legal, ""])  # Conditions: nothing to map, left blank on purpose

    if no_name:
        with open(out_dir / "NO_NAME_NOT_DRAFTED.txt", "w") as f:
            f.write(f"{len(no_name)} row(s) have neither ishaan_name nor james_name -- "
                    f"not drafted, nothing to call the file.\n\n")
            for r in no_name:
                f.write(f"id {r[col['id']]}: {r[col['concept']]}\n")
        print(f"  {len(no_name)} row(s) have no usable name -- written to NO_NAME_NOT_DRAFTED.txt")
    print(f"  {len(unique)} row(s) have a unique name and will be drafted")

    tmp_xlsx = Path(args.out).with_suffix("") / "_candidates_as_parms.xlsx"
    tmp_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb_out = openpyxl.Workbook()
    ws_out = wb_out.active
    ws_out.title = "Parms"
    for row in out_rows:
        ws_out.append(row)
    wb_out.save(tmp_xlsx)

    cmd = [sys.executable, args.engine, "--xlsx", str(tmp_xlsx), "--sheet", "Parms",
           "-o", args.out]
    if args.rule_defs:
        cmd += ["--rule-defs", args.rule_defs]
    if args.schema_dir:
        cmd += ["--schema-dir", args.schema_dir]

    print(f"\nHanding {len(picked)} remapped rows to {args.engine} unchanged...\n")
    subprocess.run(cmd, check=True)

    print("\nReminder: every file just written has an unreliable definedBy/extension, "
          "because Candidates has no Conditions column to draw from. Treat everything "
          "here as a pre-fill for a human doing the real Parms-tab promotion, not as "
          "submission-ready YAML.")


if __name__ == "__main__":
    main()
