#!/usr/bin/env python3
"""
The "unseen parameters" test set: UDB parameter files added after a cutoff date, which a model trained before it cannot have memorised.

    python scripts/find_unseen_params.py --repo ../riscv-unified-db-full --cutoff 2026-07-01 -o data/unseen_names.txt

A parameter is unseen when all three hold (same git history as udb-param-sheet-sync's udb_param_changes.py):
  1. its file spec/std/isa/param/<NAME>.yaml exists at HEAD but not at the last commit before the cutoff (the base);
  2. following renames (git log --follow --diff-filter=A), the file was first added on or after the cutoff (drops moved / renamed older files);
  3. the name appears nowhere in spec/ at the base (drops parameters that lived in another file before, e.g. inside an extension file).
Writes the names, one per line, with '#' header lines giving the cutoff, base and HEAD commits. Needs a clone with full history
(git clone --filter=blob:none https://github.com/riscv/riscv-unified-db riscv-unified-db-full); blobs are fetched on demand, so it is slow once.
"""
import argparse, subprocess, sys
from pathlib import Path

PARAM_DIR = "spec/std/isa/param"


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode not in (0, 1):            # git grep exits 1 when nothing matches
        sys.exit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def find(repo, cutoff):
    base = git(repo, "rev-list", "-1", f"--before={cutoff} 00:00", "HEAD").strip()
    head = git(repo, "rev-parse", "--short=8", "HEAD").strip()
    names = lambda c: {Path(p).stem for p in git(repo, "ls-tree", "-r", "--name-only", c, "--", PARAM_DIR).split() if p.endswith(".yaml")}
    new = sorted(names("HEAD") - names(base))
    keep, dropped = [], []
    for n in new:
        adds = git(repo, "log", "--follow", "--diff-filter=A", "--format=%ad %h", "--date=short", "--", f"{PARAM_DIR}/{n}.yaml").split("\n")
        first = [a for a in adds if a.strip()][-1] if any(a.strip() for a in adds) else "?"
        if first < cutoff:
            dropped.append((n, f"first added {first} (renamed or moved older file)")); continue
        if git(repo, "grep", "-l", "-w", n, base, "--", "spec/").strip():
            dropped.append((n, "name already in spec/ at the base")); continue
        keep.append((n, first))
    return base[:8], head, keep, dropped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True); ap.add_argument("--cutoff", default="2026-07-01")
    ap.add_argument("-o", "--out", default=str(Path(__file__).resolve().parent.parent / "data" / "unseen_names.txt"))
    a = ap.parse_args()
    base, head, keep, dropped = find(a.repo, a.cutoff)
    base_date = git(a.repo, "log", "-1", "--format=%ad", "--date=short", base).strip()
    Path(a.out).write_text("\n".join([
        f"# Unseen parameters: added to UDB on or after {a.cutoff} (scripts/find_unseen_params.py).",
        f"# Base {base} ({base_date}, last commit before the cutoff), HEAD {head}. {len(keep)} kept, {len(dropped)} dropped "
        f"(renamed/moved older files or names already in spec/ at the base): {', '.join(n for n, _ in dropped)}.",
        "# Test set only: report totals, never write a rule or prompt from these rows.", *[n for n, _ in keep]]) + "\n", encoding="utf-8")
    print(f"UNSEEN: {len(keep)} parameters added on or after {a.cutoff} (base {base} {base_date}, HEAD {head}); {len(dropped)} dropped")
    for n, why in dropped:
        print(f"  dropped {n}: {why}")


if __name__ == "__main__":
    main()
