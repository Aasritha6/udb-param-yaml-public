#!/usr/bin/env python3
"""
AI agent writer: Claude writes `schema` and `definedBy` for each Yes row itself, under guards that stop it from using its memory of UDB or
guessing. The rules (generate_udb_yaml_from_sheet.py) stay as a cross-check, not the writer. Rules-only stays the default everywhere;
pipeline.py --writer agent uses this module. See docs/AGENT.md.

What the agent sees: the row's Description, Legal Values, Conditions and Normative Rule Tag text (plus the extension the tag resolves to),
the list of real UDB extension names and the list of real UDB parameter names. Not the Name or Current UDB name: the parameter is PARAM_<n>,
and its own name (and its UDB name) is replaced by PARAM_<n> inside the cells too. No real UDB parameter file content, ever.
Its own name, its UDB name and their families are also left out of the parameter-name list.

Every answer is checked by plain code (check_answer): UDB format, evidence quoted from the cells, real extension and parameter names named in
the cells, every schema value in the evidence, the logic words ("and", "any of", "or"/"not" next to a param condition, "but not",
"If X unimplemented ..."), the keep-or-flag cases (WARL codes, "2, 4, 8, ...", "subset of", "Copy (of ...)", versions), and the tag's extension.
A failed check is sent back (at most 3 tries); a field still failing is left empty and flagged "AI AGENT: no supported answer".
Cross-check: the agent's value is kept only if it passed every check AND the rules' field was empty or the extension-I fallback; every
difference is listed for a person.

    python scripts/agent_writer.py --xlsx SHEET_reviewed_DO_NOT_SEND.xlsx --udb ../riscv-unified-db -o out/agent              # --llm cached
    python scripts/agent_writer.py ... --llm cli --dry-run 3                         # 3 rows, real calls, prints outputs and cost, saves nothing
    python scripts/agent_writer.py ... --llm cli --max-cost 2                        # all rows; new answers saved in data/saved_agent_answers/
    python scripts/agent_writer.py --unseen data/unseen_names.txt --udb ../riscv-unified-db -o out/unseen [--show-name]   # memory test
"""
import argparse, contextlib, copy, datetime, hashlib, io, json, re, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate_udb_yaml_from_sheet as g          # noqa: E402
import llm_backend as LB                          # noqa: E402
from llm_structurer import cells_sha, _parse_json, _related   # noqa: E402
from paths import DATA, PROMPTS, RULE_DEFS        # noqa: E402
from score_vs_udb import norm                     # noqa: E402

PROMPT_VERSION = "agent_v2"          # the tool-using loop; agent_v1 (one prompt + repair) is kept and selectable
SAVED = DATA / "saved_agent_answers"
MAX_TRIES = 3
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_EFFORT = "medium"
FIELDS = ("schema", "definedBy")
NO_ANSWER = "AI AGENT: no supported answer"
_METER_LOCK = threading.Lock()
EST_OUT_TOKENS = 1500                  # output tokens assumed for a call's cost estimate before the first real call


# ------------------------------------------------------------------ what the agent sees

def hidden_names(raw_name, udb_name=None):
    """The spellings of the parameter's own name that must not reach the agent: the Name, its UDB name, the Name without a
    row-id suffix (MSECCFG_PMM_7 -> MSECCFG_PMM) and the CSR-field spelling (SSTATEEN0_JVT -> sstateen0.JVT)."""
    out = set()
    for n in (raw_name, udb_name):
        n = str(n or "").strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{2,}", n) or n.lower() == "unverified":
            continue
        out |= {n, n.replace("_", ".")}
        base = re.sub(r"_\d+$", "", n)
        if base != n and "_" in base:
            out |= {base, base.replace("_", ".")}
    return out


def mask(text, names, token):
    """text with every occurrence of every name replaced by token (case ignored; a name inside a longer word or tag is replaced too,
    so 'norm:mhartid_always_rd' does not give MHARTID away)."""
    if text is None:
        return None
    s = str(text)
    for n in sorted(names, key=len, reverse=True):
        s = re.sub(rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])", token, s, flags=re.I)
    return s


def clean(text):
    return " ".join(str(text).split()) if text is not None else ""


def visible_cells(raw, token, hide, tag_exts):
    """The cells shown to the agent (whitespace collapsed, own names masked). Evidence is checked against exactly these."""
    cells = {"Description": clean(mask(raw.get("description"), hide, token)),
             "Legal Values": clean(mask(raw.get("legal_values"), hide, token)),
             "Conditions": clean(mask(raw.get("conditions"), hide, token)),
             "Normative Rule Tag": clean(mask(raw.get("tag"), hide, token))}
    if tag_exts:
        cells["Normative Rule Tag resolves to extension"] = ", ".join(sorted(tag_exts))
    return cells


def allowed_params(known_params, hide):
    """Real UDB parameter names minus the parameter itself and its family (llm_structurer._related), so the list cannot name the answer."""
    hide_up = {h.upper() for h in hide if "." not in h}
    return sorted(p for p in (known_params or ()) if p not in hide_up and not any(_related(p, h) for h in hide_up))


def tool_user_prompt(token, cells):
    """The tool loop's first message: the cell names only (the agent reads them with read_cell)."""
    return (f"Parameter: {token}\nCells of this row: " + ", ".join(f"{k} ({'empty' if not v else str(len(v)) + ' characters'})"
                                                          for k, v in cells.items())
            + "\nRead the cells with read_cell, look up names with the tools, then submit.")


def system_prompt(known_exts, version=PROMPT_VERSION):
    return (PROMPTS / version / "system.md").read_text(encoding="utf-8") + \
        f"\nExtension names in UDB ({len(known_exts)}): " + ", ".join(sorted(known_exts)) + "\n"


def user_prompt(token, cells, params):
    lines = [f"Parameter: {token}"] + [f"{k}: {v if v else '(empty)'}" for k, v in cells.items()]
    if params is not None:
        lines += ["", f"UDB parameter names you may use in a param condition ({len(params)}): " + ", ".join(params)]
    else:
        lines += ["", "Use the tools to look up names, then submit."]
    return "\n".join(lines)


# ------------------------------------------------------------------ checks (plain code)

def _n(s):
    return " ".join(str(s).split()).casefold()


def _word(w, text):
    """w in text as a whole word or phrase ('rw' is not found inside 'otherwise')."""
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", text))


def _nums(text):
    """Every number a text states: decimal, hex, and a^b / a**b powers."""
    t = str(text)
    out = {int(x) for x in re.findall(r"(?<![\w.])-?\d+(?![\w.])", t)}
    out |= {int(x, 16) for x in re.findall(r"\b0x[0-9a-fA-F]+\b", t)}
    out |= {int(a) ** int(b) for a, b in re.findall(r"\b(\d+)\s*(?:\^|\*\*)\s*(\d+)\b", t) if int(b) < 70}
    return out


_BOOL_WORDS = re.compile(r"\b(booleans?|bool|true|false|yes|no)\b", re.I)
_INT_WORDS = re.compile(r"\d|\bint(eger)?\b|\bbits?\b|\brange\b", re.I)
_WARL = re.compile(r"\{([^{}]*\b(?:ro\d|rw)\b[^{}]*)\}", re.I)
_OPEN_SERIES = re.compile(r"(,\s*(\.\.\.|…|etc\.?)\s*|\.\.\.\s*)$", re.I)
_SCHEMA_KEYS = {"type", "enum", "minimum", "maximum", "items", "minItems", "maxItems", "uniqueItems", "$ref", "const"}
_PARAM_OPS = {"equal", "notEqual", "includes", "greaterThan", "lessThan", "greaterThanOrEqual", "lessThanOrEqual"}
_ALIAS = {"U": "U-mode", "S": "S-mode", "Sm": "M-mode"}


def _schema_values(s, out):
    """(numbers, strings, keys, types, refs) used anywhere in a schema."""
    if isinstance(s, dict):
        for k, v in s.items():
            out["keys"].add(k)
            if k == "type":
                out["types"].add(str(v))
            elif k == "$ref":
                out["refs"].add(str(v))
            elif k in ("enum",) and isinstance(v, list):
                for x in v:
                    (out["nums"] if isinstance(x, (int, float)) and not isinstance(x, bool) else out["strs"]).append(x)
            elif k == "const":
                (out["nums"] if isinstance(v, (int, float)) and not isinstance(v, bool) else out["strs"]).append(v)
            elif k in ("minimum", "maximum"):
                out["nums"].append(v)
            elif k in ("minItems", "maxItems"):
                out["sizes"].append(v)
            elif isinstance(v, (dict, list)):
                _schema_values(v, out)
    elif isinstance(s, list):
        for x in s:
            _schema_values(x, out)
    return out


def _walk_defined_by(d, exts, params, ops, neg=False, under=()):
    """Collect extension refs (name, version, negated?), param conditions (dict, combinators above it) and combinators used."""
    if isinstance(d, list):
        for x in d:
            _walk_defined_by(x, exts, params, ops, neg, under)
        return
    if not isinstance(d, dict):
        return
    for k, v in d.items():
        if k == "extension":
            _walk_defined_by(v, exts, params, ops, neg, under)
        elif k == "param":
            params.append((v, under))
        elif k == "name" and "param" not in under:
            exts.append((v, d.get("version"), neg, under))
        elif k in ("allOf", "anyOf", "oneOf", "noneOf", "not"):
            ops.append((k, v))
            _walk_defined_by(v, exts, params, ops, neg or k in ("noneOf", "not"), under + (k,))


def _negated(cond):
    """Extensions the Conditions text excludes ('S but not H', 'without X', 'X not implemented'); 'If X unimplemented then' is not one
    (the rules' own reading, generate_udb_yaml_from_sheet.parse_conditions_freetext)."""
    neg = set()
    for cl in re.split(r"[;,]", cond):
        if re.match(r"\s*if\b", cl, re.I):
            continue
        neg |= set(re.findall(r"(?i:\b(?:not|except|without|unless))\s+(?:the\s+|an?\s+)?([A-Z][A-Za-z0-9-]*)", cl))
        neg |= set(re.findall(r"\b([A-Z][A-Za-z0-9-]*)\s+(?:is\s+|are\s+)?(?i:not\s+(?:supported|implemented|present)|unimplemented)\b", cl))
    return {g.EXTENSION_ALIASES.get(x, x) for x in neg}


def _value_only_exts(cond):
    """'If X unimplemented then ... else if Y ...': the extensions after X only pick the value (rule 6). Returns (X, {Y...}) or (None, set())."""
    m = re.match(r"\s*if\s+(.+?)\s+(?:is\s+)?(?:unimplemented|not\s+implemented|not\s+supported)\s+then\b(.*)$", cond, re.I | re.S)
    if not m:
        return None, set()
    alias = lambda xs: {g.EXTENSION_ALIASES.get(x, x) for x in xs}
    x = alias(g._ext_tokens(m.group(1)))
    return (next(iter(x)) if len(x) == 1 else None), alias(g._ext_tokens(m.group(2))) - x


def _named(ext, text):
    """Whether the text names the extension (the name as a word, or U-mode / S-mode / M-mode for U / S / Sm)."""
    words = [ext] + ([_ALIAS[ext]] if ext in _ALIAS else [])
    return any(re.search(rf"(?<![A-Za-z0-9]){re.escape(w)}(?![A-Za-z0-9])", text) for w in words)


def check_answer(ans, C):
    """Errors per field for one answer: {"schema": [...], "definedBy": [...], "_": [...]} ('_' = the whole answer). Each error starts
    with its kind in brackets: [format] [evidence] [names] [values] [logic] [keep] [tag]. C: the row's check context (make_context)."""
    E = {"schema": [], "definedBy": [], "_": []}
    if not isinstance(ans, dict) or "schema" not in ans or "definedBy" not in ans:
        E["_"].append("[format] the answer must be one JSON object with the keys schema, definedBy, evidence, unsure, notes")
        return E
    ev = ans.get("evidence") if isinstance(ans.get("evidence"), dict) else {}
    cells = C["cells"]
    pool = [_n(v) for v in cells.values() if v]
    legal, cond = cells.get("Legal Values", ""), cells.get("Conditions", "")

    def quoted(field):
        q = ev.get(field)
        qs = q if isinstance(q, list) else [q]
        if not q or not all(isinstance(x, str) and x.strip() for x in qs):
            E[field].append(f"[evidence] no evidence for {field}: quote the cell text it comes from")
            return ""
        for x in qs:
            if not any(_n(x) in c for c in pool):
                E[field].append(f"[evidence] the {field} evidence '{x[:80]}' is not in the row's cells (copy it exactly)")
        return " ".join(qs)

    # ---- schema
    s = ans["schema"]
    if s is not None:
        evs = quoted("schema")
        if not isinstance(s, dict) or not s:
            E["schema"].append("[format] schema must be a JSON Schema object or null")
        else:
            if C.get("validator") is not None:
                errs = list(C["validator"].iter_errors(_doc(s, {"extension": {"name": "I"}})))
                if errs:
                    E["schema"].append(f"[format] not valid UDB format: {errs[0].message[:160]}")
            V = _schema_values(s, {"nums": [], "strs": [], "keys": set(), "types": set(), "refs": set(), "sizes": []})
            bad_keys = V["keys"] - _SCHEMA_KEYS
            if bad_keys:
                E["schema"].append(f"[values] keys {sorted(bad_keys)} have no source in the cells; use only type/enum/minimum/maximum/items/minItems/maxItems/uniqueItems/$ref")
            evn, nums = _n(evs), _nums(evs)
            for x in V["nums"]:
                if not (isinstance(x, (int, float)) and float(x).is_integer() and int(x) in nums):
                    E["schema"].append(f"[values] {x} is not in the schema evidence")
            evw = " ".join(re.sub(r"[-_/]", " ", evn).split())
            for x in V["strs"]:
                code_ok = any(_word(w, evw) for w, c in g._ENUM_WORDING.items() if c == x)
                if not (isinstance(x, str) and (_word(_n(x), evn) or code_ok)):
                    E["schema"].append(f"[values] '{x}' is not in the schema evidence")
            enum_len = max([len(v) for v in _find(s, "enum")] or [0])
            for x in V["sizes"]:
                if not (isinstance(x, int) and (x in nums or (enum_len and 1 <= x <= enum_len))):
                    E["schema"].append(f"[values] minItems/maxItems {x} is neither in the evidence nor the size of the listed set")
            for r in V["refs"]:
                bits = r.rsplit("/", 1)[-1]
                if not ((bits == "uint64" and re.search(r"\b(M?XLEN|64)[\s-]*bits?\b", evs, re.I))
                        or (bits == "uint32" and re.search(r"\b32[\s-]*bits?\b", evs, re.I))):
                    E["schema"].append(f"[values] {r} needs 'MXLEN bit' / '64-bit' (uint64) or '32-bit' (uint32) in the evidence")
            for t in V["types"]:
                if t == "boolean" and not (_BOOL_WORDS.search(evs) or _BOOL_WORDS.search(legal)):
                    E["schema"].append("[values] boolean: no cell says boolean / true / false / yes / no")
                elif t == "integer" and not (_INT_WORDS.search(evs) or V["nums"]):
                    E["schema"].append("[values] integer: the evidence states no number, width or range")
                elif t == "string" and not V["strs"]:
                    E["schema"].append("[values] a string type with no values listed is not supported by the cells")
                elif t == "array" and not (re.search(r"\barray\b|booleans", evs + " " + legal, re.I)
                                           or any(p in _n(legal + " " + cond) for p in g.SEVERAL_VALUES_PHRASES)):
                    E["schema"].append("[values] array: no cell says 'array' or a several-values phrase ('implementation support')")
                elif t not in ("boolean", "integer", "string", "array"):
                    E["schema"].append(f"[values] type {t} is not supported by the cells")
            # keep-or-flag cases
            w = _WARL.search(legal)
            if w:
                codes = sorted(_n(c).strip() for c in w.group(1).split(",") if c.strip())
                if not (s.get("type") == "string" and sorted(_n(x) for x in s.get("enum") or []) == codes):
                    E["schema"].append(f"[keep] Legal Values holds WARL codes {{{w.group(1)}}}: write them as a string enum exactly as written, or null")
            if _OPEN_SERIES.search(legal.strip()):
                E["schema"].append("[keep] the list in Legal Values ends with '...' and no last value: schema must be null (do not cut the list)")
            if re.search(r"\bsubset of\b", legal, re.I):
                E["schema"].append("[keep] 'subset of ...' gives no values: schema must be null")
            if re.search(r"\bcopy\b", legal, re.I) and not any("copy" in _n(x) for x in V["strs"]):
                E["schema"].append("[keep] Legal Values has a 'Copy (of ...)' option: keep it as written, or null")

    # ---- definedBy
    d = ans["definedBy"]
    if d is not None:
        evd = quoted("definedBy")
        if not isinstance(d, dict) or not d:
            E["definedBy"].append("[format] definedBy must be an object or null")
        else:
            if C.get("validator") is not None:
                errs = list(C["validator"].iter_errors(_doc({"type": "boolean"}, d)))
                if errs:
                    E["definedBy"].append(f"[format] not valid UDB format: {errs[0].message[:160]}")
            exts, params, ops = [], [], []
            _walk_defined_by(d, exts, params, ops)
            text = " ".join(cells.values())
            neg = _negated(cond)
            x_only, value_only = _value_only_exts(cond)
            pos = set()
            for name, ver, negated, under in exts:
                if name not in C["known_exts"]:
                    E["definedBy"].append(f"[names] '{name}' is not a UDB extension name")
                    continue
                if not _named(name, text):
                    E["definedBy"].append(f"[evidence] extension '{name}' is not named in any cell")
                if ver:
                    num = re.sub(r"(\.0)+$", "", re.sub(r"^[^\d]*", "", str(ver)))
                    if not num or num not in text:
                        E["definedBy"].append(f"[evidence] version '{ver}' is not stated in the cells")
                if negated:
                    if "none of" not in _n(cond):
                        E["definedBy"].append(f"[logic] '{name}' is written as an exclusion (noneOf/not); the cell does not say 'none of': leave it out and list it in unsure")
                else:
                    pos.add(name)
                    if name in neg:
                        E["definedBy"].append(f"[logic] the Conditions text excludes '{name}' ('not' / 'but not' / 'without'): leave it out and list it in unsure")
                    if name in value_only:
                        E["definedBy"].append(f"[logic] 'If {x_only} unimplemented then ... else if {name} ...': {name} only picks the value; the condition is {x_only}")
            for op, items in ops:
                n_ext = len(items) if isinstance(items, list) else 1
                if op == "anyOf" and n_ext > 1 and not re.search(r"\bany of\b|\bor\b|\beither\b|\bone of\b", cond, re.I):
                    E["definedBy"].append("[logic] anyOf, but the Conditions text says neither 'any of' nor 'or'")
                if op == "allOf" and n_ext > 1 and any("extension" not in (i or {}) and "param" not in (i or {}) for i in items) \
                        and re.search(r"\bany of\b", cond, re.I) and not re.search(r"\band\b", cond, re.I):
                    E["definedBy"].append("[logic] allOf of extensions, but the Conditions text says 'any of'")
            for pc, under in params:
                pname = (pc or {}).get("name")
                said = next((a for a, b in g.XLEN_ALIASES.items() if b == pname and re.search(rf"\b{a}\b", cond)), pname)
                if pname not in C["params"]:
                    E["definedBy"].append(f"[names] '{pname}' is not in the list of UDB parameter names you may use")
                    continue
                m = re.search(rf"(?<![A-Za-z0-9_]){re.escape(str(said))}(?![A-Za-z0-9_])", cond)
                if not m:
                    E["definedBy"].append(f"[evidence] the Conditions cell does not state a condition on {pname}")
                    continue
                clause = g._clause(cond, m.start())
                if g._OR_NOT.search(clause) or set(under) & {"anyOf", "oneOf", "noneOf", "not"}:
                    E["definedBy"].append(f"[logic] the clause '{clause.strip()[:80]}' has 'or' / '|' / 'not' / 'unless' / 'except': leave the {pname} condition out and list it in unsure")
                if re.match(r"\s*if\b", cond[:m.start()].rsplit(";", 1)[-1], re.I):
                    E["definedBy"].append(f"[logic] the {pname} comparison sits in an 'if ... then' clause: it limits the values, it is not a condition")
                ops_used = [k for k in pc if k in _PARAM_OPS]
                if len(ops_used) != 1:
                    E["definedBy"].append(f"[format] a param condition needs exactly one of {sorted(_PARAM_OPS)}")
                    continue
                val = pc[ops_used[0]]
                if str(val).lower() not in _n(clause):
                    E["definedBy"].append(f"[evidence] the value {val!r} for {pname} is not in the Conditions text")
                if pname in ("SXLEN", "UXLEN", "VSXLEN", "VUXLEN") and ops_used[0] == "equal":
                    E["definedBy"].append(f"[logic] {pname} is an array of supported values: use 'includes', not 'equal'")
                if pname == "MXLEN" and ops_used[0] == "includes":
                    E["definedBy"].append("[logic] MXLEN is one integer: use 'equal', not 'includes'")
            if C.get("tag_exts") and pos != set(C["tag_exts"]):
                E["definedBy"].append(f"[tag] the Normative Rule Tag resolves to {sorted(C['tag_exts'])}: use exactly that extension, not {sorted(pos)}")
    return E


def _find(x, key):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(x, list):
        for i in x:
            yield from _find(i, key)


def _doc(schema, defined_by):
    return {"$schema": "param_schema.json#", "kind": "parameter", "name": "PARAM_X", "long_name": "PARAM_X", "description": "x",
            "schema": schema, "definedBy": defined_by}


def repair_message(E):
    lines = [e for k in ("_",) + FIELDS for e in E[k]]
    return ("Your answer fails these checks:\n- " + "\n- ".join(lines) +
            "\nFix them using only the cells, or set the field to null and say why in \"unsure\". Return the JSON object only.")


# ------------------------------------------------------------------ the agent loop

class Budget:
    """--max-cost: a call is refused when the spent cost, the calls in flight and this call's estimate would pass the limit."""
    def __init__(self, max_usd, model):
        self.max, self.model, self.spent, self.held, self.lock, self.per_call = max_usd, model, 0.0, 0.0, threading.Lock(), []

    def estimate(self, system, user):
        if self.per_call:
            return max(self.per_call)
        p = LB.PRICES.get(self.model or "", (3.0, 15.0, None))
        return (len(system) + len(user)) / 3.5 * p[0] / 1e6 + EST_OUT_TOKENS * p[1] / 1e6

    def take(self, est):
        with self.lock:
            if self.max is not None and self.spent + self.held + est > self.max:
                return False
            self.held += est
            return True

    def done(self, est, cost):
        with self.lock:
            self.held -= est
            self.spent += cost or est
            self.per_call.append(cost or est)


def saved_path(save_dir, name, sha, version=PROMPT_VERSION):
    return Path(save_dir) / f"{name}.{sha}.{version}.json"


class _Session:
    """One row's conversation with Claude: the next reply comes from the saved file (cached: replayed in order, only for the same cells
    fingerprint and prompt version) or from a real call (budget, meter, tokens, cost). save() writes every reply of a real run."""
    def __init__(self, raw, C, mode, backend, save_dir, meter, budget, version, R):
        self.raw, self.C, self.mode, self.backend, self.save_dir, self.meter, self.budget = raw, C, mode, backend, save_dir, meter, budget
        self.version, self.R, self.replies, self.replay, self.ok = version, R, [], None, True
        if mode == "cached":
            p = saved_path(save_dir, raw["name"], R["cells_sha"], version)
            if not p.exists():
                others = sorted(x.name for x in Path(save_dir).glob(f"{raw['name']}.*.json")) if Path(save_dir).is_dir() else []
                R["note"] = ("no saved agent answer for these cells" + (f" (saved for other cells or another prompt: {', '.join(others)}; "
                                                                     "stale, not replayed)" if others else ""))
                self.ok = False
                return
            rec = json.load(open(p, encoding="utf-8"))
            assert rec["cells_sha"] == R["cells_sha"] and rec["prompt_version"] == version, p
            self.replay, R["model"] = rec["tries"], rec.get("model")

    def next(self, msgs):
        """The next reply text, or None (replay used up, budget reached, call failed: the reason is in R['note'])."""
        t, R = len(self.replies), self.R
        if self.replay is not None:
            if t >= len(self.replay):
                R["note"] = f"the saved answer has {len(self.replay)} replies; the checks now want another: not called in cached mode"
                return None
            text, info = self.replay[t]["reply"], {}
        else:
            est = self.budget.estimate(self.C["system"], "\n".join(m["content"] for m in msgs)) if self.budget else 0
            if self.budget and not self.budget.take(est):
                R["note"], R["stopped_by_budget"] = f"--max-cost reached before call {t + 1}: not called", True
                return None
            t0 = time.time()
            try:
                text, info = self.backend(self.C["system"], msgs)
            except Exception as ex:
                if self.budget:
                    self.budget.done(est, 0.0)
                R["note"] = f"call failed: {str(ex)[:200]}"
                if self.meter is not None:
                    with _METER_LOCK:
                        self.meter.add({"src": "failed"})
                return None
            info = dict(info, src="fresh", seconds=round(time.time() - t0, 1))
            if self.budget:
                self.budget.done(est, info.get("cost_usd"))
            if self.meter is not None:
                with _METER_LOCK:
                    self.meter.add(info)
            R["cost_usd"] += info.get("cost_usd") or 0
            for k, v in (info.get("tokens") or {}).items():
                R["tokens"][k] = R["tokens"].get(k, 0) + (v or 0)
            R["model"] = info.get("model")
        self.replies.append({"reply": text, "tokens": info.get("tokens"), "cost_usd": info.get("cost_usd"), "seconds": info.get("seconds"),
                             "message_sha": hashlib.sha1(msgs[-1]["content"].encode()).hexdigest()[:12]})
        return text

    def save(self, save, udb_commit):
        R = self.R
        R["replies"] = [x["reply"] for x in self.replies]
        if self.replay is None and self.replies and save:
            Path(self.save_dir).mkdir(parents=True, exist_ok=True)
            json.dump({"name": self.raw["name"], "cells_sha": R["cells_sha"], "prompt_version": self.version, "model": R.get("model"),
                       "backend": getattr(self.backend, "label", None), "time": datetime.datetime.now().isoformat(timespec="seconds"),
                       "udb_commit": udb_commit, "tokens": R["tokens"], "cost_usd": round(R["cost_usd"], 6), "tries": self.replies},
                      open(saved_path(self.save_dir, self.raw["name"], R["cells_sha"], self.version), "w", encoding="utf-8"), indent=1)


def _new_result(raw, C, mode):
    return {"name": raw["name"], "token": C["token"], "cells_sha": cells_sha(raw), "tries": 0, "turns": 0, "tool_calls": {},
            "values": {f: None for f in FIELDS}, "status": {f: "not run" for f in FIELDS}, "evidence": {}, "unsure": [], "notes": "",
            "errors": {}, "error_counts": {}, "replies": [], "src": mode, "cost_usd": 0.0, "tokens": {}}


def _count_errors(R, E):
    for k in ("_",) + FIELDS:
        for e in E[k]:
            kind = e.split("]")[0].strip("[")
            R["error_counts"][kind] = R["error_counts"].get(kind, 0) + 1


def _finish(R, ans, E):
    """Field status from the last checked answer: ok (passed), null (the agent left it empty), rejected (failed the checks)."""
    if E is None:
        return
    R["errors"] = {k: v for k, v in E.items() if v}
    ok = isinstance(ans, dict) and not E["_"]
    for f in FIELDS:
        R["status"][f] = ("ok" if ok and not E[f] and ans.get(f) is not None else "null" if ok and not E[f] else "rejected")
        if R["status"][f] == "ok":
            R["values"][f] = ans[f]
    if isinstance(ans, dict):
        ev = ans.get("evidence") if isinstance(ans.get("evidence"), dict) else {}
        R["evidence"] = {f: ev.get(f) for f in FIELDS if R["status"][f] == "ok"}
        u = ans.get("unsure") or []
        R["unsure"] = [str(x) for x in u] if isinstance(u, list) else [str(u)]
        R["notes"] = str(ans.get("notes") or "")


def _parse_check(text, C):
    try:
        ans = _parse_json(text)
        return ans, check_answer(ans, C)
    except Exception as ex:
        return None, {"schema": [], "definedBy": [], "_": [f"[format] the reply is not one JSON object ({str(ex)[:80]})"]}


TOOL_VERSIONS = {"agent_v2"}            # prompt versions that run the tool-using loop; agent_v1 is one prompt + repair
MAX_TURNS = 10                          # model replies per row in the tool loop (each tool call is one turn)
TOOLS = ("read_cell", "is_extension", "find_extensions", "find_params", "check", "submit")


def run_agent(raw, C, mode, backend=None, save_dir=SAVED, meter=None, budget=None, save=True, version=PROMPT_VERSION, udb_commit=None,
              resume=False):
    """One row through the agent. agent_v1: ask, check, repair (at most MAX_TRIES answers). agent_v2 and later tool versions: the tool loop
    (run_tool_agent). mode cached replays the saved replies of a file whose cells fingerprint and prompt version match exactly."""
    if resume and mode in ("api", "cli") and saved_path(save_dir, raw["name"], cells_sha(raw), version).exists():
        mode = "cached"                      # --resume: an answer saved for these same cells is replayed, not paid for again
    if version in TOOL_VERSIONS:
        return run_tool_agent(raw, C, mode, backend, save_dir, meter, budget, save, version, udb_commit)
    R = _new_result(raw, C, mode)
    S = _Session(raw, C, mode, backend, save_dir, meter, budget, version, R)
    if not S.ok:
        return R
    msgs = [{"role": "user", "content": C["user"]}]
    ans, E = None, None
    for _ in range(MAX_TRIES):
        text = S.next(msgs)
        if text is None:
            break
        ans, E = _parse_check(text, C)
        _count_errors(R, E)
        if not any(E.values()):
            break
        msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": repair_message(E)}]
    R["tries"] = R["turns"] = len(S.replies)
    _finish(R, ans, E)
    S.save(save, udb_commit)
    return R


def tool_result(name, args, C):
    """Run one tool for the agent. Names only, never file content; find_params never returns the row's own name or its family."""
    args = args if isinstance(args, dict) else {}
    if name == "read_cell":
        want = args.get("names", args.get("name"))
        want = [want] if isinstance(want, str) else list(want or [])
        unknown = [w for w in want if w not in C["cells"]]
        if unknown or not want:
            return {"error": f"cells are: {', '.join(C['cells'])}", "unknown": unknown}
        return {w: (C["cells"][w] or "(empty)") for w in want}
    if name == "is_extension":
        n = str(args.get("name", "")).strip()
        return {"name": n, "real_udb_extension": n in C["known_exts"]}
    if name == "find_extensions":
        q = str(args.get("text", "")).strip().lower()
        hits = sorted(x for x in C["known_exts"] if q and q in x.lower())
        return {"matches": hits[:40], **({"more": len(hits) - 40} if len(hits) > 40 else {})}
    if name == "find_params":
        q = str(args.get("text", "")).strip().upper()
        hits = sorted(p for p in C["params"] if q and q in p)
        return {"matches": hits[:40], **({"more": len(hits) - 40} if len(hits) > 40 else {})}
    if name == "check":
        E = check_answer(args.get("answer"), C)
        return {"errors": [e for k in ("_",) + FIELDS for e in E[k]]}
    return {"error": f"unknown tool '{name}'; tools: {', '.join(TOOLS)}"}


def run_tool_agent(raw, C, mode, backend=None, save_dir=SAVED, meter=None, budget=None, save=True, version="agent_v2", udb_commit=None):
    """The tool-using loop: each reply calls one tool ({"tool", "args"}); the result goes back; "submit" is checked like a v1 answer.
    Stops at a passing submit, after MAX_TRIES submits, or after MAX_TURNS replies (then nothing was accepted)."""
    R = _new_result(raw, C, mode)
    S = _Session(raw, C, mode, backend, save_dir, meter, budget, version, R)
    if not S.ok:
        return R
    msgs = [{"role": "user", "content": C["user"]}]
    ans, E, submits = None, None, 0
    for _ in range(MAX_TURNS):
        text = S.next(msgs)
        if text is None:
            break
        try:
            call = _parse_json(text)
            name, args = call.get("tool"), call.get("args") or {}
        except Exception as ex:
            call, name, args = None, None, {}
            reply = {"error": f"reply with ONE JSON object {{\"tool\": ..., \"args\": ...}} ({str(ex)[:80]})"}
        if call is not None and name is None and "schema" in call and "definedBy" in call:
            name, args = "submit", {"answer": call}        # an answer given without the submit wrapper counts as a submit
        R["tool_calls"][name or "?"] = R["tool_calls"].get(name or "?", 0) + 1
        if name == "submit":
            submits += 1
            ans = args.get("answer", args)
            E = check_answer(ans, C)
            _count_errors(R, E)
            if not any(E.values()) or submits >= MAX_TRIES:
                break
            reply = {"submit": "rejected", "errors": [e for k in ("_",) + FIELDS for e in E[k]],
                     "submits_left": MAX_TRIES - submits}
        elif call is not None:
            reply = tool_result(name, args, C)
        msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": f"RESULT of {name}: " + json.dumps(reply)}]
    else:
        R["note"] = f"no passing submit in {MAX_TURNS} turns"
    if E is None and S.replies and "note" not in R:
        R["note"] = "the agent never submitted an answer"
    if E is None and S.replies:
        E = {"schema": [], "definedBy": [], "_": ["[format] no answer was submitted"]}
        ans = None
    R["tries"], R["turns"] = submits, len(S.replies)
    _finish(R, ans, E)
    S.save(save, udb_commit)
    return R


def make_context(raw, n, udb_name, tag_exts, known_exts, known_params, validator, show_name=False, version=PROMPT_VERSION):
    """Everything one row's prompt and checks need. show_name: the memory control (the real name shown, nothing masked).
    Tool versions get the cells only: names are looked up with the tools instead of long lists in the prompt."""
    hide = hidden_names(raw["name"], udb_name)
    token = raw["name"] if show_name else f"PARAM_{n}"
    cells = visible_cells(raw, token, set() if show_name else hide, tag_exts)
    params = allowed_params(known_params, hide)
    tools = version in TOOL_VERSIONS
    system = (PROMPTS / version / "system.md").read_text(encoding="utf-8") if tools else system_prompt(known_exts or (), version)
    user = tool_user_prompt(token, cells) if tools else user_prompt(token, cells, params)
    return {"token": token, "cells": cells, "params": set(params), "known_exts": set(known_exts or ()), "tag_exts": set(tag_exts or ()),
            "validator": validator, "system": system, "user": user, "version": version}


def run_rows(items, mode, backend, save_dir, meter, budget, save, workers, version=PROMPT_VERSION, udb_commit=None, resume=False):
    """items: [(raw, C)] -> [result] in the same order."""
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        return list(ex.map(lambda rc: run_agent(rc[0], rc[1], mode, backend, save_dir, meter, budget, save, version, udb_commit, resume), items))


# ------------------------------------------------------------------ cross-check and the two outputs

def short(x, n=160):
    s = json.dumps(x, default=str)
    return s if len(s) <= n else s[:n - 3] + "..."


def agent_flags(R):
    """The REVIEW_NEEDED lines for one row's agent answer. tries = answers checked (submits); turns = all replies, tool calls included."""
    out, tries = [], f"{R['tries']}" + (f" (turns {R['turns']}, tools {json.dumps(R.get('tool_calls'))})" if R.get("tool_calls") else "")
    for f in FIELDS:
        st = R["status"][f]
        if st == "ok":
            ev = R["evidence"].get(f)
            out.append(f"AI AGENT [{f}]: {short(R['values'][f])} | evidence: '{ev if isinstance(ev, str) else ' / '.join(map(str, ev or []))}' | tries: {tries}")
        elif st == "null":
            why = "; ".join(u for u in R["unsure"] if f.lower() in u.lower()) or "; ".join(R["unsure"]) or "no reason given"
            out.append(f"AI AGENT [{f}]: left empty by the agent ({why[:200]}) | tries: {tries}")
        elif st == "rejected":
            out.append(f"{NO_ANSWER} [{f}] after {tries} tries ({R.get('note', '')}); last check errors: {' | '.join(R['errors'].get(f, []) + R['errors'].get('_', []))[:300]}")
        else:
            out.append(f"AI AGENT [{f}]: not run ({R.get('note', '')})")
    return out


def cross_check(entry, flags, used_tag, R):
    """Agent + rules: keep the agent's value only if it passed every check AND the rules' field was empty or the I fallback (gap_fields);
    otherwise the rules' value. Every difference is listed for a person. Returns (entry, flags, counts) with entry['_override'] set."""
    e, flags = copy.deepcopy(entry), list(flags)
    rules = g.build_udb_yaml(dict(e, _override=None))
    gaps = g.gap_fields(e, flags)
    flags += agent_flags(R)
    ov, c = {}, {"agree": 0, "disagree": 0, "agent_kept": 0}
    for f in FIELDS:
        if R["status"][f] != "ok":
            continue
        A, Rv = R["values"][f], rules[f]
        if norm(A) == norm(Rv):
            c["agree"] += 1
            flags.append(f"AI AGENT [{f}]: agrees with rules")
            continue
        c["disagree"] += 1
        take = f in gaps and not (f == "definedBy" and used_tag)
        if take:
            ov[f] = A
            c["agent_kept"] += 1
        flags.append(f"AI AGENT vs RULES [{f}]: agent {short(A)} | rules {short(Rv)} | written: "
                     + ("AGENT (the rules had no answer)" if take else "RULES") + " (person decides)")
    if ov:
        if e.get("_requirements") and "schema" in ov:
            e["_requirements"] = None
            flags.append("requirements dropped: they were written for the rules' schema, which the agent's answer replaced")
        e["_override"] = ov
    return e, flags, c


def agent_alone_doc(entry, R):
    """The file the agent alone would write: its schema and definedBy; an empty schema ({}) or the extension-I placeholder (so the file
    is valid) where it gave no supported answer. Name, long_name, description: as the rules write them."""
    e = copy.deepcopy(entry)
    doc = g.build_udb_yaml(dict(e, _override=None))
    rules_schema = doc["schema"]
    doc["schema"] = R["values"]["schema"] if R["status"]["schema"] == "ok" else {}
    doc["definedBy"] = R["values"]["definedBy"] if R["status"]["definedBy"] == "ok" else {"extension": {"name": "I"}}
    if "requirements" in doc and norm(doc["schema"]) != norm(rules_schema):
        del doc["requirements"]
    return doc


def write_docs(outdir, docs, header):
    """[(name, yaml dict, flags)] -> <outdir>/<NAME>.yaml (same layout as the rules' writer) + REVIEW_NEEDED.txt."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("*.yaml"):
        old.unlink()
    lines = [header, "=" * 60, ""]
    for name, doc, flags in docs:
        with open(outdir / f"{name.upper()}.yaml", "w", encoding="utf-8") as f:
            f.write("---\n")
            yaml.safe_dump(doc, f, sort_keys=False, allow_unicode=True)
        lines += [f"{name}:"] + [f"  - {x}" for x in flags] + [""]
    (outdir / "REVIEW_NEEDED.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tag_extensions(entry, used_tag):
    if not used_tag:
        return set()
    return {n for d in entry.get("impl-defs", []) if d.get("kind") == "extension" for n in d.get("instances", []) if isinstance(n, str)}


# ------------------------------------------------------------------ one round on the sheet (also used by pipeline.py --writer agent)

def make_backend(mode, model, effort):
    if mode == "api":
        return LB.ApiBackend(model, effort)
    if mode == "cli":
        return LB.CliBackend(model, effort)
    return None


def sheet_round(entries, prepared, udb, mode, save_dir=SAVED, meter=None, max_cost=None, limit=0, save=True, model=DEFAULT_MODEL,
                effort=DEFAULT_EFFORT, workers=4, version=PROMPT_VERSION):
    """The agent on every prepared (rules) row. entries: read_sheet's entries (they still hold _raw); prepared: prepare_entries' output.
    Returns {"cross": prepared list for write_yaml_files, "alone": [(name, doc, flags)], "results": [...], "counts": {...}}."""
    schema_dir = Path(udb) / "spec/schemas"
    known_exts = g.load_known_extensions(str(schema_dir)) or set()
    known_params = g.load_known_params(str(schema_dir)) or set()
    validator = g.get_validator(str(schema_dir))
    first = {}
    for e in entries:
        first.setdefault(e["name"], e)
    items = []
    for i, (e, flags, used_tag) in enumerate(prepared, 1):
        src = first[e["name"]]
        C = make_context(src["_raw"], i, src.get("_udb_name"), tag_extensions(e, used_tag), known_exts, known_params, validator, version=version)
        items.append((src["_raw"], C))
    backend = make_backend(mode, model, effort) if mode in ("api", "cli") else None
    budget = Budget(max_cost, model)
    todo = items if not limit else items[:limit]
    results = run_rows(todo, mode, backend, save_dir, meter, budget, save, workers if mode != "cached" else 1, version, udb_commit(udb))
    results += [{"name": raw["name"], "token": C["token"], "status": {f: "not run" for f in FIELDS}, "values": {f: None for f in FIELDS},
                 "tries": 0, "errors": {}, "error_counts": {}, "evidence": {}, "unsure": [], "note": "--dry-run: not sent"} for raw, C in items[len(todo):]]
    cross, alone = [], []
    counts = {"rows": len(items), "agent_run": sum(1 for r in results if r["tries"]), "tries": sum(r["tries"] for r in results),
              "repairs": sum(max(0, r["tries"] - 1) for r in results), "turns": sum(r.get("turns", 0) for r in results),
              "tool_calls": {}, "agree": 0, "disagree": 0, "agent_kept": 0,
              "empty_null": sum(1 for r in results for f in FIELDS if r["status"][f] == "null"),
              "empty_rejected": sum(1 for r in results for f in FIELDS if r["status"][f] == "rejected"),
              "not_run": sum(1 for r in results for f in FIELDS if r["status"][f] == "not run"),
              "fields_ok": sum(1 for r in results for f in FIELDS if r["status"][f] == "ok"), "check_errors": {}}
    for r in results:
        for k, v in r["error_counts"].items():
            counts["check_errors"][k] = counts["check_errors"].get(k, 0) + v
        for k, v in (r.get("tool_calls") or {}).items():
            counts["tool_calls"][k] = counts["tool_calls"].get(k, 0) + v
    for (e, flags, used_tag), R in zip(prepared, results):
        ce, cf, c = cross_check(e, flags, used_tag, R)
        for k in ("agree", "disagree", "agent_kept"):
            counts[k] += c[k]
        cross.append((ce, cf, used_tag))
        alone.append((e["name"], agent_alone_doc(e, R), agent_flags(R)))
    return {"cross": cross, "alone": alone, "results": results, "counts": counts, "items": items}


def udb_commit(udb):
    r = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h %cs"], capture_output=True, text=True)
    return r.stdout.strip() or None


def score(xlsx, folder, udb, out):
    r = subprocess.run([sys.executable, str(HERE / "score_vs_udb.py"), "--xlsx", str(xlsx), "--generated", str(folder),
                        "--udb-params", str(Path(udb) / "spec/std/isa/param"), "--assessment", "Yes", "-o", str(out)],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"score_vs_udb.py failed on {folder}: {r.stdout}{r.stderr}")
    return json.load(open(Path(out) / "score.json", encoding="utf-8"))


def _sb(s):
    return f"{s['definedBy']}/{s['compared']} / {s['schema']}/{s['compared']} / {s['both']}/{s['compared']}"


def main_sheet(a, mode, meter):
    out = Path(a.out)
    schema_dir = Path(a.udb) / "spec/schemas"
    by_tag = g.load_norm_rules(Path(a.rule_defs))
    with contextlib.redirect_stdout(io.StringIO()):
        entries, skipped = g.read_sheet(a.xlsx, a.sheet, by_tag, a.assessment, g.load_known_extensions(str(schema_dir)),
                                        g.load_known_params(str(schema_dir)))
    sk_rules = list(skipped)
    prepared = g.prepare_entries(entries, sk_rules)
    for sub in ("rules", "agent_alone", "agent_cross"):
        (out / sub).mkdir(parents=True, exist_ok=True)
        if not (out / sub / "REVIEW_NEEDED.txt").exists() and any((out / sub).glob("*.yaml")):
            sys.exit(f"{out / sub} holds YAML files this script did not write; use a new -o folder")
    g.write_yaml_files(prepared, sk_rules, out / "rules")
    rnd = sheet_round(entries, prepared, a.udb, mode, a.saved, meter, a.max_cost, a.dry_run, not a.dry_run, a.model, a.effort,
                      LB.settings(mode)["max_workers"], a.prompt_version)
    if a.dry_run:
        for (raw, C), R in list(zip(rnd["items"], rnd["results"]))[:a.dry_run]:
            print(f"\n=== {raw['name']} (shown to the agent as {C['token']}), {R['tries']} submits, {R.get('turns', 0)} turns, "
                  f"tools {json.dumps(R.get('tool_calls'))}, model {R.get('model')}, ${R.get('cost_usd', 0):.4f}")
            for line in agent_flags(R):
                print("  " + line)
            print("  unsure: " + "; ".join(R["unsure"]) if R["unsure"] else "  unsure: -")
            if R.get("errors"):
                print("  last check errors: " + json.dumps(R["errors"])[:600])
        s = meter.summary()
        print(f"\nDRY RUN: {len(rnd['results'][:a.dry_run])} rows, {s['new_calls']} calls, tokens {s['tokens']}, cost ${s['cost_usd']} "
              f"({', '.join(s['cost_source'])}); nothing saved. Full run: {rnd['counts']['rows']} rows, about "
              f"${(s['cost_usd'] or 0) / max(1, a.dry_run) * rnd['counts']['rows']:.2f}.")
        return
    g.write_yaml_files(rnd["cross"], list(skipped), out / "agent_cross")
    write_docs(out / "agent_alone", rnd["alone"], f"{len(rnd['alone'])} files written by the AI agent alone (prompt {a.prompt_version}); "
               "an empty schema or extension I marks a field with no supported answer. Not for UDB: compare with agent_cross/ and rules/.")
    val = {}
    for sub in ("rules", "agent_alone", "agent_cross"):
        res, err = g.validate_all(out / sub, str(schema_dir))
        val[sub] = f"{sum(1 for v in res.values() if v is None)}/{len(res)}" if res is not None else err
    sc = {sub: score(a.xlsx, out / sub, a.udb, out / f"score_{sub}") for sub in ("rules", "agent_alone", "agent_cross")}
    c = rnd["counts"]
    s = meter.summary()
    report = {"prompt": a.prompt_version, "llm": mode, "udb": udb_commit(a.udb), "valid": val,
              "score": {k: {x: v[x] for x in ("compared", "definedBy", "schema", "both")} for k, v in sc.items()},
              "counts": c, "usage": s, "rows": [{k: r.get(k) for k in ("name", "token", "tries", "status", "values", "evidence", "unsure",
                                                                       "notes", "errors", "note")} for r in rnd["results"]]}
    json.dump(report, open(out / "agent.json", "w", encoding="utf-8"), indent=1, default=str)
    md = [f"# AI agent writer vs rules ({datetime.date.today()})", "",
          f"Prompt {a.prompt_version}, --llm {mode}, UDB {report['udb']}. Sheet: {a.xlsx}.", "",
          "| writer | files valid | definedBy | schema | both |", "|---|---|---|---|---|"]
    for k, lab in (("rules", "rules"), ("agent_alone", "agent alone"), ("agent_cross", "agent + rules cross-check")):
        md.append(f"| {lab} | {val[k]} | {sc[k]['definedBy']}/{sc[k]['compared']} | {sc[k]['schema']}/{sc[k]['compared']} | {sc[k]['both']}/{sc[k]['compared']} |")
    md += ["", f"Agent fields: {c['fields_ok']} answered and passed every check, {c['empty_null']} left empty by the agent (null), "
               f"{c['empty_rejected']} empty because no answer passed the checks in {MAX_TRIES} tries, {c['not_run']} not run.",
           f"Against the rules: {c['agree']} fields agree, {c['disagree']} disagree ({c['agent_kept']} written from the agent because the rules had no answer).",
           f"Answers checked (tries) {c['tries']} on {c['agent_run']} rows, repairs {c['repairs']}, model turns {c['turns']}, "
           f"tool calls {json.dumps(c['tool_calls'], sort_keys=True)}; check failures by kind: {json.dumps(c['check_errors'], sort_keys=True)}.",
           f"New calls {s['new_calls']}, tokens {s['tokens']}, cost ${s['cost_usd']}.", "",
           "Per row: agent_alone/REVIEW_NEEDED.txt and agent_cross/REVIEW_NEEDED.txt. Scores: score_*/SCORE.md."]
    (out / "AGENT_REPORT.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[4:9]))
    print(f"AGENT WRITER: rules {_sb(sc['rules'])} | agent alone {_sb(sc['agent_alone'])} | agent + rules {_sb(sc['agent_cross'])} | "
          f"fields empty {c['empty_null'] + c['empty_rejected']} (null {c['empty_null']}, rejected {c['empty_rejected']}), not run {c['not_run']} | "
          f"disagree {c['disagree']} (agent kept {c['agent_kept']}) | evidence rejections {c['check_errors'].get('evidence', 0)} | "
          f"repairs {c['repairs']}, turns {c['turns']} | new calls {s['new_calls']}, cost ${s['cost_usd']}")
    print(f"Report: {out / 'AGENT_REPORT.md'}")


def pick_every(names, k):
    """Every k-th name (positions 0, k, 2k, ...): a sample spread over the whole list, so a cost limit never leaves out whole families
    (the unseen list holds HPM_COUNTER3..31_WIDTH in a row). k = 1: all."""
    return list(names)[::max(1, int(k or 1))]


def main_unseen(a, mode, meter):
    """Memory test: the agent on parameters added to UDB after the model's training (data/unseen_names.txt), with sheet-like text
    rendered from the real file by benchmark_groundtruth.py; the name hidden (default) or shown (--show-name, the control)."""
    import benchmark_groundtruth as BG
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pdir, sdir = Path(a.udb) / "spec/std/isa/param", Path(a.udb) / "spec/schemas"
    names = pick_every([x.strip() for x in open(a.unseen, encoding="utf-8") if x.strip() and not x.startswith("#")], a.every)
    known_exts, known_params, validator = g.load_known_extensions(str(sdir)) or set(), g.load_known_params(str(sdir)) or set(), g.get_validator(str(sdir))
    items, reals, missing = [], [], []
    for n in names:
        f = pdir / f"{n}.yaml"
        if not f.exists():
            missing.append(n)
            continue
        real = yaml.safe_load(open(f, encoding="utf-8"))
        raw = {"name": n, "description": clean(real.get("description")), "legal_values": BG.render_legal(real.get("schema"))[0],
               "conditions": BG.render_conditions(real.get("definedBy")), "tag": None}
        items.append((raw, make_context(raw, len(items) + 1, None, set(), known_exts, known_params, validator, show_name=a.show_name,
                                        version=a.prompt_version)))
        reals.append(real)
    if a.dry_run:
        items, reals = items[:a.dry_run], reals[:a.dry_run]
    backend = make_backend(mode, a.model, a.effort) if mode in ("api", "cli") else None
    results = run_rows(items, mode, backend, a.saved, meter, Budget(a.max_cost, a.model), not a.dry_run,
                       LB.settings(mode)["max_workers"] if mode != "cached" else 1, a.prompt_version, udb_commit(a.udb), a.resume)
    n_d = n_s = n_b = 0
    rows = []
    for (raw, C), R, real in zip(items, results, reals):
        doc = {"schema": R["values"]["schema"] if R["status"]["schema"] == "ok" else {},
               "definedBy": R["values"]["definedBy"] if R["status"]["definedBy"] == "ok" else {"extension": {"name": "I"}}}
        d_ok, s_ok = norm(doc["definedBy"]) == norm(real.get("definedBy")), norm(doc["schema"]) == norm(real.get("schema"))
        n_d, n_s, n_b = n_d + d_ok, n_s + s_ok, n_b + (d_ok and s_ok)
        rows.append({"name": raw["name"], "definedBy_match": d_ok, "schema_match": s_ok, "status": R["status"], "tries": R["tries"],
                     "note": R.get("note")})
    c = {"empty": sum(1 for r in results for f in FIELDS if r["status"][f] in ("null", "rejected")),
         "not_run": sum(1 for r in results for f in FIELDS if r["status"][f] == "not run"),
         "repairs": sum(max(0, r["tries"] - 1) for r in results), "check_errors": {}}
    for r in results:
        for k, v in r["error_counts"].items():
            c["check_errors"][k] = c["check_errors"].get(k, 0) + v
    s = meter.summary()
    label = "name shown (control)" if a.show_name else "name hidden"
    json.dump({"label": label, "every": a.every, "prompt": a.prompt_version, "llm": mode, "udb": udb_commit(a.udb), "n": len(items), "missing": missing,
               "definedBy": n_d, "schema": n_s, "both": n_b, "counts": c, "usage": s, "rows": rows},
              open(out / "agent_unseen.json", "w", encoding="utf-8"), indent=1, default=str)
    print(f"AGENT UNSEEN ({label}): {len(items)} rows ({len(missing)} not in UDB now) | definedBy {n_d}/{len(items)} | schema {n_s}/{len(items)} | "
          f"both {n_b}/{len(items)} | fields empty {c['empty']}, not run {c['not_run']} | repairs {c['repairs']} | "
          f"evidence rejections {c['check_errors'].get('evidence', 0)} | new calls {s['new_calls']}, cost ${s['cost_usd']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", help="the sheet (normally the local copy with data/reviews/review.yaml applied)")
    ap.add_argument("--udb", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--assessment", default="Yes")
    ap.add_argument("--rule-defs", default=str(RULE_DEFS))
    LB.add_arguments(ap, default="cached")
    ap.add_argument("--max-cost", type=float, default=None, metavar="USD", help="stop before the new calls would cost more than this")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--prompt-version", default=PROMPT_VERSION)
    ap.add_argument("--saved", default=None, help="saved answers folder (default data/saved_agent_answers[_unseen[_named]])")
    ap.add_argument("--unseen", default=None, help="memory test on these UDB names (data/unseen_names.txt) instead of the sheet")
    ap.add_argument("--show-name", action="store_true", help="memory test control: show the real name")
    ap.add_argument("--resume", action="store_true", help="api/cli: replay rows that already have a saved answer for the same cells "
                    "(after a stopped run); call only the others")
    ap.add_argument("--every", type=int, default=1, help="memory test: only every k-th name of the list (same sample for both runs)")
    a = ap.parse_args(argv)
    a.effort = a.effort or DEFAULT_EFFORT
    if a.saved is None:
        a.saved = str(SAVED if not a.unseen else DATA / ("saved_agent_answers_unseen" + ("_named" if a.show_name else "")))
    if not a.unseen and not a.xlsx:
        sys.exit("give --xlsx (the sheet) or --unseen (the memory test)")
    if a.llm == "off":
        sys.exit("--llm off: the agent writer needs cached (saved answers), api or cli")
    LB.configure(a, DEFAULT_EFFORT)
    mode, why = LB.choose(a.llm, saved_dirs=[a.saved])
    if mode in ("api", "cli"):
        print(f"Agent model {a.model}, effort {a.effort}; new answers go to {a.saved}" + (" (dry run: not saved)" if a.dry_run else ""))
    meter = LB.Meter()
    (main_unseen if a.unseen else main_sheet)(a, mode, meter)
    s = meter.summary()
    if s["new_calls"] or s["failed_calls"]:
        print(f"COST: {s['new_calls']} new calls ({s['failed_calls']} failed), models reported {s['models']}, tokens {s['tokens']}, "
              f"${s['cost_usd']} ({', '.join(s['cost_source'])})")
    if not a.dry_run:
        LB.write_manifest(a.out, dict(LB.manifest_block(mode, why, meter, a.prompt_version, a.effort), model=a.model if mode in ("api", "cli") else None),
                          key="agent")


if __name__ == "__main__":
    main()
