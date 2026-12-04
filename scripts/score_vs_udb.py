#!/usr/bin/env python3
"""
Score generated YAML against the REAL UDB files.

For every sheet row (default: Assessment == Yes) that has a "Current UDB name",
compare our generated definedBy and schema with the real file in UDB.
Order inside anyOf/allOf lists is ignored. Also reported (extra_checks): the requirements block (present in the real file, ours matching),
the description (whitespace ignored) and the full file (identical after ignoring key order, anyOf/allOf order and whitespace inside
strings). Prints a table and writes SCORE.md + score.json,
so each change you make has a number you can put in an email.

Usage:
  python scripts/score_vs_udb.py --xlsx ../SHEET.xlsx --generated out_yes \
      --udb-params ../riscv-unified-db/spec/std/isa/param [--assessment Yes] [-o score_out]
"""
import argparse, json
from pathlib import Path
import openpyxl, yaml
from names import canon_name


def norm(x):
    """Canonical form: lists inside anyOf/allOf/oneOf sorted, so order doesn't matter."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            v = norm(v)
            if k in ("anyOf", "allOf", "oneOf") and isinstance(v, list):
                v = sorted(v, key=lambda i: json.dumps(i, sort_keys=True, default=str))
            out[k] = v
        return out
    if isinstance(x, list):
        return [norm(i) for i in x]
    return x


def _ws(x):
    """Every string with its whitespace collapsed (so line breaks and indentation in YAML text do not count)."""
    if isinstance(x, dict):
        return {k: _ws(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_ws(i) for i in x]
    return " ".join(x.split()) if isinstance(x, str) else x


def extra_checks(ours, real):
    """requirements / description / whole-file comparison of one generated file with the real one. Shared by the scorer and the benchmark."""
    ro, rr = ours.get("requirements"), real.get("requirements")
    req = ("both absent" if ro is None and rr is None else "real only" if ro is None else "ours only" if rr is None
           else "match" if norm(_ws(ro)) == norm(_ws(rr)) else "differ")
    return {"requirements": req, "real_has_requirements": rr is not None, "requirements_match": req in ("both absent", "match"),
            "description_match": _ws(str(ours.get("description") or "")) == _ws(str(real.get("description") or "")),
            "identical": norm(_ws(ours)) == norm(_ws(real))}


def extra_totals(rows):
    """Counts of extra_checks results (rows: dicts holding the extra_checks keys)."""
    return {"real_has_requirements": sum(r["real_has_requirements"] for r in rows),
            "requirements_match": sum(r["requirements_match"] for r in rows),
            "requirements_match_where_real_has_one": sum(r["requirements"] == "match" for r in rows),
            "description_match": sum(r["description_match"] for r in rows), "identical": sum(r["identical"] for r in rows)}


def short(x, n=110):
    s = json.dumps(x, sort_keys=True, default=str)
    return s if len(s) <= n else s[: n - 3] + "..."


def yes_rows(ws, ix, assessment="Yes"):
    """[(NAME, Current UDB name or None)] for the rows the generator turns into files. Shared by the scorer and the reviewer role so both
    always compare a draft with the same real file. NAME is upper case; a cell holding several names becomes "A + B" (not scored)."""
    rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not r[ix["Name"]]:
            continue
        if assessment and str(r[ix.get("Assessment", 0)]).strip().lower() != assessment.lower():
            continue
        rows.append((str(r[ix["Name"]]).strip().upper().replace("\n", " + "), r[ix["Current UDB name"]] if "Current UDB name" in ix else None))
    return rows


def real_file(udb_name, param_dir):
    """Path of the real UDB file a sheet's "Current UDB name" points to (zero padding tolerated), or a path that does not exist."""
    real = Path(param_dir) / f"{str(udb_name).strip()}.yaml"
    if not real.exists():       # the sheet may spell HPM_COUNTER03_WIDTH where UDB has HPM_COUNTER3_WIDTH
        real = next((p for p in Path(param_dir).glob("*.yaml") if canon_name(p.stem) == canon_name(str(udb_name).strip())), real)
    return real


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--generated", required=True, help="folder with our generated *.yaml")
    ap.add_argument("--udb-params", required=True)
    ap.add_argument("--assessment", default="Yes", help="row filter; use '' for all rows")
    ap.add_argument("-o", "--out", default="score_out")
    a = ap.parse_args()

    wb = openpyxl.load_workbook(a.xlsx, data_only=True)
    if a.sheet not in wb.sheetnames:
        raise SystemExit(f"The workbook has no tab called '{a.sheet}'. Tabs found: {wb.sheetnames}")
    if not list(Path(a.generated).glob("*.yaml")):
        raise SystemExit(f"No generated .yaml files in {a.generated}: nothing to score. Run the generator first.")
    ws = wb[a.sheet]
    hdr = [c.value for c in ws[1]]
    ix = {h: i for i, h in enumerate(hdr) if h}
    for need in ("Name", "Current UDB name") + (("Assessment",) if a.assessment else ()):
        if need not in ix:
            raise SystemExit(f"The '{a.sheet}' tab has no '{need}' column.")
    import generate_udb_yaml_from_sheet as g       # the generator's own names (markup, split names, row-id suffixes, duplicates)
    rows = g.scored_rows(a.xlsx, a.sheet, a.assessment)

    lines, res = [], []
    n_cmp = n_def = n_sch = n_full = 0
    cant = []
    for name, udb in rows:
        gen = Path(a.generated) / f"{name}.yaml"
        if not udb:
            cant.append((name, "no 'Current UDB name' in sheet (new parameter, nothing to score against)"))
            continue
        real = real_file(udb, a.udb_params)
        if not gen.exists():
            cant.append((name, "no YAML was generated for this row")); continue
        if not real.exists():
            cant.append((name, f"UDB has no file {real.name}")); continue
        G = yaml.safe_load(open(gen, encoding="utf-8"))
        R = yaml.safe_load(open(real, encoding="utf-8"))
        d_ok = norm(G.get("definedBy")) == norm(R.get("definedBy"))
        s_ok = norm(G.get("schema")) == norm(R.get("schema"))
        n_cmp += 1; n_def += d_ok; n_sch += s_ok; n_full += d_ok and s_ok
        ex = extra_checks(G, R)
        res.append({"name": name, "udb": str(udb).strip(), "definedBy_match": d_ok, "schema_match": s_ok, **ex,
                    "ours_definedBy": G.get("definedBy"), "real_definedBy": R.get("definedBy"),
                    "ours_schema": G.get("schema"), "real_schema": R.get("schema")})
        lines.append(f"| {name} | {udb} | {'OK' if d_ok else 'DIFF'} | {'OK' if s_ok else 'DIFF'} | {ex['requirements']} | "
                     f"{'OK' if ex['description_match'] else 'DIFF'} | {'yes' if ex['identical'] else 'no'} |")

    X = extra_totals(res)
    head = (f"# Score vs real UDB\n\n"
            f"Rows compared: **{n_cmp}**  |  definedBy match: **{n_def}/{n_cmp}**  |  "
            f"schema match: **{n_sch}/{n_cmp}**  |  both: **{n_full}/{n_cmp}**\n\n"
            f"Also: requirements block in the real file {X['real_has_requirements']}/{n_cmp}, ours matches it {X['requirements_match_where_real_has_one']}"
            f"/{X['real_has_requirements']} (requirements match incl. both absent {X['requirements_match']}/{n_cmp})  |  "
            f"description match {X['description_match']}/{n_cmp}  |  full file identical {X['identical']}/{n_cmp} "
            f"(key order, anyOf/allOf order and whitespace in strings ignored)\n\n"
            f"| our name | UDB file | definedBy | schema | requirements | description | identical |\n|---|---|---|---|---|---|---|\n")
    detail = ["\n## Differences (ours vs real)\n"]
    for r in res:
        if not (r["definedBy_match"] and r["schema_match"]):
            detail.append(f"### {r['name']}  (vs {r['udb']})")
            if not r["definedBy_match"]:
                detail.append(f"- definedBy ours: `{short(r['ours_definedBy'])}`\n- definedBy real: `{short(r['real_definedBy'])}`")
            if not r["schema_match"]:
                detail.append(f"- schema ours: `{short(r['ours_schema'])}`\n- schema real: `{short(r['real_schema'])}`")
    if cant:
        detail.append("\n## Not scored\n" + "\n".join(f"- {n}: {why}" for n, why in cant))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    md = head + "\n".join(lines) + "\n" + "\n".join(detail) + "\n"
    (out / "SCORE.md").write_text(md, encoding="utf-8")
    json.dump({"compared": n_cmp, "definedBy": n_def, "schema": n_sch, "both": n_full, **X, "rows": res,
               "not_scored": cant}, open(out / "score.json", "w"), indent=1, default=str)
    print(f"compared {n_cmp} | definedBy {n_def}/{n_cmp} | schema {n_sch}/{n_cmp} | both {n_full}/{n_cmp}")
    print(f"also: requirements in real {X['real_has_requirements']}/{n_cmp}, ours matching {X['requirements_match_where_real_has_one']}/{X['real_has_requirements']} | "
          f"description {X['description_match']}/{n_cmp} | identical {X['identical']}/{n_cmp}")
    print(f"not scored: {len(cant)}   (details in {out}/SCORE.md)")


if __name__ == "__main__":
    main()
