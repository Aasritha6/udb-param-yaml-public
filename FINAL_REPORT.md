# Final report: udb-param-yaml

RVI LFX mentorship, Fall 2026 (RISC-V UDB parameters). Mentee: Aasrita. Mentors and sheet reviewer: see the LFX project page.
Updated 2026-11-30. Every number below comes from `python scripts/run_everything.py` (35 of 35 steps OK) on the Nov sheet (raw fingerprint
53f1d336e8b4) with the reviewer's written answers (`data/reviews/review.yaml`) applied to a local copy, and UDB commit 5d1ded1f (2026-11-19).
Kept run: `results/run_2026-11-29/` (RESULTS.xlsx there has one row per file). Every change and its effect: `ACCURACY_IMPROVEMENT.md`.

## Recommendation (mentor deliverable 1)

Use the direct writer (`scripts/generate_udb_yaml_from_sheet.py`, run by `scripts/pipeline.py`). With the 2-change patch and the sheet reader,
James's exporter writes the same 33 files, so nothing is lost by choosing the direct writer. But his exporter was removed from docs-resources
main (PR #262), and even patched it cannot write extension versions or nested groups. His route stays in `scripts/james_route/` as the evidence.

## What it does

It turns the Parms rows with Assessment = Yes into UDB parameter YAML files, checks them against UDB's schema, and scores them against the
real UDB files the sheet points to ("Current UDB name"). Every guess is written to `generated_params/REVIEW_NEEDED.txt`, a reviewer gives
each file accept / review / reject, and a readiness report says which sheet cell still has to be filled in.

James's route (`scripts/james_route/`): a sheet reader writes his params.json format, then his exporter runs with a patch of 2 changes in one
hunk (allOf for "and", parameter conditions). His original files are kept unchanged (SHA256SUMS match docs-resources 3184f3f). The sheet
reader uses the direct writer's own parser, so the comparison shows that his exporter adds nothing and loses nothing on these rows; it is
not an independent second reading of the sheet. Even patched, it cannot write extension versions or nested groups (none of these 32 rows
needs them, so that limit is not exercised here).

## Numbers

| what | result |
|---|---|
| Yes rows -> files | 32 -> 32 (33 Yes rows in the sheet; the reviewer deleted MCOUNTINHIBIT_IMPLEMENTED); 32/32 pass param_schema.json |
| UDB's own checks (test:schema / IDL type / definedBy condition) | 32/32 / 24/32 / 22/32 (rerun 2026-12-08, unchanged; 18/28 without the 4 empty-schema files; MXLEN as WARL codes breaks the XLEN-dependent checks, see below) |
| Against the 20 real UDB files the sheet names: definedBy / schema / both | **14/20 / 10/20 / 9/20** (2026-12-08; 13/9/8 before the reviewer's 12-08 answers) |
| Same 20: requirements block matched / full file identical | 0/13 (UDB has a requirements block in 13; the sheet has no cell for them) / 0/20 |
| Reviewer: accept / review / reject | 9 / 19 / 4 (accept means "matches the real UDB file", so the 9 accepts are the 9 full matches, not a second measure) |
| Readiness: files that need nothing more from the sheet | 8 of 32 |
| Reader benchmark, both match (rows rendered from the real files, not the sheet) | 193/225; dev 129/150, held-out 64/75 |
| James route: original / patched, identical to the direct writer | 21/32 / 31/32 (even patched, his exporter drops MCONFIGPTR's version "Sm >= 1.12.0"); his own 93 inputs unchanged by the patch (2026-11-29) |
| Claude, extracted parameters (Ishaan's 199 rows, 71 with a UDB name), both match | rules 24/71; Claude 43/71; Claude given only the name 41/71; without memory 6/30 |
| Claude, 85 parameters added to UDB after 2026-07-01 | 18/85 |
| AI agent writer (agent results, docs/AGENT.md; run 2026-12-03, before the reviewer's 12-08 answers): agent alone / agent + rules cross-check, on the same 20 | 13/20 / 8/20 / 7/20; 13/20 / 9/20 / 8/20 (the 3 rows the reviewer changed have no saved agent answer yet) |
| AI agent memory test, 34 unseen rows: name hidden / name shown, both match | 9/34 / 9/34 (the name no longer helps) |

How to read these numbers:
- 20 scored rows is a small sample: one row is 5 points.
- Three reading rules were written while looking at the rows they fix (HSXLEN -> SXLEN; "MXLEN bit integer" -> uint64; step 29's "If X
  unimplemented then ..."), and the Claude "when-unsure" policy too. Their gains on these 20 rows are not an independent test.
- The benchmark tests the reader on clean text rendered from UDB's own files, not the sheet. Its rules 15-16 were written before the
  dev / held-out split, from all 225 rows (5 of the 14 rows they fixed are held-out), so held-out 64/75 is slightly optimistic (BENCHMARK.md).
- 13 of the 20 scored rows have a different name in UDB (ASIDLEN / ASID_WIDTH, HGATP_MODE_SV39X4 / SV39X4_TRANSLATION ...). A pull request
  would have to choose between the sheet's names and UDB's.
- The Claude numbers are mostly memory of UDB. Claude is off by default. When it is on, the default policy is fill-gaps (2026-12-01): rules
  first, Claude only for fields the rules left empty, marked AI DRAFT; with the saved answers it equals the rules on the 20 scored rows, but 3 scored
  rows are gaps, so a fresh run can change them (docs/LLM_POLICY.md).
- An empty schema passes param_schema.json, so "32/32 valid" says little on its own.
- The AI agent writer (2026-12-03) is not better than the rules: alone one schema worse, with the cross-check equal. It never guessed
  an empty field and memory no longer helps it; it is kept as a second reading, off by default (docs/AGENT.md).

## Files not ready for UDB (guesses or empty)

The files are written so every row can be reviewed, but these hold guesses or nothing; each is explained in REVIEW_NEEDED.txt:
- Empty schema: MHARTID, VFREDUSUM_NODE_ROUNDING_PRECISION (the reviewer: for the UDB/parameter meeting), SENVCFG_CBIE_LEGAL, HENVCFG_CBIE_LEGAL ("subset of").
- Extension I as a fallback (Conditions empty, "very likely wrong"): MARCHID_VALUE, MHARTID, VFREDUSUM_NODE_ROUNDING_PRECISION.
- CACHE_BLOCK_SIZE: "2, 4, 8, ..." is written as only 2, 4, 8 (the list has no end).
- SSTATEEN0_JVT: "Copy (of mstateen.JVT)" kept as a value; UDB has no such value.
- MXLEN, XSTATUS_SXLEN, XSTATUS_UXLEN: WARL codes ro1 / ro2 / rw kept as the reviewer asked; UDB needs MXLEN as a number (32 / 64), and with the codes
  UDB's condition check fails for the 4 HGATP and 6 PMLEN files.

## Why each row still differs (2026-12-08: definedBy 14/20, schema 10/20, both 9/20)

9 rows match fully. The other 11 differ for a reason in the sheet or a decision by its owners, not a reading error. Raising the score
by copying UDB's values into the YAML would make the score meaningless (UDB is the answer key), so that was not done.

| row | what differs | why | who can fix it |
|---|---|---|---|
| MARCHID_VALUE | definedBy, schema | Conditions cell is empty (UDB: Sm and MARCHID_IMPLEMENTED); UDB also says "not 0" | sheet |
| SSTATEEN0_JVT | definedBy, schema | sheet lists "Copy (of mstateen.JVT)", a value UDB does not have; Conditions name Ssstateen, UDB uses S and Smstateen/Ssstateen | sheet / the reviewer |
| CACHE_BLOCK_SIZE | schema | sheet says "2, 4, 8, ..." with no end; UDB lists 1 to 2^63 | sheet |
| ELEN | schema | sheet stops at 65536; UDB goes to 2^21 | sheet |
| VLEN | definedBy | sheet says V; UDB defines VLEN under Zvl32b (the 8 and 16 were dropped after the reviewer's 12-08 answer, so the schema now matches) | sheet / the reviewer |
| MENVCFG / SENVCFG / HENVCFG_CBIE_LEGAL | definedBy, schema | the sheet maps them to UDB's FORCE_UPGRADE_CBO_INVAL_TO_FLUSH, a single boolean; the rows describe the whole CBIE value list. Expected, the mapping is the owners' choice; S and H also say "subset of", which cannot be read | sheet owners |
| MXLEN, XSTATUS_SXLEN, XSTATUS_UXLEN | schema | The reviewer keeps the WARL codes ro1 / ro2 / rw; UDB uses 32 / 64 | The reviewer's decision |

Change made for this table (step 29): "If U-mode unimplemented then ro0 else if S-mode is implemented then ..." (XSTATUS_UXLEN) is now read as
"exists with U"; S only chooses the value. definedBy 12 -> 13/20. This rule was written while looking at that row, so it is not an
independent test; the 225-row benchmark is unchanged (193/225), so it breaks nothing else.

## The reviewer's answers (applied, `data/reviews/review.yaml`)

- 2026-11-07 (U005): MCOUNTINHIBIT_MASK / _VALUE as 32-boolean arrays (medeleg form), bit 1 (TM) false; VALUE bit i cannot be 1 where MASK
  bit i is 1 (mask:value 11 = copy, not allowed); MCOUNTINHIBIT_IMPLEMENTED deleted, so Conditions is Sm only.
- 2026-11-10: PMLEN as six booleans SUPPORTED_PMLEN_SMMPM7/16, SMNPM7/16, SSNPM7/16 (as Sail has; UDB has three arrays); MHARTID and
  VFREDUSUM_NODE_ROUNDING_PRECISION need more work (several harts; the reduction tree): for the next UDB/parameter meeting.
- Meeting (relayed 2026-11-29): keep the WARL codes ro1 / ro2 / rw as written.
- 2026-12-08: VLEN minimum is 32 (RVA23, ISA explorer), so 8 and 16 dropped; MCONFIGPTR_VALUE Conditions "Sm >= 1.12.0";
  HGATP_MODE_SV57x5 is a typo for SV57x4. Score 13/9/8 -> 14/10/9 (MCONFIGPTR now matches fully, VLEN's schema matches).

## Still open (never answered)

| row | question | UDB at 5d1ded1f |
|---|---|---|
| 48, VLEN | Conditions say V; UDB defines VLEN under Zvl32b. Should the cell say Zvl32b? (min 32 answered 12-08) | [VLEN.yaml](https://github.com/riscv/riscv-unified-db/blob/5d1ded1f93ab36d3bb6720880a3d12d1d5a8c67e/spec/std/isa/param/VLEN.yaml) |
| 13, ELEN | UDB goes up to 2097152; should the sheet follow? | [ELEN.yaml](https://github.com/riscv/riscv-unified-db/blob/5d1ded1f93ab36d3bb6720880a3d12d1d5a8c67e/spec/std/isa/param/ELEN.yaml) |
| 2, MARCHID_VALUE | Conditions empty; UDB has Sm and MARCHID_IMPLEMENTED == true, and "not 0" | [ARCH_ID_VALUE.yaml](https://github.com/riscv/riscv-unified-db/blob/5d1ded1f93ab36d3bb6720880a3d12d1d5a8c67e/spec/std/isa/param/ARCH_ID_VALUE.yaml) |
| 6, CACHE_BLOCK_SIZE | "2, 4, 8, ...": first and last value? | [CACHE_BLOCK_SIZE.yaml](https://github.com/riscv/riscv-unified-db/blob/5d1ded1f93ab36d3bb6720880a3d12d1d5a8c67e/spec/std/isa/param/CACHE_BLOCK_SIZE.yaml) |
| 3, SSTATEEN0_JVT | UDB has no "copy" value; what should it be? | [SSTATEEN_JVT_TYPE.yaml](https://github.com/riscv/riscv-unified-db/blob/5d1ded1f93ab36d3bb6720880a3d12d1d5a8c67e/spec/std/isa/param/SSTATEEN_JVT_TYPE.yaml) |
| 16-17, S/HENVCFG_CBIE_LEGAL | Can the cells list the values instead of "subset of"? | (mapping kept as the owners decided) |
| 37, HINT_XLEN_REDUCTION_BEHAVIOR | Every UDB parameter ending _BEHAVIOR is an enum; is boolean meant? | no UDB file |

## Decisions and why

- long_name is the parameter name (the mentor's decision, relayed verbally on 2026-10-11; not seen in writing).
- A Normative Rule Tag that resolves to an extension is used before the Conditions text: the tag is a real source, the text is a reading.
- Extension names from free text are kept only if UDB has that extension; prose words are dropped and flagged.
- When a cell cannot be read, the schema is left empty and flagged rather than guessed.
- The *_CBIE_LEGAL rows keep the sheet owners' mapping to FORCE_UPGRADE_CBO_INVAL_TO_FLUSH; their DIFF in the score is expected.
- Rules may be chosen from dev benchmark failures or from what the sheet text clearly says, never from held-out failures.
- Raising the score by copying UDB's values into the YAML was not done: UDB is the answer key.

## Not done

- No pull request to UDB (it needs the open answers above and a choice between sheet names and UDB names).
- Ishaan's extraction pipeline was not rerun (needs API credits).

## Other open questions and who decides

| question | owner |
|---|---|
| The long-name rule (name = long_name) is relayed, not seen in writing: confirm | The reviewer |
| Open a UDB pull request? Which repository, which files, who reviews (MCOUNTINHIBIT would be the first) | The reviewer |
| Rerun Ishaan's pipeline (needs API credits) | The reviewer / Parameter SIG |
