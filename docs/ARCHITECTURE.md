# Architecture: the six roles of the YAML pipeline

`scripts/pipeline.py` runs six roles in order. Each role is one file in `scripts/agents/`, does one job, and hands its result to the next through a shared
`Context` (`scripts/agents/base.py`). After each role the runner writes `stages/NN_<role>.json` (what it did, counts, seconds), so a run can be
inspected step by step.

| # | role | input (from Context) | output (into Context and files) | AI? |
|---|---|---|---|---|
| 1 | reader | the sheet, data/normative_rule_defs/, UDB's extension files | entries: one per Yes name, with schema, impl-defs, flags | no |
| 2 | structurer | entries | prepared: duplicates dropped; optional Claude answer per row, under a policy | only with --llm cached / claude |
| 3 | writer | prepared | yaml/<NAME>.yaml, yaml/REVIEW_NEEDED.txt; validation against param_schema.json | no |
| 4 | reviewer | drafts, the real UDB parameter files, the sheet's "Current UDB name" | REVIEW_VERDICTS.md / .csv: accept, review or reject per file, with reasons | no |
| 5 | evaluator | yaml/, the real UDB files | score/SCORE.md; metrics (definedBy, schema, both) | no |
| 6 | reporter | everything above | readiness/, PIPELINE_REPORT.md, run_manifest.json, optional results/RESULTS_LOG.md line | no |

## Why roles, and why most of them are not AI
The hard part of this job is reading the sheet correctly and checking the result, and those are best done by code that gives the same answer every
time. The roles make each step separately testable and visible (stages/), and make it obvious where AI enters: only in the structurer, only when asked,
and only for fields the rules flagged as guesses (default policy). The record shows why: Claude on every row scored definedBy 7/20 against 11/20 for the
rules; used only where the rules guessed it scored the same as the rules (docs/LLM_POLICY.md, results/).

## The reviewer is a separate check, not a second generator
The writer's own check is UDB's `param_schema.json`, and that check is weak: an empty schema passes it. The reviewer looks at each file a second way,
using only the real UDB checkout:
- the real file, found exactly as the evaluator finds it (shared code), or the same name when the sheet names none: compared field by field;
- conventions it LEARNS from the checkout each run (no hand-typed list): when at least 95% of at least 5 parameters whose names end the same way share
  one schema kind (29 of 29 `*_IMPLEMENTED` are booleans, all `*_WIDTH` are integer ranges, all `*_TYPE` enums ...), a draft that breaks it is flagged;
- rare patterns: extensions joined with anyOf are rare in UDB (7 of 318 parameters, against 44 with allOf), so a draft with anyOf anywhere in definedBy is flagged;
- an empty schema is rejected; anything the reader had to guess is flagged.
On the Oct 16 sheet this found 8 files with an empty schema that "28/28 valid" had hidden (now 5, after the set-notation rule).

## What every run records (so results can be compared)
`run_manifest.json`: sheet name and SHA-256 fingerprint, UDB commit, a fingerprint of all code and prompts, Claude mode, policy and prompt version,
scores, verdicts, readiness. With `--log-results` the reporter adds the same facts as one line to `results/RESULTS_LOG.md`. Two results can be compared
only when the sheet fingerprint and the UDB commit are the same.

## How it was checked
An independent agent audited the roles: six problems found, all fixed with regression tests; files and verdicts on the real sheet unchanged.

## How to extend it
- New prompt: copy an existing version to a new folder prompts/<new version>/ (never edit an existing one), edit system.md, run `scripts/pipeline.py --llm claude --prompt-version <new version> --log-results --note "..."`, compare with v1 in results/.
- New reading rule: change `scripts/generate_udb_yaml_from_sheet.py`, add a unit test in tests/test_generator.py, run `scripts/run_everything.py`, log the run with a note.
- New check: add a function to scripts/agents/reviewer.py (it gets the draft, the reader's flags, the learned conventions and the real file) and a test in tests/test_pipeline.py.
- New role: a class with `name`, `role` and `run(ctx) -> dict` in scripts/agents/, added to `ROLES` in scripts/pipeline.py.

## Same files as the plain generator
`generate_udb_yaml_from_sheet.py` and the roles share the same functions (`read_sheet`, `prepare_entries`, `write_yaml_files`). `run_everything.py` runs both
and the writer role checks, byte for byte, that the files are identical (28/28 on the Oct 16 sheet). When the plain generator's main loop was split into those
functions, its output was compared before and after: identical in both modes (rules only, and with saved Claude answers).
