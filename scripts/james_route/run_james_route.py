#!/usr/bin/env python3
"""
The route proposed to the mentor, end to end, and a head-to-head with the direct writer.

  sheet (Yes rows) --sheet_to_james_json.py--> params.json --> James's exporter --> UDB YAML

It runs the SAME params.json through
  (A) James's ORIGINAL exporter, untouched (original/)            -> shows what is lost without the in-between changes
  (B) the PATCHED exporter (export_params_to_udb_patched.py)      -> the proposed route
and compares both with the direct writer's files (generate_udb_yaml_from_sheet.py) and with the real UDB files.

  python scripts/james_route/run_james_route.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out_route [--direct out_direct]
Writes ROUTE_COMPARISON.md in the output folder.
"""
import argparse, re, shutil, subprocess, sys
from pathlib import Path
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import generate_udb_yaml_from_sheet as g


def run(cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def score(xlsx, gen_dir, params, out):
    code, text = run([sys.executable, ROOT / "score_vs_udb.py", "--xlsx", xlsx, "--generated", gen_dir,
                      "--udb-params", params, "--assessment", "Yes", "-o", out])
    m = re.search(r"compared (\d+) \| definedBy (\d+)/\d+ \| schema (\d+)/\d+ \| both (\d+)/\d+", text)
    return tuple(int(x) for x in m.groups()) if m else None


def load_dir(d):
    return {f.name: yaml.safe_load(open(f, encoding="utf-8")) for f in Path(d).glob("*.yaml")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--udb", required=True, help="riscv-unified-db clone")
    ap.add_argument("--direct", default=None, help="folder of the direct writer's YAML (made if missing)")
    ap.add_argument("--james-json", default=None, help="James's own params.json (built from his hand-written files); the original and the patched exporter must give byte-identical files on it")
    ap.add_argument("-o", "--out", default="out_route")
    a = ap.parse_args()
    # some steps run in other folders (James's exporter runs in original/), so every path is made absolute first
    a.xlsx, a.udb, a.out = (str(Path(x).resolve()) for x in (a.xlsx, a.udb, a.out))
    a.direct = str(Path(a.direct).resolve()) if a.direct else None
    a.james_json = str(Path(a.james_json).resolve()) if a.james_json else None
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    schemas, params = f"{a.udb}/spec/schemas", f"{a.udb}/spec/std/isa/param"

    direct = Path(a.direct) if a.direct else out / "direct"
    if not a.direct or not list(direct.glob("*.yaml")):   # our own folder is always rebuilt: a folder left by an earlier run is stale
        if not a.direct and direct.exists():
            shutil.rmtree(direct)
        run([sys.executable, ROOT / "generate_udb_yaml_from_sheet.py", "--xlsx", a.xlsx, "--rule-defs", ROOT.parent / "data" / "normative_rule_defs",
             "--schema-dir", schemas, "--assessment", "Yes", "-o", direct])

    code, text = run([sys.executable, HERE / "sheet_to_james_json.py", "--xlsx", a.xlsx, "--rule-defs", ROOT.parent / "data" / "normative_rule_defs",
                      "--assessment", "Yes", "--schema-dir", schemas, "-o", out / "in_between"])
    if code: sys.exit("adapter failed:\n" + text)
    pj = out / "in_between" / "params.json"
    c1, t1 = run([sys.executable, "export_params_to_udb.py", "-i", pj, "-o", out / "A_original", ], cwd=HERE / "original")
    c2, t2 = run([sys.executable, HERE / "export_params_to_udb_patched.py", "-i", pj, "-o", out / "B_patched"])

    rows, ref = [], load_dir(direct)
    for label, d, code_ in (("A. James's original exporter, untouched", out / "A_original", c1),
                            ("B. James's exporter with the patch (proposed route)", out / "B_patched", c2),
                            ("C. Direct writer (generate_udb_yaml_from_sheet.py)", direct, 0)):
        files = load_dir(d)
        valid = None
        try:
            res, err = g.validate_all(d, schemas)
            valid = f"{sum(1 for v in res.values() if v is None)}/{len(res)}" if not err else "n/a"
        except Exception:
            valid = "n/a"
        same = sum(1 for k, v in files.items() if ref.get(k) == v)
        sc = score(a.xlsx, d, params, out / f"score_{label[0]}")
        rows.append((label, len(files), valid, f"{same}/{len(ref)}", sc, code_))

    same_on_james = None
    if a.james_json and Path(a.james_json).is_file():
        jo, jp = out / "james_input_original", out / "james_input_patched"
        run([sys.executable, "export_params_to_udb.py", "-i", Path(a.james_json).resolve(), "-o", jo.resolve()], cwd=HERE / "original")
        run([sys.executable, HERE / "export_params_to_udb_patched.py", "-i", Path(a.james_json).resolve(), "-o", jp.resolve()])
        names = sorted(f.name for f in jo.glob("*.yaml"))
        import filecmp
        mism = filecmp.cmpfiles(jo, jp, names, shallow=False)[1] if names else ["no files"]
        same_on_james = (len(names) - len(mism), len(names), sorted(f.name for f in jp.glob("*.yaml")) == names)

    lines = ["# James route: original vs patched vs direct writer", "",
             f"Sheet: {a.xlsx}  |  UDB: {a.udb}", "",
             "| route | files | pass schema | identical to the direct writer | definedBy | schema | both | exit code |", "|---|---|---|---|---|---|---|---|"]
    for label, n, valid, same, sc, code_ in rows:
        s = f"{sc[1]}/{sc[0]} | {sc[2]}/{sc[0]} | {sc[3]}/{sc[0]}" if sc else "n/a | n/a | n/a"
        lines.append(f"| {label} | {n} | {valid} | {same} | {s} | {code_} |")
    if same_on_james:
        lines += ["", f"James's own input ({a.james_json}): the original and the patched exporter wrote {same_on_james[0]}/{same_on_james[1]} byte-identical files "
                      "(none of his entries uses the two new optional fields, so the patch must change nothing)."]
    lines += ["", "definedBy / schema / both = matches with the real UDB file over the rows that have a UDB name in the sheet.",
              "Row A shows what James's exporter loses on the same params.json; row B shows the patch fixing it (PATCH.diff, "
              f"{sum(1 for l in open(HERE / 'PATCH.diff') if l[:1] in '+-' and l[:3] not in ('+++', '---'))} changed lines).", ""]
    # per-file differences for A
    diffs = [k for k, v in load_dir(out / "A_original").items() if ref.get(k) != v]
    lines += ["## Files where the original exporter differs from the direct writer", ""] + [f"- {k}" for k in sorted(diffs)] if diffs else []
    (out / "ROUTE_COMPARISON.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:12 + len(rows) - 3]))
    A, B = rows[0], rows[1]
    if A[4] and B[4]:
        extra = f"; on James's own input {same_on_james[0]}/{same_on_james[1]} files byte-identical original vs patched" if same_on_james else ""
        print(f"ROUTE CHECK: James original {A[3]} identical to the direct writer, definedBy {A[4][1]}/{A[4][0]}; "
              f"with the patch {B[3]} identical, definedBy {B[4][1]}/{B[4][0]}{extra}")


if __name__ == "__main__":
    main()
