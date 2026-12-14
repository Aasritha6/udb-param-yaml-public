# Agent handoff: Parm SIG sheet -> UDB parameter YAML

You are taking over a working project. Read this, then `CLAUDE.md` (the rules), then `ACCURACY_IMPROVEMENT.md` (what was tried and what it scored).
Do not redo what is listed as done; start from "Next". In Claude Code, `/udb-yaml` runs the loop below.

## The goal, in one line
Rows of the Parm SIG sheet with Assessment = Yes become RISC-V UDB parameter YAML files that match what UDB would accept, with every guess visible,
and a number that says how close they are to the real UDB files.

## People
Aasrita (owner; RVI LFX Fall 2026 mentee). Mentor: see the LFX project page. The sheet reviewer edits the sheet and reviews (U099 split into U099/U099m/U099s; MISA parameters;
asked for a "class" column). Debanjan owns the Candidates cleanup and the MISA rows. Earlier work: Ishaan (AI extraction pipeline, ground_truth.json),
James Ball (hand-written parameter YAML and the original exporter).

## State now (Nov sheet 53f1d336e8b4 + the reviewer's written review, UDB 5d1ded1f; step 28, 2026-11-29)
- Step 28: the reviewer's later answers applied (review.yaml): MCOUNTINHIBIT_IMPLEMENTED deleted, VALUE "no copy" requirement, 6 PMLEN booleans with his
  names; WARL codes kept as written (meeting). 32 files, 32/32 valid, UDB test:schema 32/32; 12/20, 9/20, 8/20; reviewer 8/20/4; readiness 8/32.
  Kept run: `results/run_2026-11-29/`. Trap found: MXLEN as a string breaks UDB's XLEN-dependent condition checks (HGATP, PMLEN): the reviewer chose the codes; note it before any UDB PR.
  Step 29: one reading rule, definedBy 13/20 (both 8/20, benchmark unchanged). The lines below are step 27.
- Final check (step 27): every number rerun and the same; reviewer now 8 accept / 18 review / 7 reject (MCOUNTINIBIT_IMPLEMENTED, a one-letter
  typo of a real UDB name, is 'review', not 'accept'); apply_review.py stops on a repeated row id. No reading rule changed; nothing honest
  left to improve without the sheet owners' answers. Summary for the mentor and the open questions: `FINAL_REPORT.md`.
- An independent code review found 12 defects; all fixed with tests (CLAUDE.md "Latest", ACCURACY_IMPROVEMENT.md step 25). Sheet 8/20, reviewer
  9/17/7, benchmark 193/225: unchanged. Kept run: `results/run_2026-11-25/` (RESULTS.xlsx there). run_everything 35 of 35 OK.
- UDB's own validation (installed here 2026-11-25; step-27 numbers, see step 28 above for now): 33/33 accepted; condition 26/26 without the 7 empty-schema files (23/33 with them).
- A second independent review (step 26) found no regression; its fixes are in CLAUDE.md. The sheet Claude step replays a saved answer only when the
  row's cells are the same as when it was saved (cells_sha): on the Nov sheet 19 replay, 6 are stale. Claude on every row: 8/20 definedBy, 7/20
  schema vs rules 12/20, 9/20. A fresh run (`--llm cli`) would answer the 6 changed rows.
- The reviewer's written answers live in `data/reviews/review.yaml` (cell edits with their source, plus open questions). `run_everything.py` step 1
  applies them to a local copy (`SHEET_reviewed_DO_NOT_SEND.xlsx` in the run folder); every sheet step reads the copy. Add his next answers there.
  Applied: U005m/U005v as arrays of 32 booleans, bit 1 false, extension Sm (his 11-07 email, the YAML he said looks OK). Asked, not applied:
  whether 'copy' is allowed for U005, the circular MCOUNTINHIBIT_IMPLEMENTED condition, the WARL codes, the PMLEN names.

## Before the review (Nov sheet with the reviewer's edits, UDB 5d1ded1f of 2026-11-19; step 23, 2026-11-24)
- 33 Yes rows -> 33 files, 33/33 pass param_schema.json (`generated_params/`). vs the 20 real files the sheet points to: definedBy 12/20, schema 9/20, both 8/20.
  Reviewer 9 accept, 17 review, 7 reject. One spreadsheet per run for reviewers: `results/run_2026-11-24/pipeline/RESULTS.xlsx` (scripts/results_to_xlsx.py).
- The sheet now writes some CSR fields in WARL codes (MXLEN '{ro1,ro2}', xstatus_sxlen / xstatus_uxlen '{ro1, ro2, rw}', 'ro0' in Conditions). Not encoded on purpose:
  what each code means as a parameter value is a question for the reviewer. That is why MXLEN's schema no longer matches (8/20, not 9/20).
- PMLEN is 6 rows, two per Name (U099.7 / U099.16 ...): written as MSECCFG_PMM_7 / _16, MENCFG_PMM_7 / _16, SSENCFG_PMM_7 / _16 (row-id number appended, flagged).
  The reviewer's intended names are SUPPORTED_PMLEN_SMMPM7/16, SMNPM7/16, SSNPM7/16; the sheet does not give them. UDB has 3 arrays instead.
- U005 is two rows now (U005m, U005v) with Legal Values '{0,1}' and 'bit 1 must be 0' in Conditions: written as given and flagged; the reviewer's array form
  (a local test run, not in this copy) needs 'array of 32 booleans; bit 1 is false' in Legal Values.
- Unseen test: 3 of the 88 (MSTATEEN1..3_SE0_TYPE) were renamed in UDB after cadd46e2; `--allow-missing` drops them: v3 siblings excluded 18/85.
- Extracted parameters -> YAML (James's ask via Debanjan, 2026-11-24): `scripts/extraction_to_yaml.py` on Ishaan's parameters.csv (199 rows). Rules only:
  199/199 valid; the 71 names UDB has: both 24/71 (definedBy 32, schema 31; dev 16/45, held-out 8/26). Claude v3 (answers from Claude Code agents,
  saved, `--llm cached`): 43/71; but the name alone gives 41/71 (memory), and on the 30 rows memory misses v3 gets 6/30. The 128 new drafts:
  expect about 1 in 4 right. Trap: agent batches can show a parameter its own or a sibling's real file through another item's examples; use make_answer_batches.py.
- The Oct 16 numbers are kept in `docs/PROJECT_HISTORY.md`.

## Earlier states
The Oct 16 sheet state is in `docs/PROJECT_HISTORY.md`.

## How it is built
Six roles in `scripts/agents/`, run by `scripts/pipeline.py`: reader -> structurer -> writer -> reviewer -> evaluator -> reporter (`docs/ARCHITECTURE.md`).
Only the structurer can use AI. The plain generator (`scripts/generate_udb_yaml_from_sheet.py`) uses the same functions; the writer role checks the files are
byte-identical on every run. Every folder path is in `scripts/paths.py`.

## How to work here (the loop)
1. `python scripts/run_everything.py` before you change anything; note the numbers.
2. Change ONE thing (a reading rule, a reviewer check, a prompt version).
3. Add or update a unit test.
4. `python scripts/run_everything.py` again; every step must be OK.
5. `python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/pipeline --log-results --note "<what you changed>"`.
6. Add a row to the table in `ACCURACY_IMPROVEMENT.md`. Say "own rows" if the rule was written while looking at the rows it fixes.
   If the change is kept: copy `out/pipeline/yaml/*` to `generated_params/` AND copy `out/pipeline/` to `results/run_<today>/pipeline/`
   (`tests/test_docs.py` checks that `generated_params/` equals the newest `results/run_*/pipeline/yaml/`; without the second copy run_everything fails); `git add -f` it: yaml/ folders under results/run_* are git-ignored).

## Next (in order of what moves the result)
1. The reviewer's answers to the open questions in `data/reviews/review.yaml` (WARL codes ro1/ro2/rw for MXLEN, SXLEN, UXLEN; whether 'copy' is
   allowed for U005; the circular MCOUNTINHIBIT_IMPLEMENTED condition; the PMLEN names; the MCOUNTINIBIT typo). Add each answer there as an
   edit with its source and rerun. Then the sheet: the readiness report (Nov sheet + review) lists 23 rows that need cells (6 Conditions,
   10 Conditions + Legal Values, 7 Legal Values); the 7 rejected files (empty schema: MHARTID, VFREDUSUM_NODE_ROUNDING_PRECISION,
   SENVCFG/HENVCFG_CBIE_LEGAL, and the 3 WARL-code rows) need Legal Values from the sheet owners (the mentor, the reviewer). Ask rather than guess.
2. Sets of supported values: DONE for SXLEN, UXLEN, VSXLEN, VUXLEN (step 14, keyed on "implementation support" in the sheet text, own rows).
   Still open: SUPPORTED_PMLEN_* (arrays in UDB) once the PMLEN row is split; ask the sheet owners whether "implementation support" is the wording they mean.
3. `requirements:` blocks (for example `MUTABLE_MISA_A -> MISA_CSR_IMPLEMENTED`, from the reviewer's MISA note): not written yet. (Version constraints are now read from Conditions, step 16.)
4. DONE: `scripts/benchmark_groundtruth.py` (225 rows derived from the real files; tests the reader, not the sheet): definedBy 213/225, schema 198/225,
   both 193/225 (dev 129/150, held-out 64/75). Parameter conditions done (step 15: 9/19; 6 of the rest differ only by `reason`). Versions done (step 16: 5/5). Nested "any of"/"none of" inside "and" done (step 17, dev definedBy 145/150).
   Dev failures left (2026-11-03), none fixable without fitting: `default` keys (9) and `reason` text (5) are in no sheet cell; typed array items
   tried and reverted (B7: UDB's own files disagree, sheet 9 -> 7); boolean arrays: the plain form (3: H/M/SCOUNTENABLE_EN) is read since step 22 (the reviewer's U005 form); the 2 with per-item `const` (COUNTINHIBIT_EN,
   HPM_COUNTER_EN) and "uint64, not 0" (1) have no sheet wording and the renderer writes them empty; "64-bit unsigned integer" (2) is the renderer's phrase only. '>' param conditions: 0 dev failures. requirements blocks:
   no score measures them and no sheet cell holds them. Rerun the benchmark after every reader change; a gain on the 20 sheet rows that loses here is overfitting.
5. Description-only benchmark done (`scripts/benchmark_description_only.py`, prompts v2 and v3, ACCURACY_IMPROVEMENT.md D1-D4): at UDB cadd46e2, when the answers were made: v3 dev both 118/150, held-out 62/75.
   Most of the gain is sibling retrieval. On the sheet rows as v3_sheet (steps 20-21): 11/11/9 of 20, not better than the rules, kept optional.
6. Prompt v4 (v3 + rule text, CSR fields of similar parameters, extension summary): DONE, not kept (D7). Context found for 82 of 150 dev rows (CSR fields), 10 (rule
   text); it did not lift the score.
7. CSR definedBy hint (D8, `scripts/csr_hint.py`, prompt `v3csr`): tried, not kept (unseen 21 -> 21, held-out 47 -> 46). A field's parameter is
   usually defined by more than its CSR's extension; definedBy on unseen stays at 27/88.

## Traps (each one cost time before)
- The benchmark has a held-out set (every third parameter by sorted name, 75 rows, saved in `data/heldout_names.txt`; the benchmark reads that file). Look only at
  dev failures (the other 150) when choosing a reader rule; never look at held-out failures (the report shows held-out totals only, `BENCHMARK.md`).
  Report dev and held-out separately in BENCHMARK.md, README.md and ACCURACY_IMPROVEMENT.md. Baseline at the split: dev both 126/150, held-out both 64/75.
  5 held-out rows were already fixed by steps 15-16 before the split. Never change the split rule or edit the file to move a number.
- "28/28 valid" hid 8 empty schemas: an empty schema passes param_schema.json. Read the reviewer, not only the validator.
- UDB keeps most CSR files in subfolders of spec/std/isa/csr: search recursively (an early alias count was far too low).
- UDB changes every few days; the sheet too. Compare numbers only with the same sheet fingerprint and UDB commit (run_manifest.json).
- Sheet cells carry tabs, trailing spaces, lower-case x (SV39x4), bundled names, zero-padded names (HPM_COUNTER03_WIDTH vs UDB's HPM_COUNTER3_WIDTH). All handled; keep the tests.
- Prose in Conditions ("Applies", "Pointer-masking") is not an extension name: extension names are checked against UDB's ext folder.
- James's exporter: keep `scripts/james_route/original/` untouched (SHA256SUMS and a test guard it); the patch is two changes in one hunk.
- Never paste an API key into chat, a file or a commit. Use the ANTHROPIC_API_KEY environment variable (`read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY`).
- Every Claude call goes through scripts/llm_backend.py ("Choosing a Claude backend" in HOW_TO_RUN.md). Claude Code exports its own CLAUDE_EFFORT
  into every shell it starts; inside a Claude Code session that value is ignored, so pass --effort. A real run writes new answers next to the
  saved ones (benchmark scripts) or to llm_cache/ (sheet pipeline); --llm cached replays the newest answer per name, so never run a real
  benchmark run into data/ unless you mean to replace the published answers. --dry-run never saves.
- The reviewer and the evaluator must find the real UDB file the same way: both use score_vs_udb.yes_rows() and real_file(). Do not add a second lookup.
- An independent review found six bugs in the first version of the roles (`docs/CODE_REVIEW.md`); ask for one again after a large change.
- Never write into the shared sheet. Tools write a dated copy.
- UDB's tools: never run `bin/mise exec`, `bin/udb`, `./do` or `bin/setup` in ../riscv-unified-db for a check. UDB's .mise.toml auto-installs npm, uv and
  git-submodule deps into the checkout (it did once on 2026-11-03: .venv, node_modules, doc/node_modules, gen/, ext/rbi-central; all git-ignored, no tracked
  file changed). `scripts/udb_native_validate.py` calls UDB's Ruby and bundler directly in a temporary copy instead.
- The CSR alias proposal (now in `udb-param-sheet-sync`, extras/) was "would be nice", not a task.
