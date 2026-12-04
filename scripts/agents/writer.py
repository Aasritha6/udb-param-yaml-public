"""Role 3, WRITER: writes one UDB YAML file per row (James's layout) and REVIEW_NEEDED.txt with every guess, then checks every file
against UDB's own param_schema.json. With compare_with it also proves that its files are byte-identical to the plain generator's."""
from pathlib import Path

import generate_udb_yaml_from_sheet as g
from agents.base import Agent


class WriterAgent(Agent):
    name = "writer"
    role = "writes the YAML files and REVIEW_NEEDED.txt; validates every file against param_schema.json"

    def run(self, ctx):
        out = Path(ctx.out) / "yaml"
        written, tag_resolved, ctx.drafts = g.write_yaml_files(ctx.prepared, ctx.skipped, out)
        res, err = g.validate_all(out, ctx.schemas)
        ctx.validation = res or {}
        ok = sum(1 for v in ctx.validation.values() if v is None)
        summary = {"files_written": len(written), "pass_param_schema": f"{ok}/{len(ctx.validation)}" if not err else err,
                   "rows_skipped": len(ctx.skipped)}
        if ctx.compare_with:
            other = Path(ctx.compare_with)
            same = sum(1 for n in written if (other / n).is_file() and (other / n).read_bytes() == (out / n).read_bytes())
            summary["identical_to_plain_generator"] = f"{same}/{len(written)}"
        return summary
