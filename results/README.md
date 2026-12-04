# results/

- `RESULTS_LOG.md` — one line per logged run (`python scripts/pipeline.py ... --log-results --note "what changed"`), written by the reporter role:
  date, change, Claude mode, sheet fingerprint, UDB commit, code fingerprint, definedBy / schema / both, reviewer verdicts.
- `run_2026-11-02/` — every output of the run behind the numbers in README.md (Oct 16 sheet, UDB cadd46e2):
  - `pipeline/` — PIPELINE_REPORT.md, REVIEW_VERDICTS.md/.csv, run_manifest.json, yaml/ (the files, same as `generated_params/`),
    score/SCORE.md (ours vs the real file, row by row), readiness/YAML_READINESS.md/.csv (what to write in which cell), stages/
  - `llm_policy/` — rules vs Claude vs Claude-only-where-unsure, on the saved real answers
  - `james_route/` — James's exporter, original vs patched vs the direct writer (ROUTE_COMPARISON.md)
  - `groundtruth_yaml/` — one YAML per ground_truth.json entry, checked against UDB (GROUNDTRUTH_YAML_REPORT.md)
  - `benchmark_groundtruth/` — BENCHMARK.md, benchmark.json, rows.xlsx, yaml/: the reader on 225 rows derived from the real files (tests the reader, not the sheet)
  - `candidates_expert_confirmed/` — skeleton YAML from the Candidates tab (not finished files)
  - `STATUS.md` — `scripts/run_everything.py`: every step, OK / FAILED / SKIPPED. This one is from the combined parm_pipeline run
    (24 steps, before the split); the sync steps and `new_udb_params/` are now in udb-param-sheet-sync.

- `candidates_ai_drafts/` — AI DRAFTS (Claude v3, siblings excluded) for the 37 expert-confirmed Candidates rows, for human review: CANDIDATES_AI_DRAFTS.md, VERDICTS.csv, yaml/, udb_native/.
- `run_2026-11-03/` — `score/` (SCORE.md with the requirements / description / identical columns), `benchmark_groundtruth/` (dev and held-out reported separately; held-out as totals only) , `udb_native/` (UDB's own validation of generated_params/: UDB_NATIVE_CHECK.md, udb_native.json), `desc_only/` (name + description only: rules, prompts v1, v2, v3; DESC_ONLY_BENCHMARK.md, desc_only.json) and `desc_only_unseen/` and `probe_name_only_unseen/` (the 88 unseen parameters), `STATUS.md` (29 of 29 OK).
  No rule changed, so every other output is identical to run_2026-11-02.

- `run_2026-11-06/` — step 19 (standard enum codes): `pipeline/` (the kept run: yaml/ is `generated_params/`; only SSTATEEN0_JVT changed, scores 11/12/9 of 20 as before), `benchmark_groundtruth/` (unchanged: dev both 126/150, held-out 64/75), `pipeline_v3_sheet/` (step 21: Claude prompt v3_sheet after the tag-hint fix, replayed from the saved answers, when-unsure: 11/11/9 of 20, reviewer 10/18/0), `pipeline_v3_sheet_before_fix/` (step 20: 11/10/8, reviewer 9/19/0; its answers are in commit 398502d), `STATUS.md` (29 of 29 OK).
- `run_2026-11-07/` — L1 (sibling rule: `desc_only_leakage/sibling/`, `desc_only_unseen/sibling/`) and step 22 (`benchmark_groundtruth/`: dev both 129/150, held-out 64/75), `STATUS.md`.
- `run_2026-11-07/v4/` — D7 batch runs of prompts v3 and v4 (`--llm cli`): dev, held-out, unseen, each normal and siblings excluded, with logs.
- `run_2026-11-09/v4/` — D7 replays from the saved answers (0 calls): the numbers in BENCHMARK.md, "Prompt v4"; `STATUS.md`.
- `run_2026-11-09/csr_hint/` — D8 CSR definedBy hint: call runs (dev/, held-out/, unseen/ with logs) and replays (bench/, unseen_all/).
- `allen_u005/` — Allen's U005 review (step 22): the two YAML files from a local test copy of the sheet, UDB's own validation, README.md.
- `run_2026-11-25/` — step 25 (review fixes): `pipeline/` (the kept run: yaml/ is `generated_params/`, `RESULTS.xlsx`), `udb_native/` (UDB's own validation, V2), `STATUS.md` (35 of 35 OK).
- `run_2026-11-24/` — the Nov sheet (Allen's edits, 33 Yes rows) on UDB 5d1ded1f: `pipeline/` (the kept run with Allen's review applied,
  step 24: yaml/ is `generated_params/`, `RESULTS.xlsx` one row per file), `STATUS.md` (34 of 35 OK, 1 skipped), `benchmark_groundtruth/`,
  `desc_only_unseen/`, and the optional extracted-parameters routes `extraction/` (rules, E1) and `extraction_ai/` (Claude v3, E3).
- `run_2026-11-10/` — R1 review fixes: `STATUS.md` (29 of 29 OK) and `udb_native/UDB_NATIVE_CHECK.md` (28/28 accepted); LN1 `long_names/` (LONG_NAMES.md, long_names.json: dev rows only in detail); T1 `candidates_triage/triage.json` (held-out totals, Candidates per row).

## Regenerating yaml/ folders

Only the kept run's YAML is in git (`run_2026-11-25/pipeline/yaml/`, which `generated_params/` must equal; also `run_2026-11-24/pipeline/yaml/`, `run_2026-11-24/extraction*/yaml/` and older kept runs' `yaml/`). The `yaml/` folders of older runs (and every `yaml_with_long_name/`, also rebuilt by `benchmark_groundtruth.py`) were removed
from git on 2026-11-07 (commit "Git size"); the reports and JSON next to them stay. To get them back:
- exactly as they were: `git checkout 4601523 -- results/run_2026-11-03/desc_only/v3/yaml` (any path; 4601523 is the last commit that has them);
- or rebuilt with today's code from the saved Claude answers, no API call (same numbers only if the code and UDB commit are the same):
  `python scripts/benchmark_description_only.py --gt ../ground_truth.json --udb ../riscv-unified-db --methods rules,v1,v2,v3 --llm cached -o out/desc_only`
  (add `--exclude-family digits|sibling` or `--param-names data/unseen_names.txt` for the leakage and unseen runs),
  `python scripts/benchmark_groundtruth.py --gt ../ground_truth.json --udb ../riscv-unified-db -o out/benchmark`,
  `python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/pipeline [--llm cached]`.
A new kept run: `git add -f results/run_<date>/pipeline/yaml` (yaml/ folders under results/run_* are git-ignored).

Compare two numbers only when the sheet fingerprint and the UDB commit are the same; a newer sheet or UDB moves the numbers without any code change.
How the numbers got here, change by change: `../ACCURACY_IMPROVEMENT.md`.
