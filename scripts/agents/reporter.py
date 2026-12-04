"""Role 6, REPORTER: writes what a human reads after a run.

  readiness/YAML_READINESS.md + .csv   which Yes rows need cells filled in, and exactly what to write
  PIPELINE_REPORT.md                   one page: every role, what it did, how long it took, the score, the reviewer's verdicts
  run_manifest.json                    exactly what produced this result: sheet fingerprint, UDB commit, code version, prompt version, modes
  results/RESULTS_LOG.md (--log-results)   one more line in the running log, so changes are compared on the same footing
                                           (the same idea as Ishaan's RECALL_IMPROVEMENT.md)"""
import hashlib
import json
import platform
import subprocess
import sys
from datetime import date
from pathlib import Path

from agents.base import Agent, HERE
from paths import PROMPTS, RESULTS, ROOT

LOG_HEADER = """# Results log

One line per run that was logged (`python pipeline.py ... --log-results`). Compare lines only when the sheet fingerprint and the UDB commit are the same:
a different sheet or a newer UDB changes the numbers without any change to the code. definedBy / schema / both = matches with the real UDB file
over the Yes rows that have a UDB name in the sheet. accept / review / reject = the reviewer's verdicts.

| date | what changed | Claude step | sheet (fingerprint) | UDB commit | code | definedBy | schema | both | accept / review / reject |
|---|---|---|---|---|---|---|---|---|---|
"""


def sha12(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def code_version():
    """A fingerprint of every script, role and prompt, so a logged result can be tied to the exact code that produced it."""
    h = hashlib.sha256()
    files = sorted(list(HERE.glob("*.py")) + list((HERE / "agents").glob("*.py")) + list((HERE / "james_route").glob("*.py"))
                   + list(PROMPTS.glob("*/system.md")))
    for f in files:
        h.update(str(f.relative_to(ROOT)).encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:12]


def append_log(row):
    log = RESULTS / "RESULTS_LOG.md"
    log.parent.mkdir(exist_ok=True)
    if not log.exists():
        log.write_text(LOG_HEADER, encoding="utf-8")
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("| " + " | ".join(" ".join(str(x).split()).replace("|", "/") for x in row) + " |\n")   # newlines/tabs -> one space
    return log


class ReporterAgent(Agent):
    name = "reporter"
    role = "readiness list, one-page report, run manifest, optional results-log line"

    def run(self, ctx):
        out = Path(ctx.out)
        r = subprocess.run([sys.executable, str(HERE / "yaml_readiness.py"), "--xlsx", ctx.xlsx, "--sheet", ctx.sheet, "--schema-dir", ctx.schemas,
                            "--assessment", ctx.assessment, "--rule-defs", ctx.rule_defs, "-o", str(out / "readiness")], capture_output=True, text=True)
        readiness = (r.stdout.strip().splitlines() or ["(readiness report failed: " + r.stderr.strip()[-200:] + ")"])[-1]
        try:
            udb_commit = subprocess.run(["git", "-C", ctx.udb, "log", "-1", "--format=%h %ad", "--date=short"],
                                        capture_output=True, text=True).stdout.strip() or "unknown"
        except OSError:
            udb_commit = "unknown"
        agent = getattr(ctx, "writer", "rules") == "agent"
        if agent:
            import agent_writer
        prompt_version = agent_writer.PROMPT_VERSION if agent else ctx.prompt_version
        prompt_file = PROMPTS / prompt_version / "system.md"
        verdicts = {v: sum(1 for x in ctx.verdicts if x["verdict"] == v) for v in ("accept", "review", "reject")}
        llm_label = ("off" if ctx.llm == "off" else f"AI AGENT writer, {ctx.llm}, prompt {prompt_version}, rules as cross-check" if agent
                     else f"{ctx.llm}, policy {ctx.llm_policy}, prompt {ctx.prompt_version}")
        manifest = {"date": str(date.today()), "sheet": Path(ctx.xlsx).name, "sheet_sha256_12": sha12(ctx.xlsx), "udb_commit": udb_commit,
                    "code_version": code_version(), "llm": ctx.llm, "llm_policy": ctx.llm_policy if ctx.llm != "off" else None,
                    "prompt_version": prompt_version if ctx.llm != "off" else None, **({"writer": "agent"} if agent else {}),
                    "prompt_sha256_12": sha12(prompt_file) if ctx.llm != "off" and prompt_file.is_file() else None,
                    "python": platform.python_version(), "metrics": ctx.metrics, "verdicts": verdicts, "readiness": readiness,
                    "roles": [s["agent"] for s in ctx.stages] + [self.name], "note": ctx.note}
        if ctx.llm != "off":
            import llm_backend
            manifest["llm_backend"] = llm_backend.manifest_block(ctx.llm, ctx.llm_reason, ctx.meter, prompt_version)
        (out / "run_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        m = ctx.metrics
        lines = [f"# Pipeline report {manifest['date']}", "",
                 f"Sheet {manifest['sheet']} (fingerprint {manifest['sheet_sha256_12']}) | UDB {udb_commit} | code {manifest['code_version']} | Claude step: {llm_label}", "",
                 "| # | role | what it does | seconds | result |", "|---|---|---|---|---|"]
        lines += [f"| {s['n']} | {s['agent']} | {s['role']} | {s['seconds']} | " + ", ".join(f"{k} {v}" for k, v in s["summary"].items()) + " |"
                  for s in ctx.stages]
        lines += ["", f"Against the real UDB files ({m['compared']} rows have one): definedBy {m['definedBy']}/{m['compared']}, schema {m['schema']}/{m['compared']}, both {m['both']}/{m['compared']}.",
                  f"Reviewer: {verdicts['accept']} accept, {verdicts['review']} review, {verdicts['reject']} reject (REVIEW_VERDICTS.md says why, file by file).",
                  f"Readiness: {readiness.replace('YAML READINESS: ', '')} (readiness/YAML_READINESS.md says what to write in which cell).", "",
                  "Where to look: yaml/ (the files and REVIEW_NEEDED.txt), REVIEW_VERDICTS.md, readiness/, score/SCORE.md, run_manifest.json, stages/.", "",
                  "Only the structurer can use AI, and only with --llm cached|api|cli|auto. Every other role is deterministic code on the sheet and the real UDB files."]
        (out / "PIPELINE_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        logged = None
        if ctx.log_results:
            logged = append_log([manifest["date"], ctx.note or "-", llm_label, f"{manifest['sheet']} ({manifest['sheet_sha256_12']})", udb_commit,
                                 manifest["code_version"], f"{m['definedBy']}/{m['compared']}", f"{m['schema']}/{m['compared']}",
                                 f"{m['both']}/{m['compared']}", f"{verdicts['accept']} / {verdicts['review']} / {verdicts['reject']}"])
        return {"report": "PIPELINE_REPORT.md", "manifest": "run_manifest.json", "readiness": readiness.replace("YAML READINESS: ", ""),
                "logged_to": str(logged.relative_to(ROOT)) if logged else "-"}
