#!/usr/bin/env python3
"""Can ground_truth.json (Ishaan's pipeline output) regenerate the real UDB param YAML?
Usage: python compare_groundtruth_vs_udb.py --gt ground_truth.json --udb <path to riscv-unified-db>/spec/std/isa/param
Reports, per UDB field, how many params round-trip exactly from the JSON."""
import argparse, json, glob, yaml, collections
ap = argparse.ArgumentParser(); ap.add_argument("--gt", required=True); ap.add_argument("--udb", required=True)
a = ap.parse_args()
GT = json.load(open(a.gt, encoding="utf-8"))["parameters"]
real = {}
for f in glob.glob(a.udb + "/*.yaml"):
    y = yaml.safe_load(open(f, encoding="utf-8")); real[y["name"]] = y

def rebuild(p):  # best-effort schema from Ishaan's value_type digest
    t, d = p["value_type"]["type"], p["value_type"]["details"]
    if t == "binary": return {"type": "boolean"}
    if t == "range":  return {"type": "integer", "minimum": d["minimum"], "maximum": d["maximum"]}
    if t == "enum":
        v = d["values"]   # integer-valued enums are type integer in UDB
        return {"type": "integer" if v and all(isinstance(x, int) and not isinstance(x, bool) for x in v) else "string", "enum": v}
    return None  # bitmask / set / value: digest too lossy

c = collections.Counter()
for p in GT:
    r = real.get(p["name"])
    if not r: c["in GT but gone from UDB"] += 1; continue
    c["compared"] += 1
    c["definedBy exact (from defined_by.raw)"] += p["defined_by"]["raw"] == r.get("definedBy")
    c["description exact"] += p["description"].strip() == (r.get("description") or "").strip()
    c["long_name exact"] += p["long_name"] == r.get("long_name")
    c["real file has requirements (GT keeps only a text summary)"] += "requirements" in r
    rb = rebuild(p)
    if rb is None: c["schema NOT rebuildable (" + p["value_type"]["type"] + ")"] += 1
    else: c["schema exact"] += rb == r.get("schema"); c["schema attempted"] += 1
c["in UDB now but missing from GT"] = len(set(real) - {p["name"] for p in GT})
for k, v in sorted(c.items()): print(f"{v:5d}  {k}")
