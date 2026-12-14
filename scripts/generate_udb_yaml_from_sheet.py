#!/usr/bin/env python3
"""
Parms-tab Excel sheet -> real UDB parameter YAML files, combining:

  - Ishaan's authoritative tag-resolution logic (build_param_defs.py /
    load_norm_rules / resolve_impl_defs), which reads the REAL, tagged
    normative rule definitions from the riscv-isa-manual spec text --
    this is ground truth, not a guess, for any row whose "Normative Rule
    Tag" column points at a rule that's properly marked
    impl-def-behavior: true.

  - James Ball's YAML-writing logic (export_params_to_udb.py, recovered
    from riscv/docs-resources commit 3184f3f before its 2026-09-25 removal),
    re-implemented here with these differences: it can write allOf, it adds
    parameter conditions, it writes `requirements` only for boolean arrays whose bit rules the Legal Values text states, never `$source`, and
    long_name is the parameter name (the mentor's decision for the Parms tab).

  - A free-text fallback parser for Legal Values / Conditions, used ONLY
    when a row has no tag, or its tag doesn't resolve to a properly
    marked rule. Every field this fallback produces is flagged in
    REVIEW_NEEDED.txt, because free text is a guess and a tag-resolved
    answer is not.

This ordering matters and is not cosmetic: tested on the real Sep 30
sheet, PMP_ENTRY_COUNT has an EMPTY Conditions cell, so free-text parsing
alone would silently default to "extension: I" (no extension required)
-- which is flat wrong, since PMP requires Sm. Its Normative Rule Tag
(norm:pmp_entry_count) resolves correctly to Sm. That's not a confidence
difference, it's a correctness difference, which is why the tag is
checked FIRST and free text is a fallback, never the other way round.

Usage:
    python scripts/generate_udb_yaml_from_sheet.py --xlsx SHEET.xlsx \
        --rule-defs data/normative_rule_defs -o out

    # also validate output against a real UDB clone's schemas:
    python scripts/generate_udb_yaml_from_sheet.py --xlsx SHEET.xlsx \
        --rule-defs data/normative_rule_defs -o out \
        --schema-dir /path/to/riscv-unified-db/spec/schemas
"""
import argparse, math, json, os, re, sys
from collections import defaultdict
from pathlib import Path
import openpyxl
import yaml

# -----------------------------------------------------------------------
# PART A: tag-based resolution (Ishaan's logic, reused as-is)
# -----------------------------------------------------------------------

IMPL_DEF_NAME = re.compile(r"^[A-Z][A-Z0-9_]+$")


def load_norm_rules(rule_dir: Path) -> dict:
    """Index every normative rule by each tag it carries. A list per tag,
    not a single rule -- several tags carry two entries (one naming the
    implementation-defined behaviour, one naming an ordinary normative
    rule on the same sentence), and keeping only the last would silently
    drop the useful one."""
    by_tag = defaultdict(list)
    if not rule_dir.exists():
        return by_tag
    for path in sorted(rule_dir.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for rule in doc.get("normative_rule_definitions") or []:
            tags = rule.get("tags") or ([rule["tag"]] if "tag" in rule else [])
            for tag in tags:
                if isinstance(tag, str):
                    by_tag[tag].append(rule)
    return by_tag


def resolve_impl_defs(anchor, by_tag):
    """Return (usable impl-def names, extension instance) for a tag. A
    rule marked impl-def-behavior wins outright, since that marking is
    what guarantees the upper-case name this needs."""
    if not anchor:
        return [], None, None
    best = ([], None, None)
    for rule in by_tag.get(anchor, []):
        candidates = ([rule["name"]] if rule.get("name") else []) + list(rule.get("names") or [])
        usable = [c for c in candidates if IMPL_DEF_NAME.match(c)]
        if not usable:
            continue
        instance = rule.get("instance") or rule.get("instances")
        if rule.get("impl-def-behavior"):
            return usable, instance, rule.get("kind")
        if not best[0]:
            best = (usable, instance, rule.get("kind"))
    return best


# -----------------------------------------------------------------------
# PART B: free-text fallback (used only when Part A has nothing)
# -----------------------------------------------------------------------

_STOPWORDS = {"only", "when", "supported", "any", "of", "are", "and", "if",
              "subset", "exists", "implemented", "the", "is"}


# Standard UDB enum code sets (UDB cadd46e): 29 of the 30 *_TYPE parameters use {rw, read-only-0, read-only-1};
# all 5 *_ENDIANNESS parameters use {little, big, dynamic}. Sheet wording for these codes -> the code (case-insensitive,
# spaces/hyphens/underscores treated alike). Every mapping is flagged; options that match nothing are kept as written and flagged.
_ENUM_CODES = {
    "rw": ("writable", "read write", "rw", "r w"),
    "read-only-0": ("read only 0", "ro0", "ro 0", "read only zero"),
    "read-only-1": ("read only 1", "ro1", "ro 1", "read only one"),
    "little": ("little", "little endian"),
    "big": ("big", "big endian"),
    "dynamic": ("dynamic", "dynamic endian", "dynamic endianness"),
}
_ENUM_WORDING = {w: code for code, ws in _ENUM_CODES.items() for w in ws}


def map_enum_codes(opts):
    """String enum options -> (options with standard UDB codes where the wording is one, note). Only when at least one
    option maps; the others stay as written and are named in the note. Codes already written as codes are unchanged."""
    out, mapped, kept = [], [], []
    for o in opts:
        key = " ".join(re.sub(r"[-_/]", " ", o.lower()).split())
        code = _ENUM_WORDING.get(key)
        out.append(code or o)
        if code and code != o:
            mapped.append(f"'{o}' -> {code}")
        elif not code:
            kept.append(o)
    if not mapped:
        return opts, ""
    note = " Mapped to UDB's standard codes: " + ", ".join(mapped) + "; confirm."
    if len(set(out)) < len(out):           # two wordings of one code: an enum must not repeat a value (param_schema.json)
        dup = sorted({c for c in out if out.count(c) > 1})
        out = list(dict.fromkeys(out))
        note += " Several options gave the same code (" + ", ".join(dup) + "), written once; check the cell."
    if kept:
        note += " Not a standard code, kept as written: " + ", ".join(f"'{k}'" for k in kept) + "."
    return out, note


# Boolean arrays (the sheet reviewer, U005, 2026-11-07): UDB writes mask-style CSR parameters as a fixed-size array of booleans, e.g.
# MCOUNTENABLE_EN: {type: array, items: {type: boolean}, minItems: 32, maxItems: 32}, with fixed bits and relations in a
# requirements block (idl() + reason). Only clauses the text states are written; anything else is flagged, never guessed.
_BOOL_ARRAY = re.compile(r"^\s*(?:an?\s+)?array\s+of\s+(\d+)\s+booleans?\b\s*[;,.]?\s*(.*)$", re.I | re.S)
_BIT_FIXED = re.compile(r"^bit\s+(\d+)\s+(?:is|must\s+be|=)\s*(?:always\s+)?(false|true|0|1)$", re.I)
_BIT_WHERE = re.compile(r"^bit\s+i\s+(?:cannot|can\s*not|must\s+not)\s+be\s+(true|1)\s+where\s+([A-Z][A-Z0-9_]*)\s+bit\s+i\s+is\s+(true|1)$", re.I)


class _Block(str):
    """A multi-line string written as a YAML literal block (|), as UDB writes idl() and reason. Only requirements use it, so no other
    file's bytes change."""


yaml.SafeDumper.add_representer(_Block, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", str(v), style="|"))


def parse_bool_array(name, text, known_params=None):
    """'array of N booleans[; bit K is false|true|0|1][; bit i cannot be true where OTHER bit i is true]' ->
    (schema, confidence, note, requirements or None). None when the text does not start with 'array of N booleans'."""
    m = _BOOL_ARRAY.match(str(text or ""))
    if not m:
        return None
    n = int(m.group(1))
    schema = {"type": "array", "items": {"type": "boolean"}, "minItems": n, "maxItems": n}
    lines, reasons, notes, fixed = [], [], [], {}
    for clause in [c.strip().rstrip(".") for c in re.split(r"[;\n]", m.group(2)) if c.strip().strip(".")]:
        f, w = _BIT_FIXED.match(clause), _BIT_WHERE.match(clause)
        if f and int(f.group(1)) < n and fixed.get(f.group(1), f.group(2).lower() in ("false", "0")) != (f.group(2).lower() in ("false", "0")):
            notes.append(f"NOT ENCODED: '{clause}' contradicts an earlier clause for bit {f.group(1)}")
        elif f and int(f.group(1)) < n:
            neg = f.group(2).lower() in ("false", "0")
            if f.group(1) in fixed:
                continue                       # the same fact twice
            fixed[f.group(1)] = neg
            lines.append(f"-> {'!' if neg else ''}{name}[{f.group(1)}];")   # IDL: an implication with no antecedent is a fact
            reasons.append(f"bit {f.group(1)} is always {'false' if neg else 'true'} (sheet: '{clause}')")
        elif w and w.group(2).isupper() and w.group(2) != name:   # re.I is for the words; the parameter name must be in capitals
            other = w.group(2).upper()
            lines.append(f"for (U32 i = 0; i < {n}; i++) {{\n  {other}[i] -> !{name}[i];\n}}")
            reasons.append(f"bit i cannot be true where {other} bit i is true (sheet: '{clause}')")
            if known_params is not None and other not in known_params:
                notes.append(f"'{other}' is not a UDB parameter (yet): the requirement refers to it by the sheet's name; confirm it exists")
        else:
            notes.append(f"NOT ENCODED: '{clause}' (understood: 'bit K is false/true', 'bit i cannot be true where OTHER bit i is true', "
                         f"bit K below {n})")
    req = {"idl()": _Block("\n".join(lines) + "\n"), "reason": _Block("From the sheet's Legal Values:\n" + "\n".join(reasons) + "\n")} if lines else None
    note = f"'array of {n} booleans' written as UDB's boolean array (the form of MCOUNTENABLE_EN)."
    if req:
        note += f" requirements written from the text: {' | '.join(' '.join(x.split()) for x in lines)}; confirm."
    if notes:
        note += " " + " ".join(notes)
    return schema, ("high" if not req and not notes else "medium"), note, req


def parse_legal_values(text):
    if not text or not str(text).strip():
        return {}, "missing", "Legal Values column is empty"
    t = str(text).strip()
    tl = t.lower()

    m = re.fullmatch(r"range\((-?\d+)\s*,\s*(-?\d+)\)", t)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return {"type": "integer", "minimum": lo, "maximum": hi}, "high", ""

    mb = re.search(r"\btrue\s*/\s*false\b|\byes\s*/\s*no\b|\bboolean\b", tl)
    if mb:
        rest = re.sub(r"\b(?:true|false|yes|no|boolean|bool)\b|[/,;.:()\-]", " ", t[:mb.start()] + " " + t[mb.end():], flags=re.I)
        rest = " ".join(rest.split())
        if re.search(r"[A-Za-z0-9]", rest):
            return {"type": "boolean"}, "medium", (f"Written as a boolean; the rest of the cell ('{rest[:70]}') is not encoded "
                                                    "(a constraint like 'must be false if ...' belongs in a requirements block). Check it.")
        return {"type": "boolean"}, "high", ""

    if re.search(r"\bmxlen\s*bit", tl):
        # Real UDB files for MXLEN-wide values (for example CONFIG_PTR_ADDRESS) use the shared uint64 type.
        return {"$ref": "schema_defs.json#/$defs/uint64"}, "medium", (
            f"'{t}' written as UDB's shared uint64 type (the convention in real files). "
            "Real files sometimes add limits (for example 'not 0'); confirm."
        )
    if re.search(r"\b(xlen|sxlen|uxlen)\s*bit", tl):
        return {"type": "integer"}, "guess", (
            f"'{t}' ties the width to a runtime value -- needs a human."
        )

    if "..." in t or "\u2026" in t or re.search(r"\betc\b", tl):
        nums = re.findall(r"-?\d+", t)
        m_end = re.search(r"(?:\.\.\.|\u2026)\s*,?\s*(-?\d+)\b\D*$", t)
        if m_end and len(nums) >= 3:
            # an explicit last value after '...' ("0, 1, 2 ... 31"): the series the first values start, up to it
            head, last = [int(n) for n in nums[:-1]], int(nums[-1])
            steps = {b - a for a, b in zip(head, head[1:])}
            ratios = {b / a for a, b in zip(head, head[1:]) if a}
            if steps == {1} and last > head[-1]:
                return {"type": "integer", "minimum": head[0], "maximum": last}, "medium", (
                    f"'{t[:40]}' read as every integer from {head[0]} to {last}; confirm.")
            if ratios == {2.0} and head[0] > 0 and last > head[-1] and (last / head[0]) == 2 ** round(math.log2(last / head[0])):
                vals = [head[0] * 2 ** i for i in range(round(math.log2(last / head[0])) + 1)]
                return {"type": "integer", "enum": vals}, "medium", f"'{t[:40]}' read as the powers of two from {head[0]} to {last}; confirm."
            return {}, "guess", f"NOT ENCODED: '{t[:60]}' has '...' but the series is not clear (not +1 steps, not doubling). Needs a human."
        if nums:
            return ({"type": "integer", "enum": [int(n) for n in nums]}, "guess",
                     f"List has no stated stopping point; only wrote the "
                     f"{len(nums)} values given. Needs a human to confirm "
                     "the real upper bound.")

    m = re.match(r"enum of\s*\[(.+)\]", t, re.I)
    if m:
        vals, why = map_enum_codes([v.strip() for v in m.group(1).split(",") if v.strip()])
        return {"type": "string", "enum": vals}, "medium", (
            "Parsed as a plain enum of the literal tokens given." + why
        )

    if t.count("\n") >= 1 and t.strip().startswith("-"):
        opts, why = map_enum_codes([l.strip("- ").strip() for l in t.splitlines() if l.strip()])
        return {"type": "string", "enum": opts}, "guess", (
            f"Parsed {len(opts)} bullet options as a raw enum; real UDB "
            "enum values are often short codes, not this wording." + why
        )

    # Set notation: "{32, 64}" (optionally followed by an explanation, which is NOT encoded and is flagged).
    m = re.match(r"\{\s*(-?\d+(?:\s*,\s*-?\d+)*)\s*\}(.*)$", t, re.S)
    if m:
        found = [int(v) for v in re.findall(r"-?\d+", m.group(1))]
        vals = list(dict.fromkeys(found))              # duplicates removed, order kept
        rest = " ".join(m.group(2).split()).strip(" ,;.")
        if len(vals) != len(found):
            return {"type": "integer", "enum": vals}, "medium", f"The set {found} repeats values; wrote {vals}. Check the cell."
        if not rest:
            return {"type": "integer", "enum": vals}, "high", ""
        return {"type": "integer", "enum": vals}, "medium", (
            f"Wrote the set {vals} as an integer enum; the text after it ('{rest[:60]}') is not encoded. "
            "If it means the hart may support several of these values, UDB writes an array of them (as SXLEN does); confirm.")

    # A bare list of numbers only ("0, 16, 64"). Any other text ("not in {0, 1}", "except 0, 1", "{- 1, 2}") is NOT read as a list.
    nums = re.findall(r"-?\d+", t)
    if re.fullmatch(r"\s*-?\d+(\s*,\s*-?\d+)+\s*", t):
        return {"type": "integer", "enum": [int(n) for n in nums]}, "high", ""

    # WARL code sets such as "{ro1, ro2, rw}" (the reviewer's notation for the behaviour of a CSR field). The reviewer said in a meeting to keep
    # them as written (relayed by Aasrita on 2026-11-29, not seen in writing): a string enum of the codes, exactly as the sheet has
    # them. They are NOT mapped to UDB's read-only-0/-1 codes (ro1 here is an MXL encoding, not "fixed to 1") nor to 32/64.
    if re.fullmatch(r"\{\s*(?:ro\d+|rw)(?:\s*,\s*(?:ro\d+|rw))*\s*\}", t, re.I):
        codes = list(dict.fromkeys(c.strip().lower() for c in t.strip("{} ").split(",")))
        return {"type": "string", "enum": codes}, "medium", (
            f"WARL codes '{t}' kept as written, as the reviewer asked in a meeting (relayed, not in writing). They are not UDB's "
            "standard codes and not the values UDB uses for this parameter; review before a UDB pull request.")
    return {}, "guess", f"Could not confidently parse '{t[:60]}'."


# Wording that says the hart may support SEVERAL of the listed values (not pick one). UDB writes such a parameter as an array
# of the supported values (SXLEN, UXLEN, VSXLEN, VUXLEN). Read from the Legal Values and Conditions cells, never from the name.
SEVERAL_VALUES_PHRASES = ("implementation support", "one or more of", "may support several", "supports several")


def as_supported_set(schema, legal_text, cond_text):
    """An integer enum from set notation + a 'several values' phrase in either cell -> (array schema, phrase); else (None, None)."""
    if not (schema.get("type") == "integer" and list(schema) == ["type", "enum"]):
        return None, None
    text = " ".join(f"{legal_text or ''} {cond_text or ''}".split()).lower()
    hit = next((p for p in SEVERAL_VALUES_PHRASES if p in text), None)
    if not hit:
        return None, None
    vals = schema["enum"]
    return {"type": "array", "items": {"enum": vals}, "minItems": 1, "maxItems": len(vals), "uniqueItems": True}, hit


KNOWN_XLEN_PARAMS = {"MXLEN", "SXLEN", "UXLEN", "VSXLEN", "VUXLEN"}   # real UDB parameter names
# The sheet says HSXLEN (the XLEN of HS-mode). UDB has no such parameter; the real files for the
# hypervisor translation modes (SV39X4_TRANSLATION and friends) use SXLEN for the same condition.
XLEN_ALIASES = {"HSXLEN": "SXLEN"}


def load_known_params(schema_dir=None):
    """Names of the parameter files in UDB (spec/std/isa/param), derived from --schema-dir. None when the folder cannot be found:
    then a 'NAME = value' condition on a parameter other than the XLENs is NOT written (it is flagged), never guessed."""
    d = Path(schema_dir).parent / "std" / "isa" / "param" if schema_dir else None
    if not d or not d.is_dir():
        return None
    return {f.stem for f in d.glob("*.yaml")} or None


_PARAM_OP = {"=": "equal", "==": "equal", "!=": "notEqual", "includes": "includes"}
# 'or', '|', '||', 'unless', 'not', 'except': a condition joined this way is not an "and"; writing it into allOf would change its meaning.
_OR_NOT = re.compile(r"\bor\b|\|\|?|\bunless\b|\bnot\b|\bexcept\b", re.I)


def _clause(text, pos):
    """The clause around position pos: split at ';' and at brackets, so an 'or' / 'not' elsewhere in the cell (a note in brackets, another
    clause) does not block a condition that is stated plainly."""
    cuts = [-1] + [i for i, ch in enumerate(text) if ch in ";()[]"] + [len(text)]
    lo = max(c for c in cuts if c < pos)
    hi = min(c for c in cuts if c >= pos)
    return text[lo + 1:hi]


def _param_value(v):
    v = v.strip(".,;")
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    return int(v) if re.fullmatch(r"-?\d+", v) else v


def parse_ext_versions(text):
    """'Sm >= 1.12.0', 'H ~> 1.0', 'Sm >=1.12' -> {'Sm': '>= 1.12.0', ...}. Operators are the ones UDB's definedBy uses (>=, >, <=, <, ~>, =);
    the version must contain a dot, so 'SXLEN = 64' is never read as a version. Written as 'op version' (UDB's usual spacing)."""
    return {m.group(1): f"{m.group(2)} {m.group(3)}"
            for m in re.finditer(r"\b([A-Z][A-Za-z0-9]*)\s*(>=|<=|~>|>|<|=)\s*(\d+(?:\.\d+){1,2})\b", str(text or ""))}


def parse_param_conditions(text, self_name=None, known_params=None):
    """'NAME = value' / 'NAME == value' / 'NAME != value' / 'NAME includes value' on a real UDB parameter (any name with an
    underscore, checked against known_params) -> {name, equal|notEqual|includes: value}. Returns (conditions, not_encoded).
    Not encoded (flagged instead): a name UDB does not have, no parameter list, an 'if ...' clause or the parameter itself (a value
    rule), and any text joined with 'or' (written as allOf it would be wrong)."""
    conds, not_encoded = [], []
    text = str(text or "")
    found = list(re.finditer(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]*[A-Z0-9])\s*(==|!=|=|includes\b)\s*([A-Za-z0-9_.\-]+)", text))
    for m in found:
        has_or = bool(_OR_NOT.search(_clause(text, m.start())))
        pname, op, val = m.group(1), m.group(2), _param_value(m.group(3))
        said = f"{pname} {op} {m.group(3).strip('.,;')}"
        clause = text[:m.start()].rsplit(";", 1)[-1].strip().lower()
        if re.match(r"if\b", clause) or pname == self_name:
            not_encoded.append(f"'{said}': a value rule (an 'if ...' clause or the parameter itself), not when the parameter exists")
        elif has_or:
            not_encoded.append(f"'{said}': the text has 'or' / '|' / 'not' / 'unless' / 'except'; writing it as allOf would change its meaning")
        elif known_params is None:
            not_encoded.append(f"'{said}': no UDB parameter list was given, so the name cannot be checked")
        elif pname not in known_params:
            not_encoded.append(f"'{said}': UDB has no parameter '{pname}' (typo or renamed?)")
        else:
            conds.append({"name": pname, _PARAM_OP[op]: val})
    return conds, not_encoded


def parse_xlen_conditions(text, self_name=None):
    """'... AND SXLEN = 64' -> a UDB param condition. Returns (param_conditions, unknown_mentions, aliased, value_rules).
    A mention inside an 'if ...' clause ('if MXLEN = 32, SXLEN = 32') or naming the parameter itself limits the
    parameter's VALUES; it is not a condition for the parameter to exist, so it goes to value_rules, not definedBy."""
    conds, unknown, aliased, value_rules = [], [], [], []
    text = str(text or "")
    for m in re.finditer(r"\b([A-Z]{0,3}XLEN)\s*(?:==|=|is|includes)\s*(32|64)\b", text):
        x, n = m.group(1), int(m.group(2))
        target = XLEN_ALIASES.get(x, x)
        clause = text[:m.start()].rsplit(";", 1)[-1].strip().lower()
        if re.match(r"if\b", clause) or target == self_name:
            value_rules.append(f"{x} = {n}")
            continue
        if target in KNOWN_XLEN_PARAMS and _OR_NOT.search(_clause(text, m.start())):
            value_rules.append(f"{x} = {n} (the text has 'or' / 'not' / 'unless': not written as an 'and' condition)")
            continue
        if target in KNOWN_XLEN_PARAMS:
            # MXLEN is one integer in UDB (MTVEC_BASE_ALIGNMENT_* use 'equal'); SXLEN, UXLEN, VSXLEN, VUXLEN are arrays of supported values
            conds.append({"name": target, ("equal" if target == "MXLEN" else "includes"): n})
            if target != x:
                aliased.append(f"{x} -> {target}")
        else:
            unknown.append(f"{x} = {n}")
    return conds, unknown, aliased, value_rules


def _ext_tokens(t):
    """Extension-like words in a piece of Conditions text (capitalised, not a stopword, not a parameter or an XLEN name)."""
    tokens = [w.strip(".,") for w in re.split(r"[,\s]+", t)
              if w and w[0].isupper() and w.lower() not in _STOPWORDS
              and w.strip(".,").lower() not in ("true", "false")
              and not re.fullmatch(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+", w.strip(".,"))   # FOO_BAR is a parameter, not an extension
              and not re.fullmatch(r"[A-Z]{0,3}XLEN", w.strip(".,"))]   # XLEN fields are params, not extensions
    return list(dict.fromkeys(tokens))


# "X and any of A, B" / "X and none of A, B": a group inside an 'and' list, written as anyOf / noneOf inside the allOf.
GROUP_OPS = (("any of", "anyOf"), ("none of", "noneOf"))


def _nested_groups(t):
    """'and'-joined clauses where at least one starts with 'any of' / 'none of' -> (plain names, [{op, instances}]); else None."""
    clauses = [c.strip() for c in re.split(r"\s+and\s+", t, flags=re.I) if c.strip()]
    if len(clauses) < 2:
        return None
    plain, groups = [], []
    for c in clauses:
        op = next((o for w, o in GROUP_OPS if c.lower().startswith(w + " ")), None)
        toks = _ext_tokens(c[len("any of "):] if op == "anyOf" else c[len("none of "):] if op == "noneOf" else c)
        if op and len(toks) > 1:
            groups.append({"op": op, "instances": toks})
        elif op == "noneOf" and toks:
            groups.append({"op": op, "instances": toks})
        else:
            plain += toks
    return (list(dict.fromkeys(plain)), groups) if groups else None


def parse_conditions_freetext(text):
    if not text or not str(text).strip():
        return [], "missing", "Conditions column is empty -- falling back to extension: I, which is the weakest possible answer and very likely wrong. A Normative Rule Tag, if one exists, should be filled in instead of leaving this to guesswork."
    t = str(text).strip()
    tl = t.lower()
    tokens = _ext_tokens(t)
    if not tokens:
        return [], "guess", f"No extension-like tokens found in '{t[:60]}'"
    # 'If X unimplemented then ro0 else [if Y is implemented then <value rule>] ...': the field only exists with X (without it, it is
    # read-only 0), so X alone is the condition; extensions in the later 'if ... then' clauses only choose among the values.
    m = re.match(r"\s*if\s+(.+?)\s+(?:is\s+)?(?:unimplemented|not\s+implemented|not\s+supported)\s+then\b", t, re.I)
    if m and len(tokens) > 1 and len(_ext_tokens(m.group(1))) == 1:
        x = _ext_tokens(m.group(1))
        return ([{"kind": "extension", "instances": x}], "medium",
                f"Text is 'If {m.group(1)} unimplemented then ... else ...': written as {x[0]} only; the other extensions "
                f"({[k for k in tokens if k not in x]}) sit in the later value rules. Confirm.")
    nested = _nested_groups(t)
    neg = set()
    for cl in re.split(r"[;,]", t):
        if re.match(r"\s*if\b", cl, re.I):        # 'If S-mode unimplemented then ...' is a rule on the values, not an exclusion
            continue
        neg |= set(re.findall(r"(?i:\b(?:not|except|without|unless))\s+(?:the\s+|an?\s+)?([A-Z][A-Za-z0-9-]*)", cl))
        neg |= set(re.findall(r"\b([A-Z][A-Za-z0-9-]*)\s+(?:is\s+|are\s+)?(?i:not\s+(?:supported|implemented|present)|unimplemented)\b", cl))
    neg &= set(tokens)
    if neg:
        kept = [x for x in tokens if x not in neg]
        why = (f"The text excludes {sorted(neg)} ('not' / 'except' / 'without' / 'unless'); an exclusion is not encoded (UDB would need "
               "noneOf), so those extensions were left out. Check definedBy by hand.")
        if not kept:
            return [], "guess", why
        if nested:          # an exclusion inside an 'any of' group: drop it from the group too
            plain, groups = nested
            plain = [x for x in plain if x not in neg]
            groups = [dict(gr, instances=[x for x in gr["instances"] if x not in neg]) for gr in groups]
            groups = [gr for gr in groups if gr["instances"]]
            if groups:
                return [{"kind": "extension", "instances": plain, "op": "allOf", "groups": groups}], "low", why
        return [{"kind": "extension", "instances": kept, **({"op": "allOf"} if " and " in tl and len(kept) > 1 else {})}], "low", why
    if nested:
        plain, groups = nested
        return ([{"kind": "extension", "instances": plain, "op": "allOf", "groups": groups}], "medium",
                "Text says 'and' with an 'any of' / 'none of' group: written as allOf with that group nested (anyOf / noneOf). Confirm.")
    if " and " in tl and len(tokens) > 1:
        return ([{"kind": "extension", "instances": tokens, "op": "allOf"}], "medium",
                "Text says 'and', so written as ALL of these extensions (allOf). "
                "Confirm it does not mean 'either'.")
    if "any of" in tl and len(tokens) > 1:
        return [{"kind": "extension", "instances": tokens}], "high", ""
    if len(tokens) == 1:
        return [{"kind": "extension", "instances": tokens}], "high", ""
    return ([{"kind": "extension", "instances": tokens}], "medium",
            f"Multiple extensions ({tokens}), no clear and/or wording -- "
            "defaulted to 'any of', please confirm.")


# -----------------------------------------------------------------------
# PART C: read the sheet, resolving extension via tag first, free text second
# -----------------------------------------------------------------------

def _labels_for(name, names):
    """Labels a cell may use for one of several names in a row: the full name, and the part after the names' common prefix
    (MCOUNTINHIBIT_MASK / MCOUNTINHIBIT_VALUE -> MASK / VALUE)."""
    pre = 0
    split = [n.split("_") for n in names]
    while all(len(x) > pre + 1 for x in split) and len({tuple(x[:pre + 1]) for x in split}) == 1:
        pre += 1
    short = "_".join(name.split("_")[pre:])
    return [name] + ([short] if short and short != name else [])


def per_name_text(cell, name, names):
    """A cell of a row holding several names may give each name its own text: "MCOUNTINHIBIT_MASK: ...  MCOUNTINHIBIT_VALUE: ..." (or the
    short labels MASK: / VALUE:), each label at the start of the cell or of a line, or after ';'. Used only when EVERY name has a label;
    returns (text for this name, True), else (the cell unchanged, False)."""
    if cell is None or len(names) < 2:
        return cell, False
    t = str(cell)
    found = {}
    for n in names:
        alts = "|".join(re.escape(x) for x in sorted(_labels_for(n, names), key=len, reverse=True))
        ms = list(re.finditer(r"(?:^|[\n;])\s*(?:" + alts + r")\s*:", t, re.I))
        if len(ms) != 1:
            return cell, False
        found[n] = ms[0]
    order = sorted(found.items(), key=lambda kv: kv[1].start())
    shared = t[:order[0][1].start()].strip().strip(";").strip()      # text before the first label is about every name: kept for each
    for i, (n, m) in enumerate(order):
        if n == name:
            end = order[i + 1][1].start() if i + 1 < len(order) else len(t)
            own = t[m.end():end].strip().strip(";").strip()
            return ((shared + "\n" + own) if shared else own), True
    return cell, False


def _expand_bundled_names(rows, name_ix, per_name_cols=None):
    """A Name cell that holds several names (newline, "/", comma or semicolon) is ONE sheet row describing several parameters.
    Every Yes row must become YAML, so such a row is split: one entry per name, each with the row's shared text and a note saying so.
    A cell in per_name_cols ({column index: column name}: Description, Legal Values, Conditions) that labels a text for every name gives
    each name its own text (per_name_text)."""
    per_name_cols = per_name_cols or {}
    for row in rows:
        if not row or not any(row) or not row[name_ix]:
            yield row, None
            continue
        parts = [p.strip() for p in re.split(r"[\n/,;]", str(row[name_ix])) if p.strip()]
        if len(parts) > 1:
            for p in parts:
                r = list(row)
                r[name_ix] = p
                own = []
                for ix in per_name_cols:
                    if ix is not None and ix < len(r):
                        r[ix], hit = per_name_text(r[ix], p, parts)
                        if hit:
                            own.append(ix)
                mine = [per_name_cols[ix] for ix in own]
                shared = [c for c in ("Description", "Legal Values", "Conditions") if c not in mine]
                head = f"split from a sheet row that holds {len(parts)} names ({', '.join(parts)}): each file gets the row's shared "
                tail = ". Confirm the text fits this name on its own, or split the row in the sheet."
                note = (head + "Description, Legal Values and Conditions" + tail if not mine else      # unchanged wording for unlabelled cells
                        head + (" and ".join(shared) if shared else "nothing") + "; its own " + " and ".join(mine)
                        + " from the label for this name in the cell" + tail)
                yield tuple(r), note
        else:
            yield row, None


# Prose in a Conditions cell is not an extension name. Words such as "Applies", "ISA" or "Pointer-masking" start with a capital letter and
# used to be taken as extensions, which UDB's schema rejects (names look like Sm, S, Zicbom). Free-text candidates are therefore checked
# against the extension files of the real UDB checkout. These three prose forms map to a real extension (UDB: U, S and Sm).
EXTENSION_ALIASES = {"U-mode": "U", "S-mode": "S", "M-mode": "Sm"}


def load_known_extensions(schema_dir=None, ext_dir=None):
    """Names of the extension files in UDB (spec/std/isa/ext). Derived from --schema-dir (<udb>/spec/schemas) unless --ext-dir is given.
    Returns None when the folder cannot be found: then free-text extension names are NOT checked (the run says so)."""
    d = Path(ext_dir) if ext_dir else (Path(schema_dir).parent / "std" / "isa" / "ext" if schema_dir else None)
    if not d or not d.is_dir():
        return None
    names = set()
    for f in d.glob("*.yaml"):
        try:
            y = yaml.safe_load(open(f, encoding="utf-8"))
            if isinstance(y, dict) and y.get("name"):
                names.add(str(y["name"]))
        except Exception:
            pass
    return names or None


def keep_real_extensions(impl_defs, known_exts, flags):
    """Free-text extension candidates -> only names that are real UDB extensions (after the prose aliases). Says what it dropped."""
    out, dropped, aliased = [], [], []
    for d in impl_defs:
        if d.get("kind") != "extension":
            out.append(d); continue
        def real(names):
            kept = []
            for x in names:
                y = EXTENSION_ALIASES.get(x, x)
                if y != x:
                    aliased.append(f"{x} -> {y}")
                if y in known_exts:
                    if y not in kept:
                        kept.append(y)
                else:
                    dropped.append(x)
            return kept
        kept = real(d.get("instances", []))
        groups = [dict(gr, instances=k) for gr in d.get("groups", []) for k in [real(gr["instances"])] if k]
        if kept or groups:
            out.append(dict(d, instances=kept, **({"groups": groups} if groups else {})))
    if aliased:
        flags.append(f"conditions [prose mapped to an extension]: {', '.join(aliased)} (UDB extensions U, S and Sm are the user, supervisor and machine privilege levels). Confirm.")
    if dropped:
        flags.append(f"conditions [ignored words]: {sorted(set(dropped))} are not UDB extension names, so they were not used.")
    if not any(d.get("kind") == "extension" for d in out):
        flags.append("conditions [no extension found]: no real UDB extension name in the Conditions text; extension I is the fallback and is very likely wrong. "
                     "Fill the Normative Rule Tag or write the extension name in the Conditions cell.")
    return out


def unsure_fields(flags):
    """Which fields the rules had to guess. definedBy: any 'conditions [...]' flag except the ones that do not report doubt about the result:
    a parameter condition that was added or a prose privilege level that was mapped (both only ask to confirm a detail), and 'tag found but
    not usable' (it only explains why the free text was used; a doubtful free-text parse carries its own medium/low/missing flag).
    schema: any 'legal_values [...]' flag."""
    out = set()
    for f in flags:
        if f.startswith("conditions [") and not f.startswith(("conditions [param condition added]", "conditions [prose mapped", "conditions [tag found but not usable]")):
            out.add("definedBy")
        if f.startswith("legal_values ["):
            out.add("schema")
    return out


def restrict_to_unsure_fields(override, flags):
    """--llm-policy when-unsure: keep Claude's answer only for the fields the rules were unsure about. Returns (override or None, fields kept from the rules)."""
    unsure = unsure_fields(flags)
    kept = [k for k in ("schema", "definedBy") if k in override and k not in unsure]
    new = {k: v for k, v in override.items() if k in unsure}
    return (new or None), kept


def gap_fields(entry, flags):
    """--llm-policy fill-gaps: the fields the rules left with NO answer: an empty schema ({}), or a definedBy that is only the
    fallback (Conditions empty, no extension-like word, or only words that are not UDB extensions: 'conditions [missing' /
    'conditions [guess' / 'conditions [no extension found'). A rule's answer is never
    replaced, even a doubtful one (on the Nov sheet, when-unsure let Claude replace VSXLEN / VUXLEN schemas the rules had right)."""
    out = set()
    if not entry.get("json-schema"):
        out.add("schema")
    if any(f.startswith(("conditions [missing", "conditions [guess", "conditions [no extension found")) for f in flags):
        out.add("definedBy")
    return out


def strip_markup(cell):
    """Editor marks around a cell ('**mseccfg_pmm', ' **norm:x') are not part of the value (the sheet's editors mark changed
    cells this way). Only a run of 2+ asterisks at the start or end is removed. Returns (text, removed?)."""
    if cell is None:
        return None, False
    s = str(cell)
    t = re.sub(r"\s*\*{2,}\s*$", "", re.sub(r"^\s*\*{2,}\s*", "", s))
    return t, t.strip() != s.strip()


def fix_set_brackets(cell):
    """'{0,1]' or '[0,1}' (mismatched brackets, a typo) -> '{0,1}'. Matched brackets are left alone. Returns (text, fixed?)."""
    if cell is None:
        return cell, False
    s = str(cell).strip()
    if len(s) > 1 and ((s[0], s[-1]) in (("{", "]"), ("[", "}"))) and not re.search(r"[{}\[\]]", s[1:-1]):
        return "{" + s[1:-1] + "}", True
    return cell, False


def pick_tag(tag, by_tag):
    """A cell holding several tags ('norm:vsxlen, norm:hstatus_vsxl_op'): the first one that resolves to an extension is used.
    Returns (tag to use, note or None)."""
    tags = list(dict.fromkeys(re.findall(r"norm:[A-Za-z0-9_\-]+", tag or "")))   # a tag repeated in one cell counts once
    if len(tags) <= 1:
        return (tags[0] if tags and len(re.findall(r"norm:", tag)) > 1 else tag), None
    for t in tags:
        usable, instance, _ = resolve_impl_defs(t, by_tag)
        if usable and instance:
            return t, f"the cell holds {len(tags)} tags {tags}; used '{t}', the first that resolves to an extension"
    return tags[0], f"the cell holds {len(tags)} tags {tags}; none resolves to an extension, so '{tags[0]}' is reported below"


def row_id_suffix(pointer):
    """The sub-number of a row id: 'U099.7' -> '7', 'U099m.16' -> '16', 'U099s16' -> '16'. It must be set off from the id's own number by a
    dot or a letter; a plain id ('U3', 'U003') has no sub-number (None), so two plain rows with one Name stay duplicates, not new names."""
    m = re.fullmatch(r"\s*([A-Za-z]+\d+)([A-Za-z]*)(\.?)(\d+)\s*", str(pointer or ""))
    return m.group(4) if m and (m.group(2) or m.group(3)) else None


def read_sheet(xlsx_path, sheet_name, by_tag, assessment=None, known_exts=None, known_params=None):
    if not Path(xlsx_path).is_file():
        sys.exit(f"Sheet not found: {xlsx_path}")
    wb = openpyxl.load_workbook(xlsx_path)
    if sheet_name not in wb.sheetnames:
        sys.exit(f"The workbook has no tab called '{sheet_name}'. Tabs found: {wb.sheetnames}")
    ws = wb[sheet_name]
    hdr = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(hdr) if h}
    needed = ["Name", "Description/Concept", "Legal Values", "Conditions"]
    missing = [n for n in needed if n not in col]
    if missing:
        sys.exit(f"Sheet is missing expected column(s): {missing}")
    if assessment is not None and "Assessment" not in col:
        sys.exit(f"--assessment {assessment} was given but the '{sheet_name}' tab has no 'Assessment' column. "
                 "Without it every row would be dropped, so nothing was written.")
    has_tag_col = "Normative Rule Tag" in col
    # optional "Long name" column (header matched ignoring case, spaces and underscores). Only the sheet cell is used: never UDB's long_name.
    long_ix = next((i for h, i in col.items() if re.sub(r"[\s_]+", "", str(h)).lower() == "longname"), None)

    entries, skipped = [], []
    rows = list(_expand_bundled_names(ws.iter_rows(min_row=2, values_only=True), col["Name"],
                                      {col["Description/Concept"]: "Description", col["Legal Values"]: "Legal Values",
                                       col["Conditions"]: "Conditions"}))
    ptr_ix = col.get("Master list pointer")
    # Yes rows that share one Name but have different row ids ending in a number (U099.7 / U099.16: one CSR field, one row per
    # legal encoding) are different parameters: each gets the id's number appended, so neither is dropped as a duplicate.
    ids_by_name = {}
    for row, _ in rows:
        if not row or not any(row) or not row[col["Name"]]:
            continue
        if assessment is not None and str(row[col["Assessment"]]).strip().lower() != assessment.strip().lower():
            continue
        nm = strip_markup(row[col["Name"]])[0].strip().upper()
        ids_by_name.setdefault(nm, []).append(row[ptr_ix] if ptr_ix is not None else None)
    suffix_names = {nm for nm, ids in ids_by_name.items()
                    if len(ids) > 1 and all(row_id_suffix(i) for i in ids) and len({row_id_suffix(i) for i in ids}) == len(ids)}
    for row, split_note in rows:
        if not row or not any(row):
            continue

        # --assessment Yes : only rows whose Assessment cell is exactly that value
        if assessment is not None:
            a = row[col["Assessment"]] if "Assessment" in col else None
            if str(a).strip().lower() != assessment.strip().lower():
                continue

        if not row[col["Name"]]:
            pointer = row[col["Master list pointer"]] if "Master list pointer" in col else "?"
            skipped.append((f"<no name -- pointer {pointer}>",
                "this row has no Name assigned yet."))
            continue

        name_cell, name_marked = strip_markup(row[col["Name"]])
        name_orig = name_cell.strip()
        name = name_orig.upper()   # UDB names must match ^[A-Z][A-Z_0-9]*$
        desc_cell, desc_marked = strip_markup(row[col["Description/Concept"]] or "")
        desc = desc_cell.strip()
        legal_raw, bracket_fixed = fix_set_brackets(row[col["Legal Values"]])
        cond_raw = row[col["Conditions"]]
        tag = row[col["Normative Rule Tag"]] if has_tag_col else None
        tag_marked, tag_note = False, None
        if tag is not None:
            tag, tag_marked = strip_markup(tag)
            tag = " ".join(str(tag).split()) or None      # a tab or a trailing space in the cell must not make a real tag look "not found"
            tag, tag_note = pick_tag(tag, by_tag)
        pre_flags = []
        if name in suffix_names:
            sfx = row_id_suffix(row[ptr_ix])
            pre_flags.append(f"name [made unique from the row id]: {len(ids_by_name[name])} Yes rows share the Name '{name_orig}' "
                             f"({', '.join(str(i) for i in ids_by_name[name])}); this one (row {row[ptr_ix]}) is written as "
                             f"{name}_{sfx}. Confirm the real parameter name with the sheet owner.")
            name = f"{name}_{sfx}"
        if name_marked or desc_marked or tag_marked:
            pre_flags.append("cells [markup removed]: '**' editor marks were removed from "
                             + ", ".join(c for c, m in (("Name", name_marked), ("Description", desc_marked),
                                                        ("Normative Rule Tag", tag_marked)) if m))
        if tag_note:
            pre_flags.append(f"tag [several in one cell]: {tag_note}")
        if bracket_fixed:
            pre_flags.append(f"legal_values [bracket typo fixed]: '{row[col['Legal Values']]}' read as '{legal_raw}'; fix the cell")

        bools = parse_bool_array(name, legal_raw, known_params)
        requirements = None
        if bools:
            schema, s_conf, s_note, requirements = bools
            arr = None
        else:
            schema, s_conf, s_note = parse_legal_values(legal_raw)
            arr, phrase = as_supported_set(schema, legal_raw, cond_raw)
        if arr:
            schema, s_conf = arr, "medium"
            s_note = (f"The sheet says '{phrase}', read as: the hart may support several of {arr['items']['enum']}. "
                      "Written as UDB's array of supported values (at least one). Confirm it does not mean a single value.")

        flags = list(pre_flags)
        if split_note:
            flags.append(f"name [split]: {split_note}")
        if name != name_orig:
            flags.append(f"name [normalized]: sheet says '{name_orig}', UDB requires upper case -> '{name}'")
        # --- extension resolution: tag first, free text only as fallback ---
        impl_defs = []
        from_text = False
        if tag:
            usable, instance, rkind = resolve_impl_defs(tag, by_tag)
            if usable and instance and rkind == "base":
                # Base-ISA rules (instance 'RV32I', 'Any') name no extension. James's exporter maps
                # kind 'base' to extension I; do the same, and say so.
                impl_defs = [{"kind": "extension", "instances": ["I"]}]
                c_conf = "high"
                flags.append(f"conditions [tag is a base-ISA rule]: tag '{tag}' has instance '{instance}', which is "
                             "not an extension. Written as extension I (James's convention). Confirm.")
            elif usable and instance:
                impl_defs = [{"kind": "extension", "instances": [instance] if isinstance(instance, str) else list(instance)}]
                c_conf = "high"
            else:
                if tag not in by_tag:
                    why = f"tag '{tag}' was not found in normative_rule_defs (typo, or the folder is missing)"
                elif usable:
                    why = (f"tag '{tag}' resolves to {usable} but names no extension instance, "
                           "so there is nothing safe to write")
                else:
                    why = (f"tag '{tag}' exists in the real normative rules but isn't marked "
                           "impl-def-behavior, so it can't be trusted as an extension source")
                flags.append(f"conditions [tag found but not usable]: {why}. Falling back to free text.")
                impl_defs, c_conf, c_note = parse_conditions_freetext(cond_raw)
                from_text = True
                if c_conf != "high":
                    flags.append(f"conditions [{c_conf}, free-text fallback]: {c_note}")
        else:
            impl_defs, c_conf, c_note = parse_conditions_freetext(cond_raw)
            from_text = True
            if c_conf != "high":
                flags.append(f"conditions [{c_conf}, no tag -- free text only]: {c_note}")
        if from_text and known_exts and impl_defs:
            impl_defs = keep_real_extensions(impl_defs, known_exts, flags)
        ext_names = {n for d in impl_defs if d.get("kind") == "extension"
                     for n in d.get("instances", []) + [m for gr in d.get("groups", []) for m in gr["instances"]] if isinstance(n, str)}
        if not from_text and cond_raw and known_exts:
            extra = [x for x in dict.fromkeys(_ext_tokens(str(cond_raw))) if x in known_exts and x not in ext_names]
            if extra:
                flags.append(f"conditions [NOT USED]: the Conditions cell names {extra}, but the tag gave {sorted(ext_names)} and the tag "
                             "is used for the extension. Check whether the file also needs them.")
        ext_versions = {}
        for x, v in parse_ext_versions(cond_raw).items():
            if x in ext_names:
                ext_versions[x] = v
            else:
                flags.append(f"conditions [NOT ENCODED]: version '{x} {v}' -- '{x}' is not an extension written to this file.")
        if ext_versions:
            flags.append(f"conditions [version added]: {ext_versions} from the Conditions text; confirm")

        param_conds, unknown_x, aliased_x, value_rules = parse_xlen_conditions(cond_raw, name)
        if value_rules:
            flags.append(f"conditions [NOT ENCODED, value rule]: {value_rules} limit the values (an 'if ...' clause or the "
                         "parameter itself), not when the parameter exists. Not written to definedBy; UDB puts such "
                         "rules in a requirements block, which the generator does not write yet.")
        if param_conds:
            note = f" ({', '.join(sorted(set(aliased_x)))}: UDB has no HSXLEN; real files use SXLEN)" if aliased_x else ""
            flags.append(f"conditions [param condition added]: {param_conds}{note} -- 'includes' (an array of supported values) or 'equal' "
                         "(MXLEN, one value) is a guess for '=', confirm")
        for u in unknown_x:
            flags.append(f"conditions [NOT ENCODED]: '{u}' -- not a UDB parameter name (UDB has MXLEN, SXLEN, UXLEN, "
                         "VSXLEN, VUXLEN). Needs a human to pick the right parameter.")
        other_conds, other_not = parse_param_conditions(cond_raw, name, known_params)
        if other_conds:
            param_conds = param_conds + other_conds
            flags.append(f"conditions [param condition added]: {other_conds} -- read from 'NAME = value' / 'NAME includes value' "
                         "on a real UDB parameter; confirm")
        for why in other_not:
            flags.append(f"conditions [NOT ENCODED]: {why}. Add the param condition by hand.")
        handled = {c["name"] for c in other_conds} | {w.split("'")[1].split()[0] for w in other_not}
        for pname in dict.fromkeys(re.findall(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b", str(cond_raw or ""))):
            if pname in handled:
                continue
            flags.append(f"conditions [NOT ENCODED]: the text depends on parameter '{pname}'. Not written as an "
                         "extension; add the param condition by hand (and check the name exists in UDB).")
        cmp = re.findall(r"\b([A-Z]{0,3}XLEN)\s*(>=|<=|>|<|\u2264|\u2265)\s*(\d+|[A-Z]{0,3}XLEN\b)", str(cond_raw or ""))
        if cmp:
            flags.append(f"conditions [NOT ENCODED, value rule]: {[' '.join(c) for c in cmp]} -- a comparison on an XLEN that "
                         "limits the values ('... then {..} else {..}'), not when the parameter exists. Not written; check by hand.")
        bit_rule = re.search(r"\bbit\s+\d+\s+(?:must be|is)\s+(?:[01]|true|false)\b", str(cond_raw or ""), re.I)
        if bit_rule and schema.get("type") != "array":
            flags.append(f"legal_values [NOT ENCODED]: the Conditions cell says '{bit_rule.group(0)}', so the parameter seems to hold "
                         "one value per bit (an array, as in the reviewer's U005 review), but the sheet does not say how many bits. "
                         "The Legal Values were written as given. Write e.g. 'array of 32 booleans; bit 1 is false' in Legal "
                         "Values to get the array form.")
        if s_conf != "high":
            flags.append(f"legal_values [{s_conf}]: {s_note}")
        long_cell = " ".join(str(row[long_ix]).split()) if long_ix is not None and long_ix < len(row) and row[long_ix] is not None else ""
        if long_cell and split_note:
            flags.append(f"long_name [NOT USED]: the Long name cell ('{long_cell[:60]}') belongs to a row holding several names; "
                         "set to the parameter name. Split the row to give each name its own long name.")
            long_cell = ""
        if long_cell:
            flags.append("long_name [from the Long name column]: written as the sheet gives it; confirm the wording")
        else:
            flags.append("long_name [set to the parameter name]: mentor decision for the Parms tab; "
                         "replace later if real long names are written")

        tag_used = bool(tag and impl_defs and "tag found but not usable" not in " ".join(flags))
        entries.append({
            "name": name,
            "long-name": long_cell or name,
            "description": desc,
            "json-schema": schema,
            "impl-defs": impl_defs if impl_defs else [{"kind": "extension", "instances": ["I"]}],
            "_flags": flags,
            "_param_conds": param_conds,
            "_ext_versions": ext_versions,
            "_requirements": requirements,
            "_raw": {"name": name, "description": desc, "legal_values": legal_raw,
                     "conditions": cond_raw, "tag": tag, "tag_resolved": tag_used},
            # a row holding several names points to one UDB file at most: score none of the split names against it (one file, many names)
            "_udb_name": ((str(row[col["Current UDB name"]]).strip() or None) if "Current UDB name" in col and row[col["Current UDB name"]]
                          and not split_note else None),
            "_tag_used": tag_used,
        })
    return entries, skipped


def scored_rows(xlsx_path, sheet_name="Parms", assessment="Yes"):
    """[(file name the generator writes, the row's Current UDB name or None)] in sheet order, named exactly as read_sheet names them
    (markup removed, several names split, PMLEN-style row-id suffixes) and with a repeated name kept once (prepare_entries writes only the
    first). The scorer and the reviewer use this, so they always compare the file that was really written with the right real file."""
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        entries, _ = read_sheet(xlsx_path, sheet_name, {}, assessment or None)
    out, seen = [], set()
    for e in entries:
        n = e["name"].upper()
        if n in seen:
            continue
        seen.add(n)
        out.append((n, e.get("_udb_name")))
    return out


# -----------------------------------------------------------------------
# PART D: structured fields -> real UDB YAML (James' exact logic)
# -----------------------------------------------------------------------

def build_udb_yaml(param):
    name = param["name"]
    desc = param.get("description", "")
    note = param.get("note", "")
    if desc and note:
        description = f"{desc}\nNOTE: {note}"
    elif desc:
        description = desc
    elif note:
        description = f"NOTE: {note}"
    else:
        description = ""

    extension_names, groups = [], []
    ext_op = "anyOf"
    for impldef in param.get("impl-defs", []):
        if impldef.get("op") == "allOf":
            ext_op = "allOf"
        if impldef.get("kind") == "extension":
            extension_names += [n for n in impldef.get("instances", []) if isinstance(n, str)]
            groups += impldef.get("groups", [])
        elif impldef.get("kind") == "base":
            extension_names.append("I")
    vers = param.get("_ext_versions") or {}
    ext = lambda n: {"name": n, "version": vers[n]} if n in vers else {"name": n}
    # a group of one ('X and any of A' after unknown names were dropped) is just one more name in the allOf, except noneOf
    nest = [{gr["op"]: [ext(n) for n in gr["instances"]]} for gr in groups if len(gr["instances"]) > 1 or gr["op"] == "noneOf"]
    extension_names += [gr["instances"][0] for gr in groups if len(gr["instances"]) == 1 and gr["op"] != "noneOf"]
    if not extension_names and not nest:
        extension_names = ["I"]
    if nest:
        items = [ext(n) for n in extension_names] + nest
        defined_by = {"extension": items[0] if len(items) == 1 else {"allOf": items}}
    elif len(extension_names) == 1:
        defined_by = {"extension": ext(extension_names[0])}
    else:
        defined_by = {"extension": {ext_op: [ext(n) for n in extension_names]}}
    if param.get("_param_conds"):
        defined_by = {"allOf": [defined_by] + [{"param": pc} for pc in param["_param_conds"]]}

    out = {
        "$schema": "param_schema.json#",
        "kind": "parameter",
        "name": name,
        "long_name": param["long-name"],
        "description": description,
        "schema": param.get("json-schema", {}),
        "definedBy": defined_by,
    }
    if param.get("_requirements"):
        out["requirements"] = param["_requirements"]
    ov = param.get("_override") or {}      # set by the Claude step (llm_structurer.py)
    if ov.get("schema"):
        out["schema"] = ov["schema"]
    if ov.get("definedBy"):
        out["definedBy"] = ov["definedBy"]
    return out


def sheet_udb_names(xlsx_path, sheet_name="Parms"):
    """Every name in the sheet's 'Current UDB name' column (all rows, not only Yes rows)."""
    ws = openpyxl.load_workbook(xlsx_path, data_only=True)[sheet_name]
    hdr = [c.value for c in ws[1]]
    if "Current UDB name" not in hdr:
        return set()
    i = hdr.index("Current UDB name")
    out = set()
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[i]:
            out.update(x.strip() for x in re.split(r"[,\n;/]", str(row[i])) if x.strip())
    return out


def get_validator(schema_dir):
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource
    import os
    resources = []
    for fn in os.listdir(schema_dir):
        if fn.endswith(".json"):
            d = json.load(open(Path(schema_dir) / fn))
            resources.append((fn, Resource.from_contents(d)))
    registry = Registry().with_resources(resources)
    schema = json.load(open(Path(schema_dir) / "param_schema.json"))
    return Draft7Validator(schema, registry=registry)


def validate_all(outdir, schema_dir):
    try:
        validator = get_validator(schema_dir)
    except ImportError:
        return None, "pip install jsonschema referencing"
    results = {}
    for f in sorted(Path(outdir).glob("*.yaml")):
        d = yaml.safe_load(open(f))
        errors = list(validator.iter_errors(d))
        results[f.name] = errors[0].message if errors else None
    return results, None


def prepare_entries(entries, skipped, llm_fn=None, policy="fill-gaps"):
    """STRUCTURER step: drops duplicate names (listed in `skipped`) and applies the optional Claude step under the chosen policy.
    Returns [(entry, flags, used_tag)]. Used by the command line and by pipeline.py (same code, same result)."""
    prepared, seen_names = [], set()
    for e in entries:
        e = dict(e)                                    # work on a copy: the caller's entries stay usable (the structurer can run twice)
        flags = list(e.pop("_flags"))
        used_tag = e.pop("_tag_used")
        raw = e.pop("_raw")
        if e["name"] in seen_names:
            skipped.append((e["name"], "duplicate name: an earlier Yes row already wrote this file; "
                                       "this row was NOT written (it would have overwritten it)"))
            continue
        seen_names.add(e["name"])
        if llm_fn:
            ov, note = llm_fn(raw, e)
            if ov and policy == "when-unsure":
                ov, kept = restrict_to_unsure_fields(ov, flags)
                if kept:
                    note += f"  [policy when-unsure: rules' answer kept for {', '.join(kept)}]"
            elif ov and policy == "fill-gaps":
                gaps = gap_fields(e, flags)
                kept = [k for k in ("schema", "definedBy") if k in ov and k not in gaps]
                ov = {k: v for k, v in ov.items() if k in gaps} or None
                note += "  [policy fill-gaps: " + ("gap field(s) offered to Claude: " + ", ".join(sorted(gaps)) if ov else "no gap, rules kept") + "]"
                if kept and ov:
                    note += f" [rules' answer kept for {', '.join(kept)}]"
            flags.append(note)
            if ov:
                if used_tag and ov.get("definedBy"):
                    ov = {k: v for k, v in ov.items() if k != "definedBy"}      # when-unsure may have kept definedBy only
                    flags.append("llm: definedBy ignored because the normative rule tag already gave the extension")
                if e.get("_requirements") and ov.get("schema") and ov["schema"] != e.get("json-schema"):
                    e["_requirements"] = None
                    flags.append("requirements dropped: they were written for the sheet's schema, which the Claude step replaced")
                if ov:
                    e["_override"] = ov
                    if policy == "fill-gaps":       # name exactly the fields that now hold a value different from the rules' (after the tag guard)
                        base = {"long-name": e.get("name"), "description": "", **{k: v for k, v in e.items() if k != "_override"}}
                        rules = build_udb_yaml(base)
                        changed = sorted(k for k in ov if ov[k] != rules.get(k))
                        flags.append(f"llm: AI DRAFT for {', '.join(changed)} (policy fill-gaps; check against the spec)" if changed
                                     else "llm: Claude's answer equals the rules' (policy fill-gaps), nothing replaced")
        prepared.append((e, flags, used_tag))
    return prepared


def write_yaml_files(prepared, skipped, outdir):
    """WRITER step: one <NAME>.yaml per prepared entry (James's layout) and REVIEW_NEEDED.txt with every guess.
    Returns (written file names, rows whose extension came from a real tagged rule, [(name, yaml dict, flags, used_tag)])."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    olds = list(outdir.glob("*.yaml"))     # files of an earlier run would otherwise be validated and scored as if this run wrote them
    if olds and not (outdir / "REVIEW_NEEDED.txt").exists():
        sys.exit(f"{outdir} already holds {len(olds)} YAML files that this generator did not write (no REVIEW_NEEDED.txt there). "
                 "Write to a new folder; nothing was deleted.")
    for old in olds:
        old.unlink()
    review_lines, written, tag_resolved, drafts = [], [], 0, []
    for e, flags, used_tag in prepared:
        if used_tag:
            tag_resolved += 1
        udb_yaml = build_udb_yaml(e)
        out_path = outdir / f"{e['name'].upper()}.yaml"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("---\n")
            yaml.safe_dump(udb_yaml, f, sort_keys=False, allow_unicode=True)
        written.append(out_path.name)
        drafts.append((e["name"], udb_yaml, flags, used_tag))
        tag_note = " [extension resolved from real tagged normative rule, not a guess]" if used_tag else ""
        review_lines.append(f"{e['name']}:{tag_note}")
        for fl in flags:
            review_lines.append(f"  - {fl}")
        review_lines.append("")

    for name, reason in skipped:
        review_lines.append(f"{name}:\n  - SKIPPED (no file generated): {reason}\n")

    (outdir / "REVIEW_NEEDED.txt").write_text(
        f"{len(written)} YAML files generated ({tag_resolved} with the extension "
        f"resolved from a real tagged normative rule, not guessed from free text). "
        f"{len(skipped)} rows skipped.\n\n" + "=" * 60 + "\n\n" + "\n".join(review_lines)
    )
    return written, tag_resolved, drafts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--sheet", default="Parms")
    ap.add_argument("--rule-defs", default=str(Path(__file__).resolve().parent.parent / "data" / "normative_rule_defs"),
                     help="Path to the real normative_rule_defs/ folder (from riscv-isa-manual). "
                          "Without this, every row falls back to free-text parsing.")
    ap.add_argument("-o", "--output-dir", default="generated_yaml")
    ap.add_argument("--schema-dir", default=None)
    ap.add_argument("--ext-dir", default=None, help="UDB extension folder (<udb>/spec/std/isa/ext); default: derived from --schema-dir. "
                     "Free-text extension names are checked against it.")
    ap.add_argument("--assessment", default=None,
                     help="Only process rows whose Assessment column equals this (e.g. Yes).")
    import llm_backend
    llm_backend.add_arguments(ap, default="off")      # --llm off|cached|api|cli|auto (aliases claude, claude-cli), --dry-run N, --effort
    ap.add_argument("--llm-policy", choices=["always", "when-unsure", "fill-gaps"], default="fill-gaps",
                     help="fill-gaps (default) = use Claude only for a field the rules left empty (empty schema or the extension-I fallback) and never replace a rule answer; when-unsure = use Claude's answer only for a field the rules flagged as a guess, and keep the rules' answer where they were "
                          "confident; always = use Claude's answer for schema and definedBy on every row. (On the Oct 16 sheet with real saved answers: always "
                          "7/20 definedBy, when-unsure 11/20; see docs/LLM_POLICY.md.)")
    ap.add_argument("--udb-params", default=None,
                     help="Path to <riscv-unified-db>/spec/std/isa/param (real files used as few-shot examples).")
    ap.add_argument("--prompt-version", default="v1", help="Claude prompt version: prompts/<version>/system.md (only with --llm claude or cached)")
    ap.add_argument("--llm-cache", default="llm_cache", help="Folder where Claude answers are cached.")
    args = ap.parse_args()

    if not Path(args.rule_defs).is_dir():
        sys.exit(f"--rule-defs folder not found: {args.rule_defs}\n"
                 "Without it every Normative Rule Tag would be ignored and every extension guessed from free text, "
                 "silently. Point --rule-defs at the normative_rule_defs folder that ships with this repo.")
    if args.schema_dir and not (Path(args.schema_dir) / "param_schema.json").is_file():
        sys.exit(f"--schema-dir does not contain param_schema.json: {args.schema_dir} "
                 "(use <riscv-unified-db>/spec/schemas)")
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    by_tag = load_norm_rules(Path(args.rule_defs))
    known_exts = load_known_extensions(args.schema_dir, args.ext_dir)
    if known_exts:
        print(f"Checking free-text extension names against {len(known_exts)} real UDB extensions.")
    else:
        print("NOTE: no UDB extension folder found (give --schema-dir or --ext-dir): extension names taken from free text are NOT checked.")
    entries, skipped = read_sheet(args.xlsx, args.sheet, by_tag, args.assessment, known_exts, load_known_params(args.schema_dir))

    llm_backend.configure(args)
    llm_fn, meter, t0 = None, llm_backend.Meter(), __import__("time").time()
    mode, why = ("off", "--llm off") if args.llm == "off" else llm_backend.choose(args.llm, saved_dirs=[args.llm_cache])
    if mode != "off":
        import llm_structurer
        llm_structurer.use_prompt_version(args.prompt_version)
        validator = get_validator(args.schema_dir) if args.schema_dir else None
        llm_fn = llm_structurer.make_structurer(mode, args.udb_params, args.llm_cache, validator,
                                                exclude=sheet_udb_names(args.xlsx, args.sheet), meter=meter, limit=args.dry_run)
    prepared = prepare_entries(entries, skipped, llm_fn, args.llm_policy)
    if args.dry_run and mode != "off":
        llm_backend.dry_run_report(meter, min(args.dry_run, len(entries)), len(entries), __import__("time").time() - t0,
                                   llm_backend.settings(mode)["max_workers"], "rows")
        return
    if mode != "off":
        llm_backend.write_manifest(outdir, llm_backend.manifest_block(mode, why, meter, args.prompt_version))
    written, tag_resolved, _drafts = write_yaml_files(prepared, skipped, outdir)

    print(f"Read {len(entries) + len(skipped)} rows from '{args.sheet}'")
    print(f"Wrote {len(written)} YAML files to {outdir}/")
    print(f"  {tag_resolved} used the authoritative tagged-rule source for their extension")
    print(f"  {len(written) - tag_resolved} fell back to free-text parsing")
    print(f"Skipped {len(skipped)} rows -- see {outdir}/REVIEW_NEEDED.txt")

    if args.schema_dir:
        results, err = validate_all(outdir, args.schema_dir)
        if err:
            print(f"\nValidation skipped: {err}")
        else:
            ok = sum(1 for v in results.values() if v is None)
            print(f"\nValidated: {ok}/{len(results)} valid against {args.schema_dir}/param_schema.json")
            for fn, msg in results.items():
                if msg:
                    print(f"  INVALID {fn}: {msg}")


if __name__ == "__main__":
    main()
