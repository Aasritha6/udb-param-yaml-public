#!/usr/bin/env python3
"""
IN-BETWEEN STEP 1 of the James route: Parms sheet (rows with Assessment = Yes) -> a params.json in JAMES'S format.

James's exporter needs a finished params.json (name, long-name, description, json-schema, impl-defs). Nothing produced one from the sheet.
This script reads the sheet with the same code as the direct generator (generate_udb_yaml_from_sheet.py: tag lookup, Conditions parser,
Legal Values parser, XLEN conditions, name rules) and writes the result in his format, plus two optional fields that the patched exporter
understands: "op": "allOf" inside impl-defs, and "x-param-conditions".

Writes <out>/params.json and <out>/params_review.txt (every guess, same wording as REVIEW_NEEDED.txt).

  python scripts/james_route/sheet_to_james_json.py --xlsx ../SHEET.xlsx --rule-defs data/normative_rule_defs --assessment Yes -o out_james
"""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import generate_udb_yaml_from_sheet as g


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--rule-defs", default=str(Path(__file__).resolve().parent.parent.parent / "data" / "normative_rule_defs"))
    ap.add_argument("--assessment", default="Yes")
    ap.add_argument("--schema-dir", default=None, help="<udb>/spec/schemas; used to check free-text extension names against the real UDB extensions")
    ap.add_argument("-o", "--out", default="out_james")
    a = ap.parse_args()

    if not Path(a.rule_defs).is_dir():
        sys.exit(f"--rule-defs folder not found: {a.rule_defs}")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    entries, skipped = g.read_sheet(a.xlsx, a.sheet, g.load_norm_rules(Path(a.rule_defs)), a.assessment,
                                     g.load_known_extensions(a.schema_dir), g.load_known_params(a.schema_dir))
    params, review, seen = [], [], set()
    for e in entries:
        flags = e.pop("_flags"); used_tag = e.pop("_tag_used"); e.pop("_raw")
        if e["name"] in seen:
            skipped.append((e["name"], "duplicate name: an earlier Yes row already has this name; this row was NOT written"))
            continue
        seen.add(e["name"])
        p = {"name": e["name"], "long-name": e["long-name"], "description": e.get("description", ""),
             "json-schema": e.get("json-schema", {}), "impl-defs": e.get("impl-defs", [])}
        if e.get("note"):
            p["note"] = e["note"]
        if e.get("_param_conds"):
            p["x-param-conditions"] = e["_param_conds"]
        if e.get("_requirements"):          # James's exporter copies an input 'requirements' field as it is (no patch needed)
            p["requirements"] = e["_requirements"]
        # What James's exporter (even patched) cannot write: say so per file instead of dropping it silently.
        if e.get("_ext_versions"):
            flags = flags + [f"james route [LOST]: extension version {e['_ext_versions']} is not written by James's exporter "
                             "(the direct writer writes it)"]
        if any(d.get("groups") for d in e.get("impl-defs", [])):
            flags = flags + ["james route [LOST]: a nested any-of / none-of group is not written by James's exporter "
                             "(the direct writer writes it)"]
        params.append(p)
        review.append(f"{e['name']}:" + (" [extension resolved from real tagged normative rule, not a guess]" if used_tag else ""))
        review += [f"  - {f}" for f in flags] + [""]
    for name, why in skipped:
        review.append(f"{name}:\n  - SKIPPED (not in params.json): {why}\n")
    (out / "params.json").write_text(json.dumps({"parameters": params}, indent=2) + "\n", encoding="utf-8")
    (out / "params_review.txt").write_text(f"{len(params)} parameters in params.json, {len(skipped)} rows skipped.\n\n" + "\n".join(review), encoding="utf-8")
    print(f"params.json: {len(params)} parameters ({len(skipped)} rows skipped) -> {out}/params.json")


if __name__ == "__main__":
    main()
