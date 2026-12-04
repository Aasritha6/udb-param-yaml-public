"""Role 4, REVIEWER: a second, independent look at every draft before anyone trusts it. It uses nothing but the real UDB checkout.

  - The real file: the sheet's "Current UDB name" for that Yes row, found exactly as the evaluator finds it (score_vs_udb.yes_rows and
    real_file are shared, so the two never compare a draft with different files); when the sheet names none, the same name in UDB.
    Compared field by field (definedBy and schema; order inside anyOf/allOf ignored).
  - UDB's own naming conventions, LEARNED from the checkout, not typed in: when 95% or more of at least 5 parameters whose names end the
    same way share one kind of schema (every *_IMPLEMENTED is a boolean, every *_WIDTH an integer range, every *_TYPE an enum ...), a draft
    that breaks the pattern is flagged.
  - How rare a pattern is: extensions joined with anyOf are rare in real UDB (allOf is far more common), so a draft with an anyOf over
    extensions ANYWHERE in definedBy (also inside an allOf with a parameter condition) is flagged for a human to confirm "any one of".
  - An empty schema is rejected (no real UDB parameter has one). Anything the rules had to guess is flagged.
  - A draft with no real file whose name is nearly a real UDB name (difflib ratio >= 0.85, as the sheet sync uses) is flagged as a possible typo.

Verdicts:  accept  = matches the real file, or (provisional) no guess was needed and it follows the conventions
           review  = says exactly why
           reject  = empty schema
Writes REVIEW_VERDICTS.csv and REVIEW_VERDICTS.md."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
import yaml

import generate_udb_yaml_from_sheet as g
from agents.base import Agent
from names import canon_name
from score_vs_udb import norm, real_file, yes_rows


def schema_kind(s):
    s = s or {}
    if s.get("type") == "boolean":
        return "boolean"
    if "$ref" in s:
        return "ref:" + s["$ref"].split("/")[-1]
    if "enum" in s:
        return "enum"
    if s.get("type") == "integer":
        return "integer-range" if ("minimum" in s or "maximum" in s) else "integer"
    if s.get("type") == "array":
        return "array"
    if any(k in s for k in ("allOf", "oneOf", "anyOf")):
        return "composite"
    return "other"


def definedby_shape(d):
    j = json.dumps(d)
    if '"param"' in j:
        return "param-cond"
    if "version" in j:
        return "version"
    if '"allOf"' in j:
        return "allOf-ext"
    if '"anyOf"' in j:
        return "anyOf-ext"
    return "single-ext"


def ext_combinator_anywhere(d, op):
    """True if definedBy contains an extension list joined with `op` ("anyOf" / "allOf") anywhere, at any depth."""
    if isinstance(d, dict):
        e = d.get("extension")
        if isinstance(e, dict) and op in e:
            return True
        return any(ext_combinator_anywhere(v, op) for v in d.values())
    if isinstance(d, list):
        return any(ext_combinator_anywhere(v, op) for v in d)
    return False


def derive_conventions(params, min_members=5, min_agreement=0.95):
    """Learn the naming conventions from real UDB parameters ({name: yaml dict})."""
    groups = defaultdict(Counter)
    for n, y in params.items():
        toks = n.split("_")
        for k in (1, 2):
            if len(toks) > k:
                groups["_".join(toks[-k:])][schema_kind(y.get("schema"))] += 1
    rules = {}
    for suf, c in groups.items():
        total = sum(c.values())
        kind, cnt = c.most_common(1)[0]
        if total >= min_members and cnt / total >= min_agreement:
            rules[suf] = (kind, cnt, total)
    return {"suffix_rules": rules, "shapes": dict(Counter(definedby_shape(y.get("definedBy")) for y in params.values())),
            "ext_anyof": sum(1 for y in params.values() if ext_combinator_anywhere(y.get("definedBy"), "anyOf")),
            "ext_allof": sum(1 for y in params.values() if ext_combinator_anywhere(y.get("definedBy"), "allOf")),
            "total": len(params)}


def review_draft(name, y, flags, conv, real=None):
    """(verdict, [reasons]) for one draft. `real` is the real UDB file's yaml when there is one."""
    sch, db = y.get("schema"), y.get("definedBy")
    if not sch:
        return "reject", ["empty schema: no real UDB parameter has one; the Legal Values cell could not be read"]
    reasons, verdict = [], "accept"
    if real is not None:
        diffs = [k for k in ("definedBy", "schema") if norm(y.get(k)) != norm(real.get(k))]
        if not diffs:
            return "accept", ["matches the real UDB file (definedBy and schema)"]
        reasons.append("differs from the real UDB file in: " + ", ".join(diffs))
        verdict = "review"
    toks, kind = name.split("_"), schema_kind(sch)
    for k in (2, 1):
        suf = "_".join(toks[-k:]) if len(toks) > k else None
        if suf and suf in conv["suffix_rules"]:
            want, cnt, total = conv["suffix_rules"][suf]
            if kind != want:
                reasons.append(f"convention: {cnt} of the {total} UDB parameters ending _{suf} use a {want} schema; this draft is {kind}")
                verdict = "review"
            break
    if ext_combinator_anywhere(db, "anyOf"):
        reasons.append(f"anyOf over extensions: only {conv.get('ext_anyof', 0)} of {conv['total']} real UDB parameters use it "
                       f"({conv.get('ext_allof', 0)} use allOf); check the text really means 'any one of'")
        verdict = "review"
    unsure = g.unsure_fields(flags)
    if unsure:
        reasons.append("the rules had to guess: " + ", ".join(sorted(unsure)))
        verdict = "review"
    if not reasons:
        reasons.append("no guess was needed and it follows UDB's naming conventions; no real file to compare with, so this is provisional")
    return verdict, reasons


def close_udb_name(name, udb_names, cutoff=0.85):
    """A real UDB parameter name that is nearly the same as `name` but not equal (a likely typo, e.g. MCOUNTINIBIT_IMPLEMENTED vs
    MCOUNTINHIBIT_IMPLEMENTED), or None. Same cutoff as the sheet sync's 'CHECK BY HAND' note (udb-param-sheet-sync)."""
    import difflib
    hit = difflib.get_close_matches(name, [n for n in udb_names if canon_name(n) != canon_name(name)], 1, cutoff)
    return hit[0] if hit else None


def load_params(param_dir):
    out = {}
    for f in Path(param_dir).glob("*.yaml"):
        y = yaml.safe_load(open(f, encoding="utf-8"))
        if isinstance(y, dict) and y.get("name"):
            out[y["name"]] = y
    return out


def sheet_udb_map(xlsx, sheet, assessment="Yes"):
    """{NAME: Current UDB name} for the Yes rows, read exactly as the evaluator reads them (first row wins for a repeated name,
    as the generator writes the first one and skips the repeat)."""
    m = {}
    for name, udb in g.scored_rows(xlsx, sheet, assessment):        # the generator's own names, as the evaluator uses them
        if udb and name not in m:
            m[name] = udb
    return m


class ReviewerAgent(Agent):
    name = "reviewer"
    role = "checks every draft against the real UDB file (if any), UDB's learned naming conventions and how rare its patterns are"

    def run(self, ctx):
        params = load_params(ctx.params)
        conv = derive_conventions(params)
        by_canon = {canon_name(n): n for n in params}
        sheet_map = sheet_udb_map(ctx.xlsx, ctx.sheet, ctx.assessment)
        rows, counts = [], Counter()
        for name, y, flags, _used_tag in ctx.drafts:
            key = name.strip().upper()
            extra = []
            if key in sheet_map:                                  # the sheet names the real file: use exactly what the evaluator uses
                path = real_file(sheet_map[key], ctx.params)
                real_name = path.stem if path.exists() else None
                if real_name is None:
                    extra = [f"the sheet points to {sheet_map[key]}, which UDB does not have"]
            else:                                                 # the sheet names none: the same name in UDB, if it exists
                real_name = by_canon.get(canon_name(key))
                near = None if real_name else close_udb_name(key, params)
                if near:                                          # no real file, but a real name one or two letters away: never a silent accept
                    extra = [f"name is close to the real UDB parameter {near} (typo, or the same parameter?); confirm with the sheet owner"]
            real = None
            if real_name:
                real = yaml.safe_load(open(Path(ctx.params) / f"{real_name}.yaml", encoding="utf-8"))
            verdict, reasons = review_draft(name, y, flags, conv, real)
            if extra:
                reasons = extra + reasons
                verdict = "reject" if verdict == "reject" else "review"
            counts[verdict] += 1
            rows.append({"file": name, "verdict": verdict, "real_udb_file": real_name or "", "reasons": " | ".join(reasons)})
        ctx.verdicts = rows
        out = Path(ctx.out)
        with open(out / "REVIEW_VERDICTS.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["file", "verdict", "real_udb_file", "reasons"])
            w.writeheader()
            w.writerows(rows)
        rules = "; ".join(f"_{s}: {k} {c}/{t}" for s, (k, c, t) in sorted(conv["suffix_rules"].items()))
        lines = ["# Reviewer verdicts", "",
                 f"accept {counts['accept']} | review {counts['review']} | reject {counts['reject']}  (of {len(rows)} files)", "",
                 f"Naming conventions learned from the real UDB checkout ({conv['total']} parameters; suffix: schema kind, agreeing/members): {rules}", "",
                 f"definedBy shapes in real UDB: {conv['shapes']}; extensions joined with anyOf anywhere: {conv['ext_anyof']}, with allOf anywhere: {conv['ext_allof']}", ""]
        for v in ("reject", "review", "accept"):
            lines += [f"## {v}", ""] + [f"- {r['file']}: {r['reasons']}" for r in rows if r["verdict"] == v] + [""]
        (out / "REVIEW_VERDICTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"accept": counts["accept"], "review": counts["review"], "reject": counts["reject"],
                "with_a_real_udb_file": sum(1 for r in rows if r["real_udb_file"]), "conventions_learned": len(conv["suffix_rules"])}
