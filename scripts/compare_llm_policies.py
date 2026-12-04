#!/usr/bin/env python3
"""
Rules only vs Claude on every row vs Claude only where the rules guessed, all scored against the real UDB files.
Uses SAVED answers of a real Claude run (--llm cached), so it costs nothing and makes no API call.

  python scripts/compare_llm_policies.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db --llm-cache data/saved_claude_answers -o out_llm_policy
Writes LLM_POLICY_COMPARISON.md (table + the rows where the routes differ) and prints one summary line.
"""
import argparse, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def sh(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=ROOT)
    return r.returncode, r.stdout + r.stderr


def rows(score_md):
    d = {}
    for line in Path(score_md).read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| (\S+) \| (\S+) \| (OK|DIFF) \| (OK|DIFF) \|", line)
        if m:
            d[m.group(1)] = (m.group(3), m.group(4))
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True); ap.add_argument("--udb", required=True)
    ap.add_argument("--llm-cache", default=str(ROOT.parent / "data" / "saved_claude_answers")); ap.add_argument("-o", "--out", default="out_llm_policy")
    a = ap.parse_args()
    # the steps below run from scripts/, so relative paths given from udb-param-yaml/ (or anywhere) are made absolute first
    a.xlsx, a.udb, a.llm_cache, a.out = (str(Path(x).resolve()) for x in (a.xlsx, a.udb, a.llm_cache, a.out))
    if not Path(a.llm_cache).is_dir():
        sys.exit(f"No saved Claude answers in {a.llm_cache}")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    schemas, params = f"{a.udb}/spec/schemas", f"{a.udb}/spec/std/isa/param"
    routes = [("rules only", []), ("Claude on every row (policy always)", ["--llm", "cached", "--llm-policy", "always"]),
              ("Claude only where the rules guessed (policy when-unsure)", ["--llm", "cached", "--llm-policy", "when-unsure"]),
              ("Claude only where the rules gave nothing (policy fill-gaps)", ["--llm", "cached", "--llm-policy", "fill-gaps"])]
    res, per_row = [], []
    for i, (label, extra) in enumerate(routes):
        d = out / f"route{i}"
        code, text = sh([sys.executable, "generate_udb_yaml_from_sheet.py", "--xlsx", a.xlsx, "--rule-defs", str(ROOT.parent / "data" / "normative_rule_defs"), "--schema-dir", schemas,
                         "--udb-params", params, "--assessment", "Yes", "-o", d, "--llm-cache", a.llm_cache] + extra)
        code2, t2 = sh([sys.executable, "score_vs_udb.py", "--xlsx", a.xlsx, "--generated", d, "--udb-params", params, "--assessment", "Yes", "-o", out / f"score{i}"])
        m = re.search(r"compared (\d+) \| definedBy (\d+)/\d+ \| schema (\d+)/\d+ \| both (\d+)/\d+", t2)
        if code or code2 or not m:
            sys.exit(f"route '{label}' failed:\n{text[-400:]}\n{t2[-300:]}")
        res.append((label, *[int(x) for x in m.groups()])); per_row.append(rows(out / f"score{i}" / "SCORE.md"))
    n = res[0][1]
    lines = ["# Rules vs Claude vs Claude-only-where-unsure vs Claude-only-for-gaps", "",
             f"Sheet: {a.xlsx}  |  UDB: {a.udb}  |  saved Claude answers: {a.llm_cache}", "",
             "| route | definedBy | schema | both |", "|---|---|---|---|"]
    lines += [f"| {l} | {d}/{n} | {s}/{n} | {b}/{n} |" for l, _, d, s, b in res]
    diff = [k for k in per_row[0] if len({r.get(k) for r in per_row}) > 1]
    lines += ["", "## Rows where the routes differ (definedBy / schema against the real UDB file)", "",
              "| row | rules | Claude always | when-unsure | fill-gaps |", "|---|---|---|---|---|"]
    lines += [f"| {k} | " + " | ".join("/".join(r[k]) for r in per_row) + " |" for k in diff]
    lines += ["", "Read this carefully:",
              f"- {n} rows is a small sample and the Claude answers come from one run. One row is {100 // n} percentage points.",
              "- The when-unsure policy was designed after looking at these rows, so its result on them is not an independent test.",
              "- The case for it is the design, not the number: do not let an unchecked answer replace a rule result that was confident and cross-checked.",
              "- fill-gaps (2026-12-01) is stricter: Claude writes only a field the rules left empty (empty schema, or the extension-I fallback),",
              "  so it cannot change a file the rules already wrote. Its effect is on unscored or empty rows, as AI drafts.",
              "- Every value Claude chose is marked 'llm [...]' in REVIEW_NEEDED.txt and must be checked against the spec."]
    (out / "LLM_POLICY_COMPARISON.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    rv = (out / "route1" / "REVIEW_NEEDED.txt").read_text(encoding="utf-8") if (out / "route1" / "REVIEW_NEEDED.txt").exists() else ""
    replayed, stale = rv.count("saved answer") - rv.count("[cached, stale]"), rv.count("[cached, stale]")
    (out / "LLM_POLICY_COMPARISON.md").open("a", encoding="utf-8").write(
        f"\nSaved Claude answers replayed: {replayed}; not replayed because the row's cells changed since they were saved: {stale}.\n")
    print("LLM POLICY: " + " | ".join(f"{l.split(' (')[0]} {d}/{n} definedBy {s}/{n} schema" for l, _, d, s, b in res)
          + f" | Claude answers replayed {replayed}, stale {stale}" + (" (NO saved answer matches this sheet: the Claude rows equal the rules)" if replayed == 0 else ""))


if __name__ == "__main__":
    main()
