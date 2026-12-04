"""Role 1, READER: reads the Yes rows of the sheet. For each row it resolves the extension (a real tagged normative rule first, then the
Conditions text, whose extension names are checked against UDB's real extension files), parses the Legal Values and any condition on another
parameter, and cleans the name (upper case, zero padding, rows holding several names split). Deterministic: no AI."""
from pathlib import Path

import generate_udb_yaml_from_sheet as g
from agents.base import Agent


class ReaderAgent(Agent):
    name = "reader"
    role = "reads the Yes rows; extension from a tagged rule or checked text; parses Legal Values and Conditions"

    def run(self, ctx):
        if not Path(ctx.rule_defs).is_dir():
            raise SystemExit(f"--rule-defs folder not found: {ctx.rule_defs}")
        by_tag = g.load_norm_rules(Path(ctx.rule_defs))
        known = g.load_known_extensions(ctx.schemas)
        ctx.entries, ctx.skipped = g.read_sheet(ctx.xlsx, ctx.sheet, by_tag, ctx.assessment, known,
                                                g.load_known_params(ctx.schemas))
        return {"rows_read": len(ctx.entries) + len(ctx.skipped), "entries": len(ctx.entries), "skipped": len(ctx.skipped),
                "extension_from_a_real_tagged_rule": sum(1 for e in ctx.entries if e.get("_tag_used")),
                "real_udb_extensions_checked_against": len(known) if known else 0}
