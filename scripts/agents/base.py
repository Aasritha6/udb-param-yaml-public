"""Shared pieces of the role-based pipeline: the Context handed from role to role, the Agent base class, and the runner that
times each role and records what it did in <out>/stages/NN_<role>.json.

Only one role can use AI (the structurer, and only with --llm cached|api|cli|auto). Every other role is deterministic code working on the
sheet and the real UDB files, so the same inputs always give the same outputs."""
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # scripts/
from paths import RULE_DEFS, SAVED_ANSWERS                      # noqa: E402


class PipelineError(Exception):
    """A role could not do its job (bad input, missing file). The message says which role and why."""


@dataclass
class Context:
    xlsx: str
    udb: str                                   # riscv-unified-db clone
    out: Path
    sheet: str = "Parms"
    assessment: str = "Yes"
    rule_defs: str = str(RULE_DEFS)
    llm: str = "off"                           # off | cached | api | cli (resolved by llm_backend.choose; auto is resolved before this)
    llm_policy: str = "fill-gaps"              # always | when-unsure | fill-gaps (default: Claude only where the rules gave nothing)
    llm_cache: str = str(SAVED_ANSWERS)
    prompt_version: str = "v1"
    compare_with: str | None = None            # folder of the plain generator's output: the writer proves the files are identical
    log_results: bool = False
    note: str = ""                             # free text for the results log ("after fixing the PMLEN legal values", ...)
    llm_reason: str = ""                       # why that backend was chosen (printed once, kept in run_manifest.json)
    dry_run: int = 0                           # --dry-run N: send only N rows to Claude, print the estimate, stop
    meter: object = None                       # llm_backend.Meter: new calls, tokens, cost
    writer: str = "rules"                      # rules (default) | agent (agent_writer.py; the rules become the cross-check)
    max_cost: float | None = None              # --writer agent: stop before new calls cost more than this (USD)
    # filled by the roles, in this order
    entries: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    prepared: list = field(default_factory=list)
    drafts: list = field(default_factory=list)       # (name, yaml dict, flags, used_tag)
    validation: dict = field(default_factory=dict)
    verdicts: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    stages: list = field(default_factory=list)

    @property
    def schemas(self):
        return f"{self.udb}/spec/schemas"

    @property
    def params(self):
        return f"{self.udb}/spec/std/isa/param"


class Agent:
    name = "agent"
    role = ""

    def run(self, ctx: Context) -> dict:
        """Do the job; return a small dict of counts that goes into the report and stages/NN_<name>.json."""
        raise NotImplementedError


class DryRunDone(Exception):
    """--dry-run: the structurer printed the estimate; the pipeline stops here on purpose (not an error)."""


def run_agents(agents, ctx: Context):
    (Path(ctx.out) / "stages").mkdir(parents=True, exist_ok=True)
    for i, ag in enumerate(agents, 1):
        t0 = time.time()
        try:
            summary = ag.run(ctx) or {}
        except SystemExit as e:                        # the scripts report bad input with sys.exit("message")
            raise PipelineError(f"{ag.name}: {e}") from e
        rec = {"n": i, "agent": ag.name, "role": ag.role, "status": "ok", "seconds": round(time.time() - t0, 2), "summary": summary}
        ctx.stages.append(rec)
        (Path(ctx.out) / "stages" / f"{i:02d}_{ag.name}.json").write_text(json.dumps(rec, indent=1, default=str), encoding="utf-8")
