# Benchmark of the reader: dev and held-out

`scripts/benchmark_groundtruth.py` writes one Parms-tab row from each real UDB file still listed in ground_truth.json (225), runs the rows
through the reader and writer, and scores the files against the real ones. It tests the reader on clean derived text, not the sheet.
Never quote it as the sheet's score (that is 11/20 definedBy, 12/20 schema, 9/20 both; README.md).

## The split

- Held-out: every third parameter by sorted name (0-based positions 2, 5, 8, ...), 75 names, saved once in `data/heldout_names.txt`
  (UDB cadd46e). The benchmark reads the file, not the rule, so a parameter added to or removed from UDB never moves another across the split.
  `tests/test_benchmark.py` checks the file holds 75 names; on 2026-11-03 the file was checked to equal the rule applied to the 225 names.
- Dev: the other 150.
- Choose a reader rule by looking at dev failures only. Never look at held-out failures. The report and `benchmark.json` show held-out
  totals only: the failure-type table, the breakdowns by schema kind / Legal Values form / definedBy shape, and per-parameter details
  cover dev rows only (held-out entries carry the name only). The generated files in `yaml/` include held-out files: do not open them to write a rule.
- Never edit `data/heldout_names.txt` or change the split rule to move a number.
- Steps 15 and 16 were written before the split, looking at failing rows from all 225 (5 of the 14 rows they fixed are held-out:
  JVT_BASE_MASK, SV32X4_TRANSLATION, SV39_VSMODE_TRANSLATION, SV57X4_TRANSLATION, MSTATEEN_JVT_TYPE). The held-out number is independent
  only for rules written after the split.

## Numbers (UDB cadd46e 2026-10-31, ground_truth.json fc21ef77c64a; `python scripts/run_everything.py` on 2026-11-03)

| | all | dev | held-out |
|---|---|---|---|
| parameters | 225 | 150 | 75 |
| pass param_schema.json | 225/225 | 150/150 | 75/75 |
| definedBy matches the real file | 213/225 (94%) | 145/150 (96%) | 68/75 (90%) |
| schema matches the real file | 198/225 (88%) | 130/150 (86%) | 68/75 (90%) |
| both | 193/225 (85%) | 129/150 (86%) | 64/75 (85%) |
| real file has a requirements block | 46/225 | 29/150 | 17/75 |
| ours matches that block | 0/46 | 0/29 | 0/17 |
| description matches (whitespace ignored) | 195/225 (86%) | 129/150 (86%) | 66/75 (88%) |
| full file identical (key order, anyOf/allOf order, whitespace ignored) | 0/225 | 0/150 | 0/75 |
| ... same, if the rows also had a Long name column (filled from the real file) | 142/225 (63%) | 97/150 (64%) | 45/75 (60%) |

History, step by step: `ACCURACY_IMPROVEMENT.md` (benchmark table). Full report of this run:
`results/run_2026-11-03/benchmark_groundtruth/BENCHMARK.md`.

## Unseen parameters (headline for the Claude methods)

The test set the model cannot have memorised: 88 parameters added to UDB on or after 2026-07-01 (`data/unseen_names.txt`, built by
`scripts/find_unseen_params.py` from the git history of ../riscv-unified-db-full: base b8117283 of 2026-06-25, HEAD cadd46e2). Rules: the file
is new since the base; following renames it was first added after the cutoff (14 older files under new names dropped); the name appears nowhere
in spec/ at the base. Name + description from the real file, prompt v3 unchanged, claude-opus-5-5 via `claude -p`, effort high. Test set:
totals only, never used to write a rule.

Examples come only from files UDB had before the cutoff (`--pool-exclude data/unseen_names.txt`, since 2026-11-09): no unseen parameter is
ever an example for another one, as for a parameter that starts a new family.

| retrieval | definedBy | schema | both |
|---|---|---|---|
| v3, siblings excluded (the headline) | 27/88 (31%) | 57/88 (65%) | **21/88 (24%)** |
| v3, normal retrieval | 29/88 (33%) | 58/88 (66%) | 23/88 (26%) |

The old 78/88 and 34/88 were higher because the other 87 new parameters were allowed as retrieved examples, so a new family (29 HPM_COUNTER*_WIDTH, 31 SDTRIG_*) could copy from its own new members; with only pre-cutoff files as examples, 8 of the 88 rows find a sibling instead of 78. (First measurement, 2026-11-03, other unseen files allowed: 34/88 siblings excluded, 78/88 normal;
`results/run_2026-11-03/desc_only_unseen/`.)

In the normal run 8 of the 88 rows retrieved a sibling from before the cutoff (5 of them right; the 80 without: 18 right). 29 of the 88 are
HPM_COUNTER3..31_WIDTH and 31 are SDTRIG_*, families that are new themselves.

Memorisation probe on 10 of them (name only, `scripts/probe_name_only.py --names-file data/unseen_names.txt`): definedBy 2/10, schema 8/10,
both 2/10, description word for word 0/10 (mean similarity 0.16; held-out probe: 4/10 and 0.65). Not 0: the schema hits are shapes a name
gives away (4 booleans named *_WRITABLE / *_HARDWIRED_1, 4 counter widths 0..64), and the 2 "both" follow pre-cutoff conventions
(MSTATEEN*_TYPE enum, a delegation array). No sign the files themselves were seen.

Reports: `results/run_2026-11-09/v4/unseen_{none,sibling}/` (v3 rows), `results/run_2026-11-03/probe_name_only_unseen/`; first measurement `results/run_2026-11-03/desc_only_unseen/{none,sibling}/`.

## Prompt v4: v3 + context (2026-11-09, ACCURACY_IMPROVEMENT.md D7). Not kept

v4 = v3 plus a context block (`scripts/context_v4.py`, `prompts/v4/system.md`): (a) the normative rule text when an impl-def rule names the
parameter (what a resolved tag gives), (b) UDB CSR fields that use the SIMILAR parameters retrieved as examples (field, location, type(),
reset_value()), (c) the extension YAML summary of that rule / those CSRs. Never the parameter's own file; no held-out or unseen file is an
example, and no context line names the parameter, a held-out or an unseen name (in sibling mode also no sibling): asserted per row, tested
(`tests/test_desc_only.py`). For a fair comparison v3 was run on the same pool (`--pool-exclude data/unseen_names.txt`: no unseen file is
ever an example, also for the unseen rows). claude-opus-5-5 via `claude -p` (the owner's Claude Code login, no API key), effort high; batches
dev, held-out, unseen; 463 new v4 calls ($16.13 reported) and 87 new v3 calls ($2.60); every number below replayed from the saved answers
(`--llm cached`, 0 calls). No prompt tuning was done after the runs.

| retrieval | method | dev d/s/b of 150 | held-out d/s/b of 75 | unseen d/s/b of 88 |
|---|---|---|---|---|
| normal | v3 | 133/127/**116** | 65/65/**58** | 29/58/**23** |
| normal | v4 | 134/126/**115** | 65/66/**59** | 27/53/**21** |
| siblings excluded | v3 | 117/125/**99** | 56/60/**47** | 27/57/**21** |
| siblings excluded | v4 | 116/122/**97** | 55/61/**47** | 24/52/**18** |

Verdict: not kept. v4 does not raise unseen sibling-excluded (v3 21/88 -> v4 18/88 on the same pool), and it does not help dev or held-out (dev both -1 and -2; held-out +1 and 0). Context was found for about
half the dev rows (CSR fields for 82 of 150, rule text for 10; held-out and unseen keep totals only), and it did not lift the dev score.

The v3 rows of this run are now the unseen numbers in "Unseen parameters" above (23/88 normal, 21/88 siblings excluded). On the benchmark the change is small (v3 dev
116/150 vs 118 published; held-out 58 vs 62), because few unseen files were close to benchmark rows.

Reports: `results/run_2026-11-09/v4/{bench,unseen}_{none,sibling}/` (replays) and `results/run_2026-11-07/v4/` (the batch runs with their logs).

## CSR definedBy hint (2026-11-09/10, ACCURACY_IMPROVEMENT.md D8). Not kept

`scripts/csr_hint.py`: the CSR names a description mentions (whole lower-case words, `time` skipped as a prose word), looked up in UDB's CSR files
as they were at b8117283 (the last commit before the 2026-07-01 cutoff, read from ../riscv-unified-db-full, so a CSR added with a new parameter
cannot help); the hint is the extension part of the CSR's definedBy (xlen and param conditions dropped), and only when every named CSR agrees.
A hint exists for 110/150 dev, 54/75 held-out, 50/88 unseen rows. (b) puts one line in v3's user turn; v3's system prompt is unchanged, so a
row without a hint has v3's exact prompt and reuses its answer. Tuned on dev only; `claude -p`, effort high, 214 new calls ($5.91 reported).

| method (siblings excluded, no unseen file as an example) | dev d/s/b of 150 | held-out d/s/b of 75 | unseen d/s/b of 88 |
|---|---|---|---|
| v3 (before) | 117/125/**99** | 56/60/**47** | 27/57/**21** |
| (a) CSR hint as a rule on its own (definedBy only; schema stays empty) | 70/0/0 | 33/0/0 | 9/0/0 |
| (b) v3 + CSR hint in the user turn (`v3csr`) | 117/123/**98** | 55/60/**46** | 27/65/**21** |

Verdict: not kept. Unseen both does not go up (21 -> 21; definedBy 27 -> 27) and held-out goes down (47 -> 46). As a rule on its own the CSR's
extension is right for definedBy on only 70/150 dev and 9/88 unseen: a parameter about a CSR field is usually defined by more than the CSR's
extension (misa -> allOf [A, Sm], mstatus.FS -> allOf [F, Sm]), or by the extension of the feature (Zicfilp for a landing-pad check reported in
stval). The one dev row the hint fixed (HW_MSTATUS_FS_DIRTY_UPDATE) is the row its example "F for mstatus.FS" was taken from, so it is fitted.
Reports: `results/run_2026-11-09/csr_hint/` (bench/, unseen_all/ = the replays; dev/, held-out/, unseen/ = the call runs with logs).

## Long names and triage of AI drafts (2026-11-10, ACCURACY_IMPROVEMENT.md LN1 and T1)

Long names (`scripts/long_name_proposals.py`, prompt `ln1`, same retrieval rules as v3: siblings excluded, no held-out or unseen example, only
files whose long_name is not TODO). Scored where UDB's long_name is not TODO; exact ignores case, spacing and a final period; F1 = word overlap.

| set | scored | ln1 exact | ln1 F1 | name as long_name: exact / F1 |
|---|---|---|---|---|
| dev | 66 | 15 | 0.687 | 0 / 0.530 |
| held-out | 29 | 6 | 0.668 | 0 / 0.525 |
| unseen | 87 | 9 | 0.458 | 0 / 0.468 |

Source: `results/run_2026-11-10/long_names/LONG_NAMES.md`. The prompt was not tuned. On unseen the word overlap is no better than writing the name.

Triage (`scripts/candidates_triage.py`): a draft is "likely right" when 3 v3 runs with the same prompt agree on definedBy and schema and the reviewer
has no warning. On held-out (rule fixed before the run): 65 of 75 marked, 47 of them both right (72%; one run alone 47/75 = 62%); the 10 not
marked were all wrong. Source: `results/CANDIDATES_SHORTLIST.md`.

## Leakage checks (description-only benchmark, 2026-11-03/04; no prompt change)

Same prompts v2 and v3, same model (claude-opus-5-5 via `claude -p`, effort high), UDB cadd46e. "both" = definedBy and schema match.
Family = the name with digits removed (HPM_COUNTER3_WIDTH -> HPM_COUNTER_WIDTH, SV39_TRANSLATION -> SV_TRANSLATION). Sibling = family, or
names with the same number (at least 2) of '_' parts differing in exactly one (MUTABLE_MISA_A / MUTABLE_MISA_B), which the digits rule does not catch.
(Before 2026-11-07 one-part names counted too, so any two one-part names such as VLEN and MXLEN were "siblings"; fixed, step L1.)

| retrieval | v2 dev both | v2 held-out both | v3 dev both | v3 held-out both |
|---|---|---|---|---|
| normal (never self, never held-out; UDB cadd46e2, when the answers were made; replayed at 5d1ded1f v3 gives 115/150, 58/75) | 116/150 | 62/75 | 118/150 | 62/75 |
| same family excluded (digits) | 114/150 | 60/75 | 118/150 | 61/75 |
| siblings excluded (digits or one part different, at least 2 parts) | 97/150 | 52/75 | 96/150 | 49/75 |

Breakdown of the normal runs (rows with such an example retrieved, and how many of them were right; then rows without):

| | v2 dev | v2 held-out | v3 dev | v3 held-out |
|---|---|---|---|---|
| same-family (digits) example retrieved: rows (both right) | 5 (5) | 3 (3) | 5 (5) | 3 (3) |
| no same-family example: rows (both right) | 145 (111) | 72 (59) | 145 (113) | 72 (59) |
| sibling example retrieved: rows (both right) | 99 (86) | 57 (51) | 99 (87) | 57 (52) |
| no sibling example: rows (both right) | 51 (30) | 18 (11) | 51 (31) | 18 (10) |

Memorisation probe (`scripts/probe_name_only.py`, prompt `prompts/probe_name_only/`): 10 held-out parameters (every 7th by sorted name), Claude
given ONLY the name, asked for the full YAML from memory: definedBy 7/10, schema 8/10, both 5/10, long_name 0/10, description exact 4/10
(mean similarity 0.65), full file identical 0/10.

Held-out never used as an example: `retrieval_pool()` drops held-out files before retrieval, `examples_for()` excludes the parameter itself
and the held-out names again, an assert stops the run if either appears, and each run counts rows whose examples include self or a held-out
file: 0 in every run above (dev and held-out). Test: `tests/test_desc_only.py::test_examples_never_self_heldout_or_family`.

What this says: the digits family rule barely matters (5 dev rows). Siblings matter: removing them costs about 19-22 dev rows and 10-13
held-out rows; even then 96-97/150 dev and 49-52/75 held-out are right from name + description. The probe shows Claude remembers part of UDB
(4 of 10 held-out descriptions word for word, 5/10 both from the name alone), so the Claude numbers measure retrieval + reading + memory,
not reading alone. Reports: `results/run_2026-11-03/desc_only_leakage/{none,digits}/`, `results/run_2026-11-07/desc_only_leakage/sibling/` (after L1), `results/run_2026-11-03/probe_name_only/`.

## After a reader change

```bash
python scripts/benchmark_groundtruth.py --gt ../ground_truth.json --udb ../riscv-unified-db -o out/benchmark --log-results --note "<change>"
```
Record dev and held-out (definedBy/schema/both) in a new row of the benchmark table in `ACCURACY_IMPROVEMENT.md` and update the table above.
A gain on dev that loses on held-out is overfitting; so is a gain on the 20 sheet rows that loses here.
