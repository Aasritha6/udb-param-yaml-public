# CLAUDE.md: udb-param-yaml (Parm SIG sheet -> UDB parameter YAML)

Read this first. It is the standing brief for any coding agent working in this repo.

## Goal

Turn rows of the Parm SIG spreadsheet (Parms tab, rows with Assessment = Yes) into valid RISC-V Unified Database (UDB) parameter YAML files, and measure how close they are to the real UDB files. Keeping the sheet's Candidates tab in sync with new UDB parameters is the other repo, ~/parm/udb-param-sheet-sync (split from parm_pipeline on 2026-11-03, no rule changed). scripts/names.py is an identical copy in both repos: change both or neither.

The measure of progress is a number that goes up: how many generated files match the real UDB files (definedBy and schema). Always rerun and record it after a change.

## People and context

- Owner: Aasrita, a student in the RVI LFX Fall 2026 mentorship. Mentor: see the LFX project page. Co-mentee: Debanjan (owns the Candidates cleanup, MISA rows 72-83). Earlier work by Ishaan (AI extraction pipeline) and James Ball (hand-written parameter YAML and the Python tools create_params.py / export_params_to_udb.py).
- Mentor deliverables: (1) decide whether to modify James's script or build a direct writer from the Parms tab; (2) a repeatable way to import new UDB parameters into the sheet. Updates go to the mentor by email in plain paragraphs, no bullets, no bold, simple wording.
- Using AI is allowed. Never paste an API key into chat or commit it. Use the ANTHROPIC_API_KEY environment variable only.

## Repo layout (udb-param-yaml/, laid out like Ishaan's param_extraction/)
- README.md (headline + phases, one script each), HOW_TO_RUN.md, WORK_DESCRIPTION.md (tasks and status), YAML_RULES.md (sheet cell -> UDB field), BENCHMARK.md (reader benchmark, dev vs held-out),
  ACCURACY_IMPROVEMENT.md (every change and its measured effect), AGENT_HANDOFF.md (state, next steps, traps).
- scripts/: every script. pipeline.py + agents/ = THE YAML pipeline, six roles (reader, structurer, writer, reviewer, evaluator, reporter);
  generate_udb_yaml_from_sheet.py = the reading/writing code the roles use (byte-identical output, checked every run); score_vs_udb.py; yaml_readiness.py;
  llm_structurer.py (optional Claude step); llm_backend.py (THE way every script reaches Claude: --llm off|cached|api|cli|auto, --dry-run N); compare_llm_policies.py; names.py (zero padding, same file as in udb-param-sheet-sync);
  compare_groundtruth_vs_udb.py; groundtruth_to_yaml.py; candidates_to_draft_yaml.py (skeletons only, never present as finished); run_everything.py (35 steps, STATUS.md; step 1 applies data/reviews/review.yaml to a local copy of the sheet, --no-review skips it); apply_review.py (a reviewer's written answers -> local *_DO_NOT_SEND.xlsx copy); extraction_to_yaml.py (extracted parameters -> YAML -> scored against UDB); make_answer_batches.py + import_batch_answers.py (Claude via Claude Code agents when there is no API key; leak-free batches); score_extraction_runs.py; paths.py (every folder path).
- scripts/james_route/: the route proposed to the mentor. original/ = James's exporter and shared_utils.py verbatim from docs-resources 3184f3f
  (never edit; SHA256SUMS + test guard them); export_params_to_udb_patched.py = 2 changes in one hunk (PATCH.diff), do NOT widen it;
  sheet_to_james_json.py; run_james_route.py (ROUTE_COMPARISON.md).
- prompts/<version>/system.md: versioned Claude prompts (v1 produced data/saved_claude_answers/; v3_sheet, retrieved examples for the sheet, data/saved_claude_answers_v3_sheet/: 11/11/9 of 20 vs rules 11/12/9, optional).
- data/: normative_rule_defs/ (frozen snapshot, upstream deleted it; the tag lookup needs it), saved_claude_answers/ (real answers, `--llm cached`).
- generated_params/: the 32 YAML files of the latest kept run (Nov sheet + the reviewer's answers) + REVIEW_NEEDED.txt. data/reviews/review.yaml: the reviewer's written answers (cell edits with source) and open questions. results/: RESULTS_LOG.md and run_<date>/ (every output of that run).
- tests/: unit tests (fixtures only; `bash tests/run_all.sh` runs them all). docs/: background (architecture, James route, Claude policy, reviews, history; EXPERIMENTS.md lists the side experiments; README_UNTIL_2026-11-25.md has every phase in detail). FINAL_REPORT.md: the mentor summary, the recommendation (direct writer) and the questions for the reviewer. LICENSE: BSD-3-Clause-Clear.
- .claude/skills/udb-yaml/SKILL.md: the improvement loop as a Claude Code skill (`/udb-yaml`).

## Commands (Ubuntu / WSL, from udb-param-yaml/)

```bash
cd ~/parm && source .venv/bin/activate && cd udb-param-yaml
python scripts/run_everything.py                                                        # everything, no API, writes ../attachments/udb-param-yaml/run_<date>/STATUS.md
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/pipeline   # the YAML pipeline
python scripts/pipeline.py ... --llm cached                                             # replay saved real Claude answers
python scripts/pipeline.py ... --llm claude                                             # needs ANTHROPIC_API_KEY
python scripts/pipeline.py ... --llm claude-cli                                         # via `claude -p`, Claude Code login, no API key
```
Expected inputs next to the repo: ../SHEET.xlsx, ../riscv-unified-db (git clone --filter=blob:none https://github.com/riscv/riscv-unified-db),
../ground_truth.json; optional ../attachments/james_params_regenerated.json.

## Rules for working here

0. Nothing simulated: no mock modes, no invented data, no placeholder numbers in results. A number in a report must come from a real run on the real files.

1. Verify, then say. Rerun before quoting any number. Label anything not rerun as UNVERIFIED.
2. Never edit the shared Parm SIG sheet. Write a new copy (synced_DO_NOT_SEND.xlsx) and let the owner decide.
3. Never invent extension names, versions, parameter names or legal values. When the source does not say, flag it in REVIEW_NEEDED.txt.
4. Every file the generator writes must validate against spec/schemas/param_schema.json. Validity is a weak test: score against the real UDB file as well.
5. long_name is the parameter name (the mentor said the Parms tab can keep the name as the long name; relayed by Aasrita on 2026-10-11, not seen in writing). Do not make up other long names. If the Parms tab has a "Long name" column and the cell is filled, that cell is used (flagged). Never take long_name from UDB for sheet output.
6. Keep prompts versioned (prompts/vN/), log each prompt change with its score in results/, and keep the best one.
7. Keep changes small and rerun the score after each. Do not rewrite working scripts without a reason.
8. Keep files and docs short and plain. No marketing wording.

- Free-text extension names must be REAL UDB extension names (checked against <udb>/spec/std/isa/ext); never write a prose word as an extension. Clean whitespace in every sheet cell used as a key (tags, names).

## UDB format facts the code relies on

- A parameter file has $schema "param_schema.json#", kind "parameter", name (^[A-Z][A-Z_0-9]*$), long_name, description, schema (JSON Schema), definedBy, and optionally requirements.
- definedBy grammar: {extension: {name}}; with version {name, version: ">= 1.12.0"}; extension anyOf / allOf lists; {allOf: [{extension...}, {param: {name, equal|notEqual|includes|greaterThan|lessThan|..., reason}}]}.
- Real parameter files live in riscv-unified-db/spec/std/isa/param/. The schema is spec/schemas/param_schema.json.

## Verified facts (each line names its sheet and UDB commit; the first lines are from UDB 383d5b6, 2026-10-09; the current state is under "Final check")

- ground_truth.json: 236 entries; 228 still in UDB. definedBy rebuilds exactly for 219 of 228. Schema is only a type label (166 of 207 attempted rebuilds match; 21 cannot be rebuilt). It keeps only a summary of requirements (48 real files have a requirements block). It is an answer key, not a generator.
- James's exporter (docs-resources commit 3184f3f, removed from main on 2026-09-25 in PR #262): writes only a single extension or anyOf; copies a requirements field if the input has one; no parameter condition, no version constraint; stops the whole run on a missing long-name; cannot read a spreadsheet. Ceiling with perfect input: 172 of 228 (75%); 153 if requirements are not passed through. His hand-written YAML: https://github.com/james-ball-qualcomm/riscv-arch-test/tree/prep-for-crd-generators/docs/crd/param_defs (his regenerated params.json: 93 entries, only 14 names match UDB).
- Yes rows in the 2026-10-07 sheet: 17. Generator: all 17 Yes rows become files: 18 files, because one row holds two names (MCOUNTINHIBIT_MASK, MCOUNTINHIBIT_VALUE) and is split into one file per name; 18/18 pass the schema. The two split files have an empty schema and extension I (the sheet text could not be parsed) and are drafts to complete by hand. Score vs real UDB over the 14 rows that have a UDB name: first baseline definedBy 4/14, schema 6/14, both 2/14; after the "and means allOf" fix definedBy 5/14; after mapping HSXLEN to SXLEN (real files use SXLEN for the same condition) and MXLEN-bit integers to uint64: definedBy 9/14, schema 7/14, both 6/14. Caveat: those two rules were written while looking at the very rows they fix (4 HGATP rows, MCONFIGPTR_VALUE), so the gain is not an independent test; MARCHID_VALUE (also "MXLEN bit integer") still differs because the real file adds "not 0".
- Causes of the remaining definedBy misses: dropped version constraint (CONFIG_PTR_ADDRESS), an empty Conditions cell (MARCHID_VALUE), and the three *_CBIE_LEGAL rows mapped to FORCE_UPGRADE_CBO_INVAL_TO_FLUSH, a boolean (probably a wrong mapping, asked of the mentor).
- James route (james_route/ROUTE_COMPARISON.md, same 18 parameters through three writers): James's original exporter 10/18 identical to the direct writer, definedBy 4/14, schema 7/14, both 2/14; with the 2-change patch 18/18 identical, definedBy 9/14, schema 7/14, both 6/14. All pass the schema, so validity alone proves little.
- Later UDB state (commit 71ad457a, 2026-10-22): 317 parameters, 99 untracked in the Oct 16 sheet, 3 removed and 2 same-family renames since 2026-08-10. UDB changes between runs, so always quote the commit.
- The sheet tracked 226 of 273 UDB names: 53 untracked (29 are HPM_COUNTER3..31_WIDTH). 6 sheet names no longer exist in UDB (MSTATUS_TVM_IMPLEMENTED, PMLEN, STVEC_MODE_DIRECT/VECTORED, VSTVEC_MODE_DIRECT/VECTORED).

- Claude step on the Oct 16 sheet (real run, saved in saved_claude_answers/), 20 scored rows: rules only 11/20 definedBy, 7/20 schema; Claude on every row 7/20, 8/20; `--llm-policy when-unsure` (the default then; fill-gaps since 2026-12-01) 11/20, 8/20. Small sample; the policy was written after seeing the rows.
- The sheet now spells HPM_COUNTER03..09_WIDTH (mentor's request); UDB's files are still HPM_COUNTER3..9_WIDTH.

- Step 32 (2026-12-08): the reviewer's answers (VLEN min 32, MCONFIGPTR Sm >= 1.12.0, SV57x5 -> x4) in review.yaml: 14/20, 10/20, 9/20; reviewer 9/19/4;
  readiness 8 of 32; James patched 31/32 (drops the version); fill-gaps = rules; agent's 3 changed rows not rerun. Kept run results/run_2026-12-08/.
- Hybrid (2026-12-01): --llm-policy fill-gaps is the default policy: Claude writes only a field the rules left empty (empty schema or the
  extension-I fallback), never replaces a rule answer. Saved answers: 13/20, 9/20, 8/20 = rules; when-unsure 13/7/6 (it replaced VSXLEN/VUXLEN schemas).
  Outside review fixes (30b): 'no extension found' is a gap; labels name only changed fields; defaults pinned by tests; scored files' families
  excluded from Claude's examples. Equal to the rules only with these saved answers: 3 scored rows are gaps (MARCHID, S/HENVCFG_CBIE).
- Outside review (2026-11-30, two passes): numbers reproduced; fixed: test_docs.py now checks README/FINAL_REPORT quote the kept run's score, verdicts and file count; live docs corrected (README condition-check note, EXPLAINED reviewer wording); scorer test (tests/test_score.py, catches a broken definedBy/schema compare),
  FINAL_REPORT.md rewritten with one set of numbers + the files not ready for UDB + missing caveats (3 tuned rules, benchmark rules 15-16 before
  the split, 0/20 identical, 0/13 requirements, 13 of 20 renamed in UDB, reviewer accept = matches UDB), run_everything's expected column refreshed.
- Step 29 (2026-11-29): 'If X unimplemented then ... else if Y ...' -> X only; definedBy 13/20 (both 8/20); benchmark 193/225 unchanged.
  FINAL_REPORT.md says why each other row differs (sheet cells or owners' decisions).
- Step 28 (2026-11-29): the reviewer's later answers in review.yaml (IMPLEMENTED deleted, no copy, 6 PMLEN booleans SUPPORTED_PMLEN_SMMPM7/16 ...);
  WARL code sets written as a string enum as written (the reviewer, meeting, relayed). 32 files; 12/20, 9/20, 8/20; reviewer 8/20/4; readiness 8/32;
  UDB test:schema 32/32, but MXLEN as a string makes UDB's condition check fail for HGATP and PMLEN files (18/28 without the 4 empty schemas).
- Final check (step 27, 2026-11-25): every number below rerun on the Nov sheet (raw fingerprint 53f1d336e8b4) + review.yaml at UDB 5d1ded1f, same
  (35 of 35 OK). Fixed with tests: reviewer flags a draft with no real file whose name is one letter from a real UDB name (MCOUNTINIBIT_IMPLEMENTED
  -> review; reviewer now 8/18/7); apply_review.py stops on a repeated row id. The reviewed copy's fingerprint changes on every save (openpyxl
  writes a timestamp): compare runs by the raw sheet's fingerprint. FINAL_REPORT.md has the open questions with their owners.
- Step 25 (2026-11-25): an independent code review; 12 defects fixed, each with a test: 'or' / '|' / 'unless' / 'not' in Conditions were
  written as 'and' (now flagged NOT ENCODED); MXLEN conditions use equal (not includes); 'S but not H' became anyOf [S, H] (now H dropped, flagged);
  text after 'boolean' and '0, 1, 2 ... 31' (now a range) were lost; Conditions extensions ignored when a tag resolves are flagged; XLEN < MXLEN
  flagged; old YAML files in the output folder were validated and scored (now cleared); scorer and reviewer now take the generator's own names;
  plain ids (U3/U4) no longer give made-up NAME_3 names; a single saved Claude answer is replayed on the sheet only for the exact prompt it
  answered (the Oct 16 answers do not match the Nov sheet, so the LLM-policy step now shows no Claude answer); apply_review.py compares
  resolved paths; the James adapter flags versions / nested groups it drops; agent batches also hide siblings (extraction 46 -> 43/71).
  Sheet score unchanged 8/20 (definedBy 12, schema 9), reviewer 9/17/7, benchmark unchanged 193/225 (dev 129/150, held-out 64/75), Oct 16
  sheet unchanged 11/12/9. (Step 26 refined this: U005's IMPLEMENTED condition is written again, see above.)
  Readiness 9 of 33 (HINT_XLEN_REDUCTION_BEHAVIOR's 'XLEN < MXLEN' is now flagged). generated_params/ = this run (results/run_2026-11-25/).
- Second independent review (2026-11-25, step 26) of the step-25 fixes: no regression on the real sheets; fixed with tests: strict Claude replay
  rejected every saved answer (it keyed on the UDB examples): it now compares a fingerprint of the row's cells (cells_sha, stored in _meta; the
  Oct 16 answers were fingerprinted from the Oct 16 sheet) -> Oct 16 sheet reproduces Claude-every-row 7/20, 8/20 again; Nov sheet: 19 answers
  replayed, 6 stale; 'or' / 'not' now block only the clause holding the condition (U005 is again allOf [Sm, MCOUNTINHIBIT_IMPLEMENTED == true],
  as its cell states; the circularity stays a question for the reviewer); negation is case-insensitive, handles 'S-mode' and 'X not implemented',
  works inside 'any of' groups, and ignores 'if ...' value rules; '≤' / '≥' flagged (U167, U196); '... 31 (inclusive)' read; 'Boolean
  (true/false)' not flagged; a split Name does not share one UDB file in scoring; write_yaml_files refuses to clear a folder it did not write.
  Scores unchanged (8/20; 9/17/7; benchmark 193/225; Oct 16 11/12/9); UDB-native unchanged. Readiness 9 of 33.
- UDB's own validation, rerun 2026-11-25 at UDB 5d1ded1f (Ruby 3.4.11 via bin/mise, gems, Z3 from UDB's extconf.rb): 33/33 accepted by test:schema;
  definedBy condition 23/33, but 26/26 without the 7 empty-schema files (an empty schema breaks UDB's solver for every file that shares its
  extension; the report now gives both); idl_type 22/33 (the 7 empty schemas, and 4 arrays UDB's own array files fail the same way).
  run_everything 35 of 35 OK, none skipped. Candidates AI drafts: UDB's own validation 37/37.
- Step 24 (2026-11-24): Nov sheet + the reviewer's written review (data/reviews/review.yaml: only what he wrote; where his 11-07 email and his Nov sheet edits disagree, nothing applied and a question listed). Changes U005 only: MCOUNTINHIBIT_MASK / _VALUE as arrays of 32 booleans, bit 1 false, allOf [Sm, MCOUNTINHIBIT_IMPLEMENTED]. Score unchanged 8/20 (no real UDB file for those two). 
- Before that (Nov sheet with the reviewer's edits, 33 Yes rows, UDB 5d1ded1f of 2026-11-19, step 23): 33/33 valid; definedBy 12/20, schema 9/20, both 8/20; reviewer 9/17/7. WARL-code cells ({ro1, ro2, rw}) are NOT ENCODED on purpose (question for the reviewer); same-Name rows split by row id (PMLEN .7/.16). Results as one spreadsheet: scripts/results_to_xlsx.py.
- Extracted parameters (Ishaan's parameters.csv, 199 rows, data/extraction_ishaan_v3/) -> YAML, rules only (2026-11-24, UDB 5d1ded1f): 199/199 valid; of the 71 names UDB has, definedBy 32/71, schema 31/71, both 24/71 (dev 16/45, held-out 8/26). Tried and dropped: schema from UDB naming conventions (no gain, 2 wrong). Claude v3 (agents, batches where no parameter sees its own or a sibling's real file, saved): both 43/71 (definedBy 53, schema 56; dev 26/45, held-out 17/26). Earlier runs with a sibling leak gave 45-46 (vote and v3_extraction no gain there). Claude given ONLY the name gets 41/71: mostly memory. Without memory (30 rows the name-only probe misses): v3 6/30, rules 0/30. Never put two parameters in one agent batch when one's examples show the other's real file or a sibling's (make_answer_batches.py checks).
- Before that (Oct 16 sheet, UDB cadd46e2 of 2026-10-31): 28/28 valid; definedBy 11/20, schema 12/20, both 9/20; reviewer 10 accept, 13 review, 5 reject (5 empty schemas); readiness 10 of 28 ready. "{32, 64}" plus "implementation support" in the row is written as UDB's array of supported values (step 14). Set notation "{32, 64}" is read as an integer enum (text after it flagged).
- An empty schema passes param_schema.json: never report "valid" without the reviewer's verdicts.
- UDB's own validation at UDB cadd46e (Oct 16 sheet): 28/28 accepted; its IDL type step fails on the 5 empty schemas and on the 4 XLEN arrays (UDB's own SXLEN files fail the same way). `udb validate spec` is broken at cadd46e (cli.rb passes nil $resolver); the Rakefile's test:schema works.
- Benchmark (scripts/benchmark_groundtruth.py, UDB cadd46e2): 225 rows derived from the real files through the reader: definedBy 213/225, schema 198/225,
  both 193/225 (after step 22: boolean arrays; step 16: param conditions and extension versions). Held-out (every third by sorted name, saved in data/heldout_names.txt): dev both 129/150,
  held-out both 64/75; choose new rules from dev failures only, never look at held-out failures (BENCHMARK.md). It tests the reader on clean derived text, not the sheet; never quote it as the sheet's score.

## UNVERIFIED (do not quote without checking)

- Claims of a 180/271 round trip and a "54 row" sync from an earlier session.
- That ground_truth.json comes from Ishaan's export_udb_params.py with no LLM calls (from his docs, not run here).
- Ishaan's README recall figures disagree with his committed metrics file; check which run is meant.

## Fixed on 2026-10-16 (found by code review, each pinned by a test in tests/test_generator.py)

- long_name was written as TODO; it is now the parameter name.
- The Claude step's few-shot examples included the real files it is scored against (ARCH_ID_VALUE, ASID_WIDTH, CACHE_BLOCK_SIZE, CONFIG_PTR_ADDRESS). They are now excluded (every name in the sheet's "Current UDB name" column). Do the same per parameter in any evaluation harness.
- A tag-resolved extension is no longer replaced by the Claude step's definedBy (the prompt said the tag is authoritative, the code did not enforce it).
- Six base-ISA rules (instance "RV32I" or "Any") were written as extension names; they are now written as extension I (James's convention) and flagged.
- A tag whose rule names no extension instance no longer writes the rule's parameter-style name as an extension; it falls back to the Conditions text.
- A Name cell holding several names (newline, "/", comma, semicolon) is split into one entry per name, each flagged "name [split]"; every Yes row must become YAML, none may be skipped.
- Two Yes rows with the same name no longer overwrite each other's file; the second is skipped and listed in REVIEW_NEEDED.txt.
- Parameter-style words (FOO_BAR, True, False) in a Conditions cell are no longer taken as extension names; the row is flagged NOT ENCODED.
- An unknown tag now says "not found in normative_rule_defs" instead of "not marked impl-def-behavior".

## Not done yet

See AGENT_HANDOFF.md "Next" (kept in one place).

## Definition of done for any change

The generator still runs, `python scripts/run_everything.py` shows every step OK (35 of 35; the UDB-native step may be SKIPPED without UDB's Ruby), the change is logged (`scripts/pipeline.py --log-results --note ...`) and added to ACCURACY_IMPROVEMENT.md, all generated files validate, and the score line is recorded with the change.
