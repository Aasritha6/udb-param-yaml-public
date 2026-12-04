"""Role 2b, AI WRITER (only with pipeline.py --writer agent; a rules run does not have this role, so its files and stages are unchanged).
A tool-using Claude loop writes schema and definedBy for every row itself (scripts/agent_writer.py: read_cell, is_extension,
find_extensions, find_params, check, submit). The parameter's name is hidden (PARAM_<n>), no UDB file is ever shown, every answer passes
the plain-code checks (quoted evidence, real names, values in the evidence, logic words, keep-or-flag cases, tag extension) or that field
is left empty and flagged. The rules' entries (from the structurer) are the cross-check: the agent's value is written only where the rules
gave nothing, and every difference is listed in REVIEW_NEEDED.txt for a person; a rule answer is never overwritten silently."""
import agent_writer
from agents.base import Agent, DryRunDone


class AIWriterAgent(Agent):
    name = "ai_writer"
    role = "AI agent (tool-using Claude loop) writes schema + definedBy under the guards; the rules are the cross-check"

    def run(self, ctx):
        n_in = len(ctx.prepared)
        rnd = agent_writer.sheet_round(ctx.entries, ctx.prepared, ctx.udb, ctx.llm, ctx.llm_cache, ctx.meter, ctx.max_cost, ctx.dry_run,
                                       save=not ctx.dry_run)
        if ctx.dry_run:
            import llm_backend
            llm_backend.dry_run_report(ctx.meter, min(ctx.dry_run, n_in), n_in, 0, 1, "rows")
            raise DryRunDone()
        ctx.prepared = rnd["cross"]
        c = rnd["counts"]
        return {"llm": ctx.llm, "prompt": agent_writer.PROMPT_VERSION, "rows": n_in, "agent_fields_ok": c["fields_ok"],
                "agent_fields_empty": c["empty_null"] + c["empty_rejected"], "agree": c["agree"], "disagree": c["disagree"],
                "agent_written": c["agent_kept"], "repairs": c["repairs"], "turns": c["turns"], "tool_calls": c["tool_calls"],
                "check_errors": c["check_errors"]}
