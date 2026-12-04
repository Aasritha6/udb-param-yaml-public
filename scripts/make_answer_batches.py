#!/usr/bin/env python3
"""
Split prompts into batch files for Claude Code agents (one agent per file), when no API key or `claude -p` login is available.
The answers come back through import_batch_answers.py and are replayed with `--llm cached`.

    python scripts/extraction_to_yaml.py --udb ../riscv-unified-db -o out/x --prompt v3 --write-prompts out/prompts_v3.json
    python scripts/make_answer_batches.py --prompts out/prompts_v3.json --out out/batches --tag v3_r1 --size 24

Leak rule: an agent reads its whole batch, so a parameter must never share a batch with another parameter whose retrieved examples
include its real UDB file or the file of one of its siblings (its own examples exclude siblings, so a batch-mate must not show them either;
one call per parameter, as the API does, cannot see that). Batches are built greedily so that no batch contains such a pair, and the script
stops if any remains. (Found on 2026-11-24: batches of 20-36 leaked 1-13 answers each; a later review found 9 of 71 sibling leaks.)
"""
import argparse, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_description_only import sibling       # noqa: E402

HEAD = """# Blind drafting task ({tag})

You are acting as a language-model step in a measured benchmark. For each parameter below, answer exactly as the
SYSTEM PROMPT says, using ONLY the text in this file. This is a blind test: do NOT open any other file, do NOT run
commands, do NOT search the web or GitHub, and do not try to look up the real UDB files. Answer from this file alone.

When done, use the Write tool ONCE to write {out} containing one JSON object:
  {{"PARAM_NAME": {{"schema": {{...}}, "definedBy": {{...}}, "confidence": "high|medium|low", "notes": "..."}}, ...}}
with one key per parameter below (all {n} of them), and reply with only "done {n}".

========== SYSTEM PROMPT (same for every parameter) ==========
{shared}
========== END SYSTEM PROMPT ==========
"""


def example_names(system):
    return set(re.findall(r'"name": "([A-Z][A-Z0-9_]*)"', system))


def shows(ex_names, n):
    """Whether a prompt whose examples are ex_names shows parameter n's real file or a sibling's."""
    return any(x == n or sibling(x, n) for x in ex_names)


def group(prompts, size):
    """Greedy: each prompt goes into the first batch where it neither shows nor is shown by any member (itself or a sibling)."""
    ex = {p["name"]: example_names(p["system"]) for p in prompts}
    batches = []
    for p in prompts:
        n = p["name"]
        for b in batches:
            if len(b) < size and all(not shows(ex[m["name"]], n) and not shows(ex[n], m["name"]) for m in b):
                b.append(p); break
        else:
            batches.append([p])
    return batches, ex


def leaks(batch, ex):
    names = {p["name"] for p in batch}
    return sorted(n for n in names if any(shows(ex[m], n) for m in names if m != n))


def shared_prefix(prompts):
    s = prompts[0]["system"]
    cut = s.find("\n\nMOST SIMILAR REAL UDB PARAMETERS")
    pre = s if cut < 0 else s[:cut]
    assert all(p["system"].startswith(pre) for p in prompts), "prompts do not share a system prefix"
    return pre


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompts", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--tag", required=True, help="batch name prefix, e.g. v3_r1"); ap.add_argument("--size", type=int, default=24)
    ap.add_argument("--answers-dir", help="where the agents write answers (default: <out>/../answers)")
    a = ap.parse_args()
    prompts = json.load(open(a.prompts, encoding="utf-8"))
    batches, ex = group(prompts, a.size)
    bad = {i: leaks(b, ex) for i, b in enumerate(batches) if leaks(b, ex)}
    if bad:
        raise SystemExit(f"leaking batches remain: {bad}")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    ans = Path(a.answers_dir or out.parent / "answers").resolve(); ans.mkdir(parents=True, exist_ok=True)
    shared = shared_prefix(prompts)
    for i, b in enumerate(batches):
        tag = f"{a.tag}_b{i:02d}"
        txt = HEAD.format(tag=tag, out=ans / f"{tag}.json", n=len(b), shared=shared)
        for j, p in enumerate(b, 1):
            txt += (f"\n---------- PARAMETER {j} of {len(b)}: {p['name']} ----------\n[extra system text for this parameter]"
                    f"{p['system'][len(shared):]}\n[user turn]\n{p['user']}")
        (out / f"{tag}.md").write_text(txt, encoding="utf-8")
    print(f"BATCHES {a.tag}: {len(prompts)} prompts in {len(batches)} files ({', '.join(str(len(b)) for b in batches)}); "
          f"leaks inside a batch: 0")


if __name__ == "__main__":
    main()
