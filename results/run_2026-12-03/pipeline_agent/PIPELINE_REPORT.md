# Pipeline report 2026-12-03

Sheet SHEET_reviewed_DO_NOT_SEND.xlsx (fingerprint 2b602e8222e8) | UDB 5d1ded1 2026-11-19 | code 966e6967091e | Claude step: AI AGENT writer, cached, prompt agent_v2, rules as cross-check

| # | role | what it does | seconds | result |
|---|---|---|---|---|
| 1 | reader | reads the Yes rows; extension from a tagged rule or checked text; parses Legal Values and Conditions | 3.04 | rows_read 32, entries 32, skipped 0, extension_from_a_real_tagged_rule 7, real_udb_extensions_checked_against 186 |
| 2 | structurer | drops duplicate names; optional Claude step (off by default) under the chosen policy and prompt version | 0.0 | llm cached, policy fill-gaps, prompt v1, entries_in 32, entries_out 32, claude_answer_applied 0 |
| 3 | ai_writer | AI agent (tool-using Claude loop) writes schema + definedBy under the guards; the rules are the cross-check | 1.59 | llm cached, prompt agent_v2, rows 32, agent_fields_ok 55, agent_fields_empty 9, agree 53, disagree 2, agent_written 0, repairs 1, turns 140, tool_calls {'read_cell': 33, 'submit': 33, '?': 25, 'is_extension': 27, 'check': 17, 'find_params': 5}, check_errors {'format': 1} |
| 4 | writer | writes the YAML files and REVIEW_NEEDED.txt; validates every file against param_schema.json | 0.2 | files_written 32, pass_param_schema 32/32, rows_skipped 0 |
| 5 | reviewer | checks every draft against the real UDB file (if any), UDB's learned naming conventions and how rare its patterns are | 1.74 | accept 8, review 20, reject 4, with_a_real_udb_file 20, conventions_learned 15 |
| 6 | evaluator | scores the files against the real UDB files (definedBy, schema, both) | 1.59 | compared 20, definedBy 13, schema 9, both 8 |

Against the real UDB files (20 rows have one): definedBy 13/20, schema 9/20, both 8/20.
Reviewer: 8 accept, 20 review, 4 reject (REVIEW_VERDICTS.md says why, file by file).
Readiness: 8 of 32 files need nothing more from the sheet; 7 needs: Conditions; 9 needs: Conditions + Legal Values; 8 needs: Legal Values (readiness/YAML_READINESS.md says what to write in which cell).

Where to look: yaml/ (the files and REVIEW_NEEDED.txt), REVIEW_VERDICTS.md, readiness/, score/SCORE.md, run_manifest.json, stages/.

Only the structurer can use AI, and only with --llm cached|api|cli|auto. Every other role is deterministic code on the sheet and the real UDB files.
