#!/usr/bin/env python3
"""
Save answers that Claude wrote outside llm_backend (Claude Code agents, one batch file of prompts each) in the same form as
llm_structurer.ask() saves them, so `--llm cached` replays them like any other saved answer.

    python scripts/import_batch_answers.py --prompts prompts_v3.json --answers answers/v3_b*.json --prompt v3 \
        --out data/saved_claude_answers_extraction/v3_siblingex --label "agent:claude-opus-5-5"

--prompts: [{"name", "system", "user"}] exactly as the script would send them (extraction_to_yaml.build_prompt).
--answers: JSON files {NAME: {"schema", "definedBy", "confidence", "notes"}}. Each answer is checked against param_schema.json;
an answer that fails is not saved (listed), and the script then keeps its rules draft for that row, as for a failed API answer.
"""
import argparse, glob, hashlib, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
import llm_structurer as L


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prompts", required=True); ap.add_argument("--answers", nargs="+", required=True)
    ap.add_argument("--prompt", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--label", required=True, help="who answered, e.g. agent:claude-opus-5-5 (part of the cache key and the _meta)")
    ap.add_argument("--udb", default=str(Path(__file__).resolve().parents[2] / "riscv-unified-db"))
    a = ap.parse_args()
    L.use_prompt_version(a.prompt)
    validator = g.get_validator(Path(a.udb) / "spec/schemas")
    prompts = {p["name"]: p for p in json.load(open(a.prompts, encoding="utf-8"))}
    answers = {}
    for f in sorted(x for pat in a.answers for x in glob.glob(pat)):
        answers.update(json.load(open(f, encoding="utf-8")))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    saved, bad, missing = 0, [], sorted(set(prompts) - set(answers))
    extra = sorted(set(answers) - set(prompts))
    for n, res in answers.items():
        if n not in prompts:
            continue
        err = L._check(n, res, validator)
        if err:
            bad.append((n, err)); continue
        p = prompts[n]
        key = hashlib.sha1((L.PROMPT_VERSION + a.label + p["system"] + p["user"]).encode()).hexdigest()[:10]
        for old in out.glob(f"{n}.*.json"):
            old.unlink()
        json.dump(dict(res, _meta={"backend": "agent", "label": a.label, "src": "batch file, one agent per batch"}),
                  open(out / f"{n}.{key}.json", "w", encoding="utf-8"), indent=1)
        saved += 1
    print(f"IMPORT {a.prompt}: {saved} saved, {len(bad)} invalid, {len(missing)} missing, {len(extra)} not asked")
    for n, e in bad:
        print(f"  invalid {n}: {e[:150]}")
    if missing:
        print("  missing: " + ", ".join(missing))


if __name__ == "__main__":
    main()
