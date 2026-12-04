#!/usr/bin/env python3
"""
Extracted parameters -> UDB parameter YAML -> checked against UDB (James Ball's ask, relayed by Debanjan on 2026-11-24:
"an agent based system to generate the yaml files from the extracted parameters and then validate them with the existing ones in the UDB").

    python scripts/extraction_to_yaml.py --udb ../riscv-unified-db -o out/extraction                 # rules only, no Claude
    python scripts/extraction_to_yaml.py --udb ../riscv-unified-db -o out/extraction_ai --llm cli    # Claude drafts schema + definedBy

Input (--csv): the extraction pipeline's output, one row per extracted parameter (Ishaan's parameters.csv format: parameter_name, excerpt,
adoc_file, value_type, validation ...). Default: data/extraction_ishaan_v3/parameters.csv (199 rows; SOURCE.md says where it comes from).

What each field comes from:
  name, long_name    parameter_name (long_name = name, as for the sheet)
  description        the spec excerpt
  schema             rules: value_type 'binary' -> boolean; any other value_type gives no legal values -> empty schema, NOT ENCODED
  definedBy          rules: the extension the spec file is named after (smctr.adoc -> Smctr, any file whose name is a real UDB extension),
                     or the fixed table BASE_CHAPTERS; any other file -> extension I, NOT ENCODED
                     (both tables were written before anything was scored)
  --llm cli|api|cached: Claude prompt v3 with sibling-excluded retrieval (as candidates_ai_drafts.py) writes schema and definedBy from name
                     + excerpt; the parameter itself and its siblings are never examples. Saved answers: data/saved_claude_answers_extraction/<prompt>_siblingex/.
                     Without an API key or `claude -p` login: --write-prompts, then make_answer_batches.py (Claude Code agents, leak-free
                     batches) and import_batch_answers.py; then --llm cached.
Checks: param_schema.json, UDB's own validation (SKIPPED without UDB's Ruby tools), the reviewer role (it never sees the real file), and
for every name that is already a UDB parameter, definedBy and schema compared with the real file (score_vs_udb.norm).
Writes: yaml/*.yaml + yaml/REVIEW_NEEDED.txt, REVIEW_VERDICTS.csv, EXTRACTION_RESULTS.md, RESULTS.xlsx (results_to_xlsx.py).
Every file is a DRAFT: the extraction output says nothing about conditions on other parameters or legal-value ranges.
"""
import argparse, collections, csv, json, re, subprocess, sys, time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
from agents.reviewer import derive_conventions, load_params, review_draft
from score_vs_udb import norm
from paths import DATA, HELDOUT_NAMES

DEFAULT_CSV = DATA / "extraction_ishaan_v3" / "parameters.csv"
PROMPTS = ("v3", "v3_extraction")      # v3_extraction = v3 + the spec file, value type and class from the extraction row


def saved_dir(prompt):
    return DATA / "saved_claude_answers_extraction" / f"{prompt}_siblingex"
# spec chapters whose file name is not an extension name; one extension each, by the chapter's title in the ISA manual
BASE_CHAPTERS = {"machine": "Sm", "supervisor": "S", "hypervisor": "H", "v-st-ext": "V", "a-st-ext": "A", "d-st-ext": "D"}
HEADER = ("# DRAFT FROM EXTRACTED PARAMETER -- not a finished UDB file.\n"
          "# Source: {src}, {adoc} line {line} (extraction validation: {val}). schema and definedBy are {how}: check them against the spec.\n")


def read_rows(path):
    """(rows to write, skipped). Name: whitespace removed, upper case; must be a valid UDB name and used once."""
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    if not rows or "parameter_name" not in rows[0] or "excerpt" not in rows[0]:
        sys.exit(f"{path}: needs at least the columns parameter_name and excerpt")
    by, skipped = collections.defaultdict(list), []
    for i, r in enumerate(rows, start=2):
        n = re.sub(r"\s+", "", r.get("parameter_name") or "").upper()
        if not re.fullmatch(r"[A-Z][A-Z_0-9]*", n):
            skipped.append((r.get("parameter_name") or "", i, "not a valid UDB parameter name")); continue
        by[n].append(dict(r, name=n, csv_line=i, excerpt=" ".join((r.get("excerpt") or "").split())))
    out = []
    for n, rs in sorted(by.items()):
        if len(rs) > 1:
            skipped.append((n, [x["csv_line"] for x in rs], "name extracted more than once; merge the rows first"))
        elif not rs[0]["excerpt"]:
            skipped.append((n, rs[0]["csv_line"], "empty excerpt"))
        else:
            out.append(rs[0])
    return out, skipped


def chapter_extension(adoc, known):
    """(extension or None, how). File named after a real UDB extension, else BASE_CHAPTERS, else None."""
    stem = Path(adoc or "").stem
    by_lower = {e.lower(): e for e in known}
    if stem.lower() in by_lower:
        return by_lower[stem.lower()], "file name"
    if stem in BASE_CHAPTERS and BASE_CHAPTERS[stem] in known:
        return BASE_CHAPTERS[stem], "chapter table"
    return None, ""


def rules_draft(r, known):
    """(schema, definedBy, flags) from the extraction row only."""
    flags = []
    vt = (r.get("value_type") or "").strip()
    if vt == "binary":
        schema = {"type": "boolean"}
        flags.append("legal_values [from value_type]: value_type 'binary' written as a boolean; check what true means in the spec text")
    else:
        schema = {}
        flags.append(f"legal_values [NOT ENCODED]: value_type '{vt or 'empty'}' gives no legal values; fill the schema from the spec")
    ext, how = chapter_extension(r.get("adoc_file"), known)
    if ext:
        definedBy = {"extension": {"name": ext}}
        flags.append(f"conditions [from spec chapter]: extension {ext} taken from the spec file {r.get('adoc_file')} ({how}); "
                     "conditions on other parameters and version limits are not in the extraction output")
    else:
        definedBy = {"extension": {"name": "I"}}
        flags.append(f"conditions [NOT ENCODED]: the spec file {r.get('adoc_file') or '(none)'} names no single extension; extension I written as a placeholder")
    if (r.get("validation") or "") not in ("", "KEEP"):
        flags.append(f"extraction [{r['validation']}]: the extraction pipeline did not mark this finding KEEP")
    return schema, definedBy, flags


def build_prompt(r, prompt, system_base, ext_list, top):
    """(system, user) for one row: v3 is name + excerpt (as candidates_ai_drafts.py); v3_extraction adds the extraction's hints."""
    import benchmark_description_only as B
    system, user = B.retrieval_prompt(system_base, ext_list, top, r["name"], r["excerpt"])
    if prompt == "v3_extraction":
        user += (f"Spec file: {r.get('adoc_file') or '-'}\nValue type: {r.get('value_type') or '-'}\n"
                 f"Class: {r.get('class') or '-'}\n")
    return system, user


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=str(DEFAULT_CSV), help="extraction output (parameter_name, excerpt, adoc_file, value_type, ...)")
    ap.add_argument("--udb", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--only-keep", action="store_true", help="only rows the extraction marked KEEP")
    ap.add_argument("--k", type=int, default=6, help="retrieved examples per Claude call")
    ap.add_argument("--write-prompts", metavar="FILE", help="only write the prompts ([{name, system, user}]) for make_answer_batches.py, then stop")
    ap.add_argument("--names-in-udb", choices=("all", "only", "none"), default="all", help="with --write-prompts: rows whose name UDB has (only) or not (none)")
    ap.add_argument("--prompt", choices=PROMPTS, default="v3", help="Claude prompt version (prompts/<version>/system.md)")
    import llm_backend as LB
    LB.add_arguments(ap, default="off", effort_default="high")
    a = ap.parse_args()
    udb = Path(a.udb)
    param_dir, schema_dir, ext_dir = udb / "spec/std/isa/param", udb / "spec/schemas", udb / "spec/std/isa/ext"
    out = Path(a.out); ydir = out / "yaml"
    known = g.load_known_extensions(schema_dir, ext_dir) or set()
    if not known:
        sys.exit(f"no extensions found under {ext_dir}")
    real = load_params(param_dir)

    rows, skipped = read_rows(a.csv)
    if a.only_keep:
        rows = [r for r in rows if r.get("validation") == "KEEP"]

    if a.write_prompts:                 # prompts for Claude Code agents (make_answer_batches.py), no call
        import benchmark_description_only as B
        import llm_structurer as L
        from benchmark_groundtruth import load_heldout
        held = load_heldout(HELDOUT_NAMES) or set()
        pool = B.retrieval_pool(B._udb_files(param_dir), held); retr = B.Retriever(pool)
        L.use_prompt_version(a.prompt); base = L.load_prompt(a.prompt); ext_list = ", ".join(sorted(known))
        sel = [r for r in rows if a.names_in_udb == "all" or (r["name"] in real) == (a.names_in_udb == "only")]
        out_p = []
        for r in sel:
            top, _ = B.examples_for(retr, pool, r["name"], r["excerpt"], a.k, held, "sibling")
            system, user = build_prompt(r, a.prompt, base, ext_list, top)
            out_p.append({"name": r["name"], "system": system, "user": user})
        Path(a.write_prompts).parent.mkdir(parents=True, exist_ok=True)
        json.dump(out_p, open(a.write_prompts, "w", encoding="utf-8"))
        print(f"PROMPTS {a.prompt}: {len(out_p)} written to {a.write_prompts}")
        return
    use_llm = LB.normalise(a.llm) != "off"
    if use_llm:                       # same method as candidates_ai_drafts.py, input = name + excerpt
        import benchmark_description_only as B
        import llm_structurer as L
        from benchmark_groundtruth import load_heldout
        LB.configure(a, "high")
        SAVED = saved_dir(a.prompt)
        a.llm, why_llm = LB.choose(a.llm, saved_dirs=[SAVED])
        if a.llm == "off":
            sys.exit("No Claude backend: set ANTHROPIC_API_KEY, log in to Claude Code (--llm cli), or use --llm cached.")
        held = load_heldout(HELDOUT_NAMES) or set()
        pool = B.retrieval_pool(B._udb_files(param_dir), held)
        retr = B.Retriever(pool)
        ext_list = ", ".join(sorted(known))
        L.use_prompt_version(a.prompt)
        system_base = L.load_prompt(a.prompt)
        validator = g.get_validator(schema_dir)
        backend = None if a.llm == "cached" else LB.make(a.llm)
        meter = LB.Meter()
        if a.dry_run:
            full_n, rows = len(rows), rows[:a.dry_run]
    t0 = time.time()
    if not (use_llm and a.dry_run):
        ydir.mkdir(parents=True, exist_ok=True)
        for f in ydir.glob("*.yaml"):
            f.unlink()

    drafts = []
    for r in rows:
        n = r["name"]
        schema, definedBy, flags = rules_draft(r, known)
        how = "guesses from the extraction row (rules)"
        if use_llm:
            top, _ = B.examples_for(retr, pool, n, r["excerpt"], a.k, held, "sibling")
            ex = [x for x, _, _ in top]
            assert n not in ex and not any(B.sibling(x, n) for x in ex), (n, ex)
            system, user = build_prompt(r, a.prompt, system_base, ext_list, top)
            try:
                res, note, info = L.ask(a.llm, n, system, user, validator, SAVED, backend, save=not a.dry_run)
                meter.add(info)
            except Exception as e:
                res, note = None, f"llm [call failed]: {str(e)[:200]}"
            if a.dry_run:
                continue
            if res:
                schema, definedBy = res.get("schema", {}), res.get("definedBy", definedBy)
                flags = ([f for f in flags if f.startswith("extraction [")]
                         + ["legal_values [AI draft]: schema written by Claude from the spec excerpt; a human must check it",
                            "conditions [AI draft]: definedBy written by Claude from the spec excerpt; a human must check it",
                            f"examples: {', '.join(ex)}"])
                how = f"Claude's guesses (prompt {a.prompt})"
            else:
                flags.append(note + " (rules draft kept)")
        y = {"$schema": "param_schema.json#", "kind": "parameter", "name": n, "long_name": n,
             "description": r["excerpt"], "schema": schema, "definedBy": definedBy}
        with open(ydir / f"{n}.yaml", "w", encoding="utf-8") as fh:
            fh.write(HEADER.format(src=Path(a.csv).name, adoc=r.get("adoc_file", "?"), line=r.get("line_number", "?"),
                                   val=r.get("validation") or "-", how=how) + "---\n")
            yaml.safe_dump(y, fh, sort_keys=False, allow_unicode=True)
        drafts.append((r, y, flags))

    if use_llm and a.dry_run:
        LB.dry_run_report(meter, len(rows), full_n, time.time() - t0, 1, "rows")
        return
    (ydir / "REVIEW_NEEDED.txt").write_text(
        "Every file here is a DRAFT from an extracted parameter.\n\n"
        + "\n".join(f"{r['name']}:\n" + "\n".join(f"  - {f}" for f in fl) for r, _, fl in drafts)
        + ("\n\nNot written:\n" + "\n".join(f"{n} (csv line {i}): {w}" for n, i, w in skipped) if skipped else "") + "\n", encoding="utf-8")

    valid, err = g.validate_all(ydir, schema_dir)
    if valid is None:
        sys.exit(err)
    import udb_native_validate as U
    env, why = U.find_tools(a.udb)
    native = U.run(a.udb, ydir, out / "udb_native", env) if env is not None else None
    native_rows = {x["name"]: x for x in native["rows"]} if native else {}

    conv = derive_conventions(real)
    table, counts, score = [], collections.Counter(), collections.Counter()
    for r, y, flags in drafts:
        n = r["name"]
        verdict, reasons = review_draft(n, y, flags, conv, None)      # the reviewer never sees the real file
        nat = native_rows.get(n, {})
        if native and not str(nat.get("schema_check", "")).startswith("OK"):
            verdict, reasons = "reject", [f"UDB's own validation: {str(nat.get('schema_check'))[:160]}"] + reasons
        counts[verdict] += 1
        rf = real.get(n)
        db_ok = sc_ok = ""
        if rf is not None:
            db_ok, sc_ok = norm(y["definedBy"]) == norm(rf.get("definedBy")), norm(y["schema"]) == norm(rf.get("schema"))
            score["n"] += 1; score["definedBy"] += db_ok; score["schema"] += sc_ok; score["both"] += db_ok and sc_ok
            if r.get("validation") == "KEEP":
                score["keep_n"] += 1; score["keep_both"] += db_ok and sc_ok
        table.append({"file": n, "verdict": verdict, "real_udb_file": n if rf is not None else "",
                      "definedBy_match": "-" if rf is None else ("yes" if db_ok else "no"),
                      "schema_match": "-" if rf is None else ("yes" if sc_ok else "no"),
                      "extraction_validation": r.get("validation", ""), "value_type": r.get("value_type", ""),
                      "spec_file": r.get("adoc_file", ""), "param_schema_json": "OK" if valid.get(f"{n}.yaml") is None else valid[f"{n}.yaml"][:120],
                      "reasons": " | ".join(reasons)})
    with open(out / "REVIEW_VERDICTS.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0])); w.writeheader(); w.writerows(table)

    commit = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h"], capture_output=True, text=True).stdout.strip() or "?"
    n_ok = sum(v is None for v in valid.values())
    nat_ok = sum(str(x.get("schema_check", "")).startswith("OK") for x in native_rows.values()) if native else None
    route = f"Claude prompt {a.prompt} (--llm {a.llm})" if use_llm else "rules only (no Claude)"
    score_line = (f"compared {score['n']} | definedBy {score['definedBy']}/{score['n']} | schema {score['schema']}/{score['n']} | "
                  f"both {score['both']}/{score['n']}")
    md = ["# Extracted parameters -> UDB YAML", "",
          f"Input: `{a.csv}` ({len(rows)} written, {len(skipped)} not written). UDB {commit}. Route: {route}.", "",
          f"- param_schema.json: {n_ok}/{len(valid)} valid",
          "- UDB's own validation: " + (f"{nat_ok}/{len(native_rows)} accepted" if native else f"SKIPPED ({why})"),
          f"- Reviewer (never sees the real file): accept {counts['accept']}, review {counts['review']}, reject {counts['reject']}",
          f"- Against the real UDB file, for the {score['n']} names UDB already has: {score_line}",
          f"  (rows the extraction marked KEEP: both {score['keep_both']}/{score['keep_n']})",
          f"- The other {len(rows) - score['n']} names are not in UDB: drafts only, nothing to compare with.", "",
          "Files: yaml/, yaml/REVIEW_NEEDED.txt, REVIEW_VERDICTS.csv, RESULTS.xlsx."]
    if skipped:
        md += ["", "## Not written", ""] + [f"- {n} (csv line {i}): {w}" for n, i, w in skipped]
    (out / "EXTRACTION_RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    if use_llm:
        LB.write_manifest(out, LB.manifest_block(a.llm, why_llm, meter, f"{a.prompt} (siblings excluded)"))
    subprocess.run([sys.executable, str(Path(__file__).parent / "results_to_xlsx.py"), "--run", str(out), "--udb", str(udb),
                    "-o", str(out / "RESULTS.xlsx")], check=True, stdout=subprocess.DEVNULL)
    print(f"EXTRACTION -> YAML ({route}): {len(rows)} files, {n_ok}/{len(valid)} valid; reviewer accept {counts['accept']} / "
          f"review {counts['review']} / reject {counts['reject']}; vs UDB: {score_line}")


if __name__ == "__main__":
    main()
