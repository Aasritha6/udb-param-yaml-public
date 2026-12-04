#!/usr/bin/env python3
"""
Sheet (rows with Assessment = Yes) -> UDB parameter YAML, as six roles that hand their work to each other:

  1 reader      reads the Yes rows; extension from a real tagged rule or from Conditions text checked against UDB's real extensions
  2 structurer  drops duplicate names; optional Claude step (off by default; --llm cached replays saved real answers, --llm api / cli / auto call Claude)
  3 writer      writes the YAML files + REVIEW_NEEDED.txt; validates every file against UDB's param_schema.json
  4 reviewer    second look: real UDB file (if any), UDB's naming conventions learned from the checkout, rare patterns -> accept / review / reject
  5 evaluator   scores the files against the real UDB files (definedBy, schema, both)
  6 reporter    readiness list (what to write in which cell), PIPELINE_REPORT.md, run_manifest.json, optional results-log line

The files it writes are the same as generate_udb_yaml_from_sheet.py writes (same code; --compare-with proves it byte for byte).

  python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out_pipeline
  python scripts/pipeline.py ... --llm cached --llm-policy fill-gaps            # replay the saved real Claude answers (no API call, no cost)
  python scripts/pipeline.py ... --llm api --prompt-version v1                  # new Claude calls (needs ANTHROPIC_API_KEY and credits)
  python scripts/pipeline.py ... --llm cli                                       # the same through `claude -p` (Claude Code login)
  python scripts/pipeline.py ... --llm auto --dry-run 3                          # pick a backend, try 3 rows, print the full-run estimate
  python scripts/pipeline.py ... --log-results --note "after filling the PMLEN legal values"   # add a line to results/RESULTS_LOG.md
  python scripts/pipeline.py ... --writer agent --llm cached                    # the AI agent writer (agent_writer.py) + the rules as cross-check

--writer rules (the default) is the rule writer and its files are unchanged. --writer agent: the agent answers every row under
agent_writer.py's guards; its value is written only where the rules gave nothing; every difference is listed in REVIEW_NEEDED.txt.
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paths import RULE_DEFS, SAVED_ANSWERS                      # noqa: E402

from agents.base import Context, DryRunDone, PipelineError, run_agents   # noqa: E402
from agents.evaluator import EvaluatorAgent                         # noqa: E402
from agents.reader import ReaderAgent                               # noqa: E402
from agents.reporter import ReporterAgent                           # noqa: E402
from agents.reviewer import ReviewerAgent                           # noqa: E402
from agents.structurer import StructurerAgent                       # noqa: E402
from agents.writer import WriterAgent                               # noqa: E402
from agents.ai_writer import AIWriterAgent                          # noqa: E402

ROLES = [ReaderAgent, StructurerAgent, WriterAgent, ReviewerAgent, EvaluatorAgent, ReporterAgent]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True, help="the Parm SIG sheet (.xlsx)")
    ap.add_argument("--udb", required=True, help="riscv-unified-db clone")
    ap.add_argument("-o", "--out", default="out_pipeline")
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--assessment", default="Yes")
    ap.add_argument("--rule-defs", default=str(RULE_DEFS))
    import llm_backend
    llm_backend.add_arguments(ap, default="off")      # --llm off|cached|api|cli|auto (aliases claude, claude-cli), --dry-run N, --effort
    ap.add_argument("--llm-policy", choices=["always", "when-unsure", "fill-gaps"], default="fill-gaps")
    ap.add_argument("--llm-cache", default=None, help="saved answers. Default: data/saved_claude_answers for --llm cached (the published "
                    "answers); llm_cache/ (git-ignored) for api / cli, so a new run never changes what --llm cached replays")
    ap.add_argument("--prompt-version", default="v1")
    ap.add_argument("--writer", choices=["rules", "agent"], default="rules",
                    help="rules (default): the rule writer. agent: the AI agent writer with the rules as cross-check (needs --llm cached|api|cli|auto)")
    ap.add_argument("--max-cost", type=float, default=None, metavar="USD", help="--writer agent: stop before new calls cost more than this")
    ap.add_argument("--agent-saved", default=None, help="--writer agent: saved agent answers (default data/saved_agent_answers)")
    ap.add_argument("--compare-with", default=None, help="folder of generate_udb_yaml_from_sheet.py output: the writer checks the files are identical")
    ap.add_argument("--log-results", action="store_true", help="append one line to results/RESULTS_LOG.md")
    ap.add_argument("--note", default="", help="what changed since the last logged run (goes into the results log)")
    a = ap.parse_args(argv)
    for need, label in ((a.xlsx, "sheet"), (f"{a.udb}/spec/schemas/param_schema.json", "UDB clone (spec/schemas/param_schema.json)")):
        if not Path(need).exists():
            sys.exit(f"Missing {label}: {need}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    llm_backend.configure(a)
    # each prompt version has its own answers folder, so --llm cached never mixes versions (it replays the newest answer per name)
    if a.writer == "agent" and a.llm == "off":
        sys.exit("--writer agent needs --llm cached (saved agent answers), api, cli or auto")
    saved = SAVED_ANSWERS if a.prompt_version == "v1" else SAVED_ANSWERS.parent / f"saved_claude_answers_{a.prompt_version}"
    if a.writer == "agent":
        import agent_writer
        saved = Path(a.agent_saved or agent_writer.SAVED)
    new_dir = Path(__file__).resolve().parent.parent / "llm_cache"
    new_dir = new_dir if a.prompt_version == "v1" else new_dir / a.prompt_version
    mode, why = ("off", "--llm off") if a.llm == "off" else llm_backend.choose(a.llm, saved_dirs=[a.llm_cache or saved])
    if a.writer == "agent":
        a.llm_cache = str(saved)
    elif a.llm_cache is None:
        a.llm_cache = str(saved) if mode in ("off", "cached") else str(new_dir)
        if mode in ("api", "cli"):
            print(f"New Claude answers go to {a.llm_cache} (the published answers in {saved} are left alone).")
    ctx = Context(xlsx=a.xlsx, udb=a.udb, out=out, sheet=a.sheet, assessment=a.assessment, rule_defs=a.rule_defs, llm=mode,
                  llm_policy=a.llm_policy, llm_cache=a.llm_cache, prompt_version=a.prompt_version, compare_with=a.compare_with,
                  log_results=a.log_results, note=a.note, llm_reason=why, dry_run=a.dry_run, meter=llm_backend.Meter(),
                  writer=a.writer, max_cost=a.max_cost)
    try:
        roles = ROLES if a.writer == "rules" else ROLES[:2] + [AIWriterAgent] + ROLES[2:]   # the AI role only with --writer agent
        run_agents([R() for R in roles], ctx)
    except DryRunDone:
        return                                    # the estimate is printed; nothing else to do
    except PipelineError as e:
        sys.exit(f"Pipeline stopped. {e}")
    m, v = ctx.metrics, {k: sum(1 for x in ctx.verdicts if x["verdict"] == k) for k in ("accept", "review", "reject")}
    w = next(s for s in ctx.stages if s["agent"] == "writer")["summary"]
    print(f"PIPELINE: {w['files_written']} files, {w['pass_param_schema']} pass the schema"
          + (f", {w['identical_to_plain_generator']} identical to the plain generator" if "identical_to_plain_generator" in w else "")
          + f" | vs real UDB: definedBy {m['definedBy']}/{m['compared']}, schema {m['schema']}/{m['compared']}, both {m['both']}/{m['compared']}"
          + f" | reviewer: {v['accept']} accept, {v['review']} review, {v['reject']} reject")
    print(f"Report: {out / 'PIPELINE_REPORT.md'}")


if __name__ == "__main__":
    main()
