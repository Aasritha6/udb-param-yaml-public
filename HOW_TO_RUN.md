<!--
SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# How to run

Ubuntu or WSL. Everything is run from `udb-param-yaml/`.

## 1. Folder layout (once)
```
~/parm/
  udb-param-yaml/                   this repo (sheet -> YAML)
  udb-param-sheet-sync/             the other repo (UDB -> sheet); not needed here
  SHEET.xlsx                        the latest Parm SIG sheet, renamed (the shared sheet is never written)
  riscv-unified-db/                 git clone --filter=blob:none https://github.com/riscv/riscv-unified-db
  ground_truth.json                 optional: the mentor's answer key (Phases 1 and 8)
  attachments/james_params_regenerated.json   optional: James's params.json (Phase 6)
```
```bash
cd ~/parm
python3 -m venv .venv && source .venv/bin/activate
pip install openpyxl pyyaml jsonschema referencing anthropic
git clone --filter=blob:none https://github.com/riscv/riscv-unified-db
cd riscv-unified-db && git pull && cd ..          # every time before a run: UDB changes every few days
```

## 2. Every check in one command (no API, no cost)
```bash
cd ~/parm/udb-param-yaml
python scripts/run_everything.py
```
Prints one line per step (35; OK / FAILED / SKIPPED) next to the numbers seen in the last test run, and writes
`~/parm/attachments/udb-param-yaml/run_<date>/STATUS.md` plus every output file. A different number is not an error by itself: your sheet or
UDB checkout may be newer. A FAILED step has a `.log` file in the same folder.

## 3. The YAML pipeline alone
```bash
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/pipeline
python scripts/apply_review.py --xlsx ../SHEET.xlsx --review data/reviews/allen.yaml -o ../SHEET_reviewed_DO_NOT_SEND.xlsx   # Allen's answers on a local copy
python scripts/results_to_xlsx.py --run out/pipeline --udb ../riscv-unified-db -o out/pipeline/RESULTS.xlsx   # the run as one spreadsheet, for reviewers
python scripts/extraction_to_yaml.py --udb ../riscv-unified-db -o out/extraction [--llm cli]                  # extracted parameters -> YAML -> scored against UDB
# Claude without an API key or `claude -p` login (Claude Code agents, one per batch file; then replay with --llm cached):
python scripts/extraction_to_yaml.py --udb ../riscv-unified-db -o out/x --prompt v3 --write-prompts out/prompts_v3.json
python scripts/make_answer_batches.py --prompts out/prompts_v3.json --out out/batches --tag v3_r1     # no batch shows a parameter its own file
python scripts/import_batch_answers.py --prompts out/prompts_v3.json --answers 'out/answers/v3_r1_b*.json' --prompt v3 \
    --out data/saved_claude_answers_extraction/v3_siblingex --label agent:claude-opus-5-5
```
Read, in this order: `out/pipeline/PIPELINE_REPORT.md`, `REVIEW_VERDICTS.md`, `readiness/YAML_READINESS.md`, `yaml/REVIEW_NEEDED.txt`.
The YAML files are in `out/pipeline/yaml/`.

To record a change so it can be compared later:
```bash
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/pipeline --log-results --note "what I changed"
```
This adds one line to `results/RESULTS_LOG.md`. When the run is a keeper, copy `out/pipeline/yaml/*` to `generated_params/` and `out/pipeline/` to `results/run_<today>/pipeline/`
(`tests/test_docs.py` checks that `generated_params/` equals the newest `results/run_*/pipeline/yaml/`).

## 4. The Claude step (optional)
```bash
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/claude_cached --llm cached    # saved real answers, free
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/claude --llm auto --dry-run 2  # estimate first
python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/claude --llm auto --log-results --note "prompt v1, new sheet"
```
Which backend `auto` picks, and how to set a key safely: "Choosing a Claude backend" below. New answers go to `llm_cache/`; replay them
with `--llm cached --llm-cache llm_cache`. A new prompt: copy an existing version to a new folder `prompts/<new version>/` (never edit an existing one), edit `system.md`,
run with `--prompt-version v2 --log-results`, compare with the v1 line in `results/RESULTS_LOG.md`.
(Saved answers are not in this public copy.) Each prompt version other than v1 keeps its own folders: saved answers `data/saved_claude_answers_<version>/` (what `--llm cached` replays) and new answers `llm_cache/<version>/`. `--prompt-version v3_sheet` retrieves similar real UDB files as examples per row (never a "Current UDB name" of the sheet, never the row itself); replay: `--llm cached --prompt-version v3_sheet` (both 9/20, the same as the rules, with UXLEN's schema worse, so it is not the default).

## 5. New UDB parameters for the sheet
Moved to `udb-param-sheet-sync` (its own HOW_TO_RUN.md).

## 6. Tests only
```bash
bash tests/run_all.sh                     # every test, the way run_everything.py runs them (test_llm_plumbing.py gets the UDB paths)
```

## 7. Working with Claude Code instead of copy-pasting into a chat
Claude Code runs in this folder on your laptop: it reads the README and docs, runs the scripts, reads the
reports and edits the code, so nothing has to be pasted back and forth. It needs a Pro, Max, Team, Enterprise or Console account.
```bash
curl -fsSL https://claude.ai/install.sh | bash      # inside WSL, once
cd ~/parm/udb-param-yaml
claude                                              # first time: log in through the browser
```
Then type, for example: `/udb-yaml` (the project skill in `.claude/skills/udb-yaml/`: run, read the reports, change one thing, test, log),
or plain requests such as "run the pipeline on the new sheet and tell me which rows changed".
Install guide: https://code.claude.com/docs/en/install.md . Skills: https://code.claude.com/docs/en/skills

## Choosing a Claude backend

Every script that can call Claude (`pipeline.py`, `generate_udb_yaml_from_sheet.py`, `benchmark_description_only.py`, `probe_name_only.py`,
`candidates_ai_drafts.py`, `extraction_to_yaml.py`) takes the same `--llm` option, handled in one place: `scripts/llm_backend.py`.

| `--llm` | what it does | needs | cost |
|---|---|---|---|
| `off` | no Claude (default for the sheet pipeline) | nothing | none |
| `cached` | replays the saved real answers in `data/` (default for the benchmark scripts) | nothing: no key, no login | none |
| `api` (alias `claude`) | the Anthropic API | `ANTHROPIC_API_KEY` | billed per token |
| `cli` (alias `claude-cli`) | `claude -p`, the Claude Code login on this machine | `claude` on PATH, logged in | counts toward your Claude plan |
| `auto` | `api` if `ANTHROPIC_API_KEY` is set, else `cli` if `claude` is on PATH, else `cached` if saved answers exist, else `off` | - | as chosen |

Each run prints one line saying which backend it chose and why (`LLM backend: cli (auto: ANTHROPIC_API_KEY not set; claude found at ...)`).
The key itself is never printed, logged or saved, and the `cli` backend removes it from its subprocess.

**Reproduce the published numbers with no key:** `--llm cached`. Every Claude number in this repo comes from saved answers, and
`python scripts/run_everything.py` replays them all.

**Set a key safely** (only in your own terminal, never in a chat, a file or a commit):
```bash
read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY     # type or paste the key; nothing is shown or saved in your history
```
Other settings come from environment variables (names in `.env.example`; `.env` is git-ignored):
`CLAUDE_MODEL` (api default `claude-sonnet-4-6`, cli default Claude Code's own model), `CLAUDE_EFFORT` (low ... max), `CLAUDE_MAX_WORKERS` (default 4).
Inside a Claude Code session, `CLAUDE_EFFORT` is Claude Code's own setting and is ignored: pass `--effort` instead.

**Try before a full run:** `--dry-run N` sends N items, prints the estimated time and cost of the full run, and stops. It saves no answers.
```bash
python scripts/benchmark_description_only.py --gt ../ground_truth.json --udb ../riscv-unified-db --methods v3 --llm auto --dry-run 5
```
Every new answer is saved with its backend, model, effort, tokens and cost (`_meta`), and each run writes the same to `run_manifest.json`,
so `--llm cached` replays answers from either backend. A real sheet run with `api` or `cli` saves new answers to `llm_cache/` (git-ignored),
not to the saved-answers folder, so it never changes what `--llm cached` replays.

Measured cost per full run (`claude -p`, claude-opus-5-5, effort high, cost as reported by the CLI; from the `_meta` of the saved answers):

| run | answers | time per answer | reported cost |
|---|---|---|---|
| description-only benchmark, one prompt (v3), 225 parameters | 225 | 6 s | $7.56 |
| the same, prompt v1 | 225 | 8 s | $3.03 |
| unseen parameters, v3, 88 | 88 | 11 s | $2.73 |
| Candidates AI drafts, 37 rows | 37 | 7 s | $1.37 |
| sheet pipeline, 28 rows | - | 8 s | about $1.45 (estimate from a 2-row dry run on 2026-11-06, not a full run) |

With 4 workers, 225 answers take about 6 minutes. The `api` backend has not been run here since this module was added; its cost is
computed from the tokens at the prices in `llm_backend.PRICES` (Claude API model table, 2026-10-06).

## Troubleshooting
- `Missing sheet` / `Missing UDB clone`: the inputs are not next to `udb-param-yaml/` (layout above), or pass `--sheet` / `--udb`.
- `ModuleNotFoundError: openpyxl`: the venv is not active (`source ~/parm/.venv/bin/activate`).
- A step SKIPPED: an optional input is missing; that is fine.

## Optional: UDB's own validation (Phase 10)

Needs UDB's Ruby (version from ../riscv-unified-db/.mise.toml) and its gems. One-time setup, no sudo needed on this machine (mise downloads a
prebuilt Ruby):
```bash
cd ~/parm/riscv-unified-db
bin/mise install ruby        # Ruby 3.4.11 into ~/.local/share/mise (not into the checkout)
~/.local/share/mise/installs/ruby/3.4.11/bin/bundle install     # UDB's gems into that Ruby (run it again if the first run stops on an error)
# UDB 5d1ded1f also needs Z3 and three small tools in ~/.cache/udb (official riscv-unified-db GitHub releases, checksums verified):
(mkdir -p /tmp/udbext && cd /tmp/udbext && ~/.local/share/mise/installs/ruby/3.4.11/bin/ruby ~/parm/riscv-unified-db/tools/ruby-gems/udb/ext/udb_download/extconf.rb)
cd ~/parm/udb-param-yaml && python scripts/udb_native_validate.py --udb ../riscv-unified-db -o out/udb_native
```
If mise has to compile Ruby from source instead (no prebuilt binary), install the build libraries first:
`sudo apt-get install -y build-essential libssl-dev libyaml-dev libffi-dev libgmp-dev zlib1g-dev libreadline-dev`.
Do not use `bin/mise exec`, `bin/udb` or `./do` for this: UDB's .mise.toml then installs npm/uv/submodule deps into the checkout.
Without the Ruby or the gems, `run_everything.py` marks this step SKIPPED. Without Z3 the step runs but reports "RESOLVE FAILED ... libz3".
A file with an empty schema breaks UDB's condition solver for every file sharing an extension with it, so the report also gives the condition
check without those files (2026-11-25: 23/33 with them, 26/26 without the 7).
