# data/

Inputs this repo needs that do not come from the sheet or the UDB checkout. They are read by the scripts through `scripts/paths.py`.

- `normative_rule_defs/` — a frozen snapshot of the normative rule definition files (80 YAML files, one per ISA-manual chapter).
  The reader looks up the sheet's Normative Rule Tag here to find the extension that defines a parameter. Upstream deleted this folder,
  so the copy is kept here; do not edit it.

- `heldout_names.txt` — the benchmark's held-out set: every third parameter by sorted name (75 of 225, UDB cadd46e), written once by
  `benchmark_groundtruth.py --write-heldout`. The benchmark reads this list, not the rule. Do not edit or regenerate it to move a number.

The sheet (`../SHEET.xlsx`), the UDB checkout (`../riscv-unified-db`) and the mentor's `../ground_truth.json` stay outside the repo:
the sheet is shared and changes often, and UDB is its own git repository.
- `unseen_names.txt` — 88 parameters added to UDB after 2026-07-01 (scripts/find_unseen_params.py): the unseen test set. Totals only; never write a rule from it.

Saved real AI answers kept here, so the AI part replays with no API key and no cost (`--llm cached`):
- `saved_claude_answers/`, `saved_claude_answers_v3_sheet/` — the Claude step behind the hybrid (`--llm-policy fill-gaps`, the default policy).
- `saved_agent_answers/` — the AI agent writer on the 32 rows (`scripts/agent_writer.py --llm cached`); `saved_agent_answers_unseen*/` — its memory test (name hidden vs shown).

Not in this public copy: saved answers for the Candidates tab and long-name/triage side experiments (they hold sheet text).
