#!/usr/bin/env python3
"""
YAML readiness: for every Yes row, is the sheet complete enough for a trustworthy YAML file, and if not, WHAT TO WRITE IN WHICH CELL.

It reads the sheet with the generator's own code and turns each guess the generator had to make into an instruction:
  ready                       nothing in the row made the generator guess (still compare with the real UDB file when one exists)
  needs: Legal Values         the Legal Values cell is empty or not machine-readable (guess / medium / missing)
  needs: Conditions           no extension could be found, or the text is ambiguous ("and"/"or"), or it names something that cannot be encoded
  needs: Normative Rule Tag   no tag, or the tag does not give an extension (only reported together with a Conditions problem)
Informational notes (name made upper case, row split, long name set, a parameter condition added, a tag that was not usable but free text was clear) do not count.

Writes YAML_READINESS.csv (one row per file, with the current cell texts so they can be edited straight away) and YAML_READINESS.md (counts and the rows grouped by what is missing).

  python scripts/yaml_readiness.py --xlsx ../SHEET.xlsx --schema-dir ../riscv-unified-db/spec/schemas -o yaml_readiness_out
"""
import argparse, csv, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g

INFO = ("conditions [param condition added]", "conditions [prose mapped", "conditions [tag found but not usable]", "name [", "long_name [")

LEGAL_HELP = ("write the Legal Values as `boolean`, `range(min,max)`, `Enum of [a, b, c]` or the complete list of values; "
              "a list ending in `...` only gives the values written")
COND_HELP = {
    "missing": "write which extension(s) define this parameter in Conditions (for example `Sm extension implemented`), or fill the Normative Rule Tag",
    "no extension found": "the Conditions text contains no real UDB extension name: write it (for example Sm, S, H, Zicbom) or fill the Normative Rule Tag",
    "ignored words": "words in Conditions that are not extension names were ignored: write the extension name explicitly",
    "NOT ENCODED": "Conditions name a parameter or value the generator cannot encode: refer to an existing UDB parameter (for example `SXLEN = 64`)",
    "ambiguous": "say `A and B` (all needed) or `A or B` (any one) explicitly, and name only extensions",
}


def classify(flags, tag_used):
    needs, why = [], []
    for f in flags:
        if f.startswith(INFO):
            continue
        if f.startswith("legal_values ["):
            if "Legal Values" not in needs:
                needs.append("Legal Values")
            why.append(f)
        elif f.startswith("conditions ["):
            if "Conditions" not in needs:
                needs.append("Conditions")
            why.append(f)
    return needs, why


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--rule-defs", default=str(Path(__file__).resolve().parent.parent / "data" / "normative_rule_defs"))
    ap.add_argument("--schema-dir", default=None, help="<udb>/spec/schemas: real extension names are checked against it")
    ap.add_argument("--assessment", default="Yes")
    ap.add_argument("-o", "--out", default="yaml_readiness_out")
    a = ap.parse_args()
    if not Path(a.rule_defs).is_dir():
        sys.exit(f"--rule-defs folder not found: {a.rule_defs}")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    entries, skipped = g.read_sheet(a.xlsx, a.sheet, g.load_norm_rules(Path(a.rule_defs)), a.assessment, g.load_known_extensions(a.schema_dir),
                                   g.load_known_params(a.schema_dir))

    rows, groups = [], {}
    for e in entries:
        needs, why = classify(e["_flags"], e["_tag_used"])
        raw = e["_raw"]
        todo = []
        if "Legal Values" in needs:
            todo.append("Legal Values: " + LEGAL_HELP)
        if "Conditions" in needs:
            text = " ".join(why)
            key = next((k for k in ("no extension found", "NOT ENCODED", "ignored words", "missing") if k in text), "ambiguous")
            todo.append("Conditions: " + COND_HELP[key])
        status = "ready" if not needs else "needs: " + " + ".join(needs)
        rows.append([e["name"], status, "yes" if e["_tag_used"] else "no", raw["tag"] or "", raw["legal_values"] or "", raw["conditions"] or "",
                     " | ".join(todo), " || ".join(why)])
        groups.setdefault(status, []).append(e["name"])
    with open(out / "YAML_READINESS.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "status", "extension from a real tagged rule", "Normative Rule Tag (now)", "Legal Values (now)", "Conditions (now)", "what to write", "why (generator notes)"])
        w.writerows(rows)

    ready = len(groups.get("ready", []))
    lines = [f"# YAML readiness ({a.xlsx})", "", f"{ready} of {len(rows)} files need nothing more from the sheet; {len(rows) - ready} depend on cells that are missing or not machine-readable.", ""]
    for status in sorted(groups, key=lambda s: (s != "ready", s)):
        lines += [f"## {status} ({len(groups[status])})", "", ", ".join(groups[status]), ""]
    lines += ["How to read it: `ready` means the generator did not have to guess in that row; it is not a proof that the file is right (compare with the real UDB file where one exists).",
              "The CSV lists, per file, the current cell texts and exactly what to write. Rows split from a bundled Name cell share their text; confirm it fits each name."]
    if skipped:
        lines += ["", f"Not turned into files: {[s[0] for s in skipped]}"]
    (out / "YAML_READINESS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"YAML READINESS: {ready} of {len(rows)} files need nothing more from the sheet; "
          + "; ".join(f"{len(v)} {k}" for k, v in sorted(groups.items()) if k != "ready"))


if __name__ == "__main__":
    main()
