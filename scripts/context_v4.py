#!/usr/bin/env python3
"""
Retrieved context for prompt v4 (benchmark_description_only.py). v4 = v3 (retrieved similar UDB parameter files as examples) plus:

  (a) rule text: only when a "tag would really resolve": a normative rule in data/normative_rule_defs that is marked impl-def-behavior,
      names this parameter and has a tag whose text is in James's norm-rules.json. Its text and its extension instance. No guessed
      "closest" rules.
  (b) CSR fields that reference the SIMILAR parameters (the retrieved examples), not this parameter: CSR name, field, location, type(),
      reset_value() (trimmed), the CSR's definedBy. A field is dropped if its text names a banned parameter (this parameter, any held-out
      or unseen name, and in sibling mode any sibling of this parameter), so the context never carries what an excluded file would.
  (c) the defining extension(s): the rule's instance and the CSRs' definedBy -> the extension YAML's name, long_name, latest versions and
      the start of its description.

It never reads spec/std/isa/param/ (no parameter file at all); the example names come from the caller, which takes them from the
retrieval pool (held-out and unseen files are not in it). Context.block asserts that no banned name appears in the text it returns.
"""
import collections, glob, json, re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
JAMES = REPO.parent / "james-fork" / "docs" / "crd" / "norm-rules.json"


def _flat(s, n):
    s = " ".join(str(s or "").split())
    return s[:n] + ("..." if len(s) > n else "")


class Context:
    def __init__(self, udb, rule_dir=REPO / "data" / "normative_rule_defs", james=JAMES, max_fields=6):
        udb = Path(udb)
        self.max_fields = max_fields
        self.text = {}
        if Path(james).exists():
            def walk(x):
                if isinstance(x, dict):
                    if str(x.get("name", "")).startswith("norm:") and isinstance(x.get("text"), str) and x["text"].strip():
                        self.text[x["name"]] = " ".join(x["text"].split())
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)
            walk(json.load(open(james, encoding="utf-8")))
        self.rules = collections.defaultdict(list)          # parameter name -> [(tag, instances)] for impl-def rules with text
        for f in sorted(Path(rule_dir).glob("*.yaml")):
            for r in (yaml.safe_load(open(f, encoding="utf-8")) or {}).get("normative_rule_definitions") or []:
                if not r.get("impl-def-behavior"):
                    continue
                ns = [r["name"]] if r.get("name") else list(r.get("names") or [])
                tags = [r["tag"]] if r.get("tag") else [t if isinstance(t, str) else (t or {}).get("name") for t in (r.get("tags") or [])]
                inst = r.get("instance") or r.get("instances")
                inst = [inst] if isinstance(inst, str) else [i for i in (inst or []) if isinstance(i, str)]
                for n in ns:
                    for t in tags:
                        if t in self.text:
                            self.rules[n].append((t, inst))
        self.fields = []                                     # (csr name, long name, definedBy json, field name, location, type, reset, full text)
        for f in sorted(glob.glob(str(udb / "spec/std/isa/csr/**/*.yaml"), recursive=True)):
            try:
                c = yaml.safe_load(open(f, encoding="utf-8"))
            except Exception:
                continue
            if not (isinstance(c, dict) and c.get("kind") == "csr"):
                continue
            for fn, fd in (c.get("fields") or {}).items():
                if not isinstance(fd, dict):
                    continue
                loc = next((fd[k] for k in ("location", "location_rv64", "location_rv32") if k in fd), None)
                self.fields.append((c.get("name"), _flat(c.get("long_name"), 80), json.dumps(c.get("definedBy")), fn, loc,
                                    fd.get("type()") or fd.get("type"), fd.get("reset_value()") or fd.get("reset_value"),
                                    json.dumps(fd, default=str)))
        self.ext_dir = udb / "spec/std/isa/ext"

    def rule_part(self, name):
        out, exts = [], []
        for t, inst in self.rules.get(name, []):
            out.append(f"- {t} (instance {', '.join(inst) or '-'}): {_flat(self.text[t], 600)}")
            exts += inst
        return out, exts

    def csr_part(self, examples, banned):
        """Fields that name one of the example parameters and no banned name."""
        pats = {e: re.compile(r"\b" + re.escape(e) + r"\b") for e in examples}
        ban = re.compile(r"\b(" + "|".join(map(re.escape, sorted(banned, key=len, reverse=True))) + r")\b") if banned else None
        out, exts, per_ex, seen = [], [], collections.Counter(), set()
        for csr, ln, dby, fn, loc, typ, rst, full in self.fields:
            used = [e for e, p in pats.items() if p.search(full)]
            if not used or (ban and (ban.search(full) or ban.search(dby))):
                continue
            # variety: one field per (CSR, example) and at most 2 per example (HPM_COUNTER_EN alone is used by 29 scountovf fields)
            if all((csr, e) in seen or per_ex[e] >= 2 for e in used):
                continue
            for e in used:
                seen.add((csr, e)); per_ex[e] += 1
            out.append(f"- CSR {csr} ({ln}), definedBy {_flat(dby, 160)}; field {fn} (location {loc}) uses {', '.join(used)}: "
                       f"type() = {_flat(typ, 220)}; reset_value() = {_flat(rst, 160)}")
            exts += re.findall(r'"name": "([A-Z][A-Za-z0-9]*)"', dby)
            if len(out) >= self.max_fields:
                break
        return out, exts

    def ext_part(self, exts):
        out = []
        for e in list(dict.fromkeys(exts))[:3]:
            f = self.ext_dir / f"{e}.yaml"
            if not f.exists():
                continue
            y = yaml.safe_load(open(f, encoding="utf-8")) or {}
            vers = [str(v.get("version")) for v in (y.get("versions") or []) if isinstance(v, dict)]
            out.append(f"- extension {e} ({_flat(y.get('long_name'), 80)}), versions {', '.join(vers[-3:])}: {_flat(y.get('description'), 300)}")
        return out

    def block(self, name, examples, banned):
        """(context text, which parts were found). examples: names of the retrieved example parameters. banned: names that must not
        appear (this parameter, held-out, unseen, siblings in sibling mode). Asserts that none of them is in the text."""
        banned = set(banned) | {name}
        r, e1 = self.rule_part(name)
        others = banned - {name}
        r = [l for l in r if not any(re.search(r"\b" + re.escape(b) + r"\b", l) for b in others)]   # a rule text naming another banned parameter is dropped
        c, e2 = self.csr_part([x for x in examples if x not in banned], banned)
        x = [l for l in self.ext_part(e1 + e2) if not any(re.search(r"\b" + re.escape(b) + r"\b", l) for b in banned)]
        parts = []
        if r:
            parts.append("Normative rule text (the implementation-defined rule for this parameter):\n" + "\n".join(r))
        if c:
            parts.append("UDB CSR fields that use the SIMILAR parameters above (not this one):\n" + "\n".join(c))
        if x:
            parts.append("Extension(s) named by that rule / those CSRs:\n" + "\n".join(x))
        text = ("CONTEXT FROM UDB AND THE SPEC (never this parameter's own file):\n" + "\n\n".join(parts)) if parts \
            else "CONTEXT FROM UDB AND THE SPEC: none found."
        # the rule part names this parameter by design (it is the rule FOR it); everything else must not name a banned parameter
        rest = "\n".join(c + x)
        hit = [b for b in banned if re.search(r"\b" + re.escape(b) + r"\b", rest)] + \
              [b for b in others if re.search(r"\b" + re.escape(b) + r"\b", "\n".join(r))]
        assert not hit, (name, hit)
        return text, {"rule": bool(r), "csr": len(c), "ext": len(x)}
