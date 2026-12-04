#!/usr/bin/env python3
"""
Long-name proposals: Claude (prompt ln1) proposes a parameter's long_name from its name + description, with the k most similar real UDB
parameter files as examples (name, description, long_name). The same retrieval rules as the description-only benchmark (v3, siblings
excluded, no unseen file as an example):

  examples come only from real UDB files whose long_name is not TODO, never the parameter itself, never a held-out file
  (data/heldout_names.txt), never an unseen file (data/unseen_names.txt), never a sibling of the name (benchmark_description_only.sibling),
  and for the sheet rows never any name in the sheet's "Current UDB name" column.

    python scripts/long_name_proposals.py --gt ../ground_truth.json --udb ../riscv-unified-db --xlsx ../SHEET.xlsx \
        -o results/run_<date>/long_names --llm cli [--dry-run 10] [--split dev] [--log-results --note "..."]

Scored on dev / held-out / unseen rows whose real long_name is not TODO: exact match (ignoring case, spacing and a final period) and
token F1 (lower-case word overlap, mean over rows). Baseline "name": long_name = the parameter name, what the generator writes today.
Held-out and unseen are reported as totals only. Proposals for the sheet's Yes rows go to results/PROPOSED_LONG_NAMES.md for the
mentor to approve; nothing is written to the sheet or to the generated files (CLAUDE.md rule 5: never take long_name from UDB).
Answers: data/saved_claude_answers_long_name/ln1_<set>/ (--llm cached replays them).
"""
import argparse, collections, concurrent.futures as cf, datetime, json, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
import llm_structurer as L
import llm_backend as LB
import benchmark_description_only as B
from benchmark_groundtruth import build_rows, load_heldout
from paths import HELDOUT_NAMES

REPO = Path(__file__).resolve().parent.parent
ANSWERS = REPO / "data" / "saved_claude_answers_long_name"
PROMPT = "ln1"
UNSEEN = REPO / "data" / "unseen_names.txt"


def is_todo(ln):
    return not str(ln or "").strip() or str(ln).strip().upper().startswith("TODO")


def norm_ln(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().rstrip(".").strip().lower()


def words(s):
    return [w for w in re.split(r"[^a-z0-9]+", str(s or "").lower()) if w]


def token_f1(a, b):
    x, y = collections.Counter(words(a)), collections.Counter(words(b))
    common = sum((x & y).values())
    if not common:
        return 0.0
    p, r = common / sum(x.values()), common / sum(y.values())
    return 2 * p * r / (p + r)


def check(name, result, validator=None):
    """An answer is a JSON object with a one-line long_name that is not the parameter name itself."""
    if not isinstance(result, dict) or not isinstance(result.get("long_name"), str) or not result["long_name"].strip():
        return "answer must be a JSON object with a non-empty string 'long_name'"
    ln = result["long_name"].strip()
    if "\n" in ln or len(ln) > 120:
        return "long_name must be one line of at most 120 characters"
    if ln == name:
        return "long_name must not be the parameter name itself"
    return None


def ex_json(n, y, desc_chars=300):
    d = " ".join(str(y.get("description") or "").split())
    return json.dumps({"name": n, "description": d[:desc_chars] + ("..." if len(d) > desc_chars else ""), "long_name": y["long_name"]}, indent=1)


def prompt(system_base, top, name, desc):
    system = system_base + "\n\nMOST SIMILAR REAL UDB PARAMETERS (by name and description):\n" + "\n".join(ex_json(n, y) for n, y, _ in top)
    return system, f"Parameter name: {name}\nDescription: {desc}\n"


def sheet_rows(xlsx, udb):
    """[(name, description, current UDB name or None)] for the Yes rows, read by the generator's own reader (split rows included)."""
    from agents.reviewer import sheet_udb_map
    u = Path(udb) / "spec"
    entries, _ = g.read_sheet(xlsx, "Parms", {}, "Yes", g.load_known_extensions(u / "schemas", u / "std/isa/ext"), g.load_known_params(u / "schemas"))
    cur = sheet_udb_map(xlsx, "Parms")
    return [(e["name"], " ".join(str(e["description"] or "").split()), cur.get(e["name"])) for e in entries], set(cur.values())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gt", required=True); ap.add_argument("--udb", required=True); ap.add_argument("--xlsx", required=True)
    ap.add_argument("-o", "--out", default="out/long_names")
    ap.add_argument("--proposals", default=str(REPO / "results" / "PROPOSED_LONG_NAMES.md"))
    ap.add_argument("--split", choices=["all", "dev", "held-out", "unseen", "sheet"], default="all", help="only these rows (a batch)")
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--log-results", action="store_true"); ap.add_argument("--note", default="")
    LB.add_arguments(ap, default="cached", effort_default="high")
    a = ap.parse_args()
    LB.configure(a, "high")
    a.workers = a.workers or LB.settings("cli")["max_workers"]
    a.llm, why = LB.choose(a.llm, saved_dirs=[ANSWERS / f"{PROMPT}_bench"])
    if a.llm == "off":
        sys.exit("No Claude backend: use --llm cli / api, or --llm cached (saved answers).")

    udb = Path(a.udb); param_dir = udb / "spec/std/isa/param"
    files = dict(B._udb_files(param_dir))
    held = load_heldout(HELDOUT_NAMES)
    unseen = {ln.strip() for ln in UNSEEN.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
    srows, current = sheet_rows(a.xlsx, a.udb)
    pool = [(n, y) for n, y in files.items() if not is_todo(y.get("long_name")) and n not in held | unseen]
    retr = B.Retriever(pool)
    commit = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h %ad", "--date=short"], capture_output=True, text=True).stdout.strip()

    gt = json.load(open(a.gt, encoding="utf-8"))["parameters"]
    targets = []                                  # (set, name, description, real long_name or None)
    for r, y, _ in build_rows(gt, param_dir):
        targets.append(("held-out" if r[2] in held else "dev", r[2], r[3], y.get("long_name")))
    for n in sorted(unseen):
        y = files[n]
        targets.append(("unseen", n, " ".join(str(y.get("description") or "").split()), y.get("long_name")))
    for n, d, cur in srows:
        targets.append(("sheet", n, d, (files.get(cur) or {}).get("long_name") if cur else None))
    if a.split != "all":
        targets = [t for t in targets if t[0] == a.split]
    full_n = len(targets)
    if a.dry_run:
        targets = targets[::max(1, len(targets) // a.dry_run)][:a.dry_run]

    L.use_prompt_version(PROMPT)
    system_base = L.load_prompt(PROMPT)
    backend = None if a.llm == "cached" else LB.make(a.llm)
    meter, t0 = LB.Meter(), time.time()

    def one(t):
        s, n, d, real = t
        banned = {n} | held | unseen | (current if s == "sheet" else set())
        fam = {m for m, _ in pool if B.sibling(m, n)}
        top = retr.top(n, d, a.k, exclude=banned | fam)
        ex = [x for x, _, _ in top]
        assert not set(ex) & (banned | fam), (n, ex)          # never itself, held-out, unseen, a sibling (or a sheet row's UDB name)
        system, user = prompt(system_base, top, n, d)
        cache = ANSWERS / f"{PROMPT}_{'bench' if s in ('dev', 'held-out') else s}"
        try:
            res, note, info = L.ask(a.llm, n, system, user, None, cache, backend, save=not a.dry_run, check=check)
        except SystemExit:
            raise
        except Exception as e:
            res, note, info = None, f"call failed: {str(e)[:200]}", {"src": "failed"}
        return t, res, note, info, ex

    out_rows = []
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex_:
        for t, res, note, info, ex in ex_.map(one, targets):
            meter.add(info)
            out_rows.append((t, res, note, ex))
    if a.dry_run:
        LB.dry_run_report(meter, len(targets), full_n, time.time() - t0, a.workers, "parameters")
        return

    def score(rows, method):
        rs = [(t, res) for t, res, _, _ in rows if not is_todo(t[3])]
        got = [(t[1] if method == "name" else (res or {}).get("long_name", "")) for t, res in rs]
        return {"n": len(rs), "answered": sum(1 for _, res in rs if res), "exact": sum(norm_ln(x) == norm_ln(t[3]) for x, (t, _) in zip(got, rs)),
                "token_f1": round(sum(token_f1(x, t[3]) for x, (t, _) in zip(got, rs)) / len(rs), 3) if rs else None}
    summary = {"udb_commit": commit, "llm": a.llm, "prompt": PROMPT, "k": a.k, "sets": {}, "llm_backend": LB.manifest_block(a.llm, why, meter, PROMPT)}
    by = collections.defaultdict(list)
    for r in out_rows:
        by[r[0][0]].append(r)
    for s in ("dev", "held-out", "unseen", "sheet"):
        if by[s]:
            summary["sets"][s] = {"rows": len(by[s]), "ln1": score(by[s], "ln1"), "name": score(by[s], "name")}
    summary["dev_rows"] = [{"name": t[1], "real": t[3], "proposed": (res or {}).get("long_name"), "examples": ex,
                            "exact": norm_ln((res or {}).get("long_name")) == norm_ln(t[3]), "token_f1": round(token_f1((res or {}).get("long_name"), t[3]), 3)}
                           for t, res, _, ex in by["dev"] if not is_todo(t[3])]
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "long_names.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    LB.write_manifest(out, summary["llm_backend"])

    Lr = ["# Long-name proposals: scores", "", f"UDB {commit}. Claude backend {a.llm}, prompt {PROMPT}, k {a.k}. Examples: real UDB files with a real "
          "long_name, never the parameter itself, a held-out file, an unseen file or a sibling (and for sheet rows no 'Current UDB name').",
          "Scored only where the real long_name is not TODO. exact = equal ignoring case, spacing and a final period; token F1 = mean word overlap.",
          "Baseline 'name' = long_name is the parameter name (what the generator writes today). Held-out and unseen: totals only.", "",
          "| set | rows | scored (real long_name not TODO) | ln1 exact | ln1 token F1 | name exact | name token F1 |", "|---|---|---|---|---|---|---|"]
    for s, x in summary["sets"].items():
        Lr.append(f"| {s} | {x['rows']} | {x['ln1']['n']} | {x['ln1']['exact']}/{x['ln1']['n']} | {x['ln1']['token_f1']} | "
                  f"{x['name']['exact']}/{x['name']['n']} | {x['name']['token_f1']} |")
    u = meter.summary()
    saved = [json.load(open(f, encoding="utf-8")).get("_meta", {}) for f in ANSWERS.glob(f"{PROMPT}_*/*.json")]
    Lr += ["", f"This run: new calls {u['new_calls']}, failed {u['failed_calls']}. All saved answers: {len(saved)}, reported cost when they were made "
           f"${round(sum(m.get('cost_usd') or 0 for m in saved), 2)} (claude -p total_cost_usd, notional under a subscription).",
           "", "Per dev row (real, proposed, examples): long_names.json."]
    (out / "LONG_NAMES.md").write_text("\n".join(Lr) + "\n", encoding="utf-8")

    if by["sheet"] and a.split in ("all", "sheet"):
        P = ["# Proposed long names for the sheet's Yes rows (FOR APPROVAL)", "",
             "Nothing here is in the sheet or in the generated files: they still use the parameter name as long_name (CLAUDE.md rule 5). "
             "Each proposal was written by Claude (prompt ln1) from the row's name and the sheet's Description cell only, with similar real UDB "
             "parameters as style examples (never the row's own UDB file, a sibling, a held-out or an unseen file, or any 'Current UDB name').",
             f"Measured quality of this method (exact match / token F1, real long_name not TODO): " + "; ".join(
                 f"{s} {x['ln1']['exact']}/{x['ln1']['n']} / {x['ln1']['token_f1']}" for s, x in summary["sets"].items() if s != "sheet")
             + f" ({(out.resolve().relative_to(REPO) if REPO in out.resolve().parents else out).as_posix()}/LONG_NAMES.md). On the "
             + f"{summary['sets'].get('sheet', {}).get('ln1', {}).get('n', 0)} sheet rows whose UDB file has a real long_name: "
             + f"{summary['sets'].get('sheet', {}).get('ln1', {}).get('exact', 0)} exact.",
             "The 'UDB long_name' column is shown only so the reviewer can compare; it is never written to sheet output.", "",
             "| name | proposed long_name | confidence | UDB long_name (for comparison only) | approve? |", "|---|---|---|---|---|"]
        for t, res, note, ex in sorted(by["sheet"], key=lambda r: r[0][1]):
            real = " ".join(str(t[3]).split()) if t[3] and not is_todo(t[3]) else ("TODO in UDB" if t[3] else "-")
            P.append(f"| {t[1]} | {(res or {}).get('long_name', '(no answer: ' + note[:60] + ')')} | {(res or {}).get('confidence', '-')} | {real} | |")
        Path(a.proposals).write_text("\n".join(P) + "\n", encoding="utf-8")
        print(f"Proposals: {a.proposals}")
    for s, x in summary["sets"].items():
        print(f"LONG NAMES {s}: ln1 exact {x['ln1']['exact']}/{x['ln1']['n']}, token F1 {x['ln1']['token_f1']}; "
              f"name exact {x['name']['exact']}/{x['name']['n']}, token F1 {x['name']['token_f1']}")
    if a.log_results:
        from agents.reporter import append_log, code_version, sha12
        sets = summary["sets"]
        append_log([datetime.date.today(), "LONG NAMES ln1: " + (a.note or "-") + " [" + "; ".join(
            f"{s} exact {x['ln1']['exact']}/{x['ln1']['n']} F1 {x['ln1']['token_f1']}" for s, x in sets.items()) + "]",
            f"{a.llm}, prompt {PROMPT}", f"ground_truth.json ({sha12(a.gt)}) + unseen + sheet", commit, code_version(), "-", "-", "-", "-"])
        print("Logged.")


if __name__ == "__main__":
    main()
