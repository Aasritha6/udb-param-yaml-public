#!/usr/bin/env python3
"""
The mentor's ask: generate one YAML file for each parameter in ground_truth.json and verify
that they conform to UDB's param_schema.json.

    python scripts/groundtruth_to_yaml.py --gt ground_truth.json --udb <riscv-unified-db clone> -o out_groundtruth

For every entry it writes <NAME>.yaml from what the JSON keeps:
  name, long_name, description      copied
  definedBy                         from defined_by.raw (the JSON keeps the full structure)
  schema                            rebuilt from value_type for binary / range / enum only
It cannot write what the JSON does not keep:
  schema for set / bitmask / value  the JSON keeps only a class. A placeholder {} is written and the
                                    file is marked INCOMPLETE (an empty schema still passes the schema
                                    check, which is why "valid" alone proves nothing)
  requirements                      the JSON keeps a text summary only

Then it validates every file against spec/schemas/param_schema.json (Draft-07, the draft the schema
declares) and, where the parameter still exists in UDB, compares with the real file.
Writes GROUNDTRUTH_YAML_REPORT.md. Nothing here calls an API.

Provenance: written in an earlier working session as the mentor's ask ("generate one YAML file per parameter in ground_truth.json and
verify them against param_schema.json"). Only change made here: integer-valued enums are rebuilt as type integer (one more file now matches).
"""
import argparse, collections, json, os
from pathlib import Path
import yaml


def rebuild_schema(p):
    t, d = p["value_type"]["type"], p["value_type"]["details"]
    if t == "binary": return {"type": "boolean"}, None
    if t == "range": return {"type": "integer", "minimum": d["minimum"], "maximum": d["maximum"]}, None
    if t == "enum":
        v = d["values"]   # integer-valued enums (for example [1, 2, 4]) are type integer in UDB, not string
        is_int = bool(v) and all(isinstance(x, int) and not isinstance(x, bool) for x in v)
        return {"type": "integer" if is_int else "string", "enum": v}, None
    return {}, f"schema cannot be rebuilt: the JSON keeps only the class '{t}'"


def make_validator(schema_dir):
    from jsonschema import Draft7Validator
    from referencing import Registry, Resource
    res = [(fn, Resource.from_contents(json.load(open(Path(schema_dir) / fn))))
           for fn in os.listdir(schema_dir) if fn.endswith(".json")]
    schema = json.load(open(Path(schema_dir) / "param_schema.json"))
    return Draft7Validator(schema, registry=Registry().with_resources(res))


def norm(d):
    d = dict(d)
    if isinstance(d.get("description"), str): d["description"] = d["description"].strip()
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--udb", required=True, help="riscv-unified-db clone")
    ap.add_argument("-o", "--out", default="out_groundtruth")
    a = ap.parse_args()
    udb = Path(a.udb)
    GT = json.load(open(a.gt, encoding="utf-8"))["parameters"]
    real = {}
    for f in (udb / "spec/std/isa/param").glob("*.yaml"):
        y = yaml.safe_load(open(f, encoding="utf-8"))
        if isinstance(y, dict) and y.get("kind") == "parameter": real[y["name"]] = y
    val = make_validator(udb / "spec/schemas")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    c = collections.Counter(); why = collections.Counter(); incomplete = []; invalid = []
    for p in GT:
        sch, note = rebuild_schema(p)
        y = {"$schema": "param_schema.json#", "kind": "parameter", "name": p["name"],
             "long_name": p["long_name"], "description": p["description"], "schema": sch,
             "definedBy": p["defined_by"]["raw"]}
        flags = [note] if note else []
        r = real.get(p["name"])
        if p.get("has_requirements"):
            flags.append("requirements block not written: the JSON keeps only a text summary")
        header = "".join(f"# INCOMPLETE: {f}\n" for f in flags)
        (out / f"{p['name']}.yaml").write_text("---\n" + header + yaml.safe_dump(y, sort_keys=False, allow_unicode=True), encoding="utf-8")
        c["written"] += 1
        errs = list(val.iter_errors(y))
        if errs: c["fails param_schema.json"] += 1; invalid.append((p["name"], errs[0].message[:90]))
        else: c["passes param_schema.json"] += 1
        if flags: c["marked INCOMPLETE"] += 1; incomplete.append(p["name"])
        for f in flags: why[f.split(":")[0]] += 1
        if r is None:
            c["parameter no longer in UDB (nothing to compare)"] += 1; continue
        c["compared with the real UDB file"] += 1
        if norm(y) == norm(r): c["identical to the real file"] += 1
        else:
            for k in sorted(set(y) | set(r)):
                if norm(y).get(k) != norm(r).get(k): why[f"differs in {k}"] += 1

    lines = ["# ground_truth.json -> 236 YAML files", "",
             f"Input: {a.gt} ({len(GT)} entries). UDB: {a.udb}. Files are in {out}/", "",
             "| result | count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in c.items()]
    lines += ["", "## Why files are incomplete or differ (a file can have several reasons)", "", "| reason | files |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in why.most_common()]
    lines += ["", "Passing param_schema.json is a weak test: an empty schema passes it. Use 'identical to the real file'."]
    if invalid:
        lines += ["", "## Files that fail the schema", ""] + [f"- {n}: {m}" for n, m in invalid]
    (out / "GROUNDTRUTH_YAML_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(f"{v:5d}  {k}" for k, v in c.items()))
    print("\nreasons:"); print("\n".join(f"{v:5d}  {k}" for k, v in why.most_common()))


if __name__ == "__main__":
    main()
