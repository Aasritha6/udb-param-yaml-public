# AI agent writer vs rules (2026-12-03)

Prompt agent_v2, --llm cli, UDB 5d1ded1 2026-11-19. Sheet: ../attachments/udb-param-yaml/run_2026-12-03/SHEET_reviewed_DO_NOT_SEND.xlsx.

| writer | files valid | definedBy | schema | both |
|---|---|---|---|---|
| rules | 32/32 | 13/20 | 9/20 | 8/20 |
| agent alone | 32/32 | 13/20 | 8/20 | 7/20 |
| agent + rules cross-check | 32/32 | 13/20 | 9/20 | 8/20 |

Agent fields: 55 answered and passed every check, 9 left empty by the agent (null), 0 empty because no answer passed the checks in 3 tries, 0 not run.
Against the rules: 53 fields agree, 2 disagree (0 written from the agent because the rules had no answer).
Answers checked (tries) 33 on 32 rows, repairs 1, model turns 140, tool calls {"?": 25, "check": 17, "find_params": 5, "is_extension": 27, "read_cell": 33, "submit": 33}; check failures by kind: {"format": 1}.
New calls 140, tokens {'input': 286, 'output': 193028, 'cache_read': 251061, 'cache_creation': 320906}, cost $3.2396.

Per row: agent_alone/REVIEW_NEEDED.txt and agent_cross/REVIEW_NEEDED.txt. Scores: score_*/SCORE.md.
