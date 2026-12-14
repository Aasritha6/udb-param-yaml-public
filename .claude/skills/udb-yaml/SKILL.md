---
name: udb-yaml
description: Run, check and improve the Parm SIG sheet to RISC-V UDB parameter YAML pipeline in this repo. Use when asked to generate YAML from a new sheet, apply a reviewer's answers, rerun the checks, explain a score or verdict, or make one measured improvement. (Syncing new UDB parameters into the sheet is the sheet-sync skill in udb-param-sheet-sync.)
---

# UDB YAML: run, read, improve one thing, record

Read `CLAUDE.md` (the rules) and `AGENT_HANDOFF.md` (state, next steps, traps) before changing anything.
Inputs sit next to this repo: `../SHEET.xlsx` (the newest sheet), `../riscv-unified-db`, optional `../ground_truth.json`,
`../attachments/james_params_regenerated.json`. If an input is missing, say which one and stop; never make up data.

## 1. Baseline
```bash
git -C ../riscv-unified-db log -1 --format='%h %ad' --date=short
python scripts/run_everything.py
```
Step 1 applies the reviewer's written answers (`data/reviews/review.yaml`) to a local copy of the sheet
(`SHEET_reviewed_DO_NOT_SEND.xlsx` in the run folder); every sheet step reads that copy (`--no-review` uses the raw sheet).
Report the step lines that are not OK, and every number that differs from the "seen in my test run" column. A different number is not
an error by itself (newer sheet or UDB); say which input changed. The UDB-native step is SKIPPED without UDB's Ruby tools; that is fine.

## 2. Read the result, not only the validity count
Read in this order, in `../attachments/udb-param-yaml/run_<date>/pipeline/`: `PIPELINE_REPORT.md`, `REVIEW_VERDICTS.md`
(accept / review / reject and why), `readiness/YAML_READINESS.md` (what to write in which sheet cell), `score/SCORE.md` (ours vs the
real file). For reviewers who prefer a spreadsheet:
`python scripts/results_to_xlsx.py --run <run>/pipeline --udb ../riscv-unified-db -o <run>/pipeline/RESULTS.xlsx`.
An empty schema passes `param_schema.json`: never call a file good without the reviewer's verdict.

## 3. Change ONE thing
Pick from `AGENT_HANDOFF.md` "Next", or what the user asked. First decide where the fix belongs (`ACCURACY_IMPROVEMENT.md`, diagnosis table):
- **A reviewer answered in writing** (a mentor or the sheet reviewer): add the answer to `data/reviews/review.yaml` as an edit (row id, column, replace or
  prepend, value, source with date and quote). Apply only what they wrote. If it contradicts their newer sheet edits, do not apply it:
  add it under `questions`. Never edit any `.xlsx`.
- **The sheet itself is missing something**: write the exact cell text for the user to send to the sheet owners; do not edit any `.xlsx`.
- **The code**:
  - reading rules: `scripts/generate_udb_yaml_from_sheet.py`, test in `tests/test_generator.py`
  - reviewer checks: `scripts/agents/reviewer.py`, test in `tests/test_pipeline.py`
  - Claude prompt: a new folder `prompts/<new version>/`; never edit an existing version
  - never edit `scripts/james_route/original/`; keep `scripts/james_route/PATCH.diff` to its two changes (fix the adapter
    `sheet_to_james_json.py` instead)
  Add the unit test in the same change.
Never guess legal values, extension names or parameter names: when the source does not say, flag it and ask.

## 4. Check
```bash
python scripts/run_everything.py          # every step OK (the UDB-native step may be SKIPPED)
python scripts/pipeline.py --xlsx ../attachments/udb-param-yaml/run_<date>/SHEET_reviewed_DO_NOT_SEND.xlsx \
    --udb ../riscv-unified-db -o out/pipeline --log-results --note "<what changed>"
```
State the before and after numbers (definedBy, schema, both, accept / review / reject) and whether the rule was written while looking at
the rows it fixes ("own rows"). A reader change must not lose on the benchmark (`benchmark_groundtruth.py`, dev and held-out).

## 5. Record
- Add a row to the table in `ACCURACY_IMPROVEMENT.md` (step, change, files valid, definedBy, schema, both, note).
- If the change is kept, copy the run's `pipeline/` into `results/run_<date>/pipeline/` (`git add -f` its `yaml/` and `RESULTS.xlsx`)
  and its `yaml/*` into `generated_params/` (`tests/test_docs.py` checks they are the same).
- Update `expected` in `scripts/run_everything.py`, and the numbers in `README.md`, `CLAUDE.md` ("Latest") and `AGENT_HANDOFF.md`, only from this run.
- Replace machine paths (`/home/...`) in committed reports with `~/parm/`.

## Optional routes (not the main task)
- Extracted parameters (another pipeline's output, e.g. Ishaan's `parameters.csv`) -> YAML: `scripts/extraction_to_yaml.py`
  (rules, or Claude with `--llm`). Most of Claude's score on parameters UDB already has is memory of UDB (`score_extraction_runs.py`).
- Claude without an API key: `--write-prompts`, `make_answer_batches.py` (one Claude Code agent per batch file; it refuses batches where
  a parameter could see its own real file), `import_batch_answers.py`, then `--llm cached`.

## Rules
- Nothing simulated; every number from a real run. Label anything not rerun as UNVERIFIED.
- Never write into the shared sheet; tools write a `*_DO_NOT_SEND.xlsx` copy.
- Never print, store or commit an API key; the Claude step reads `ANTHROPIC_API_KEY` from the environment.
- Emails to the mentor: short plain paragraphs, no bullets, no bold.
