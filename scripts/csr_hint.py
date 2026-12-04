#!/usr/bin/env python3
"""
A deterministic definedBy hint from the CSRs a parameter's description names (2026-11-09, ACCURACY_IMPROVEMENT.md D8).

The CSR files are read as they were at the unseen-set base commit (b8117283, 2026-06-25, the last commit before the 2026-07-01 cutoff) from the
full-history clone ../riscv-unified-db-full, so a CSR file added together with a new parameter can never give its answer away. CSR names are
looked for as whole lower-case words in the description (`mtvec`, `mstatus.FS`, `hstateen0`); the hint is the extension part of each named
CSR's definedBy (xlen and param conditions dropped). Tuned on dev rows only.
"""
import json, re, subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
FULL = REPO.parent / "riscv-unified-db-full"
BASE = "b8117283"
# CSR names that are also ordinary words in descriptions (chosen on dev rows only): "time" (the time CSR) appears in prose such as "at the same time"
STOP = {"time"}


def load_index(full=FULL, commit=BASE):
    """{csr name: definedBy} from the CSR files at `commit`. Reads git objects only; the clone is not changed."""
    files = subprocess.run(["git", "-C", str(full), "ls-tree", "-r", "--name-only", commit, "spec/std/isa/csr"],
                           capture_output=True, text=True, check=True).stdout.split()
    idx = {}
    for f in files:
        if not f.endswith(".yaml"):
            continue
        txt = subprocess.run(["git", "-C", str(full), "show", f"{commit}:{f}"], capture_output=True, text=True).stdout
        try:
            y = yaml.safe_load(txt)
        except Exception:
            continue
        if isinstance(y, dict) and y.get("kind") == "csr" and y.get("name") and y.get("definedBy"):
            idx[str(y["name"])] = y["definedBy"]
    return idx


def extension_part(d):
    """The extension condition of a CSR definedBy: {extension: X} kept; in an allOf, only the extension items (xlen / param dropped).
    Several extension items -> {extension: {allOf: [...]}} when each is a single name, else None (not guessed)."""
    if not isinstance(d, dict):
        return None
    if set(d) == {"extension"}:
        return d
    if set(d) == {"allOf"} and isinstance(d["allOf"], list):
        exts = [x for x in d["allOf"] if isinstance(x, dict) and set(x) == {"extension"}]
        if len(exts) == 1:
            return exts[0]
        if exts and all(set(x["extension"]) <= {"name", "version"} for x in exts):
            return {"extension": {"allOf": [x["extension"] for x in exts]}}
    return None


def mentioned(desc, idx):
    """CSR names that occur in the description as whole words (lower case as UDB writes them), in order of first mention."""
    found = {}
    for m in re.finditer(r"(?<![A-Za-z0-9_])([a-z][a-z0-9]*)(?![A-Za-z0-9_])", desc or ""):
        n = m.group(1)
        if n in idx and n not in STOP and n not in found:
            found[n] = m.start()
    return sorted(found, key=found.get)


def hint(desc, idx):
    """(definedBy or None, [csr names used]). Only when every named CSR with an extension part agrees on it: CSRs that disagree give no hint."""
    names = mentioned(desc, idx)
    parts = {}
    for n in names:
        e = extension_part(idx[n])
        if e is not None:
            parts.setdefault(json.dumps(e, sort_keys=True), []).append(n)
    if len(parts) != 1:
        return None, names
    k, used = next(iter(parts.items()))
    return json.loads(k), used
