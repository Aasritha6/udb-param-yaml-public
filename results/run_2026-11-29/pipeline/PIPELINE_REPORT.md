# Pipeline report 2026-11-29

Sheet SHEET_reviewed_DO_NOT_SEND.xlsx (fingerprint 3ed6528aad4a) | UDB 5d1ded1f 2026-11-19 | code 9fed16a62b92 | Claude step: off

| # | role | what it does | seconds | result |
|---|---|---|---|---|
| 1 | reader | reads the Yes rows; extension from a tagged rule or checked text; parses Legal Values and Conditions | 0.88 | rows_read 32, entries 32, skipped 0, extension_from_a_real_tagged_rule 7, real_udb_extensions_checked_against 186 |
| 2 | structurer | drops duplicate names; optional Claude step (off by default) under the chosen policy and prompt version | 0.0 | llm off, policy -, prompt -, entries_in 32, entries_out 32, claude_answer_applied 0 |
| 3 | writer | writes the YAML files and REVIEW_NEEDED.txt; validates every file against param_schema.json | 0.1 | files_written 32, pass_param_schema 32/32, rows_skipped 0, identical_to_plain_generator 32/32 |
| 4 | reviewer | checks every draft against the real UDB file (if any), UDB's learned naming conventions and how rare its patterns are | 0.68 | accept 8, review 20, reject 4, with_a_real_udb_file 20, conventions_learned 15 |
| 5 | evaluator | scores the files against the real UDB files (definedBy, schema, both) | 0.76 | compared 20, definedBy 13, schema 9, both 8 |

Against the real UDB files (20 rows have one): definedBy 13/20, schema 9/20, both 8/20.
Reviewer: 8 accept, 20 review, 4 reject (REVIEW_VERDICTS.md says why, file by file).
Readiness: 8 of 32 files need nothing more from the sheet; 7 needs: Conditions; 9 needs: Conditions + Legal Values; 8 needs: Legal Values (readiness/YAML_READINESS.md says what to write in which cell).

Where to look: yaml/ (the files and REVIEW_NEEDED.txt), REVIEW_VERDICTS.md, readiness/, score/SCORE.md, run_manifest.json, stages/.

Only the structurer can use AI, and only with --llm cached|api|cli|auto. Every other role is deterministic code on the sheet and the real UDB files.
