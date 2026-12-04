Real answers saved by a real run of the Claude step (`bash run_claude_step.sh`, model claude-sonnet-4-6, one call per row) on the Oct 16 sheet, 28 rows.
They are the output of the Anthropic API, not written by hand. `--llm cached --llm-cache saved_claude_answers` replays them (no API call, no cost).
Each file is <ROW NAME>.<hash>.json with schema, definedBy, confidence and the model's notes. A row of another sheet that has no file here keeps the rules' draft.
