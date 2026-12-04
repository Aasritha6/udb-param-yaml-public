#!/usr/bin/env python3
"""
Benchmark: name + description ONLY (no Legal Values, no Conditions) -> schema and definedBy, for the 225 benchmark parameters
(every ground_truth.json parameter still in UDB), scored against the real files, dev and held-out separately (data/heldout_names.txt).

    python scripts/benchmark_description_only.py --gt ../ground_truth.json --udb ../riscv-unified-db -o out/desc_only \
        --methods rules,v1,v2 --llm cli [--effort high] [--sample 10] [--dry-run 5] [--workers 4] [--log-results --note "..."]

Methods:
  rules  the reader with empty Legal Values and Conditions (the floor: empty schema, extension I).
  v1     the sheet prompt (prompts/v1) with its fixed feature examples; held-out files and the parameter itself never shown.
  v2     prompts/v2 + the k real UDB files most similar by TF-IDF of name + description, chosen from OTHER parameter files:
         never the parameter itself and never a held-out file. Plus the list of real UDB extension names.
--llm cached (replay, the default; no key, no call) | api (ANTHROPIC_API_KEY) | cli (Claude Code login) | auto (llm_backend.py). Answers are saved per prompt in
data/saved_claude_answers_desc_only/<v1|v2>/ (same files and validation as llm_structurer.py), so --llm cached replays them.
--sample N: only N dev parameters (every k-th dev name by sorted order), for a quick look before a full run.
The report gives held-out TOTALS only; per-parameter details are written for dev rows only (BENCHMARK.md rules).
"""
import argparse, collections, concurrent.futures as cf, datetime, json, math, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

import openpyxl
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_udb_yaml_from_sheet as g
import llm_structurer as L
import llm_backend as LB
from benchmark_groundtruth import build_rows, load_heldout, HDR
from score_vs_udb import norm
from paths import HELDOUT_NAMES

REPO = Path(__file__).resolve().parent.parent
ANSWERS = REPO / "data" / "saved_claude_answers_desc_only"


# ---------------------------------------------------------------- TF-IDF retrieval (no extra packages)

def _tokens(name, desc):
    words = [w for w in name.lower().split("_") if w]
    words += re.findall(r"[a-z][a-z0-9]+", (desc or "").lower())
    return words


class Retriever:
    """TF-IDF over name + description of a pool of real UDB parameter files; cosine similarity."""
    def __init__(self, files):
        self.docs = files                                     # [(name, yaml dict)]
        toks = [_tokens(n, y.get("description")) for n, y in files]
        df = collections.Counter(t for ts in toks for t in set(ts))
        n = len(files)
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}
        self.vecs = [self._vec(ts) for ts in toks]

    def _vec(self, ts):
        tf = collections.Counter(ts)
        v = {t: c * self.idf.get(t, 0.0) for t, c in tf.items()}
        s = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / s for t, x in v.items()}

    def top(self, name, desc, k, exclude):
        q = self._vec(_tokens(name, desc))
        scored = [(sum(q.get(t, 0) * x for t, x in v.items()), n, y) for (n, y), v in zip(self.docs, self.vecs) if n not in exclude]
        scored.sort(key=lambda s: (-s[0], s[1]))
        return [(n, y, round(sc, 3)) for sc, n, y in scored[:k]]


CONTEXT_PROMPTS = {"v4"}              # prompts that get context_v4's context (rule text, CSR fields of similar parameters, extension summary)
HINT_PROMPTS = {"v3csr": "v3"}       # prompt -> base prompt: the base's system prompt plus csr_hint's line in the user turn (D8)
NO_LLM = {"rules", "csr"}            # csr: the CSR hint as a rule on its own (definedBy only; schema stays the rules')


def csr_hint_line(h, used):
    """The user-turn hint of prompt v3csr. Wording chosen on dev failures only."""
    one = len(used) == 1
    return (f"CSR hint (deterministic, from UDB's CSR files before 2026-07-01): the description names {', '.join(used)}; "
            f"{'that CSR is' if one else 'those CSRs are'} defined by {json.dumps(h)}. A parameter about a field of a CSR is usually defined "
            "by the CSR's extension, plus the extension that owns the field when there is one (for example F for mstatus.FS).\n")


def family(name):
    """Family key: the name with its digits removed (HPM_COUNTER3_WIDTH -> HPM_COUNTER_WIDTH, SV39_TRANSLATION -> SV_TRANSLATION).
    Letter-only siblings (MUTABLE_MISA_A, MUTABLE_MISA_B) are NOT one family by this rule."""
    return re.sub(r"\d+", "", name)


def sibling(a, b):
    """Same digit-family, or the same number (at least 2) of name parts with exactly one part different (MUTABLE_MISA_A / MUTABLE_MISA_B).
    One-part names are siblings only by digit-family: VLEN and MXLEN are not siblings (before 2026-11-07 any two one-part names were)."""
    if family(a) == family(b):
        return True
    x, y = a.split("_"), b.split("_")
    return len(x) == len(y) >= 2 and sum(i != j for i, j in zip(x, y)) == 1


def retrieval_pool(udb_files, held):
    """The files examples may come from: every real UDB parameter file except the held-out ones."""
    return [(n, y) for n, y in udb_files if n not in held]


def examples_for(retriever, pool, n, desc, k, held, mode="none"):
    """(top-k examples, excluded-mode changed them?). Never the parameter itself, never a held-out file; in mode digits/sibling never a
    parameter of the same family. When the exclusion leaves the top-k unchanged, the normal examples (and saved answer) are used."""
    top = retriever.top(n, desc, k, exclude={n} | set(held))
    if mode == "none":
        return top, False
    fam = {m for m, _ in pool if (family(m) == family(n) if mode == "digits" else sibling(m, n))}
    top_ex = retriever.top(n, desc, k, exclude={n} | set(held) | fam)
    changed = [x for x, _, _ in top_ex] != [x for x, _, _ in top]
    return (top_ex if changed else top), changed


def retrieval_prompt(system_base, ext_list, top, name, description):
    """(system, user) for prompts v2/v3: the prompt file, the real extension names, the retrieved examples; the user turn is name + description."""
    system = (system_base + "\n\nREAL UDB EXTENSIONS: " + ext_list + "\n\nMOST SIMILAR REAL UDB PARAMETERS (by name and description):\n"
              + "\n".join(_ex_json(y) for _, y, _ in top))
    return system, f"Parameter name: {name}\nDescription: {description}\n"


def _ex_json(y, desc_chars=300):
    d = " ".join(str(y.get("description") or "").split())
    return json.dumps({"name": y["name"], "description": d[:desc_chars] + ("..." if len(d) > desc_chars else ""),
                       "schema": y.get("schema"), "definedBy": y.get("definedBy")}, indent=1)


# ---------------------------------------------------------------- run

def _udb_files(param_dir):
    out = []
    for f in sorted(Path(param_dir).glob("*.yaml")):
        try:
            y = yaml.safe_load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if isinstance(y, dict) and y.get("name"):
            out.append((y["name"], y))
    return out


def _sample_dev(names, held, n):
    dev = sorted(x for x in names if x not in held)
    step = max(1, len(dev) // n)
    return dev[::step][:n]


def run(a):
    if (CONTEXT_PROMPTS | set(HINT_PROMPTS)) & set(a.methods.split(",")) and not a.pool_exclude:
        sys.exit("prompts v4 / v3csr: give --pool-exclude data/unseen_names.txt so no unseen file is ever shown")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    param_dir, schema_dir, ext_dir = Path(a.udb) / "spec/std/isa/param", Path(a.udb) / "spec/schemas", Path(a.udb) / "spec/std/isa/ext"
    gt = json.load(open(a.gt, encoding="utf-8"))["parameters"]
    rows = build_rows(gt, param_dir)
    held = load_heldout(HELDOUT_NAMES)
    if held is None:
        sys.exit(f"Missing {HELDOUT_NAMES}: the split is fixed and must be read from the file.")
    real = {r[2]: y for r, y, _ in rows}
    names = [r[2] for r, _, _ in rows]
    full_n = len(names)               # --dry-run estimates the whole set, also with --sample
    if a.sample:
        names = _sample_dev(names, held, a.sample)
    if a.split != "all":              # a batch: only dev or only held-out rows (answers are saved as usual, so a later full run reuses them)
        names = [n for n in names if (n in held) == (a.split == "held-out")]
    desc = {r[2]: r[3] for r, _, _ in rows}
    unseen = set()
    if a.param_names:                 # a test set of names (e.g. data/unseen_names.txt): name + description from the real file, split "unseen"
        names = [ln.strip() for ln in Path(a.param_names).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
        missing = [n for n in names if not (param_dir / f"{n}.yaml").exists()]
        if missing and not a.allow_missing:
            sys.exit(f"Not in {param_dir}: {missing} (renamed or removed in UDB since the set was made? --allow-missing drops them, "
                     "and the totals are then out of fewer rows)")
        if missing:
            print(f"UNSEEN SET: dropped {len(missing)} names no longer in this UDB checkout (renamed or removed upstream): {missing}")
            names = [n for n in names if n not in missing]
        real = {n: yaml.safe_load(open(param_dir / f"{n}.yaml", encoding="utf-8")) for n in names}
        desc = {n: " ".join(str(real[n].get("description") or "").split()) for n in names}
        unseen = set(names)
        full_n = len(names)
    if a.dry_run:                     # --dry-run N: N rows spread over the set, then the estimate for all of them
        names = sorted(names)[::max(1, len(names) // a.dry_run)][:a.dry_run]

    # the rows: name + description only
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"; ws.append(HDR)
    for n in names:
        ws.append([f"D{names.index(n) + 1:03d}", "Yes", n, desc[n], None, None, None, n])
    xlsx = out / "rows.xlsx"; wb.save(xlsx)
    known_exts = g.load_known_extensions(schema_dir, ext_dir)
    entries, skipped = g.read_sheet(xlsx, "Parms", {}, "Yes", known_exts, g.load_known_params(schema_dir))
    validator = g.get_validator(schema_dir)

    udb_files = _udb_files(param_dir)
    pool = retrieval_pool(udb_files, held)                                    # held-out files are never examples
    retriever = Retriever(pool)
    ext_list = ", ".join(sorted(known_exts or []))
    commit = subprocess.run(["git", "-C", str(a.udb), "log", "-1", "--format=%h %ad", "--date=short"], capture_output=True, text=True).stdout.strip()

    post = set()
    if a.pool_exclude:                # e.g. data/unseen_names.txt: these parameter files are never examples (nor named in v4 context)
        post = {ln.strip() for ln in Path(a.pool_exclude).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")}
        pool = retrieval_pool(udb_files, held | post)
        retriever = Retriever(pool)
    X = held | post                   # never an example
    ctx = csr_idx = None

    results, timing, meters, ctx_found = {}, {}, {}, {}
    for method in a.methods.split(","):
        t0 = time.time()
        answers, infos, shown = {}, {}, {}
        meters[method] = LB.Meter()
        with_ctx = method in CONTEXT_PROMPTS
        if with_ctx and ctx is None:
            import context_v4
            ctx = context_v4.Context(a.udb)
        hint_base = HINT_PROMPTS.get(method)
        if (hint_base or method == "csr") and csr_idx is None:
            import csr_hint
            csr_idx = csr_hint.load_index()
        if method == "csr":
            for e in entries:
                h, used = csr_hint.hint(desc[e["name"]], csr_idx)
                answers[e["name"]] = (({"schema": {}, "definedBy": h}, f"csr hint from {used}") if h else (None, "no csr hint"))
        if method not in NO_LLM:
            L.use_prompt_version(method)
            system_base = L.load_prompt(method)
            tag = "_unseen" if unseen else ""                      # test-set answers never mix with the benchmark's
            cache_base = ANSWERS / f"{method}{tag}"
            cache_ex = ANSWERS / f"{method}{tag}_{a.exclude_family}ex"
            # with --pool-exclude every configuration has its own folder; a prompt answered before (same key) is copied, not asked again
            cache_np = ANSWERS / (f"{method}{tag}" + (f"_{a.exclude_family}ex" if a.exclude_family != "none" else "") + "_nopost")
            same = [cache_base, cache_ex, ANSWERS / f"{method}{tag}_nopost"]
            if hint_base:                     # a row without a hint has the base prompt's exact prompt and key: reuse its answer
                same += [ANSWERS / str(p.name).replace(method, hint_base, 1) for p in (cache_np, ANSWERS / f"{method}{tag}_nopost")]
            backend = None if a.llm == "cached" else LB.make(a.llm)
            v1_default = L._example_block(param_dir, exclude=frozenset(X)) if method == "v1" else None   # X: held-out (+ --pool-exclude)

            def one(e):
                n = e["name"]
                if method == "v1":
                    ex = v1_default if f": {n}\n" not in v1_default else L._example_block(param_dir, exclude=frozenset(X | {n}))
                    system = system_base + "\n\n" + ex
                    raw = dict(e["_raw"], legal_values="", conditions="", tag=None)
                    cache = cache_base
                    user = L._user_prompt(raw, e)
                    ex_names = re.findall(r"^# [^:]+: (\S+)$", ex, re.M)
                else:
                    top, changed = examples_for(retriever, pool, n, desc[n], a.k, X, a.exclude_family)
                    cache = cache_np if post else (cache_ex if changed else cache_base)   # same examples -> same prompt -> reuse the saved answer
                    system, user = retrieval_prompt(system_base, ext_list, top, n, desc[n])
                    ex_names = [x for x, _, _ in top]
                    if hint_base:
                        h, used = csr_hint.hint(desc[n], csr_idx)
                        if h:
                            user += csr_hint_line(h, used)
                    if with_ctx:
                        banned = {n} | X | ({m for m, _ in udb_files if sibling(m, n)} if a.exclude_family == "sibling" else set())
                        block, found = ctx.block(n, ex_names, banned)
                        system += "\n\n" + block
                        ctx_found[n] = found
                assert n not in ex_names and not (set(ex_names) & X), (n, ex_names)   # never the answer, never held-out (or unseen)
                try:
                    res, note, info = L.ask(a.llm, n, system, user, validator, cache, backend, save=not a.dry_run,
                                            fallback_dirs=tuple(same) if post else ())
                except Exception as ex:          # a failed call (CLI error, usage limit) leaves this row unanswered; the run goes on
                    res, note, info = None, f"llm [call failed]: {str(ex)[:200]}", {"src": "failed"}
                return n, res, note, info, ex_names

            with cf.ThreadPoolExecutor(max_workers=a.workers) as pool_ex:
                for n, res, note, info, ex_names in pool_ex.map(one, entries):
                    answers[n], infos[n], shown[n] = (res, note), info, ex_names
                    meters[method].add(info)
            if a.dry_run:
                print(f"[{method}]", end=" ")
                LB.dry_run_report(meters[method], len(names), full_n, time.time() - t0, a.workers, "parameters")
                continue

        def llm_fn(raw, e):
            res, note = answers.get(e["name"], (None, "no answer"))
            return ({"schema": res["schema"], "definedBy": res["definedBy"]} if res else None), note
        prepared = g.prepare_entries(entries, list(skipped), llm_fn if method != "rules" else None, "always")   # csr: hint where found
        ydir = out / method / "yaml"
        if ydir.exists():
            shutil.rmtree(ydir)
        g.write_yaml_files(prepared, [], ydir)
        valid, err = g.validate_all(ydir, schema_dir)
        if valid is None:
            sys.exit(err)
        per = []
        for n in names:
            ours = yaml.safe_load(open(ydir / f"{n}.yaml", encoding="utf-8"))
            d_ok = norm(ours.get("definedBy")) == norm(real[n].get("definedBy"))
            s_ok = norm(ours.get("schema")) == norm(real[n].get("schema"))
            exn = shown.get(n) or []
            p = {"name": n, "split": "unseen" if n in unseen else "held-out" if n in held else "dev", "valid": valid.get(f"{n}.yaml", "missing") is None,
                 "family_example": any(family(x) == family(n) for x in exn), "sibling_example": any(sibling(x, n) for x in exn),
                 "leak": bool(set(exn) & ({n} | X)), "context": ctx_found.get(n) if with_ctx else None,
                 "definedBy_match": d_ok, "schema_match": s_ok, "answered": bool(answers.get(n, (None,))[0]) if method != "rules" else None}
            if p["split"] == "dev":
                p.update(ours_schema=ours.get("schema"), ours_definedBy=ours.get("definedBy"), examples=shown.get(n),
                         note=(answers.get(n) or (None, ""))[1][:300] if method != "rules" else "")
            per.append(p)
        fresh = [i for i in infos.values() if i.get("src") == "fresh"]
        timing[method] = {"wall_seconds": round(time.time() - t0, 1), "calls_made": len(fresh),
                          "calls_failed": sum(1 for i in infos.values() if i.get("src") == "failed"),
                          "mean_seconds_per_new_answer": round(sum(i.get("seconds", 0) for i in fresh) / len(fresh), 1) if fresh else None,
                          "cost_usd_reported": round(sum(i.get("cost_usd") or 0 for i in fresh), 4) if fresh else 0,
                          "models": sorted({str(i.get("model")) for i in fresh}) if fresh else []}
        results[method] = per
        print(f"[{method}] {timing[method]}", flush=True)

    if a.dry_run:
        return None

    def tot(ps):
        return {"n": len(ps), "valid": sum(p["valid"] for p in ps), "definedBy": sum(p["definedBy_match"] for p in ps),
                "schema": sum(p["schema_match"] for p in ps), "both": sum(p["definedBy_match"] and p["schema_match"] for p in ps),
                "answered": sum(1 for p in ps if p["answered"]),
                "with_family_example": sum(p["family_example"] for p in ps),
                "both_with_family_example": sum(p["family_example"] and p["definedBy_match"] and p["schema_match"] for p in ps),
                "with_sibling_example": sum(p["sibling_example"] for p in ps),
                "both_with_sibling_example": sum(p["sibling_example"] and p["definedBy_match"] and p["schema_match"] for p in ps),
                "examples_self_or_heldout": sum(p["leak"] for p in ps)}
    summary = {"udb_commit": commit, "llm": a.llm, "sample": a.sample, "names": names if a.sample else len(names), "k": a.k,
               "exclude_family": a.exclude_family, "methods": {},
               "llm_backend": {m: LB.manifest_block(a.llm, a.llm_reason, mt, prompt=m) for m, mt in meters.items()}}
    LB.write_manifest(out, summary["llm_backend"])
    for m, per in results.items():
        summary["methods"][m] = {"dev": tot([p for p in per if p["split"] == "dev"]), "held-out": tot([p for p in per if p["split"] == "held-out"]),
                                 "unseen": tot([p for p in per if p["split"] == "unseen"]),
                                 "timing": timing[m],
                                 "parameters": [p if p["split"] == "dev" else {"name": p["name"], "split": p["split"]} for p in per]}
    (out / "desc_only.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")

    pct = lambda x, n: f"{x}/{n} ({100 * x // n}%)" if n else "-"
    Lr = ["# Benchmark: name + description only (no Legal Values, no Conditions)", "",
          f"UDB {commit}. Claude backend: {a.llm}" + (f", effort {LB.EFFORT}" if a.llm == "cli" else "") + ". " + (f"SAMPLE: {len(names)} dev parameters only ({', '.join(names)})." if a.sample
                                                        else f"{len(names)} UNSEEN parameters from {a.param_names} (test set, totals only)." if unseen
                                                        else f"{len(names)} parameters (dev {sum(n not in held for n in names)}, held-out {sum(n in held for n in names)})."), "",
          "Each method sees only the name and the description. Examples shown to Claude never include the parameter itself or any held-out file.",
          "Held-out is reported as totals only. A low number here is expected: the description often does not say the legal values.", "",
          (f"Same-family examples EXCLUDED from retrieval (mode {a.exclude_family}: digits = same name after removing digits; sibling = digits "
           "or names differing in exactly one '_' part)." if a.exclude_family != "none" else ""),
          "| method | split | definedBy | schema | both | answered by Claude | rows with a same-family example / both among them | examples = self or held-out | new calls | mean s per new answer | wall s |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m, s in summary["methods"].items():
        t = s["timing"]
        for sp in ("dev", "held-out", "unseen"):
            x = s[sp]
            if x["n"]:
                Lr.append(f"| {m} | {sp} | {pct(x['definedBy'], x['n'])} | {pct(x['schema'], x['n'])} | {pct(x['both'], x['n'])} | "
                          f"{x['answered'] if m != 'rules' else '-'} | {x['with_family_example']} / {x['both_with_family_example']} | {x['examples_self_or_heldout']} | {t['calls_made']} | {t['mean_seconds_per_new_answer'] or '-'} | {t['wall_seconds']} |")
    Lr += ["", "Models: " + "; ".join(f"{m}: {', '.join(s['timing']['models']) or '-'}" for m, s in summary["methods"].items()),
           "Reported cost (CLI's total_cost_usd, notional under a subscription): " + "; ".join(f"{m}: {s['timing']['cost_usd_reported']}" for m, s in summary["methods"].items()),
           "", "Per dev parameter (ours, examples shown, note): desc_only.json."]
    (out / "DESC_ONLY_BENCHMARK.md").write_text("\n".join(Lr) + "\n", encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gt", required=True); ap.add_argument("--udb", required=True)
    ap.add_argument("-o", "--out", default="out/desc_only")
    ap.add_argument("--methods", default="rules,v1,v2")
    LB.add_arguments(ap, default="cached", effort_default="high")   # --llm, --dry-run N, --effort (published runs used effort high)
    ap.add_argument("--sample", type=int, default=0, help="only this many dev parameters (spread by sorted name)")
    ap.add_argument("--pool-exclude", default=None, help="names whose files are never retrieved as examples (e.g. data/unseen_names.txt); required "
                    "for v4. Answers in <prompt>[_unseen][_<mode>ex]_nopost/, reusing any identical earlier prompt")
    ap.add_argument("--split", choices=["all", "dev", "held-out"], default="all",
                    help="run only these benchmark rows (a batch); a later --split all run replays them from the saved answers")
    ap.add_argument("--k", type=int, default=6, help="v2: number of retrieved examples")
    ap.add_argument("--param-names", default=None, help="test set instead of ground_truth.json: one name per line (e.g. data/unseen_names.txt); "
                    "name + description from the real file, reported as split 'unseen' (totals only); answers in <prompt>_unseen*/")
    ap.add_argument("--allow-missing", action="store_true", help="with --param-names: drop names that are no longer in the UDB checkout (say so) instead of stopping")
    ap.add_argument("--exclude-family", choices=["none", "digits", "sibling"], default="none",
                    help="leakage check: never retrieve a parameter of the same family. digits = same name after removing digits; sibling = digits "
                         "or the names differ in exactly one '_' part. New answers in <prompt>_<mode>ex/ (a row whose examples do not change reuses its saved answer)")
    ap.add_argument("--workers", type=int, default=None, help="parallel calls (default: CLAUDE_MAX_WORKERS, else 4)")
    ap.add_argument("--log-results", action="store_true"); ap.add_argument("--note", default="")
    a = ap.parse_args()
    if (CONTEXT_PROMPTS | set(HINT_PROMPTS)) & set(a.methods.split(",")) and not a.pool_exclude:
        sys.exit("prompts v4 / v3csr: give --pool-exclude data/unseen_names.txt so no unseen file is ever shown")
    if a.param_names and not a.pool_exclude:     # else other test-set files are examples (87 of 88 unseen rows) and the leak count misses it
        sys.exit("--param-names: give --pool-exclude with the same file, so no other test-set file is ever an example")
    for need in (a.gt, Path(a.udb) / "spec/std/isa/param"):
        if not Path(need).exists():
            sys.exit(f"Missing input: {need}")
    LB.configure(a, "high")
    a.workers = a.workers or LB.settings("cli")["max_workers"]
    claude_methods = [m for m in a.methods.split(",") if m not in NO_LLM]
    if claude_methods:
        a.llm, a.llm_reason = LB.choose(a.llm, saved_dirs=[ANSWERS / m for m in claude_methods])
        if a.llm == "off":
            sys.exit("No Claude backend: set ANTHROPIC_API_KEY, install Claude Code, or use --llm cached (saved answers).")
    else:
        a.llm, a.llm_reason = "off", "rules only"
    s = run(a)
    if s is None:
        return
    for m, x in s["methods"].items():
        d, h = x["dev"], x["held-out"]
        print(f"DESC-ONLY {m}: dev definedBy {d['definedBy']}/{d['n']}, schema {d['schema']}/{d['n']}, both {d['both']}/{d['n']}"
              + (f"; held-out definedBy {h['definedBy']}/{h['n']}, schema {h['schema']}/{h['n']}, both {h['both']}/{h['n']}" if h["n"] else ""))
        print(f"DESC-ONLY {m} family: dev {d['with_family_example']} rows with a same-family example ({d['both_with_family_example']} both right), "
              f"{d['n'] - d['with_family_example']} without ({d['both'] - d['both_with_family_example']} both right); held-out {h['with_family_example']} "
              f"({h['both_with_family_example']}), {h['n'] - h['with_family_example']} ({h['both'] - h['both_with_family_example']}); "
              f"examples that are self or held-out: {d['examples_self_or_heldout'] + h['examples_self_or_heldout']}")
        print(f"DESC-ONLY {m} sibling: dev {d['with_sibling_example']} rows with a sibling example ({d['both_with_sibling_example']} both right), "
              f"{d['n'] - d['with_sibling_example']} without ({d['both'] - d['both_with_sibling_example']} both right); held-out {h['with_sibling_example']} "
              f"({h['both_with_sibling_example']}), {h['n'] - h['with_sibling_example']} ({h['both'] - h['both_with_sibling_example']})")
        u = x["unseen"]
        if u["n"]:
            print(f"DESC-ONLY {m} unseen: definedBy {u['definedBy']}/{u['n']}, schema {u['schema']}/{u['n']}, both {u['both']}/{u['n']}; "
                  f"{u['with_sibling_example']} rows with a sibling example ({u['both_with_sibling_example']} both right), "
                  f"{u['n'] - u['with_sibling_example']} without ({u['both'] - u['both_with_sibling_example']} both right); "
                  f"examples that are self or held-out: {u['examples_self_or_heldout']}")
    print(f"Report: {Path(a.out) / 'DESC_ONLY_BENCHMARK.md'}")
    if a.log_results:
        from agents.reporter import append_log, code_version, sha12
        for m, x in s["methods"].items():
            d, h, u = x["dev"], x["held-out"], x["unseen"]
            n = d["n"] + h["n"] + u["n"]
            append_log([datetime.date.today(), f"DESC-ONLY BENCHMARK (name + description only) {m}: " + (a.note or "-")
                        + f" [dev {d['definedBy']}/{d['schema']}/{d['both']} of {d['n']}; held-out {h['definedBy']}/{h['schema']}/{h['both']} of {h['n']}"
                        + (f"; unseen {u['definedBy']}/{u['schema']}/{u['both']} of {u['n']}" if u["n"] else "") + "]",
                        "off" if m == "rules" else f"{a.llm}, prompt {m}", f"ground_truth.json ({sha12(a.gt)}), {n} rows", s["udb_commit"], code_version(),
                        f"{d['definedBy'] + h['definedBy'] + u['definedBy']}/{n}", f"{d['schema'] + h['schema'] + u['schema']}/{n}",
                        f"{d['both'] + h['both'] + u['both']}/{n}", "-"])
        print("Logged.")


if __name__ == "__main__":
    main()
