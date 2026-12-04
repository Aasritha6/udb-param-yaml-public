#!/usr/bin/env python3
"""
Memorisation probe for the description-only benchmark: Claude gets ONLY a parameter name (no description, no examples) and is asked to
write the full UDB YAML file from memory. If it gets many held-out files right this way, the benchmark's Claude numbers partly measure
memory of UDB, not reading.

    python scripts/probe_name_only.py --udb ../riscv-unified-db -o out/probe --llm cli [--effort high] [--n 10] [--dry-run 2]

Names: every 7th held-out name by sorted order (data/heldout_names.txt), first N. Prompt: prompts/probe_name_only/system.md (not a
benchmark prompt). Answers saved in data/saved_claude_answers_probe/ (--llm cached replays them). Scored against the real file:
definedBy, schema, both (score_vs_udb.norm), long_name, description (whitespace ignored, and a difflib ratio), full file identical.
"""
import argparse, difflib, hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm_structurer as L
import llm_backend as LB
from score_vs_udb import norm, extra_checks, _ws
from benchmark_groundtruth import load_heldout
from paths import HELDOUT_NAMES

REPO = Path(__file__).resolve().parent.parent
SAVED = REPO / "data" / "saved_claude_answers_probe"


def pick(held, n):
    return sorted(held)[::7][:n]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--udb", required=True); ap.add_argument("-o", "--out", default="out/probe")
    LB.add_arguments(ap, default="cached", effort_default="high")   # --llm, --dry-run N, --effort (the published probe used effort high)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--names-file", default=None, help="draw the names from this list (e.g. data/unseen_names.txt), spread by sorted order; "
                    "default: the held-out list, every 7th")
    a = ap.parse_args()
    LB.configure(a, "high")
    param_dir = Path(a.udb) / "spec/std/isa/param"
    global SAVED
    if a.names_file:
        pool = sorted(ln.strip() for ln in Path(a.names_file).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#"))
        names = pool[::max(1, len(pool) // a.n)][:a.n]
        SAVED = SAVED.parent / (SAVED.name + "_" + Path(a.names_file).stem)       # e.g. saved_claude_answers_probe_unseen_names
        label = f"from {a.names_file}, spread by sorted name"
    else:
        names, label = pick(load_heldout(HELDOUT_NAMES), a.n), "held-out, every 7th by sorted name"
    names = [n for n in names if (param_dir / f"{n}.yaml").exists()]
    a.llm, why = LB.choose(a.llm, saved_dirs=[SAVED])
    if a.llm == "off":
        sys.exit("No Claude backend: set ANTHROPIC_API_KEY, install Claude Code, or use --llm cached (saved answers).")
    full_n = len(names)
    if a.dry_run:
        names = names[:a.dry_run]
    system = L.load_prompt("probe_name_only")
    backend = LB.make(a.llm) if a.llm != "cached" else None
    SAVED.mkdir(parents=True, exist_ok=True)
    rows, t0, meter = [], time.time(), LB.Meter()
    for n in names:
        key = hashlib.sha1((system + n + (backend.label if backend else "")).encode()).hexdigest()[:10]
        f = next(iter(sorted(SAVED.glob(f"{n}.*.txt"))), None) if a.llm == "cached" else SAVED / f"{n}.{key}.txt"
        if a.llm == "cached" and f is None:
            sys.exit(f"no saved probe answer for {n}")
        if not f.exists():
            c0 = time.time()
            text, info = backend(system, [{"role": "user", "content": f"Parameter name: {n}"}])
            info = dict(info, src="fresh", seconds=round(time.time() - c0, 1))
            meter.add(info)
            if a.dry_run:                 # used for the estimate only, never saved
                continue
            f.write_text(text, encoding="utf-8")
            # same metadata as llm_structurer's saved answers, next to the raw text (replays read only the .txt)
            f.with_suffix(".meta.json").write_text(json.dumps({"backend": a.llm, **{k: v for k, v in info.items() if k != "src"}}, indent=1))
        text = f.read_text(encoding="utf-8")
        m = re.search(r"```(?:yaml)?\s*\n(.*?)```", text, re.S)
        try:
            ours = yaml.safe_load(m.group(1) if m else text) or {}
            if not isinstance(ours, dict):
                ours = {}
        except Exception:
            ours = {}
        real = yaml.safe_load(open(param_dir / f"{n}.yaml", encoding="utf-8"))
        ex = extra_checks(ours, real)
        rows.append({"name": n, "parsed": bool(ours), "definedBy": norm(ours.get("definedBy")) == norm(real.get("definedBy")),
                     "schema": norm(ours.get("schema")) == norm(real.get("schema")),
                     "long_name": _ws(str(ours.get("long_name") or "")) == _ws(str(real.get("long_name") or "")),
                     "description": ex["description_match"], "identical": ex["identical"],
                     "description_ratio": round(difflib.SequenceMatcher(None, _ws(str(ours.get("description") or "")), _ws(str(real.get("description") or ""))).ratio(), 2)})
    if a.dry_run:
        LB.dry_run_report(meter, len(names), full_n, time.time() - t0, 1, "names")
        return
    rows = [dict(r, both=r["definedBy"] and r["schema"]) for r in rows]
    k = len(rows)
    tot = {c: sum(r[c] for r in rows) for c in ("parsed", "definedBy", "schema", "both", "long_name", "description", "identical")}
    tot["mean_description_ratio"] = round(sum(r["description_ratio"] for r in rows) / k, 2) if k else 0
    commit = subprocess.run(["git", "-C", str(a.udb), "log", "-1", "--format=%h %ad", "--date=short"], capture_output=True, text=True).stdout.strip()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "probe.json").write_text(json.dumps({"udb_commit": commit, "names": names, "totals": tot, "seconds": round(time.time() - t0, 1)}, indent=1))
    LB.write_manifest(out, LB.manifest_block(a.llm, why, meter, "probe_name_only"))
    # per-name results stay out of the report on purpose: these are held-out parameters (totals only)
    (out / "PROBE.md").write_text("\n".join([
        "# Memorisation probe: name only, no description, no examples", "",
        f"UDB {commit}. {k} parameters ({label}). Claude ({a.llm}, effort {a.effort}) asked for the full YAML from memory.", "",
        "| | of " + str(k) + " |", "|---|---|"] + [f"| {c} | {tot[c]} |" for c in ("parsed", "definedBy", "schema", "both", "long_name", "description", "identical")]
        + [f"| mean description similarity (difflib ratio, 0-1) | {tot['mean_description_ratio']} |", "",
           "Held-out: totals only; per-name answers are in data/saved_claude_answers_probe/ (do not read them to write a rule)."]) + "\n")
    print(f"PROBE name-only: {k} ({label}), parsed {tot['parsed']}, definedBy {tot['definedBy']}/{k}, schema {tot['schema']}/{k}, both {tot['both']}/{k}, "
          f"long_name {tot['long_name']}/{k}, description {tot['description']}/{k}, identical {tot['identical']}/{k}, "
          f"mean description similarity {tot['mean_description_ratio']}")


if __name__ == "__main__":
    main()
