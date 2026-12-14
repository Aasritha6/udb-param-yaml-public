# The AI agent writer

`scripts/agent_writer.py` (prompt `prompts/agent_v2/system.md`), in the pipeline as the role `scripts/agents/ai_writer.py`
(`python scripts/pipeline.py ... --writer agent --llm cached|cli|api`). The default stays `--writer rules`; its files are byte-identical to before.

## How it works
Claude writes `schema` and `definedBy` for each Yes row itself, as a tool-using loop. Each reply calls one tool: `read_cell`,
`is_extension`, `find_extensions`, `find_params`, `check` (the guards on a draft) or `submit`. A submit is checked; a failed one gets
the errors back (at most 3 submits, 10 turns per row). A field that never passes is left empty and flagged "AI AGENT: no supported answer".
`agent_v1` (one prompt with the cells and name lists, plus repair) is kept and selectable with `--prompt-version agent_v1`.

## Guards (plain code, `check_answer`)
- The name is hidden: the row is PARAM_<n>; its Name and Current UDB name are replaced inside every cell, the tag included. The Name
  cell cannot be read. `find_params` never returns the row's own name or its family.
- No UDB parameter file is ever shown: the tools return names only.
- Evidence for each field must be quoted from the row's cells; every schema number and enum value must be in that quote.
- Extensions must be real UDB names named in a cell; parameter conditions must use real names stated in the Conditions cell; versions
  only when stated.
- Logic words: "and" is allOf, "any of" is anyOf; "or" / "unless" / "not" next to a parameter condition is rejected; "S but not H"
  must drop H; "If X unimplemented then ... else if Y" names X only.
- Keep or flag: WARL codes stay as written; "2, 4, 8, ..." and "subset of" must be null; a "Copy (of ...)" option is kept.
- A Normative Rule Tag extension cannot be changed.
- Cross-check: the agent's value is written only if it passed every check and the rules' field was empty or the extension-I
  fallback. Every difference is listed in REVIEW_NEEDED.txt as "AI AGENT vs RULES ... (person decides)".
- Saved answers (`data/saved_agent_answers/`) are keyed by the cells fingerprint and prompt version; `--llm cached` replays only an exact
  match. `--max-cost`, `--dry-run N`, `--resume`.

## Real results (2026-12-03, Nov sheet + review.yaml, UDB 5d1ded1f, claude-sonnet-5-5 via `claude -p`, effort medium)

Sheet, 20 rows with a real UDB file (`results/run_2026-12-03/agent_writer/AGENT_REPORT.md`):

2026-12-08: these are the 2026-12-03 numbers, before the reviewer's 12-08 answers changed 3 rows (VLEN, MCONFIGPTR_VALUE, HGATP_MODE_SV57x4). Replaying them now gives agent alone 12/6/6 with 6 fields not run (no saved answer for the changed cells), so it is not a fair comparison until those 3 rows are rerun (`--resume`, a few cents). The rules are now 14/10/9.

| writer | definedBy | schema | both |
|---|---|---|---|
| rules | 13/20 | 9/20 | 8/20 |
| agent alone | 13/20 | 8/20 | 7/20 |
| agent + rules cross-check | 13/20 | 9/20 | 8/20 |

Of 64 fields: 55 passed every check, 9 left empty by the agent with a reason (no guess where the sheet is empty), 0 rejected after 3 tries.
53 agree with the rules, 2 disagree (VUXLEN: the agent wrote a plain enum where the rules write UDB's array of supported values;
MENVCFG_CBIE_LEGAL: the agent kept RO0 / RO1 / RW as written); the rules' value was kept for both. The agent filled no gap, so the
cross-check output equals the rules. 140 calls, $3.24.

Memory test (`data/unseen_names.txt`, parameters added to UDB after 2026-07-01, every second name: 42 rows in UDB now; text rendered by
benchmark_groundtruth.py; `results/run_2026-12-03/agent_unseen_hidden/`, `.../agent_unseen_named/`):

| run | rows run | definedBy | schema | both |
|---|---|---|---|---|
| name hidden | 42 | 17/42 | 34/42 | 12/42 |
| on the 34 rows both runs finished: name hidden | 34 | 12 | 30 | 9 |
| on the same 34 rows: name shown (control) | 34 | 10 | 30 | 9 |

The control stopped at its cost limit with 8 rows not run. On the same rows, showing the name did not help: memory no longer adds
anything measurable. (The earlier Claude step, without these guards: 41/71 from the name alone on extracted parameters.)

Cost: sheet $3.24; memory test $7.78 (hidden $3.16, control $4.62); dry runs $0.21. Total $11.23.

## Verdict
The agent is not better than the rules on the sheet: alone it is one schema worse (7/20 against 8/20 both); with the cross-check it
equals the rules. What it adds is a second, independent reading: where it agrees (53 of 64 fields) a reviewer can trust the rules more,
and its 2 disagreements are listed for a person. It is not a reason to replace the rules.

## Limits
- 20 scored rows and one run per setting; the memory test is 42 rows (34 compared).
- Sonnet often answered in its own `<invoke>` tool syntax instead of JSON (25 of 140 sheet calls wasted, each answered with an error).
  Accepting that syntax would cut cost; it needs a new prompt version (agent_v3), because the saved replies must replay unchanged.
- `--max-cost` is cautious: it estimates each call as the most expensive one so far, and charges a failed call that estimate.
- `claude -p` adds its own context to every call (most of the cost is cache creation); the API would be cheaper.
- The prompt was not tuned on any row (no dev or held-out failure was looked at).
