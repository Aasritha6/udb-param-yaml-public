"""Role 2, STRUCTURER: removes duplicate names and, only if asked (--llm cached|api|cli|auto), lets Claude turn the free-text cells into a
schema and a definedBy. The policy decides where Claude's answer may replace the rules' answer: by default only for a field the rules flagged
as a guess (docs/LLM_POLICY.md). The prompt comes from prompts/<version>/system.md. Every Claude answer is checked against UDB's schema first."""
import time

import generate_udb_yaml_from_sheet as g
from agents.base import Agent, DryRunDone


class StructurerAgent(Agent):
    name = "structurer"
    role = "drops duplicate names; optional Claude step (off by default) under the chosen policy and prompt version"

    def run(self, ctx):
        llm_fn = None
        if ctx.llm != "off" and ctx.writer != "agent":       # --writer agent: Claude works in the ai_writer role, not here
            import llm_structurer
            llm_structurer.use_prompt_version(ctx.prompt_version)
            llm_fn = llm_structurer.make_structurer(ctx.llm, ctx.params, ctx.llm_cache, g.get_validator(ctx.schemas),
                                                    exclude=g.sheet_udb_names(ctx.xlsx, ctx.sheet), meter=ctx.meter, limit=ctx.dry_run)
        n_in, t0 = len(ctx.entries), time.time()
        ctx.prepared = g.prepare_entries(ctx.entries, ctx.skipped, llm_fn, ctx.llm_policy)
        if ctx.dry_run and llm_fn is not None:
            import llm_backend
            llm_backend.dry_run_report(ctx.meter, min(ctx.dry_run, n_in), n_in, time.time() - t0, 1, "rows")   # the pipeline sends rows one at a time
            raise DryRunDone()
        return {"llm": ctx.llm, "policy": ctx.llm_policy if ctx.llm != "off" else "-", "prompt": ctx.prompt_version if ctx.llm != "off" else "-",
                "entries_in": n_in, "entries_out": len(ctx.prepared),
                "claude_answer_applied": sum(1 for e, _, _ in ctx.prepared if e.get("_override"))}

