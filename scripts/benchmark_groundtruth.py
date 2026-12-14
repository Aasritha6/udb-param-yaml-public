#!/usr/bin/env python3
"""
Benchmark of the sheet READER on every parameter in ground_truth.json that still exists in UDB (AGENT_HANDOFF.md, Next item 4).

    python scripts/benchmark_groundtruth.py --gt ../ground_truth.json --udb ../riscv-unified-db -o out/benchmark [--log-results --note "..."]

For each parameter it builds one Parms-tab row from only what a sheet would hold:
  Name, Description/Concept     the name and the ground_truth.json description
  Legal Values                  rendered from the real schema as plain text (render_legal: boolean, range(a,b), a number list,
                                Enum of [..], "{a, b}, the hart may support one or more of these", "64-bit unsigned integer", or empty)
  Conditions                    rendered from the real definedBy as plain text (render_conditions: "Zicbom and Sm supported",
                                "any of Zicbom, Zicboz supported", "Sm >= 1.12.0 supported", "S and SXLEN includes 64")
  Normative Rule Tag            empty (this tests the free-text reader)
Then it runs the rows through the existing reader and writer (read_sheet, prepare_entries, write_yaml_files), validates every file against
param_schema.json and scores definedBy and schema against the real file (score_vs_udb.norm: order inside anyOf/allOf ignored).

What this measures: how well the READER turns well-formed sheet text into UDB YAML. It does not test the real sheet: the rows are
derived from the real files, so they are cleaner and more complete than any real row. Each rendering is fixed per schema kind or
definedBy shape; no rule here, and no rule in the reader, is picked by looking at a particular file's answer.
Writes BENCHMARK.md, benchmark.json, the generated YAML (yaml/) and the derived rows (rows.xlsx). No API calls.

Held-out (data/heldout_names.txt) vs dev (the rest): the report and benchmark.json give held-out TOTALS only. Failure types, the
per-kind/per-shape breakdowns and the per-parameter details are written for dev rows only, so nobody writes a rule from a held-out failure.
"""
import argparse, collections, datetime, json, subprocess, sys
from pathlib import Path

import openpyxl
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
from score_vs_udb import norm, extra_checks, extra_totals
from agents.reviewer import schema_kind, definedby_shape
from paths import HELDOUT_NAMES

HDR = ["Master list pointer", "Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions",
       "Current UDB name"]


# ---------------------------------------------------------------- rendering: real file -> sheet text

def _num(v):
    return str(int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() else str(v)


def render_legal(s):
    """Real schema -> (Legal Values text, form). form: 'readable' (a form the reader documents), 'plain' (plain words), 'empty'."""
    s = s or {}
    if s.get("type") == "boolean":
        return "boolean", "readable"
    if "enum" in s and s["enum"]:
        vals = s["enum"]
        if all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            return (", ".join(_num(v) for v in vals) if len(vals) > 1 else "{" + _num(vals[0]) + "}"), "readable"
        if all(isinstance(v, str) for v in vals):
            return "Enum of [" + ", ".join(vals) + "]", "readable"
    if s.get("type") == "integer" and "minimum" in s and "maximum" in s:
        return f"range({_num(s['minimum'])},{_num(s['maximum'])})", "readable"
    if (s.get("type") == "array" and s.get("items") == {"type": "boolean"} and s.get("minItems") == s.get("maxItems")
            and isinstance(s.get("minItems"), int) and set(s) == {"type", "items", "minItems", "maxItems"}):
        return f"array of {s['minItems']} booleans", "readable"          # the wording the reader documents (the reviewer's U005 form, step 22)
    if s.get("type") == "array" and isinstance(s.get("items"), dict) and s["items"].get("enum"):
        vals = s["items"]["enum"]
        if all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            return "{" + ", ".join(_num(v) for v in vals) + "}, the hart may support one or more of these", "readable"
    if "$ref" in s and len(s) == 1:
        ref = s["$ref"].split("/")[-1]
        if ref.startswith("uint") and ref[4:].isdigit():
            return f"{ref[4:]}-bit unsigned integer", "plain"
        return ref.replace("_", " "), "plain"
    if s.get("type") == "integer" and "minimum" in s:
        return f"integer, at least {_num(s['minimum'])}", "plain"
    if s.get("type") == "integer":
        return "integer", "plain"
    return "", "empty"


def _ext_text(e):
    if not isinstance(e, dict):
        return str(e)
    if "name" in e:
        return f"{e['name']} {e['version']}" if e.get("version") else e["name"]
    if "allOf" in e:
        return " and ".join(_ext_text(x) for x in e["allOf"])
    if "anyOf" in e:
        return "any of " + ", ".join(_ext_text(x) for x in e["anyOf"])
    if "oneOf" in e:
        return "exactly one of " + ", ".join(_ext_text(x) for x in e["oneOf"])
    if "noneOf" in e:
        return "none of " + ", ".join(_ext_text(x) for x in e["noneOf"])
    if "not" in e:
        return "not " + _ext_text(e["not"])
    return "(extension condition)"


_PARAM_OPS = [("equal", "="), ("notEqual", "!="), ("includes", "includes"), ("greaterThan", ">"), ("lessThan", "<"),
              ("greaterThanOrEqual", ">="), ("lessThanOrEqual", "<="), ("oneOf", "is one of"), ("range", "in range")]


def _param_text(p):
    if "allOf" in p:                                    # param: {allOf: [{name, includes}, ...]}
        return " and ".join(_param_text(x) for x in p["allOf"])
    if "anyOf" in p:
        return " or ".join(_param_text(x) for x in p["anyOf"])
    for k, word in _PARAM_OPS:
        if k in p:
            v = p[k]
            v = str(v).lower() if isinstance(v, bool) else (", ".join(map(str, v)) if isinstance(v, list) else str(v))
            return f"{p.get('name')} {word} {v}"
    return f"{p.get('name')} (condition)"


def _cond_text(d):
    if not isinstance(d, dict):
        return str(d)
    if "extension" in d:
        return _ext_text(d["extension"])
    if "param" in d:
        return _param_text(d["param"])
    if "allOf" in d:
        return " and ".join(_cond_text(x) for x in d["allOf"])
    if "anyOf" in d:
        return " or ".join(_cond_text(x) for x in d["anyOf"])
    if "oneOf" in d:
        return "exactly one of (" + "; ".join(_cond_text(x) for x in d["oneOf"]) + ")"
    if "noneOf" in d:
        return "none of (" + "; ".join(_cond_text(x) for x in d["noneOf"]) + ")"
    if "not" in d:
        return "not (" + _cond_text(d["not"]) + ")"
    return "(condition written in IDL)"


def render_conditions(d):
    """Real definedBy -> Conditions text, in the sheet's own style ('Zicbom and Sm supported')."""
    if not d:
        return ""
    t = _cond_text(d)
    return t if '"param"' in json.dumps(d) else t + " supported"


# ---------------------------------------------------------------- failure types

def failure_types(real, ours):
    """[failure type] for one parameter: what kind of difference, named by kind/shape only (never by parameter)."""
    out = []
    rs, os_ = real.get("schema") or {}, ours.get("schema") or {}
    if norm(rs) != norm(os_):
        kr, ko = schema_kind(rs), schema_kind(os_)
        if not os_:
            out.append(f"schema: real {kr}, ours empty")
        elif kr != ko:
            out.append(f"schema: real {kr}, ours {ko}")
        else:
            keys = sorted(set(rs) ^ set(os_))
            out.append(f"schema {kr}: keys differ ({', '.join(keys)})" if keys else f"schema {kr}: values differ")
    rd, od = real.get("definedBy"), ours.get("definedBy")
    if norm(rd) != norm(od):
        sr, so = definedby_shape(rd), definedby_shape(od)
        if od == {"extension": {"name": "I"}}:
            out.append(f"definedBy: ours fell back to extension I (real {sr})")
        elif sr != so:
            out.append(f"definedBy: real {sr}, ours {so}")
        else:
            out.append(f"definedBy {sr}: names or values differ")
    return out


# ---------------------------------------------------------------- split

def held_out(names):
    """The held-out set: every third parameter by sorted name (0-based positions 2, 5, 8, ...). Fixed by name only, never by result.
    Rules written after this split must be chosen by looking at the dev set (the other two thirds) only; the held-out score is then an independent check."""
    return {n for i, n in enumerate(sorted(names)) if i % 3 == 2}


def load_heldout(path=HELDOUT_NAMES):
    """The saved held-out names (data/heldout_names.txt: one name per line, '#' lines are comments), or None if the file is missing.
    The saved list, not the rule, decides the split, so a parameter added to or removed from UDB never moves another one across it.
    A parameter not in the file is counted in the dev set."""
    p = Path(path)
    if not p.exists():
        return None
    return {ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}


def write_heldout(names, path=HELDOUT_NAMES, udb_commit="unknown"):
    """Write held_out(names) to the file once. Never rerun this to move a number (AGENT_HANDOFF.md, Traps)."""
    held = sorted(held_out(names))
    Path(path).write_text("\n".join(["# Benchmark held-out set: every third parameter by sorted name (0-based positions 2, 5, 8, ...)",
                                      f"# of the {len(list(names))} ground_truth.json parameters still in UDB {udb_commit}. Fixed; do not regenerate.",
                                      *held]) + "\n", encoding="utf-8")
    return held


def _totals(ps):
    return {"n": len(ps), "valid": sum(p["valid"] for p in ps), "definedBy": sum(p["definedBy_match"] for p in ps),
            "schema": sum(p["schema_match"] for p in ps), "both": sum(p["definedBy_match"] and p["schema_match"] for p in ps), **extra_totals(ps),
            "identical_with_long_name": sum(bool(p.get("identical_with_long_name")) for p in ps)}


# ---------------------------------------------------------------- run

def build_rows(gt_params, param_dir):
    """[(row, real yaml, legal form)] for every ground_truth.json entry whose real file still exists."""
    rows = []
    for p in gt_params:
        f = Path(param_dir) / f"{p['name']}.yaml"
        if not f.exists():
            continue
        real = yaml.safe_load(open(f, encoding="utf-8"))
        legal, form = render_legal(real.get("schema"))
        rows.append(([f"GT{len(rows) + 1:03d}", "Yes", p["name"], p.get("description") or "", None, legal,
                      render_conditions(real.get("definedBy")), p["name"]], real, form))
    return rows


def run(gt_path, udb, out, heldout_file=HELDOUT_NAMES):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    param_dir, schema_dir = Path(udb) / "spec/std/isa/param", Path(udb) / "spec/schemas"
    gt = json.load(open(gt_path, encoding="utf-8"))["parameters"]
    rows = build_rows(gt, param_dir)

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"; ws.append(HDR)
    for r, _, _ in rows:
        ws.append(r)
    xlsx = out / "rows.xlsx"; wb.save(xlsx)

    entries, skipped = g.read_sheet(xlsx, "Parms", {}, "Yes", g.load_known_extensions(schema_dir), g.load_known_params(schema_dir))
    prepared = g.prepare_entries(entries, skipped)
    ydir = out / "yaml"
    g.write_yaml_files(prepared, skipped, ydir)
    valid, err = g.validate_all(ydir, schema_dir)
    if valid is None:
        sys.exit(err)

    per, fails = [], collections.Counter()
    by_kind, by_shape, by_form = (collections.defaultdict(lambda: [0, 0]) for _ in range(3))
    saved = load_heldout(heldout_file) if heldout_file else None
    held = saved if saved is not None else held_out(r[2] for r, _, _ in rows)
    for r, real, form in rows:
        name = r[2]
        gen = ydir / f"{name}.yaml"
        ours = yaml.safe_load(open(gen, encoding="utf-8")) if gen.exists() else {}
        d_ok = bool(ours) and norm(ours.get("definedBy")) == norm(real.get("definedBy"))
        s_ok = bool(ours) and norm(ours.get("schema")) == norm(real.get("schema"))
        ft = failure_types(real, ours) if ours else ["no file written"]
        ex = extra_checks(ours, real) if ours else {"requirements": "no file", "real_has_requirements": "requirements" in real,
                                                    "requirements_match": False, "description_match": False, "identical": False}
        k, sh = schema_kind(real.get("schema")), definedby_shape(real.get("definedBy"))
        split = "held-out" if name in held else "dev"
        if split == "dev":                    # breakdowns and failure types: dev rows only (held-out failures are never shown)
            fails.update(ft)
            by_kind[k][0] += 1; by_kind[k][1] += s_ok
            by_shape[sh][0] += 1; by_shape[sh][1] += d_ok
            by_form[form][0] += 1; by_form[form][1] += s_ok
        per.append({"name": name, "split": split, "legal_values": r[5], "conditions": r[6], "legal_form": form, "schema_kind": k,
                    "definedBy_shape": sh, "definedBy_match": d_ok, "schema_match": s_ok, "valid": valid.get(f"{name}.yaml", "missing") is None,
                    "failures": ft, **ex})

    # Second pass: the same rows plus a "Long name" cell copied from the real file (what a sheet with that column filled would give).
    # Only the identical-file count is taken from it; the main numbers above are from the rows without the column.
    wb2 = openpyxl.Workbook(); ws2 = wb2.active; ws2.title = "Parms"; ws2.append(HDR + ["Long name"])
    for r, real_y, _ in rows:
        ws2.append(r + [" ".join(str(real_y.get("long_name") or "").split()) or None])
    xlsx2 = out / "rows_with_long_name.xlsx"; wb2.save(xlsx2)
    e2, sk2 = g.read_sheet(xlsx2, "Parms", {}, "Yes", g.load_known_extensions(schema_dir), g.load_known_params(schema_dir))
    ydir2 = out / "yaml_with_long_name"
    g.write_yaml_files(g.prepare_entries(e2, sk2), sk2, ydir2)
    real_by = {r[2]: real_y for r, real_y, _ in rows}
    for p in per:
        f2 = ydir2 / f"{p['name']}.yaml"
        p["identical_with_long_name"] = f2.exists() and extra_checks(yaml.safe_load(open(f2, encoding="utf-8")), real_by[p["name"]])["identical"]

    n = len(per)
    tot = {**extra_totals(per), "ground_truth_entries": len(gt), "still_in_udb": n, "files_written": len(list(ydir.glob("*.yaml"))),
           "valid": sum(p["valid"] for p in per), "definedBy": sum(p["definedBy_match"] for p in per),
           "schema": sum(p["schema_match"] for p in per),
           "both": sum(p["definedBy_match"] and p["schema_match"] for p in per), "skipped": len(skipped)}
    splits = {sp: _totals([p for p in per if p["split"] == sp]) for sp in ("dev", "held-out")}
    shown = [p if p["split"] == "dev" else {"name": p["name"], "split": p["split"]} for p in per]   # held-out: name only
    commit = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h %ad", "--date=short"],
                            capture_output=True, text=True).stdout.strip() or "unknown"
    summary = {"udb_commit": commit, "totals": tot,
               "breakdowns_cover": "dev rows only",
               "by_schema_kind": {k: {"n": v[0], "schema_match": v[1]} for k, v in sorted(by_kind.items())},
               "by_definedBy_shape": {k: {"n": v[0], "definedBy_match": v[1]} for k, v in sorted(by_shape.items())},
               "by_legal_form": {k: {"n": v[0], "schema_match": v[1]} for k, v in sorted(by_form.items())},
               "split": {"rule": "held-out = every third parameter by sorted name (0-based positions 2, 5, 8, ...)",
                         "source": str(heldout_file) if saved is not None else "the rule (no saved list)",
                         "dev": splits["dev"], "held-out": splits["held-out"]},
               "top_failures": fails.most_common(10), "parameters": shown}
    (out / "benchmark.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

    pct = lambda a, b: f"{a}/{b} ({100 * a // b if b else 0}%)"
    R, H = summary["split"]["dev"], summary["split"]["held-out"]
    A = extra_totals(per)
    A2 = sum(bool(p.get("identical_with_long_name")) for p in per)
    L = ["# Benchmark: the sheet reader on every ground_truth.json parameter still in UDB", "",
         f"UDB {commit}. {tot['ground_truth_entries']} entries in ground_truth.json, {n} still in UDB.", "",
         "This tests the READER, not the sheet. Each row is derived from the real UDB file (Legal Values from its schema, Conditions",
         "from its definedBy, written as plain sheet text), so the rows are cleaner and more complete than real sheet rows. A high score",
         "here means the reader understands well-formed text; it says nothing about how complete the real sheet is.", "",
         "Held-out set: every third parameter by sorted name (0-based positions 2, 5, 8, ...), fixed by name only and read from "
         + (f"`data/{Path(heldout_file).name}` ({len(saved)} names)" if saved is not None else "the rule (no saved list)") + ". From the split on, a",
         "reader rule may be chosen by looking at the dev set (the other rows) only; the held-out column is then the independent number. Rules written",
         "before the split (steps 15 and 16) were chosen looking at failing rows from all 225, so the held-out set is clean only for later rules.",
         "Held-out rows are reported as totals only: every table below and benchmark.json's details cover dev rows only.", "",
         "| | all | dev | held-out |", "|---|---|---|---|",
         f"| parameters | {n} | {R['n']} | {H['n']} |",
         f"| files written | {tot['files_written']} of {n} | | |",
         f"| pass param_schema.json | {tot['valid']}/{n} | {R['valid']}/{R['n']} | {H['valid']}/{H['n']} |",
         f"| definedBy matches the real file | {pct(tot['definedBy'], n)} | {pct(R['definedBy'], R['n'])} | {pct(H['definedBy'], H['n'])} |",
         f"| schema matches the real file | {pct(tot['schema'], n)} | {pct(R['schema'], R['n'])} | {pct(H['schema'], H['n'])} |",
         f"| both | {pct(tot['both'], n)} | {pct(R['both'], R['n'])} | {pct(H['both'], H['n'])} |",
         f"| real file has a requirements block | {A['real_has_requirements']}/{n} | {R['real_has_requirements']}/{R['n']} | {H['real_has_requirements']}/{H['n']} |",
         f"| ours matches that block | {A['requirements_match_where_real_has_one']}/{A['real_has_requirements']} | "
         f"{R['requirements_match_where_real_has_one']}/{R['real_has_requirements']} | {H['requirements_match_where_real_has_one']}/{H['real_has_requirements']} |",
         f"| description matches (whitespace ignored) | {pct(A['description_match'], n)} | {pct(R['description_match'], R['n'])} | {pct(H['description_match'], H['n'])} |",
         f"| full file identical (key order, list order in anyOf/allOf, whitespace ignored) | {pct(A['identical'], n)} | {pct(R['identical'], R['n'])} | {pct(H['identical'], H['n'])} |",
         f"| ... same, if the rows also had a Long name column (filled from the real file) | {pct(A2, n)} | {pct(R['identical_with_long_name'], R['n'])} | {pct(H['identical_with_long_name'], H['n'])} |", "",
         "## By schema kind of the real file (dev rows)", "", "| kind | dev parameters | schema match |", "|---|---|---|"]
    L += [f"| {k} | {v[0]} | {pct(v[1], v[0])} |"
          for k, v in sorted(by_kind.items(), key=lambda kv: -kv[1][0])]
    L += ["", "## By how the Legal Values could be written (dev rows)", "",
          "readable = a form the reader documents (boolean, range(a,b), number list, Enum of [..], set); plain = plain words the reader",
          "has no rule for (for example \"64-bit unsigned integer\"); empty = no plain-text form (composite schemas).", "",
          "| form | dev parameters | schema match |", "|---|---|---|"]
    L += [f"| {k} | {v[0]} | {pct(v[1], v[0])} |" for k, v in sorted(by_form.items(), key=lambda kv: -kv[1][0])]
    L += ["", "## By definedBy shape of the real file (dev rows)", "", "| shape | dev parameters | definedBy match |", "|---|---|---|"]
    L += [f"| {k} | {v[0]} | {pct(v[1], v[0])} |"
          for k, v in sorted(by_shape.items(), key=lambda kv: -kv[1][0])]
    L += ["", "## The 10 most common failure types (dev rows)", "", "| failure type | dev parameters |", "|---|---|"]
    L += [f"| {k} | {c} |" for k, c in fails.most_common(10)]
    L += ["", "Per dev parameter (rendered text, match, failure types): benchmark.json (held-out: name only). The derived rows: rows.xlsx. Files: yaml/."]
    (out / "BENCHMARK.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gt", required=True, help="ground_truth.json")
    ap.add_argument("--udb", required=True, help="riscv-unified-db clone")
    ap.add_argument("-o", "--out", default="out/benchmark")
    ap.add_argument("--log-results", action="store_true", help="add a line to results/RESULTS_LOG.md")
    ap.add_argument("--note", default="", help="what changed (for the log line)")
    ap.add_argument("--write-heldout", action="store_true", help=f"write the held-out list to {HELDOUT_NAMES.name} once (refuses if it exists)")
    a = ap.parse_args()
    for need in (a.gt, Path(a.udb) / "spec/std/isa/param", Path(a.udb) / "spec/schemas"):
        if not Path(need).exists():
            sys.exit(f"Missing input: {need}")
    if a.write_heldout:
        if HELDOUT_NAMES.exists():
            sys.exit(f"{HELDOUT_NAMES} exists; the split is fixed. Delete it by hand only if you mean to start a new split.")
        names = [r[2] for r, _, _ in build_rows(json.load(open(a.gt, encoding="utf-8"))["parameters"], Path(a.udb) / "spec/std/isa/param")]
        commit = subprocess.run(["git", "-C", str(a.udb), "log", "-1", "--format=%h"], capture_output=True, text=True).stdout.strip() or "unknown"
        print(f"Wrote {len(write_heldout(names, udb_commit=commit))} held-out names of {len(names)} to {HELDOUT_NAMES}")
    s = run(a.gt, a.udb, a.out)
    t = s["totals"]
    n = t["still_in_udb"]
    print(f"BENCHMARK: {n} parameters still in UDB, {t['files_written']} files, {t['valid']}/{n} pass the schema, "
          f"definedBy {t['definedBy']}/{n}, schema {t['schema']}/{n}, both {t['both']}/{n} (UDB {s['udb_commit']}); "
          f"dev both {s['split']['dev']['both']}/{s['split']['dev']['n']}, held-out both {s['split']['held-out']['both']}/{s['split']['held-out']['n']}")
    for sp in ("dev", "held-out"):
        x = s["split"][sp]
        print(f"BENCHMARK {sp}: {x['n']} parameters, definedBy {x['definedBy']}/{x['n']}, schema {x['schema']}/{x['n']}, both {x['both']}/{x['n']}")
    for sp in ("dev", "held-out"):
        x = s["split"][sp]
        print(f"BENCHMARK {sp} also: requirements in real {x['real_has_requirements']}/{x['n']}, ours matching {x['requirements_match_where_real_has_one']}"
              f"/{x['real_has_requirements']}, description {x['description_match']}/{x['n']}, identical {x['identical']}/{x['n']}"
              f" (with a Long name column {x['identical_with_long_name']}/{x['n']})")
    print(f"Report: {Path(a.out) / 'BENCHMARK.md'}")
    if a.log_results:
        from agents.reporter import append_log, code_version, sha12
        log = append_log([datetime.date.today(), "BENCHMARK (ground_truth.json rows, tests the reader, not the sheet): " + (a.note or "-")
                          + " [dev {definedBy}/{n} definedBy, {schema}/{n} schema, {both}/{n} both]".format(**s["split"]["dev"])
                          + " [held-out {definedBy}/{n} definedBy, {schema}/{n} schema, {both}/{n} both]".format(**s["split"]["held-out"]),
                          "off", f"ground_truth.json ({sha12(a.gt)}), {n} rows", s["udb_commit"], code_version(),
                          f"{t['definedBy']}/{n}", f"{t['schema']}/{n}", f"{t['both']}/{n}", "-"])
        print(f"Logged: {log}")


if __name__ == "__main__":
    main()
