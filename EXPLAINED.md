# EXPLAINED: the whole project in plain words

Read this before a meeting, or if you are new. Every number links to the file it comes from. Numbers move when the sheet or UDB changes,
so each one names the sheet and the UDB commit it was measured on. "Sheet" means the Parm SIG spreadsheet; the current copy is the Nov sheet
with the reviewer's edits (33 Yes rows; 32 after the reviewer deleted MCOUNTINHIBIT_IMPLEMENTED), with the reviewer's written review applied to a local copy (`data/reviews/review.yaml`).
UDB means the RISC-V Unified Database at commit 5d1ded1f (2026-11-19) for the Nov 24 numbers, cadd46e (2026-10-31) for earlier ones.
The timeline below keeps each day's numbers as they were. The current numbers are in [FINAL_REPORT.md](FINAL_REPORT.md) (2026-11-30: 32 files; 13/20, 9/20, 8/20).

Sources: the git logs of this repo and of [udb-param-sheet-sync](https://github.com/Aasritha6/udb-param-sheet-sync), [ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md),
[results/RESULTS_LOG.md](results/RESULTS_LOG.md), [BENCHMARK.md](BENCHMARK.md), [WORK_DESCRIPTION.md](WORK_DESCRIPTION.md), and
[docs/PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md) (the same file as in the [archive repo](https://github.com/Aasritha6/parm-pipeline-archive/blob/main/docs/PROJECT_HISTORY.md)).

## 1. The goal

RISC-V lets a chip maker choose many details, such as how wide a counter is or whether a register can be written. UDB stores each
such choice as a small YAML file, one per parameter. The Parm SIG keeps a spreadsheet of parameters. Its Parms tab has rows marked
Assessment = Yes, with a few cells: a name, a description, Legal Values, Conditions.

The task: turn every Yes row into a UDB parameter YAML file, and measure how close each file is to the real one in UDB.
A second task, now in its own repo (udb-param-sheet-sync), keeps the sheet up to date when UDB adds parameters.

Two fields matter most in a parameter file:
- `schema`: what values are allowed (for example a boolean, or an integer from 0 to 64).
- `definedBy`: when the parameter exists (for example "only if extension H is present").

The main measure is "both": how many generated files have the same schema and the same definedBy as the real UDB file.

## 2. Timeline: what was built and why

Each line gives the number before and after, and where it comes from.

### Sep to Oct 2026: understanding what exists ([PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md))
- James Ball's exporter (removed from docs-resources on 2026-09-25) can only write one extension or "any of". Even with perfect input
  it can match at most 172 of 228 real files. Phase 2 in [PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md).
- Ishaan's ground_truth.json: 236 entries, 228 still in UDB. It rebuilds definedBy for 219 of them. It is a good answer key but a poor
  source for writing files. Phase 3 in [PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md).

### Oct 7 sheet, 17 Yes rows, 14 scored ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md), first table)
| step | change | both, before -> after |
|---|---|---|
| 0 | first rule-based generator | 2/14 |
| 1 | "A and B" written as allOf, not anyOf | 2/14 -> 2/14 (definedBy 4 -> 5) |
| 2 | HSXLEN read as SXLEN; "MXLEN bit integer" as uint64 | 2/14 -> 6/14 (written while looking at these rows) |
| 3 | rows with several names are split, not skipped | 6/14 -> 6/14 (every Yes row now becomes a file) |

### Oct 16 sheet, 27 Yes rows, 28 files, 20 scored ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md), second table)
| step | change | both, before -> after |
|---|---|---|
| 4 | new sheet, same code | 6/20; 3 files failed UDB's schema (prose taken as extension names) |
| 5-6 | extension names checked against UDB; stray tabs removed from tags | 6/20 -> 6/20; 28/28 valid again |
| 7-8 | Claude on every row / only where the rules guessed | 6/20 -> 3/20 / 7/20; kept off ([docs/LLM_POLICY.md](docs/LLM_POLICY.md)) |
| 9 | reviewer role added | 6/20; it found 8 empty schemas hidden behind "28/28 valid" |
| 10 | set notation "{32, 64}" read as a list of values | 6/20 -> 7/20 |
| 14 | "implementation support" read as an array of supported values | 7/20 -> 9/20 (written while looking at these rows) |
| 15-17 | param conditions, versions, nested "any of" | 9/20 -> 9/20 (they help the benchmark, no sheet row uses them) |
| 18 | optional "Long name" column | 9/20 -> 9/20 (the sheet has no such column yet) |
| 19 | option wording for UDB's standard enum codes (Writable -> rw, Read only 1 -> read-only-1, ...) | 9/20 -> 9/20 (one file changed: SSTATEEN0_JVT, still differs) |
| 20-21 | optional Claude prompt v3_sheet (retrieved similar UDB files as examples); then the tag hint sent only when the tag resolved | 9/20 -> 8/20, after the fix 9/20; UXLEN's schema worse than the rules, so it stays optional |
| 22 | The reviewer's U005 review: 'array of N booleans' + bit rules -> boolean array + requirements; a row with two names can label each name's text | 9/20 -> 9/20 on the real sheet (U005's cells are not rewritten there); on a local copy with the reviewer's cells the 2 U005 files go from reject to review; benchmark dev 126 -> 129/150 |

On the Oct 16 sheet the same 28 files went through James's exporter with a 2-change patch and came out identical; his original exporter got
5/20 definedBy ([ROUTE_COMPARISON.md](results/run_2026-11-02/james_route/ROUTE_COMPARISON.md)). On the Nov sheet (2026-11-25): original 21/33
identical to the direct writer, patched 33/33, and James's own 93 inputs unchanged by the patch.

### Nov 2-3: a bigger test, the benchmark ([BENCHMARK.md](BENCHMARK.md), [ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) B rows)
Twenty sheet rows are too few to trust. So a benchmark builds one clean sheet row from each of 225 real UDB files and runs it through
the same reader.
| step | change | both, before -> after |
|---|---|---|
| B1 | first run | 177/225 |
| B2, B3 | param conditions, extension versions | 177 -> 190/225 |
| B4-B6 | split into dev (150) and held-out (75); held-out never looked at | dev 126/150, held-out 64/75 |
| B7 | typed array items: tried, made the sheet worse (9 -> 7 of 20), reverted | dev 126/150 |
| B8 | nested "any of" / "none of" | dev 126/150 (definedBy 142 -> 145) |
| B9 | new columns: requirements, description, identical file | identical files 0/150 dev |

### Nov 3-4: Claude with name and description only ([BENCHMARK.md](BENCHMARK.md), [ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) D rows)
What if a row has only a name and a description? Claude is called through `claude -p` (the Claude Code login, no API key).
| step | method | dev both | held-out both |
|---|---|---|---|
| D1 | rules only | 0/150 | 0/75 |
| D2 | prompt v1 (written for full sheet rows) | 42/150 | 20/75 |
| D3 | prompt v2: shows 6 similar real UDB files as examples | 116/150 | 62/75 |
| D4 | prompt v3: v2 plus "vector parameters use Zvl32b" (tuned on dev) | 118/150 | 62/75 (UDB cadd46e2) |
| D5 | v3 on 88 parameters UDB added after 2026-07-01 ("unseen") | first 34/88 with similar-family examples removed, 78/88 without; on 2026-11-09, with no other new parameter allowed as an example, 21/88 and 23/88 (the numbers to quote) | - |

Then three checks that these numbers are honest ([BENCHMARK.md](BENCHMARK.md), "Leakage checks" and "Unseen parameters"):
- Remove examples from the same family (names that differ in one part): v3 dev 118 -> 96/150, held-out 62 -> 49/75 ([BENCHMARK.md](BENCHMARK.md), after step L1).
- Ask Claude for a held-out file from its name only: 5 of 10 come out right, and 4 descriptions come out word for word.
  So Claude remembers part of UDB.
- Do the same for 10 unseen parameters: descriptions 0 of 10 word for word. No sign of memory there.

### Nov 3-4: other checks and outputs
- UDB's own validation tool accepts all 28 generated files. Its deeper IDL step fails on the 5 empty schemas and on 4 XLEN arrays, and the
  4 arrays fail in the same way on UDB's own files ([UDB_NATIVE_CHECK.md](results/run_2026-11-03/udb_native/UDB_NATIVE_CHECK.md)).
- Whole-file match: 0/20 sheet files are identical to UDB; with a Long name column filled, 97/150 dev benchmark files would be
  ([BENCHMARK.md](BENCHMARK.md), numbers table).
- Proposed cell text for the 5 rejected rows, for the mentor and the reviewer to confirm ([PROPOSED_LEGAL_VALUES.md](results/PROPOSED_LEGAL_VALUES.md)).
- AI drafts for the 37 expert-confirmed Candidates rows: 37/37 pass both validators; the reviewer puts all 37 on "review", none accepted
  ([CANDIDATES_AI_DRAFTS.md](results/candidates_ai_drafts/CANDIDATES_AI_DRAFTS.md)).
- Prompt v4 (v3 plus rule text, CSR fields and extension summaries as context): tried, not kept. It did not lift the score
  ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) D7).

### Nov 6-10: small rule fixes, the reviewer's U005 review, a code review ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) steps 18-22, R1, LN1, T1)
- Step 18: an optional "Long name" column is read if the sheet ever gets one; otherwise long_name stays the name (the mentor's decision).
- Step 19: sheet wording for UDB's standard codes (rw / read-only-0 / read-only-1, little / big / dynamic) is written as the code. Score unchanged.
- Steps 20-21: Claude on the sheet with retrieved examples (prompt v3_sheet): 11/11/9 of 20, not better than the rules (11/12/9). Kept optional, off by default.
- Step 22: the reviewer's U005 definition (2026-11-07 email): "array of 32 booleans; bit 1 is false" is written as UDB's boolean array with a
  `requirements` block. Tested on a local copy; the reviewer said the YAML looks OK.
- D8: a CSR hint for definedBy: tried, not kept (no gain on unseen parameters).
- R1: an independent code review found 5 bugs; each fixed with a test. No score change.
- LN1: long-name proposals for the mentor to approve (exact match dev 15/66). Nothing written; long_name stays the name.
- T1: a "likely right" mark for the Candidates AI drafts (3 Claude runs agree + no reviewer warning): 72% right on held-out; 28 of 37 drafts marked.

### Nov 24: the reviewer's Nov sheet and his review ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) steps 23-24)
- Step 23: the Nov sheet (the reviewer's edits, 33 Yes rows) broke four things: `**` marks in cells, two rows per PMLEN name, a `{0,1]` typo, and
  new WARL codes (`{ro1, ro2, rw}`). The first three are fixed; the WARL codes are flagged, not guessed (their meaning is a question for the reviewer).
  33/33 files, both 8/20 (9/20 on the Oct 16 sheet: MXLEN's cell is now a WARL code, so its schema is left empty on purpose).
- Step 24: the reviewer's written review kept in one file (`data/reviews/review.yaml`: each edit with its source, plus open questions) and applied
  to a local copy of the sheet by the first step of `run_everything.py`. U005 now uses his array form with extension Sm. Where his email
  and his newer sheet edits disagree, nothing is applied and a question is listed. Score unchanged (UDB has no file for the U005 names).

### Nov 25: an independent code review of both repos ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) step 25)
UDB's own validation was rerun too (its tools were installed for it): UDB accepts all 33 files; its deeper condition check passes 26/26 once
the 7 unfinished empty-schema files are left out (they break UDB's solver for files that share their extension).

A reviewer that had not seen the code found 12 defects in this repo and 10 in udb-param-sheet-sync. All were fixed, each with a test. The
worst here: 'or' and 'not' in Conditions written as 'and'; a saved Claude answer to the Oct 16 cells replayed for the Nov cells; old files
in the output folder scored; agent batches showing a sibling's real file (extraction 46 -> 43/71). The sheet score, the verdicts and the
benchmark did not move: the fixes stop wrong output, they do not add matches. In the sync repo the worst was a row without an id being
overwritten; also the "tracked" count (now 218 of 319, plus 8 names no longer in UDB).

### Nov 24: extracted parameters, an optional route ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) E1-E6, M1)
James asked (through Debanjan) for an agent system that makes YAML from extracted parameters and checks it against UDB. As a test,
Ishaan's 199 extracted parameters were turned into YAML: rules only 24/71 right (on the 71 UDB already has); Claude 43/71. But Claude
given only the name gets 41/71, so most of that is memory of UDB; on the 30 rows memory misses, Claude gets 6/30 and the rules 0/30.
The first Claude runs leaked (an agent reading a batch could see another item's real file, or a sibling's: 46/71) and were replaced; the
batching now refuses such batches. This route is kept as an option; the main task stays sheet -> YAML.

## 2b. Decisions, and why

| decision | why | evidence |
|---|---|---|
| Write YAML straight from the sheet (direct writer), and keep James's exporter as a patched alternative | James's script cannot read a spreadsheet and writes no parameter conditions or versions; with a 2-change patch and a sheet reader in front it writes the same files as the direct writer | [docs/APPROACH_JAMES_ROUTE.md](docs/APPROACH_JAMES_ROUTE.md), `james_route/ROUTE_COMPARISON.md`: original 21/33 identical, patched 33/33 |
| Rules, not AI, by default | On the sheet Claude was never better than the rules (Oct 16 sheet: Claude on every row definedBy 7/20, schema 8/20 vs rules 11/20, 7/20 at the time; later v3_sheet 11/11/9 of 20 vs rules 11/12/9) | [docs/LLM_POLICY.md](docs/LLM_POLICY.md), steps 20-21 |
| Never guess a value, extension or name; flag it | A wrong guess looks valid (an empty or wrong schema passes UDB's schema check); a flag tells the sheet owners exactly which cell to fill | `REVIEW_NEEDED.txt`, readiness report |
| Never edit the shared sheet; reviews go in `data/reviews/review.yaml` and are applied to a local copy | The sheet belongs to the SIG; every applied answer keeps its source, and a new review is one more entry, not a hand edit | step 24 |
| long_name = the parameter name | The mentor's decision (2026-10-11); proposals exist but nothing is written until he approves | LN1, [PROPOSED_LONG_NAMES.md](results/PROPOSED_LONG_NAMES.md) |
| WARL codes `{ro1, ro2, rw}` not encoded | Their meaning as a parameter value is not written anywhere; guessing would put invented values in UDB files | step 23, question in `data/reviews/review.yaml` |
| Score against the real UDB file, not only "valid" | Valid proves little; matching the real file is the measure | `score_vs_udb.py`, every step |
| A benchmark with a dev / held-out split | 20 sheet rows are too few; rules are chosen on dev only, held-out stays an independent check | [BENCHMARK.md](BENCHMARK.md) |
| Report memory separately for Claude | Claude has seen UDB in training; a name-only probe shows how much of a score is memory | [BENCHMARK.md](BENCHMARK.md) "Unseen", E3/M1 |
| Six roles (reader, structurer, writer, reviewer, evaluator, reporter) | Each role does one job and can be checked alone; the reviewer gives accept / review / reject; accept means the file matches the real UDB file, so it is not a separate measure | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Two repos | The YAML task and the sheet-sync task share little; split on 2026-11-03 with no rule changed. The older repos are archived | this repo, udb-param-sheet-sync |

## 3. How the pipeline works now

```
 Parm SIG sheet (Parms tab, Yes rows)
        |
   reader      reads Name, Legal Values, Conditions, Normative Rule Tag; cleans cells; flags every guess
        |
   structurer  optional Claude step (off by default; it scored lower on the sheet)
        |
   writer      one UDB YAML file per name  ->  generated_params/ + REVIEW_NEEDED.txt
        |
   reviewer    accept / review / reject, using UDB's own conventions
        |
   evaluator   compares with the real UDB file: definedBy, schema, both, requirements, description, identical
        |
   reporter    PIPELINE_REPORT.md, results/RESULTS_LOG.md
```
Run it with `python scripts/pipeline.py`. `python scripts/run_everything.py` runs every step and every test (34 of 35 OK, 1 skipped, at the last
commit: UDB's own validation needs UDB's Ruby tools). Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [README.md](README.md).

## 4. What the numbers mean, and what they do not

- **8/20 is the real number for the sheet** (Nov sheet + the reviewer's answers; 9/20 on the Oct 16 sheet). It is the only score on real sheet text
  ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md), steps 23-24).
  Twenty rows is small: one row moves it by 5 points.
- **"Valid" proves little.** An empty schema passes UDB's schema check. The 5 rejected files are valid and still useless.
- **"Own rows" gains are not independent.** Steps 2 and 14 were written while looking at the rows they fixed
  ([ACCURACY_IMPROVEMENT.md](ACCURACY_IMPROVEMENT.md) notes say "own rows").
- **The benchmark tests the reader, not the sheet.** Its rows are written from the real files, so they are cleaner than real sheet rows.
  193/225 there does not mean the sheet would score 86% ([BENCHMARK.md](BENCHMARK.md)).
- **Held-out is the fair benchmark number.** Rules are chosen on dev only. But steps 15-16 came before the split, so held-out is only fully
  clean for later rules ([BENCHMARK.md](BENCHMARK.md), "The split").
- **Claude's description-only numbers mix three things:** copying a similar file, reading the description, and memory of UDB.
  The 62/75 held-out (at UDB cadd46e2, when the answers were made; 58/75 replayed at 5d1ded1f) includes memory (the name-only probe got 5 of 10). The fairest Claude number is the unseen one: 21/88 with similar
  files removed ([BENCHMARK.md](BENCHMARK.md), "Unseen parameters").
- **Numbers depend on UDB and the sheet.** Compare two numbers only if they name the same sheet and UDB commit
  ([results/RESULTS_LOG.md](results/RESULTS_LOG.md) records both for every run).

## 5. Blocked on the mentor and the reviewer

The open questions are kept in [data/reviews/review.yaml](data/reviews/review.yaml) ("questions"):
1. WARL codes: what `{ro1, ro2}` (MXLEN) and `{ro1, ro2, rw}` (xstatus_sxlen / xstatus_uxlen) mean as values.
2. U005: is "copy" allowed (his 11-07 email says no; the Nov sheet says MASK bit 1 means "ReadWrite or copy")? MCOUNTINHIBIT_IMPLEMENTED is
   both the condition for MASK and "derived from MASK" in the sheet: which is meant? The U005_pre name is spelled MCOUNTINIBIT_IMPLEMENTED.
3. PMLEN (6 rows): which parameter name each row gets.
4. MHARTID and VFREDUSUM_NODE_ROUNDING_PRECISION: no Legal Values in the sheet (proposals in [PROPOSED_LEGAL_VALUES.md](results/PROPOSED_LEGAL_VALUES.md)).
5. The three *_CBIE_LEGAL rows point to FORCE_UPGRADE_CBO_INVAL_TO_FLUSH, a boolean. Is that right?
6. Who fills the 23 rows the readiness report lists (Legal Values, Conditions)?

## 6. What's next

From [AGENT_HANDOFF.md](AGENT_HANDOFF.md) ("Next"):
1. The reviewer's answers: add each to `data/reviews/review.yaml` with its source and rerun; his answers are applied (2026-11-29); 4 files are still rejected.
2. The sheet itself: most remaining misses need sheet cells filled in, not code (readiness report: 8 of 32 rows need nothing more, 2026-11-29).
3. If James means AI agents writing the YAML: the extracted-parameters route exists ([README.md](README.md) Phase 12), with the memory caveat above (43/71, 6/30 without memory).

## 7. Glossary

- **UDB**: the RISC-V Unified Database, github.com/riscv/riscv-unified-db. Parameter files live in `spec/std/isa/param/`.
- **Parameter**: one choice an implementation makes, stored as one YAML file.
- **schema**: the allowed values of a parameter, written as JSON Schema (boolean, integer range, list of names, array...).
- **definedBy**: when the parameter exists: an extension (for example `Sm`), several extensions (allOf / anyOf), or a condition on
  another parameter (for example `SXLEN includes 64`).
- **both**: schema and definedBy both match the real UDB file.
- **Yes row**: a row of the Parms tab with Assessment = Yes. Every Yes row becomes one or more files.
- **Benchmark**: 225 clean rows built from real UDB files, to test the reader on more than 20 rows.
- **dev / held-out**: the benchmark split. Rules are tuned on dev (150). Held-out (75, every third name) is never looked at, so it gives
  an independent number.
- **Retrieval**: showing Claude the most similar real UDB files (by words in the name and description) as examples.
- **Sibling**: a parameter whose name differs in one part (MUTABLE_MISA_A and MUTABLE_MISA_B). Copying a sibling is easy and inflates scores.
- **Memorisation**: Claude has seen UDB during training, so it can recall some files from the name alone.
- **Post-cutoff / unseen**: the 88 parameters UDB added after 2026-07-01. The model cannot have seen them, so they give the cleanest
  measure of the Claude methods ([data/unseen_names.txt](data/unseen_names.txt)).
- **Own rows**: a rule written while looking at the rows it fixes. Its gain is not an independent test.
