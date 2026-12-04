"""Where everything lives. Every script imports its folders from here, so the layout can change in one place.

    udb-param-yaml/           ROOT  (README.md, HOW_TO_RUN.md, AGENT_HANDOFF.md, CLAUDE.md ...)
      scripts/                SCRIPTS  (this file, the pipeline, agents/, james_route/)
      prompts/<version>/      PROMPTS  (Claude prompts)
      data/                   DATA  (normative_rule_defs/, saved_claude_answers/, heldout_names.txt)
      results/                RESULTS  (RESULTS_LOG.md, latest run)
      generated_params/       the YAML files of the latest run
      tests/                  TESTS
    ../                       WORKSPACE  (SHEET.xlsx, riscv-unified-db, ground_truth.json, attachments/)
    ../attachments/udb-param-yaml/run_<date>/   RUNS: what run_everything.py writes (the sync repo writes to its own folder)"""
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
WORKSPACE = ROOT.parent
DATA = ROOT / "data"
RULE_DEFS = DATA / "normative_rule_defs"
SAVED_ANSWERS = DATA / "saved_claude_answers"
HELDOUT_NAMES = DATA / "heldout_names.txt"
PROMPTS = ROOT / "prompts"
RESULTS = ROOT / "results"
TESTS = ROOT / "tests"
RUNS = WORKSPACE / "attachments" / "udb-param-yaml"
