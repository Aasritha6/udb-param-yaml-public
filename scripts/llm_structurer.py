#!/usr/bin/env python3
"""
The "Claude step". For each sheet row it turns the free-text Legal Values and
Conditions into a UDB `schema` and `definedBy`, then CHECKS the result against
UDB's own param_schema.json before accepting it.

Same shape as Ishaan's pipeline: prompt + real examples -> structured JSON ->
validate -> keep only what passes -> flag the rest for a human.

Backends (--llm off | cached | api | cli | auto, aliases claude = api, claude-cli = cli) live in llm_backend.py, shared by every
script that calls Claude; see its docstring and HOW_TO_RUN.md, "Choosing a Claude backend".

Every answer is cached in llm_cache/<NAME>.<hash>.json, so re-running the same
row costs nothing and gives the same answer.
"""
import hashlib, json, os, re, shutil, time
from pathlib import Path

import yaml

import llm_backend as LB

PROMPT_VERSION = "p1"
DEFAULT_MODEL = LB.DEFAULT_API_MODEL   # same model Ishaan's HOW_TO_RUN.md uses; override with CLAUDE_MODEL

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"   # udb-param-yaml/prompts
# The cache key of an answer includes this token; v1 keeps the token "p1" it had before the prompt moved to a file. The key also covers the UDB examples
# in the prompt, so a newer UDB checkout gives new keys: --llm claude then asks again, while --llm cached replays saved answers by row name.
_KEY_TOKEN = {"v1": "p1", "v3csr": "v3"}   # v3csr = v3 + a hint in the user turn: without a hint the prompt (and key) is v3's


def load_prompt(version="v1"):
    """System prompt text from prompts/<version>/system.md. Versions are kept side by side so their scores can be compared (results/RESULTS_LOG.md)."""
    p = PROMPTS_DIR / version / "system.md"
    if not p.is_file():
        raise SystemExit(f"Prompt version '{version}' not found: {p}. Versions: {sorted(d.name for d in PROMPTS_DIR.iterdir() if d.is_dir())}")
    return p.read_text(encoding="utf-8")


SYSTEM = load_prompt("v1")


VERSION = "v1"
# Prompt versions for the SHEET whose examples are retrieved per row (TF-IDF over name + text of real UDB files, the code of
# benchmark_description_only.py) instead of the fixed feature examples of v1.
RETRIEVAL_PROMPTS = {"v3_sheet"}


def use_prompt_version(version):
    """Switch the prompt used by make_structurer (and the version token in the cache key)."""
    global SYSTEM, PROMPT_VERSION, VERSION
    SYSTEM = load_prompt(version)
    PROMPT_VERSION = _KEY_TOKEN.get(version, version)
    VERSION = version


def _related(a, b):
    """Same parameter family, so one must not be an example for the other: benchmark_description_only.sibling (one name part differs,
    or the same digit family), or the same after dropping a leading privilege letter from the first part (SSTATEEN_JVT_TYPE and
    HSTATEEN_ENVCFG_TYPE -> STATEEN_*_TYPE; outside review 2026-12-01 found that pair as a v1 example)."""
    import benchmark_description_only as B
    if B.sibling(a, b):
        return True
    strip = lambda n: "_".join([re.sub(r"^(VS|M|S|H|U)(?=[A-Z]{3})", "", n.split("_")[0])] + n.split("_")[1:])
    return B.sibling(strip(a), strip(b))


def _retrieval(udb_param_dir, exclude, k=6):
    """For a retrieval prompt: (examples_for(raw) -> top-k [(name, yaml, score)], extension list). The pool is every real UDB parameter
    file except `exclude` (every 'Current UDB name' in the sheet); each row also excludes its own name. Never a file the row is scored against."""
    import benchmark_description_only as B
    import generate_udb_yaml_from_sheet as g
    exclude = frozenset(exclude)
    pool = [(n, y) for n, y in B._udb_files(udb_param_dir) if n not in exclude and not any(_related(n, x) for x in exclude)]
    retr = B.Retriever(pool)
    ext_list = ", ".join(sorted(g.load_known_extensions(ext_dir=Path(udb_param_dir).parent / "ext") or []))

    def examples(raw):
        text = " ".join(str(raw.get(c) or "") for c in ("description", "legal_values", "conditions"))
        banned = exclude | {raw["name"]}
        top = retr.top(raw["name"], text, k, exclude=banned)
        assert not ({n for n, _, _ in top} & banned), (raw["name"], [n for n, _, _ in top])   # never the scored file or the row itself
        return top
    return examples, ext_list


def _example_block(udb_param_dir, k=8, exclude=frozenset()):
    """Pick a few real UDB files that show each feature, as few-shot examples."""
    if not udb_param_dir or not Path(udb_param_dir).is_dir():
        return ""
    feats = {  # feature name -> test on the loaded yaml
        "param dependency": lambda y: "param" in json.dumps(y.get("definedBy")),
        "version constraint": lambda y: "version" in json.dumps(y.get("definedBy")),
        "anyOf extensions": lambda y: '"anyOf"' in json.dumps(y.get("definedBy")),
        "allOf extensions": lambda y: '"allOf"' in json.dumps(y.get("definedBy")) and "param" not in json.dumps(y.get("definedBy")),
        "integer range": lambda y: "minimum" in json.dumps(y.get("schema")),
        "enum": lambda y: '"enum"' in json.dumps(y.get("schema")),
        "boolean": lambda y: y.get("schema") == {"type": "boolean"},
        "single extension": lambda y: "name" in (y.get("definedBy") or {}).get("extension", {}) and len(y["definedBy"]) == 1,
    }
    chosen, seen = [], set()
    for f in sorted(Path(udb_param_dir).glob("*.yaml")):
        try:
            y = yaml.safe_load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if y.get("name") in exclude or any(_related(str(y.get("name")), x) for x in exclude):   # never the scored file, nor its family
            continue
        for fname, test in feats.items():
            if fname in seen:
                continue
            try:
                if test(y):
                    seen.add(fname)
                    chosen.append((fname, y))
                    break
            except Exception:
                pass
        if len(chosen) >= k:
            break
    out = ["REAL UDB EXAMPLES (for the output format only):"]
    for fname, y in chosen:
        out.append(f"# {fname}: {y['name']}\n" + json.dumps(
            {"schema": y.get("schema"), "definedBy": y.get("definedBy")}, indent=1))
    return "\n".join(out)


def _ext_names(baseline_entry):
    names = []
    for d in baseline_entry.get("impl-defs", []):
        names += [n for n in d.get("instances", []) if isinstance(n, str)]
    return names


def _user_prompt(raw, baseline):
    exts = _ext_names(baseline)
    hint = ""
    # only when the tag really resolved to a rule: a filled but unusable tag leaves the reader's fallback (extension I), which is not authoritative
    if raw.get("tag") and raw.get("tag_resolved") and exts:
        hint = f"Normative rule tag resolves to extension(s): {exts}  (authoritative)\n"
    return (
        f"Parameter name: {raw['name']}\n"
        f"Description: {raw['description']}\n"
        f"Legal Values (raw cell): {raw['legal_values']!r}\n"
        f"Conditions (raw cell): {raw['conditions']!r}\n"
        f"Normative Rule Tag: {raw['tag']!r}\n"
        f"{hint}"
        f"Baseline draft from the rule-based parser (may be wrong): "
        f"schema={json.dumps(baseline.get('json-schema'))}, extensions={exts}\n"
    )


def _parse_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def _check(name, result, validator):
    """Return an error string if the candidate is not a valid UDB param, else None."""
    if not isinstance(result, dict) or "schema" not in result or "definedBy" not in result:
        return "answer must be a JSON object with 'schema' and 'definedBy'"
    if validator is None:
        return None
    doc = {"$schema": "param_schema.json#", "kind": "parameter", "name": name, "long_name": name,
           "description": "x", "schema": result["schema"], "definedBy": result["definedBy"]}
    errs = list(validator.iter_errors(doc))
    return errs[0].message[:300] if errs else None


def make_backend(mode, effort=None):
    """Kept for older callers: the backend object from llm_backend (api / cli; aliases claude, claude-cli)."""
    return LB.make(mode, effort)


def _labels(meta):
    """Backend labels an answer may have been keyed with, from its own _meta (answers saved before 2026-11-07 do not store the label)."""
    meta = meta or {}
    if meta.get("label"):
        return [meta["label"]]
    m, e = meta.get("model"), meta.get("effort")
    if str(meta.get("backend")) in ("cli", "claude-cli"):
        return [f"claude-cli:{x}" + (f":effort-{e}" if e else "") for x in ("default", m) if x]
    return [x for x in (m, DEFAULT_MODEL) if x]


def cells_sha(raw):
    """Fingerprint of the question itself: the row's own cells (name, description, Legal Values, Conditions, tag). The retrieved examples and
    the rules' draft are not part of it: they change with the UDB commit and the code, while the question stays the same."""
    cells = [raw.get(k) for k in ("name", "description", "legal_values", "conditions", "tag")]
    return hashlib.sha1(json.dumps([None if c is None else " ".join(str(c).split()) for c in cells]).encode()).hexdigest()[:12]


def _key_matches(path, system, user):
    """Whether a saved answer's file key is this prompt's key under one of the backend labels its _meta allows."""
    try:
        labels = _labels(json.load(open(path, encoding="utf-8")).get("_meta"))
    except Exception:
        return False
    keys = {hashlib.sha1((PROMPT_VERSION + lb + system + user).encode()).hexdigest()[:10] for lb in labels}
    return Path(path).name.split(".")[-2] in keys


def _pick_by_key(name, saved, system, user):
    """--llm cached with several saved answers for one name: the one whose file key matches this prompt. File times are not used (a fresh
    clone does not keep them). Stops if no answer or more than one matches: replaying a guess would give unrepeatable numbers."""
    hits = []
    for p in saved:
        try:
            labels = _labels(json.load(open(p, encoding="utf-8")).get("_meta"))
        except Exception:
            labels = []
        keys = {hashlib.sha1((PROMPT_VERSION + lb + system + user).encode()).hexdigest()[:10] for lb in labels}
        if p.name.split(".")[-2] in keys:
            hits.append(p)
    if len(hits) != 1:
        raise SystemExit(f"--llm cached: {len(saved)} saved answers for {name} in {saved[0].parent} and {len(hits)} match this prompt's key "
                         f"({', '.join(p.name for p in saved)}). Keep one answer per name in a folder, or remove the stale ones.")
    return hits[0]


def ask(mode, name, system, user, validator, cache_dir, backend=None, key_system=None, save=True, fallback_dirs=(), check=None, strict=False, cells=None):
    """One answer for one parameter: cache lookup by key, else a call (with one retry carrying the validator's complaint), validated
    against param_schema.json, saved as <cache_dir>/<NAME>.<key>.json. mode cached: the saved answer for NAME (with several, the one whose key matches; else stop), no call.
    Returns (result dict or None, note, info). The same files are written by every backend, so --llm cached replays them.
    save=False (--dry-run): a new answer is used but not written, so a dry run never changes what --llm cached replays.
    check: another answer check (name, result, validator) -> error or None, for answers that are not schema + definedBy (long names).
    cells: cells_sha(raw) of the question; stored in the answer's _meta, and in strict mode compared instead of the whole prompt key.
    strict: in cached mode, replay a single saved answer only if it answers this question (same cells_sha; an answer without one: same key). The sheet route uses it: a sheet row's cells
    change between sheets, and an answer to the old cells must not be scored as an answer to the new ones (MXLEN, Oct 16 -> Nov sheet).
    Benchmarks keep the old behaviour (their question, a real UDB file's name and description, stays the same; only retrieved examples drift
    with the UDB commit, so their numbers are quoted with the commit they were made on)."""
    _check_ = check or _check
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    mode = LB.normalise(mode)
    if mode == "cached":
        saved = sorted(p for p in Path(cache_dir).glob(f"{name}.*.json") if not p.name.endswith(".meta.json"))
        if not saved:
            return None, "llm [cached]: no saved Claude answer for this row; rules draft kept", {}
        ks = system if key_system is None else key_system
        if len(saved) == 1:
            path = saved[0]
            meta = (json.load(open(path, encoding="utf-8")).get("_meta") or {}) if strict else {}
            same = (meta["cells_sha"] == cells) if (strict and cells and meta.get("cells_sha")) else (not strict or _key_matches(path, ks, user))
            if not same:
                # a saved answer is only replayed for the exact prompt it answered: if the row's cells (or the prompt) changed since, it is stale
                return None, (f"llm [cached, stale]: the saved answer {path.name} answers different cells (the row changed since it was saved); "
                              "not replayed, rules draft kept"), {}
        else:
            path = _pick_by_key(name, saved, ks, user)
        result = json.load(open(path, encoding="utf-8"))
        err = _check_(name, result, validator)
        if err:
            return None, f"llm [rejected]: the saved answer fails UDB schema validation ({err}); rules draft kept", {}
        return result, f"llm [{result.get('confidence', 'low')}, saved answer {path.name}]: {result.get('notes', '')}  -- CHECK against the spec", {"src": "saved"}
    backend = backend or make_backend(mode)
    # the API backend keeps its old key (PROMPT_VERSION + model + ...), so answers saved before this backend existed still hit
    key = hashlib.sha1((PROMPT_VERSION + backend.label + (system if key_system is None else key_system) + user).encode()).hexdigest()[:10]
    cpath = Path(cache_dir) / f"{name}.{key}.json"
    hit = next((Path(d) / cpath.name for d in fallback_dirs if (Path(d) / cpath.name).exists()), None) if not cpath.exists() else None
    if hit is not None and save:          # the same prompt (same key) was already answered in another folder: reuse it, no call
        shutil.copy(hit, cpath)
    elif hit is not None:
        cpath = hit
    if cpath.exists():
        result, src, info = json.load(open(cpath, encoding="utf-8")), "cached", {"src": "cached"}
    else:
        msgs = [{"role": "user", "content": user}]
        result, err, info, t0 = None, None, {}, time.time()
        tok, cost = {}, 0.0
        for attempt in range(2):          # one retry, with the validator's complaint
            text, info = backend(system, msgs)
            for k, v in (info.get("tokens") or {}).items():     # tokens and cost over both attempts
                tok[k] = tok.get(k, 0) + (v or 0)
            cost = None if cost is None or info.get("cost_usd") is None else cost + info["cost_usd"]
            try:
                result = _parse_json(text)
                err = _check_(name, result, validator)
            except Exception as ex:
                result, err = None, f"could not parse JSON: {ex}"
            if err is None:
                break
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"That is not valid: {err}\nReturn corrected JSON only."}]
        info = dict(info, src="fresh", seconds=round(time.time() - t0, 1), attempts=attempt + 1, tokens=tok,
                    cost_usd=round(cost, 6) if cost is not None else None)
        if err is not None:
            return None, f"llm [rejected]: Claude's answer failed UDB schema validation ({err}); kept deterministic draft", info
        if save:
            json.dump(dict(result, _meta={"backend": mode, "label": backend.label, **({"cells_sha": cells} if cells else {}),
                                          **{k: v for k, v in info.items() if k != "src"}}),
                      open(cpath, "w", encoding="utf-8"), indent=1)
        src = "fresh"
    err = _check_(name, result, validator)
    if err:
        return None, f"llm [rejected]: cached answer fails validation ({err}); kept deterministic draft", info
    return result, f"llm [{result.get('confidence', 'low')}, {src}, {backend.label}]: {result.get('notes', '')}  -- CHECK against the spec", info


def make_structurer(mode, udb_param_dir, cache_dir, validator, exclude=(), meter=None, limit=0):
    """exclude: UDB parameter names that must NOT appear as examples (for example every name in the
    sheet's 'Current UDB name' column), so the score is not inflated by showing Claude the answer.
    meter: an llm_backend.Meter that counts new calls, tokens and cost. limit: --dry-run N (only the first N rows are sent)."""
    mode = LB.normalise(mode)
    retrieval = VERSION in RETRIEVAL_PROMPTS
    if retrieval:
        import benchmark_description_only as B
        examples_for, ext_list = _retrieval(udb_param_dir, exclude)
    else:
        examples = _example_block(udb_param_dir, exclude=frozenset(exclude))
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    backend, seen = [None], [0]

    def structure(raw, baseline):
        seen[0] += 1
        if limit and seen[0] > limit:
            return None, "llm [dry run]: not sent"
        if mode != "cached" and backend[0] is None:
            backend[0] = make_backend(mode)
        if retrieval:
            top = examples_for(raw)
            system = B.retrieval_prompt(SYSTEM, ext_list, top, raw["name"], "")[0]
            key_system = system
        else:
            system, key_system = SYSTEM + "\n\n" + examples, SYSTEM + examples
        try:
            result, note, info = ask(mode, raw["name"], system, _user_prompt(raw, baseline), validator, cache_dir, backend[0], strict=True,
                                     cells=cells_sha(raw),
                                     key_system=key_system, save=not limit)
        except SystemExit:
            raise
        except Exception as ex:              # a failed call (usage limit, CLI error) keeps the rules' draft for this row; the run goes on
            result, note, info = None, f"llm [call failed]: {str(ex)[:200]}; rules draft kept", {"src": "failed"}
        if meter is not None:
            meter.add(info)
        if result is None:
            return None, note
        return {"schema": result["schema"], "definedBy": result["definedBy"]}, note

    return structure
