# Pipeline report 2026-12-08

Sheet SHEET_reviewed_DO_NOT_SEND.xlsx (fingerprint aae444c9ddd5) | UDB 5d1ded1f 2026-11-19 | code 7a53a276008b | Claude step: off

| # | role | what it does | seconds | result |
|---|---|---|---|---|
| 1 | reader | reads the Yes rows; extension from a tagged rule or checked text; parses Legal Values and Conditions | 1.07 | rows_read 32, entries 32, skipped 0, extension_from_a_real_tagged_rule 7, real_udb_extensions_checked_against 186 |
| 2 | structurer | drops duplicate names; optional Claude step (off by default) under the chosen policy and prompt version | 0.0 | llm off, policy -, prompt -, entries_in 32, entries_out 32, claude_answer_applied 0 |
| 3 | writer | writes the YAML files and REVIEW_NEEDED.txt; validates every file against param_schema.json | 0.13 | files_written 32, pass_param_schema 32/32, rows_skipped 0 |
| 4 | reviewer | checks every draft against the real UDB file (if any), UDB's learned naming conventions and how rare its patterns are | 0.66 | accept 9, review 19, reject 4, with_a_real_udb_file 20, conventions_learned 15 |
| 5 | evaluator | scores the files against the real UDB files (definedBy, schema, both) | 0.82 | compared 20, definedBy 14, schema 10, both 9 |

Against the real UDB files (20 rows have one): definedBy 14/20, schema 10/20, both 9/20.
Reviewer: 9 accept, 19 review, 4 reject (REVIEW_VERDICTS.md says why, file by file).
Readiness: 8 of 32 files need nothing more from the sheet; 7 needs: Conditions; 10 needs: Conditions + Legal Values; 7 needs: Legal Values (readiness/YAML_READINESS.md says what to write in which cell).

Where to look: yaml/ (the files and REVIEW_NEEDED.txt), REVIEW_VERDICTS.md, readiness/, score/SCORE.md, run_manifest.json, stages/.

Only the structurer can use AI, and only with --llm cached|api|cli|auto. Every other role is deterministic code on the sheet and the real UDB files.
