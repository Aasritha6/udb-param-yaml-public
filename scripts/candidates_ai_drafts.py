#!/usr/bin/env python3
"""
AI drafts for the expert-confirmed Candidates rows: Claude prompt v3 with sibling-excluded retrieval (the method measured on the unseen test
set: both 21/88 when no other new parameter is an example), from the row's NAME and CONCEPT only. Every file is an AI DRAFT for human review, never a finished UDB file.

    python scripts/candidates_ai_drafts.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o results/candidates_ai_drafts --llm cli [--dry-run 3]

Rows: review_status starting "expert-confirmed"; name = ishaan_name or james_name (whitespace removed, upper case); a name used by
more than one selected row, or not a valid UDB name, is not drafted (listed in REVIEW_NEEDED.txt). Retrieval: examples from real UDB files,
never a held-out file, never a sibling of the name (benchmark_description_only.examples_for, mode sibling), never the name itself.
Checks: param_schema.json (generate_udb_yaml_from_sheet.validate_all), UDB's own validation (udb_native_validate, SKIPPED without UDB's
Ruby tools), and the reviewer role's verdict (agents.reviewer.review_draft; schema and definedBy are both marked as guesses, so nothing is
accepted without a human). Answers: data/saved_claude_answers_candidates/v3_siblingex/ (--llm cached replays them).
"""
import argparse, collections, csv, json, os, re, sys, time
from pathlib import Path

import openpyxl
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
import llm_structurer as L
import llm_backend as LB
import benchmark_description_only as B
import udb_native_validate as U
from agents.reviewer import derive_conventions, load_params, review_draft
from benchmark_groundtruth import load_heldout
from paths import HELDOUT_NAMES

REPO = Path(__file__).resolve().parent.parent
SAVED = REPO / "data" / "saved_claude_answers_candidates" / "v3_siblingex"
STATUS = "expert-confirmed"   # the sheet's review_status for expert-confirmed rows starts with this
HEADER = ("# AI DRAFT FOR HUMAN REVIEW -- not a finished UDB file and not reviewed by anyone.\n"
          "# Written by Claude (prompt v3, sibling-excluded retrieval) from the Candidates row's name and concept only\n"
          "# (Candidates id {id}). schema and definedBy are guesses: check them against the spec before using this file.\n"
          "# On parameters UDB added after 2026-07-01 this method gets definedBy and schema both right for 21 of 88\n"
          "# (when no other new parameter may be an example; BENCHMARK.md, Unseen parameters).\n")


def select_rows(xlsx, sheet="Candidates"):
    ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)[sheet]
    rows = list(ws.iter_rows(values_only=True))
    col = {h: i for i, h in enumerate(rows[0]) if h}
    for need in ("id", "concept", "review_status", "ishaan_name", "james_name"):
        if need not in col:
            sys.exit(f"Candidates tab has no '{need}' column")
    picked = [r for r in rows[1:] if str(r[col["review_status"]] or "").startswith(STATUS)]
    by_name, skipped = collections.defaultdict(list), []
    for r in picked:
        raw = r[col["ishaan_name"]] or r[col["james_name"]]
        name = re.sub(r"\s+", "", str(raw or "")).upper()
        if not re.fullmatch(r"[A-Z][A-Z_0-9]*", name):
            skipped.append((str(raw), r[col["id"]], "not a valid UDB parameter name")); continue
        by_name[name].append({"name": name, "id": r[col["id"]], "concept": " ".join(str(r[col["concept"]] or "").split())})
    rows_out = []
    for n, rs in sorted(by_name.items()):
        if len(rs) > 1:
            skipped.append((n, [x["id"] for x in rs], "name used by several expert-confirmed rows; merge them first"))
        elif not rs[0]["concept"]:
            skipped.append((n, rs[0]["id"], "empty concept"))
        else:
            rows_out.append(rs[0])
    return picked, rows_out, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True); ap.add_argument("--udb", required=True)
    ap.add_argument("-o", "--out", default=str(REPO / "results" / "candidates_ai_drafts"))
    LB.add_arguments(ap, default="cached", effort_default="high")   # --llm, --dry-run N, --effort (the published drafts used effort high)
    ap.add_argument("--k", type=int, default=6)
    a = ap.parse_args()
    LB.configure(a, "high")
    a.llm, why = LB.choose(a.llm, saved_dirs=[SAVED])
    if a.llm == "off":
        sys.exit("No Claude backend: set ANTHROPIC_API_KEY, install Claude Code, or use --llm cached (saved answers).")
    udb = Path(a.udb); param_dir, schema_dir, ext_dir = udb / "spec/std/isa/param", udb / "spec/schemas", udb / "spec/std/isa/ext"
    out = Path(a.out); ydir = out / "yaml"

    picked, rows, skipped = select_rows(a.xlsx)
    held = load_heldout(HELDOUT_NAMES) or set()
    pool = B.retrieval_pool(B._udb_files(param_dir), held)
    retr = B.Retriever(pool)
    known = g.load_known_extensions(schema_dir, ext_dir)
    ext_list = ", ".join(sorted(known or []))
    validator = g.get_validator(schema_dir)
    L.use_prompt_version("v3")
    system_base = L.load_prompt("v3")
    backend = None if a.llm == "cached" else LB.make(a.llm)
    in_udb = {n for n, _ in B._udb_files(param_dir)}
    meter, t0 = LB.Meter(), time.time()
    if a.dry_run:                     # only N rows, no files written, the published drafts are left alone
        full_n, rows = len(rows), rows[:a.dry_run]
    else:
        ydir.mkdir(parents=True, exist_ok=True)
        for f in ydir.glob("*.yaml"):
            f.unlink()

    drafts = []
    for r in rows:
        n = r["name"]
        top, _ = B.examples_for(retr, pool, n, r["concept"], a.k, held, "sibling")
        ex = [x for x, _, _ in top]
        assert n not in ex and not (set(ex) & held) and not any(B.sibling(x, n) for x in ex), (n, ex)
        system, user = B.retrieval_prompt(system_base, ext_list, top, n, r["concept"])
        try:
            res, note, info = L.ask(a.llm, n, system, user, validator, SAVED, backend, save=not a.dry_run)
            meter.add(info)
        except Exception as e:
            res, note = None, f"llm [call failed]: {str(e)[:200]}"
        if a.dry_run:
            continue
        y = {"$schema": "param_schema.json#", "kind": "parameter", "name": n, "long_name": n, "description": r["concept"],
             "schema": (res or {}).get("schema", {}), "definedBy": (res or {}).get("definedBy", {"extension": {"name": "I"}})}
        with open(ydir / f"{n}.yaml", "w", encoding="utf-8") as fh:
            fh.write(HEADER.format(id=r["id"]) + "---\n")
            yaml.safe_dump(y, fh, sort_keys=False, allow_unicode=True)
        drafts.append((r, y, res, note, ex))

    if a.dry_run:
        LB.dry_run_report(meter, len(rows), full_n, time.time() - t0, 1, "rows")
        return
    valid, err = g.validate_all(ydir, schema_dir)
    if valid is None:
        sys.exit(err)
    env, why = U.find_tools(a.udb)
    native = U.run(a.udb, ydir, out / "udb_native", env) if env is not None else None
    native_rows = {x["name"]: x for x in native["rows"]} if native else {}

    conv = derive_conventions(load_params(param_dir))
    table, counts = [], collections.Counter()
    for r, y, res, note, ex in drafts:
        n = r["name"]
        flags = ["legal_values [AI draft]: schema written by Claude from the concept text; a human must check it",
                 "conditions [AI draft]: definedBy written by Claude from the concept text; a human must check it"]
        verdict, reasons = review_draft(n, y, flags, conv, None)
        if res is None:
            verdict, reasons = "reject", [f"no valid Claude answer ({note[:120]})"] + reasons
        nat = native_rows.get(n, {})
        if native and not str(nat.get("schema_check", "")).startswith("OK"):
            verdict, reasons = "reject", [f"UDB's own validation: {str(nat.get('schema_check'))[:160]}"] + reasons
        counts[verdict] += 1
        table.append({"name": n, "candidates_id": r["id"], "verdict": verdict, "param_schema_json": "OK" if valid.get(f"{n}.yaml") is None else valid[f"{n}.yaml"][:120],
                      "udb_schema_check": str(nat.get("schema_check", "SKIPPED: " + str(why)))[:120] if native or why else "",
                      "udb_idl_type": str(nat.get("idl_type", "-"))[:80], "claude_confidence": (res or {}).get("confidence", "-"),
                      "already_in_udb_same_name": n in in_udb, "examples": ", ".join(ex), "reasons": " | ".join(reasons),
                      "schema": json.dumps(y["schema"]), "definedBy": json.dumps(y["definedBy"])})

    with open(out / "VERDICTS.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table[0])); w.writeheader(); w.writerows(table)
    n_ok = sum(v is None for v in valid.values())
    nat_ok = sum(str(x.get("schema_check", "")).startswith("OK") for x in native_rows.values()) if native else None
    L_ = ["# AI drafts for the expert-confirmed Candidates rows (FOR HUMAN REVIEW)", "",
          f"Sheet: `{a.xlsx}` (Candidates tab, review_status \"{STATUS}\": {len(picked)} rows; {len(rows)} drafted, {len(skipped)} not drafted).",
          f"UDB {native['udb_commit'] if native else ''}. Method: Claude prompt v3 (claude-opus-5-5 via `claude -p`, effort {a.effort}), examples retrieved from",
          "real UDB files by TF-IDF of name + concept, never a held-out file and never a sibling of the name. Input: name + concept only.",
          "Every file starts with an AI DRAFT comment. Measured quality of this method on unseen UDB parameters: both right 21/88 when no other new parameter is an example (BENCHMARK.md).", "",
          f"- param_schema.json: {n_ok}/{len(valid)} valid",
          f"- UDB's own validation (test:schema checks): " + (f"{nat_ok}/{len(native_rows)} accepted; IDL type {native['idl_ok']}/{native['files']}" if native else f"SKIPPED ({why})"),
          f"- Reviewer: accept {counts['accept']}, review {counts['review']}, reject {counts['reject']} "
          "(schema and definedBy are marked as guesses, so a draft can be at best 'review')", "",
          "| verdict | name | Candidates id | schema | definedBy | Claude confidence | reasons |", "|---|---|---|---|---|---|---|"]
    order = {"reject": 0, "review": 1, "accept": 2}
    for t in sorted(table, key=lambda t: (order[t["verdict"]], t["name"])):
        L_.append(f"| {t['verdict']} | {t['name']} | {t['candidates_id']} | `{t['schema'][:70]}` | `{t['definedBy'][:80]}` | {t['claude_confidence']} | {t['reasons'][:200]} |")
    if skipped:
        L_ += ["", "## Not drafted", ""] + [f"- {n} (id {i}): {why}" for n, i, why in skipped]
    (out / "CANDIDATES_AI_DRAFTS.md").write_text("\n".join(L_) + "\n", encoding="utf-8")
    (out / "REVIEW_NEEDED.txt").write_text("Every file in yaml/ is an AI DRAFT. Check schema and definedBy against the spec before use.\n\n"
                                           + "\n".join(f"{t['name']}: {t['verdict']} -- {t['reasons']}" for t in table)
                                           + ("\n\nNot drafted:\n" + "\n".join(f"{n} (id {i}): {why}" for n, i, why in skipped) if skipped else "") + "\n")
    LB.write_manifest(out, LB.manifest_block(a.llm, why, meter, "v3 (siblings excluded)"))
    print(f"CANDIDATES AI DRAFTS: {len(rows)} drafted of {len(picked)} expert-confirmed rows; param_schema.json {n_ok}/{len(valid)}; "
          + (f"UDB own validation {nat_ok}/{len(native_rows)}; " if native else "UDB own validation SKIPPED; ")
          + f"reviewer accept {counts['accept']} / review {counts['review']} / reject {counts['reject']}")


if __name__ == "__main__":
    main()
