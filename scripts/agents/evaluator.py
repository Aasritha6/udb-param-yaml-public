"""Role 5, EVALUATOR: scores the written files against the real UDB files, row by row (definedBy and schema), with score_vs_udb.py.
This is the honest measure: passing param_schema.json alone proves little (an empty schema passes it)."""
import re
import subprocess
import sys
from pathlib import Path

from agents.base import Agent, HERE, PipelineError


class EvaluatorAgent(Agent):
    name = "evaluator"
    role = "scores the files against the real UDB files (definedBy, schema, both)"

    def run(self, ctx):
        r = subprocess.run([sys.executable, str(HERE / "score_vs_udb.py"), "--xlsx", ctx.xlsx, "--sheet", ctx.sheet, "--generated", str(Path(ctx.out) / "yaml"),
                            "--udb-params", ctx.params, "--assessment", ctx.assessment, "-o", str(Path(ctx.out) / "score")],
                           capture_output=True, text=True)
        m = re.search(r"compared (\d+) \| definedBy (\d+)/\d+ \| schema (\d+)/\d+ \| both (\d+)/\d+", r.stdout)
        if r.returncode or not m:
            raise PipelineError("evaluator: " + (r.stdout + r.stderr).strip()[-300:])
        c, d, s, b = map(int, m.groups())
        ctx.metrics = {"compared": c, "definedBy": d, "schema": s, "both": b}
        return dict(ctx.metrics)
