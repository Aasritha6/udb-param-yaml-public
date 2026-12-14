<!--
SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# udb-param-yaml: Parm SIG sheet to UDB parameter YAML

Turns the rows of the Parm SIG sheet's Parms tab that have Assessment = Yes into RISC-V Unified Database (UDB) parameter YAML files,
checks them against UDB's schema and against the real UDB files, and says row by row which sheet cell still has to be filled in.
Part of the RVI LFX Fall 2026 mentorship. The other half (new UDB parameters into the sheet) is the repo `udb-param-sheet-sync` (private for now; ask for access).

Summary for the mentor: [FINAL_REPORT.md](FINAL_REPORT.md). The whole story in plain words: [EXPLAINED.md](EXPLAINED.md).

## Recommendation (mentor deliverable 1)

Use the direct writer (`scripts/generate_udb_yaml_from_sheet.py`, run by `scripts/pipeline.py`). James's exporter was also built and
compared: with a 2-change patch and a sheet reader in front it writes the same 32 files, so nothing is lost by choosing the direct writer.
But his exporter was removed from docs-resources main (PR #262), and even patched it cannot write extension versions or nested groups.
His route stays in `scripts/james_route/` as the evidence.

## Results now (Nov sheet 53f1d336e8b4 + the reviewer's written review incl. his 2026-12-08 answers, UDB 5d1ded1f, 2026-12-08)

| what | result |
|---|---|
| Yes rows -> files | 32 -> 32 (the reviewer deleted MCOUNTINHIBIT_IMPLEMENTED); 32/32 pass param_schema.json; UDB's own test:schema 32/32 (rerun 2026-12-08). Valid is not ready: UDB's deeper condition check fails for 10 of the 28 non-empty files (MXLEN kept as WARL codes), and 9 files hold guesses (FINAL_REPORT.md, "Files not ready for UDB") |
| Against the 20 real UDB files the sheet names: definedBy / schema / both | 14/20 / 10/20 / **9/20** (why each other row differs: FINAL_REPORT.md) |
| Reviewer: accept / review / reject | 9 / 19 / 4 (accept = matches the real UDB file, so not a separate measure; the 4 rejects have an empty schema: MHARTID and VFREDUSUM wait on the UDB/parameter meeting, the 2 CBIE rows say "subset of") |
| Rows that need nothing more from the sheet | 8 of 32 |
| Reader benchmark (rows rendered from real UDB files, not the sheet): dev / held-out | 129/150 / 64/75 |
| James route: original / patched, identical to the direct writer | 21/32 / 31/32 (even patched, it drops MCONFIGPTR's "Sm >= 1.12.0" version) |
| Claude (optional, off by default), Ishaan's extracted parameters | 43/71, but 41/71 from the name alone (memory); 6/30 without memory |
| AI agent writer (optional, `--writer agent`; agent results, docs/AGENT.md; run 2026-12-03, before the reviewer's 12-08 answers): agent alone / agent + rules | 13/20 / 8/20 / 7/20; 13/20 / 9/20 / 8/20 (= rules then). The 3 rows the reviewer changed have no saved agent answer yet. Memory test: name hidden 9/34 both, shown 9/34 |
| All checks (`scripts/run_everything.py`) | 37 of 37 OK (agent step: 3 rows changed by the reviewer's 12-08 answers not rerun) |

Most of the remaining misses come from the sheet, not the code. 20 scored rows is a small sample (one row = 5 points).
Details: [SCORE.md](results/run_2026-12-08/pipeline/score/SCORE.md), [RESULTS.xlsx](results/run_2026-12-08/pipeline/RESULTS.xlsx),
[STATUS.md](results/run_2026-12-08/STATUS.md). Every change and its effect: [ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md).

## Not used upstream yet

No generated file is in UDB yet, and only 8 of 32 rows are complete. The reviewer answered MCOUNTINHIBIT, PMLEN, VLEN, MCONFIGPTR and HGATP_MODE_SV57 (applied, `data/reviews/review.yaml`). Still open:
MXLEN as WARL codes breaks UDB's own checks, MHARTID and VFREDUSUM (for the UDB/parameter meeting), VLEN's extension (V vs UDB's Zvl32b); then a first UDB pull request if the reviewer agrees.
The biggest accuracy gain now is not more parsing code: it is structured sheet columns for Legal Values (type, min, max, enum) and
Conditions (extension, version, parameter condition), so the writer copies cells instead of reading free text.

## How to run

```bash
cd ~/parm && source .venv/bin/activate && cd udb-param-yaml
python scripts/run_everything.py --sheet ../SHEET.xlsx     # every step and test, no API; writes ../attachments/udb-param-yaml/run_<date>/STATUS.md
bash tests/run_all.sh                                    # unit tests only
```
Inputs next to the repo: `../SHEET.xlsx` (the Nov sheet reproduces the numbers above), `../riscv-unified-db`, `../ground_truth.json`.
Setup and every single command: [HOW_TO_RUN.md](HOW_TO_RUN.md). How each sheet cell becomes a YAML field: [YAML_RULES.md](YAML_RULES.md).

## Layout

```
scripts/             generate_udb_yaml_from_sheet.py (the rules), pipeline.py + agents/ (six roles: reader, structurer, writer,
                     reviewer, evaluator, reporter), score_vs_udb.py, yaml_readiness.py, run_everything.py, james_route/
data/reviews/        review.yaml: the reviewer's written answers, applied to a local copy of the sheet (the shared sheet is never edited)
generated_params/    the 32 YAML files of the kept run + REVIEW_NEEDED.txt (every guess, file by file)
results/             RESULTS_LOG.md and run_<date>/ (the kept run is run_2026-11-29/)
tests/               unit tests; docs/ background; prompts/ versioned Claude prompts; .claude/skills/ the /udb-yaml skill
```


## License

BSD-3-Clause-Clear ([LICENSE](LICENSE)). Third-party material keeps its own licence: James's exporter (CC BY 4.0,
`scripts/james_route/original/ORIGIN.md`) and Ishaan's extracted parameters (`data/extraction_ishaan_v3/parameters.csv.license`).
