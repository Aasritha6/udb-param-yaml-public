# scripts/

Every script runs from `udb-param-yaml/` (`python scripts/<name>.py ...`); each one's docstring shows its usage. Folder paths are in `paths.py`.

| phase | script | what it does |
|---|---|---|
| 1 answer key | compare_groundtruth_vs_udb.py | how much of the real UDB `ground_truth.json` can rebuild (definedBy, description, schema) |
| 1 answer key | groundtruth_to_yaml.py | one YAML per `ground_truth.json` entry, validated and compared with the real files |
| all | names.py | zero-padded names (HPM_COUNTER03_WIDTH) are the same parameter as UDB's HPM_COUNTER3_WIDTH; identical copy in udb-param-sheet-sync |
| 3 sheet -> YAML | pipeline.py | the YAML pipeline: runs the six roles in `agents/` |
| 3 sheet -> YAML | agents/ | reader, structurer, writer, reviewer, evaluator, reporter, and the shared context (`base.py`) |
| 3 sheet -> YAML | generate_udb_yaml_from_sheet.py | the reading and writing rules (YAML_RULES.md); also runs on its own and writes the same files |
| 3 sheet -> YAML | score_vs_udb.py | generated vs real UDB file, row by row (SCORE.md) |
| 3 sheet -> YAML | results_to_xlsx.py | a pipeline run as one spreadsheet (verdict, ours vs real, notes per file), for reviewers who prefer a sheet to YAML |
| 3 sheet -> YAML | apply_review.py | a reviewer's written answers (data/reviews/review.yaml) applied to a local *_DO_NOT_SEND.xlsx copy; run_everything step 1 |
| 4 Claude (optional) | llm_structurer.py | the Claude step: validates every answer against UDB's schema, saves answers |
| 4 Claude (optional) | compare_llm_policies.py | rules vs Claude on every row vs Claude only where the rules guessed |
| 5 readiness | yaml_readiness.py | per Yes row: ready, or what to write in which cell |
| 6 James route | james_route/ | James's exporter (original, untouched), the 2-change patch, the sheet reader, the comparison |
| 7 Candidates | candidates_to_draft_yaml.py | skeleton YAML from the Candidates tab (not finished files) |
| 12 Extraction | extraction_to_yaml.py | extracted parameters (extraction pipeline output) -> YAML -> scored against the real UDB files; rules, or Claude with --llm |
| 12 Extraction | make_answer_batches.py, import_batch_answers.py | Claude without an API key: prompts -> leak-free batch files for Claude Code agents -> saved answers for --llm cached |
| 12 Extraction | score_extraction_runs.py | every saved Claude run on the 71 known names, the vote, and the name-only memory check |
| 7 Candidates | candidates_ai_drafts.py | AI drafts (Claude v3, siblings excluded) of the expert-confirmed Candidates rows, for human review |
| 4 Claude (optional) | csr_hint.py, context_v4.py | D8 CSR definedBy hint and D7 prompt-v4 context (both tried, not kept) |
| all | run_everything.py | every phase and every test, STATUS.md |
| all | paths.py | where every folder is |
