#!/usr/bin/env python3
"""
Claude on the extracted parameters UDB already has (71 rows): every saved run, the 3-run vote, and a memory check.

    python scripts/score_extraction_runs.py --udb ../riscv-unified-db

Reads data/saved_claude_answers_extraction/agent_runs/: v3_s1_b*.json (the kept run: no parameter can see its own or a sibling's real
file), <prompt>_r<k>_b*.json (earlier runs: own file hidden, but 9 of 71 could see a sibling's file through a batch-mate; superseded) and
name_only_probe_b*.json (Claude given ONLY the name, no description, no examples: what it remembers of UDB).
Prints definedBy / schema / both for dev and held-out (data/heldout_names.txt), then the same on the rows the name-only probe gets
wrong: on those rows a right answer cannot come from memory of the file alone.
"""
import argparse, collections, glob, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_vs_udb import norm
from agents.reviewer import load_params
from paths import DATA, HELDOUT_NAMES

RUNS = DATA / "saved_claude_answers_extraction" / "agent_runs"


def load(pattern):
    d = {}
    for f in sorted(glob.glob(str(RUNS / pattern))):
        d.update(json.load(open(f, encoding="utf-8")))
    return d


def vote(runs, names):
    """Per field the most common answer over the runs; a tie goes to the earliest run."""
    out = {}
    for n in names:
        a = [r[n] for r in runs if n in r]
        out[n] = {}
        for k in ("definedBy", "schema"):
            keys = [json.dumps(norm(x.get(k)), sort_keys=True) for x in a]
            c = collections.Counter(keys)
            out[n][k] = json.loads(max(keys, key=lambda s: (c[s], -keys.index(s))))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--udb", required=True)
    a = ap.parse_args()
    real = load_params(Path(a.udb) / "spec/std/isa/param")
    held = set(Path(HELDOUT_NAMES).read_text().split())
    names = [p["name"] for p in json.load(open(RUNS / "prompts_v3_scored.json", encoding="utf-8"))]
    gone = [n for n in names if n not in real]
    if gone:                  # UDB renames parameters between runs (MSTATEEN1..3_SE0_TYPE, 2026-11-13): score the rest, say which were dropped
        print(f"dropped {len(gone)} name(s) no longer in UDB: {', '.join(gone)}")
        names = [n for n in names if n in real]
    ok = lambda ans, n, k: n in ans and norm(ans[n].get(k)) == norm(real[n].get(k))
    both = lambda ans, n: ok(ans, n, "definedBy") and ok(ans, n, "schema")

    def line(label, ans, ns=names):
        parts = []
        for part, sel in (("dev", [n for n in ns if n not in held]), ("held-out", [n for n in ns if n in held])):
            parts.append(f"{part} {sum(ok(ans, n, 'definedBy') for n in sel)}/{sum(ok(ans, n, 'schema') for n in sel)}/"
                         f"{sum(both(ans, n) for n in sel)} of {len(sel)}")
        print(f"{label:34s} both {sum(both(ans, n) for n in ns)}/{len(ns)} | " + " | ".join(parts) + "  (definedBy/schema/both)")

    runs = {}
    s1 = load("v3_s1_b*.json")
    if set(names) <= set(s1):
        runs[("v3", "s1")] = s1
        line("v3 s1 (kept, sibling-free)", s1)
    for p in ("v3", "v3_extraction"):
        for r in ("r1", "r2", "r3"):
            ans = load(f"{p}_{r}_b*.json")
            if set(names) <= set(ans):
                runs[(p, r)] = ans
                line(f"{p} {r} (sibling leak)", ans)
        rs = [runs[(p, r)] for r in ("r1", "r2", "r3") if (p, r) in runs]
        if len(rs) == 3:
            line(f"{p} vote of 3", vote(rs, names))
    probe = load("name_only_probe_b*.json")
    line("name only (memory probe)", probe)
    nomem = [n for n in names if not both(probe, n)]
    print(f"\nRows the name-only probe gets wrong: {len(nomem)} (a right answer here needs more than memory)")
    for (p, r), ans in runs.items():
        line(f"  {p} {r}", ans, nomem)
    k = runs[("v3", "s1")]
    print(f"EXTRACTION RUNS: {len(runs)} runs; v3 s1 (sibling-free) both {sum(both(k, n) for n in names)}/{len(names)}; "
          f"name only {sum(both(probe, n) for n in names)}/{len(names)}; without memory v3 s1 {sum(both(k, n) for n in nomem)}/{len(nomem)}")


if __name__ == "__main__":
    main()
