# The approach proposed to the mentor: James's script, plus what goes in between

## The proposal
Use James Ball's exporter (`export_params_to_udb.py`) for the writing step, add what is missing "in between" so the YAML comes out correct, and use
`ground_truth.json` only as the checker. This folder (`james_route/`) implements and measures exactly that.

## The route

```
Parms tab (Assessment = Yes)
   |  james_route/sheet_to_james_json.py      IN-BETWEEN 1: read the sheet, write params.json in James's format
   v
params.json  (name, long-name, description, json-schema, impl-defs  + optional "op": "allOf" and "x-param-conditions")
   |  james_route/export_params_to_udb_patched.py   IN-BETWEEN 2: James's exporter with a small patch (PATCH.diff)
   v
<NAME>.yaml  -> validated against UDB's param_schema.json -> scored against the real UDB files
```

### In-between 1: the sheet reader (`sheet_to_james_json.py`)
James's exporter takes a finished `params.json`; nothing produced one from the sheet. This script reads the Parms rows with the same code as the
direct generator (tag lookup, Conditions parser, Legal Values parser, XLEN conditions, name rules) and writes his format. Every guess goes to
`params_review.txt`.

### In-between 2: the patch (`export_params_to_udb_patched.py`, diff in `PATCH.diff`)
James's code is changed in exactly two places, both needed to write correct YAML, in one hunk of about 9 lines (comments included):

| change | what James's original does | what the patched copy does |
|---|---|---|
| 1 | several extensions are always written as "any of", so "A and B" becomes "A or B" | an impl-def with `"op": "allOf"` is written as "all of" |
| 2 | no way to express a condition on another parameter's value; it is lost | an optional `x-param-conditions` list is written as `allOf: [extension, param ...]` |

Everything else is James's code, untouched: input format, key order, YAML layout, the "I" fallback, `anyOf` for several extensions, and the behaviour on a
missing name or long-name (still `fatal()`, because the sheet reader always supplies them). An earlier draft also made the exporter continue past a bad row and print a
summary; those changes were removed because they are not needed, to keep his script as untouched as possible.

How "untouched" is checked:
- `james_route/original/` holds his two files verbatim (compared with `git show 3184f3f:tools/...`; SHA256SUMS and a test guard them).
- A test fails if the patch grows beyond one hunk of 12 changed lines.
- For input that does not use the two new fields, the patched exporter writes byte-identical files to the original (tested on small cases, and on
  James's own 93-entry params.json built from his hand-written definitions: 93 of 93 files identical).

## Measured result (real run, Oct 7 sheet, UDB main 2026-10-09; `james_route/ROUTE_COMPARISON.md`)
The SAME `params.json` (18 parameters) goes through three writers:

| writer | files | pass schema | identical to the direct writer | definedBy vs real | schema vs real | both |
|---|---|---|---|---|---|---|
| A. James's original exporter, untouched | 18 | 18/18 | 10/18 | 4/14 | 7/14 | 2/14 |
| B. James's exporter with the patch (the proposed route) | 18 | 18/18 | 18/18 | 9/14 | 7/14 | 6/14 |
| C. Direct writer (generate_udb_yaml_from_sheet.py) | 18 | 18/18 | 18/18 | 9/14 | 7/14 | 6/14 |

What this shows:
- All three pass the schema, but A is wrong on 8 of 18 files (the four HGATP rows lose their `SXLEN` condition, SSTATEEN0_JVT becomes "any of",
  three *_CBIE_LEGAL rows become "any of"). Passing the schema proves little.
- With the patch, James's exporter gives the same 18 files as the direct writer. So the proposal is implementable with a patch of about 9 lines.
- B and C agree because they share the sheet-reading code; B is James's writer fed by that code. The writer logic itself is small
  (the whole exporter is about 120 lines); the hard part is reading the sheet, and that part is written in this repo, not in James's script.

## What is NOT covered by the patch
- `requirements:` blocks: James's exporter copies a `requirements` field if the input has one, but nothing here produces it.
- Version constraints ("Sm >= 1.12.0"): not derived from the sheet. Real example: CONFIG_PTR_ADDRESS.
- The optional Claude step is not wired into this route (it is in the direct writer only).
- James's tools were removed from docs-resources main on 2026-09-25 (PR #262). The route works from a vendored copy of commit 3184f3f (CC BY 4.0, attributed in `original/ORIGIN.md`).

## Where ground_truth.json fits
It is the checker, not the source. `groundtruth_to_yaml.py` writes one YAML file per entry (236) and compares with the real UDB files:
235 of 236 pass param_schema.json, 99 of the 228 still in UDB are identical to the real file. It cannot be a source because it keeps only a type label
for the schema (21 cannot be rebuilt; 29 entries labelled "binary" have a real schema that is not a plain boolean, for example the two-value string enum of JVT_BASE_TYPE) and only a summary of the requirements (48 real files have a block).

## Run it
```bash
python scripts/run_everything.py                           # includes this route (step 11)
python scripts/james_route/run_james_route.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/james_route   # just the route
```
