#!/usr/bin/env python3
"""
Candidates triage: which AI drafts (results/candidates_ai_drafts, prompt v3, siblings excluded) are "likely right"?

Rule (fixed before any run): a draft is "likely right" only when three independent v3 runs with the SAME prompt agree on definedBy AND
schema (score_vs_udb.norm, order inside anyOf/allOf ignored) and the reviewer role has no warning on it (agents.reviewer.review_draft
with no sheet flags: verdict accept = no convention, anyOf or empty-schema warning).

  1. Measure the rule on held-out first (75 rows, benchmark config: v3, siblings excluded, no unseen file as an example). Run 1 is the
     saved answer in data/saved_claude_answers_desc_only/v3_siblingex_nopost/; runs 2 and 3 are new calls with the identical prompt,
     saved in data/saved_claude_answers_triage/heldout_run2|3/. Precision = both right among rows marked likely right. Totals only.
  2. The 37 Candidates drafts: run 1 = data/saved_claude_answers_candidates/v3_siblingex/ (the published drafts), runs 2 and 3 with the
     identical prompt (candidates_ai_drafts.py) in data/saved_claude_answers_candidates/v3_siblingex_run2|3/.

    python scripts/candidates_triage.py --gt ../ground_truth.json --udb ../riscv-unified-db --xlsx ../SHEET.xlsx --llm cli [--phase heldout] [--dry-run 4]
Writes results/CANDIDATES_SHORTLIST.md and <out>/triage.json.
"""
import argparse, collections, concurrent.futures as cf, json, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
import llm_structurer as L
import llm_backend as LB
import benchmark_description_only as B
import candidates_ai_drafts as C
from agents.reviewer import derive_conventions, load_params, review_draft
from benchmark_groundtruth import build_rows, load_heldout
from paths import HELDOUT_NAMES
from score_vs_udb import norm

REPO = Path(__file__).resolve().parent.parent
HO_RUN1 = REPO / "data" / "saved_claude_answers_desc_only" / "v3_siblingex_nopost"
HO_RUNS = REPO / "data" / "saved_claude_answers_triage"
CAND_RUN1 = C.SAVED
UNSEEN = REPO / "data" / "unseen_names.txt"


def agree(answers):
    """All runs answered and give the same definedBy and the same schema."""
    if any(a is None for a in answers):
        return False
    return len({json.dumps(norm(a["definedBy"]), sort_keys=True) for a in answers}) == 1 and \
        len({json.dumps(norm(a["schema"]), sort_keys=True) for a in answers}) == 1


def warning(name, ans, conv):
    """The reviewer's reasons when it would not accept this draft (no sheet flags; nothing to compare with), else []."""
    if ans is None:
        return ["no answer"]
    v, reasons = review_draft(name, {"schema": ans["schema"], "definedBy": ans["definedBy"]}, [], conv, None)
    return [] if v == "accept" else reasons


def three(mode, backend, name, system, user, validator, run1_dir, runs_dir, save):
    """[run1, run2, run3] answers (None where missing or failed) and the metering infos of the new calls."""
    out, infos = [], []
    r1, _, _ = L.ask("cached", name, system, user, validator, run1_dir)
    out.append(r1)
    for k in (2, 3):
        try:
            r, _, info = L.ask(mode, name, system, user, validator, Path(f"{runs_dir}_run{k}"), backend, save=save)
        except SystemExit:
            raise
        except Exception as e:
            r, info = None, {"src": "failed", "error": str(e)[:200]}
        out.append(r)
        infos.append(info)
    return out, infos


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gt", required=True); ap.add_argument("--udb", required=True); ap.add_argument("--xlsx", required=True)
    ap.add_argument("-o", "--out", default=str(REPO / "results" / "run_2026-11-10" / "candidates_triage"))
    ap.add_argument("--shortlist", default=str(REPO / "results" / "CANDIDATES_SHORTLIST.md"))
    ap.add_argument("--phase", choices=["all", "heldout", "candidates"], default="all")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--workers", type=int, default=None)
    LB.add_arguments(ap, default="cached", effort_default="high")
    a = ap.parse_args()
    LB.configure(a, "high")
    a.workers = a.workers or LB.settings("cli")["max_workers"]
    a.llm, why = LB.choose(a.llm, saved_dirs=[HO_RUNS / "heldout_run2"])
    if a.llm == "off":
        sys.exit("No Claude backend.")
    udb = Path(a.udb); param_dir, schema_dir, ext_dir = udb / "spec/std/isa/param", udb / "spec/schemas", udb / "spec/std/isa/ext"
    validator = g.get_validator(schema_dir)
    ext_list = ", ".join(sorted(g.load_known_extensions(schema_dir, ext_dir) or []))
    L.use_prompt_version("v3")
    system_base = L.load_prompt("v3")
    backend = None if a.llm == "cached" else LB.make(a.llm)
    held = load_heldout(HELDOUT_NAMES)
    unseen = {ln.strip() for ln in UNSEEN.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
    files = B._udb_files(param_dir)
    conv = derive_conventions(load_params(param_dir))
    commit = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h %ad", "--date=short"], capture_output=True, text=True).stdout.strip()
    meter, t0 = LB.Meter(), time.time()
    out = Path(a.out); report = {"udb_commit": commit, "llm": a.llm}

    if a.phase in ("all", "heldout"):
        # the benchmark's held-out rows and prompt (benchmark_description_only.run with --exclude-family sibling --pool-exclude unseen)
        rows = [(r[2], r[3], y) for r, y, _ in build_rows(json.load(open(a.gt, encoding="utf-8"))["parameters"], param_dir) if r[2] in held]
        pool = B.retrieval_pool(files, held | unseen)
        retr = B.Retriever(pool)
        if a.dry_run:
            rows = rows[:a.dry_run]

        def one_ho(r):
            n, d, real = r
            top, _ = B.examples_for(retr, pool, n, d, a.k, held | unseen, "sibling")
            assert n not in [x for x, _, _ in top] and not ({x for x, _, _ in top} & (held | unseen))
            system, user = B.retrieval_prompt(system_base, ext_list, top, n, d)
            ans, infos = three(a.llm, backend, n, system, user, validator, HO_RUN1, HO_RUNS / "heldout", not a.dry_run)
            return n, real, ans, infos
        res = []
        with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
            for n, real, ans, infos in ex.map(one_ho, rows):
                for i in infos:
                    meter.add(i)
                res.append((n, real, ans))
        if a.dry_run:
            LB.dry_run_report(meter, len(rows), 75 + 37, time.time() - t0, a.workers, "rows (2 new calls each)")
            return
        right = lambda ans, real: ans is not None and norm(ans["definedBy"]) == norm(real.get("definedBy")) and norm(ans["schema"]) == norm(real.get("schema"))
        likely = [(n, real, ans) for n, real, ans in res if agree(ans) and not warning(n, ans[0], conv)]
        rest = [(n, real, ans) for n, real, ans in res if (n, real, ans) not in likely]
        report["heldout"] = {"rows": len(res), "answered_all_3": sum(all(x is not None for x in ans) for _, _, ans in res),
                             "run_both_right": [sum(right(ans[k], real) for _, real, ans in res) for k in range(3)],
                             "all_3_agree": sum(agree(ans) for _, _, ans in res),
                             "likely_right": len(likely), "likely_right_both_right": sum(right(ans[0], real) for _, real, ans in likely),
                             "other": len(rest), "other_both_right": sum(right(ans[0], real) for _, real, ans in rest)}
        h = report["heldout"]
        print(f"TRIAGE held-out: run 1/2/3 both right {'/'.join(map(str, h['run_both_right']))} of {h['rows']}; all 3 agree {h['all_3_agree']}; "
              f"likely right {h['likely_right']} ({h['likely_right_both_right']} both right); other {h['other']} ({h['other_both_right']} both right)")

    if a.phase in ("all", "candidates"):
        picked, rows, skipped = C.select_rows(a.xlsx)
        pool = B.retrieval_pool(files, held)                   # exactly candidates_ai_drafts.py's pool and examples
        retr = B.Retriever(pool)
        if a.dry_run:
            rows = rows[:a.dry_run]

        def one_c(r):
            n = r["name"]
            top, _ = B.examples_for(retr, pool, n, r["concept"], a.k, held, "sibling")
            system, user = B.retrieval_prompt(system_base, ext_list, top, n, r["concept"])
            ans, infos = three(a.llm, backend, n, system, user, validator, CAND_RUN1, CAND_RUN1, not a.dry_run)
            return r, ans, infos
        res = []
        with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
            for r, ans, infos in ex.map(one_c, rows):
                for i in infos:
                    meter.add(i)
                res.append((r, ans))
        if a.dry_run:
            LB.dry_run_report(meter, len(rows), 75 + 37, time.time() - t0, a.workers, "rows (2 new calls each)")
            return
        cand = []
        for r, ans in sorted(res, key=lambda x: x[0]["name"]):
            w = warning(r["name"], ans[0], conv)
            ag = agree(ans)
            cand.append({"name": r["name"], "candidates_id": r["id"], "likely_right": ag and not w, "all_3_agree": ag, "reviewer_warning": w,
                         "definedBy": [x and x["definedBy"] for x in ans], "schema": [x and x["schema"] for x in ans]})
        report["candidates"] = cand

    out.mkdir(parents=True, exist_ok=True)
    old = json.loads((out / "triage.json").read_text(encoding="utf-8")) if (out / "triage.json").exists() else {}
    old.update(report)
    old["llm_backend"] = LB.manifest_block(a.llm, why, meter, "v3 x3 (siblings excluded)")
    (out / "triage.json").write_text(json.dumps(old, indent=1, default=str), encoding="utf-8")
    report = old
    if "heldout" in report and "candidates" in report:
        h, cand = report["heldout"], report["candidates"]
        pct = lambda x, n: f"{x}/{n} ({100 * x // n}%)" if n else "0/0"
        S = ["# Candidates shortlist: AI drafts marked \"likely right\"", "",
             "Rule (fixed before any run): three v3 runs with the same prompt (siblings excluded) agree on definedBy and schema, and the reviewer "
             "role has no warning (no convention, anyOf or empty-schema warning). Everything here is still an AI draft for human review.", "",
             f"## The rule on held-out first (UDB {report['udb_commit']}, 75 rows, no unseen file as an example; totals only)", "",
             f"- Both right in a single run: run 1 {h['run_both_right'][0]}/{h['rows']}, run 2 {h['run_both_right'][1]}/{h['rows']}, run 3 {h['run_both_right'][2]}/{h['rows']}.",
             f"- All 3 runs agree on both fields: {h['all_3_agree']}/{h['rows']}.",
             f"- Marked likely right: {h['likely_right']}/{h['rows']}; of these, both right (run 1): {pct(h['likely_right_both_right'], h['likely_right'])} = the rule's precision.",
             f"- Not marked: {h['other']}; of these, both right: {pct(h['other_both_right'], h['other'])}.",
             f"- So: a single run is both right for {pct(h['run_both_right'][0], h['rows'])}; among marked rows {pct(h['likely_right_both_right'], h['likely_right'])}. "
             "The rule is a weak filter: it removes the rows where the runs disagree (none of them was right on held-out) but still marks many wrong drafts, "
             "because three runs usually repeat the same mistake. \"Likely right\" means \"check these first\", not \"correct\".", "",
             f"## The 37 Candidates drafts ({sum(c['likely_right'] for c in cand)} likely right, {sum(c['all_3_agree'] for c in cand)} with all 3 runs agreeing)", "",
             "| name | Candidates id | likely right | all 3 agree | reviewer warning | definedBy (run 1) | schema (run 1) |", "|---|---|---|---|---|---|---|"]
        for c in sorted(cand, key=lambda c: (not c["likely_right"], not c["all_3_agree"], c["name"])):
            S.append(f"| {c['name']} | {c['candidates_id']} | {'yes' if c['likely_right'] else 'no'} | {'yes' if c['all_3_agree'] else 'no'} | "
                     f"{'; '.join(c['reviewer_warning'])[:160] or '-'} | `{json.dumps(c['definedBy'][0])[:90]}` | `{json.dumps(c['schema'][0])[:70]}` |")
        runs = [json.load(open(f, encoding="utf-8")).get("_meta", {}) for f in list(HO_RUNS.glob("heldout_run*/*.json")) + list(CAND_RUN1.parent.glob(CAND_RUN1.name + "_run*/*.json"))]
        S += ["", f"Runs: held-out answers in data/saved_claude_answers_triage/, Candidates runs 2 and 3 in data/saved_claude_answers_candidates/v3_siblingex_run2|3/. "
              f"Runs 2 and 3: {len(runs)} saved answers, reported cost when made ${round(sum(m.get('cost_usd') or 0 for m in runs), 2)} (claude -p, notional under a subscription). Details: {out.relative_to(REPO) if REPO in out.parents else out}/triage.json."]
        Path(a.shortlist).write_text("\n".join(S) + "\n", encoding="utf-8")
        print(f"TRIAGE candidates: {sum(c['likely_right'] for c in cand)} likely right of {len(cand)} (all 3 agree {sum(c['all_3_agree'] for c in cand)})")
        print(f"Shortlist: {a.shortlist}")


if __name__ == "__main__":
    main()
