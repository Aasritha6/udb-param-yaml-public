<!--
SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# YAML rules: how a sheet row becomes a UDB parameter file

Every rule below is in `scripts/generate_udb_yaml_from_sheet.py` and has a unit test in `tests/test_generator.py`.
When a rule cannot decide, the file is still written, and the guess is listed in `REVIEW_NEEDED.txt` and in the readiness report.
Nothing is invented: no extension name, version, parameter name or legal value that the sheet or UDB does not contain.

## Which rows
- Only rows with Assessment = Yes in the Parms tab (`--assessment`, `--sheet` to change).
- Every Yes row becomes at least one file. A Name cell holding several names (newline, `/`, comma, semicolon) is split into one file per name
  (flag `name [split]`). Two rows with the same name: the second is skipped and listed, never overwritten.

Cleaning before anything is read (step 23, Nov sheet):
- `**` editor marks at the start or end of a Name, Description or Normative Rule Tag cell are removed (flagged).
- A tag cell holding several tags (`norm:a, norm:b`): the first that resolves to an extension is used (flagged).
- Yes rows that share a Name and differ only by the number at the end of their row id (`U099.7`, `U099.16`) are different parameters:
  each gets that number appended (`MSECCFG_PMM_7`, `MSECCFG_PMM_16`), flagged. Rows that share a Name without such ids stay duplicates (second one skipped).
- A Legal Values set with mismatched brackets (`{0,1]`) is read as `{0,1}` (flagged).

## Fields written
| UDB field | comes from | rule |
|---|---|---|
| `$schema`, `kind` | fixed | `param_schema.json#`, `parameter` |
| `name` | Name | upper-cased (UDB needs `^[A-Z][A-Z_0-9]*$`), tabs and spaces removed; zero-padded spellings (HPM_COUNTER03_WIDTH) are kept as the sheet writes them and compared with UDB's HPM_COUNTER3_WIDTH as the same parameter |
| `long_name` | Long name (optional column), else Name | the Long name cell if the tab has that column and the cell is filled (whitespace collapsed, flagged); otherwise the parameter name (the mentor's decision for the Parms tab). Never taken from UDB. A row holding several names does not use the cell (flagged) |
| `description` | Description/Concept | as written |
| `schema` | Legal Values | see "Legal Values" |
| `definedBy` | Normative Rule Tag, else Conditions | see "definedBy" |
| `requirements` | - | not written yet |

## Legal Values -> schema
| cell text | schema written | confidence |
|---|---|---|
| `range(a,b)` | integer, minimum a, maximum b | high |
| `boolean`, `true/false`, `yes/no` | boolean | high |
| `0, 16, 64` (numbers and commas only) | integer enum | high |
| `{32, 64}` | integer enum | high |
| `{32, 64}, subject to ...` | integer enum; the text after the set is flagged as not encoded (UDB may use an array, as SXLEN does) | medium |
| `MXLEN bit ...` | UDB's shared `uint64` type | medium |
| `Enum of [A, B]` | string enum of the tokens | medium |
| `2, 4, 8, ...` or `etc` | integer enum of the values given; flagged (no stated end) | guess |
| lines starting with `-` | string enum of the lines; flagged (UDB uses short codes) | guess |
| `array of N booleans` (the reviewer, U005, 2026-11-07) | `{type: array, items: {type: boolean}, minItems: N, maxItems: N}` (UDB's MCOUNTENABLE_EN form) | high |
| ... followed by `; bit K is false` / `true` / `must be 0` / `1` | `requirements: {idl(): "-> !NAME[K];" (or `-> NAME[K];`), reason}`; flagged to confirm | medium |
| ... followed by `; bit i cannot be true where OTHER bit i is true` | requirements `for (U32 i = 0; i < N; i++) { OTHER[i] -> !NAME[i]; }` + reason; flagged (and flagged again if OTHER is not a UDB parameter) | medium |
| any other clause after `array of N booleans` (bit ranges, a bit >= N, ...) | NOT ENCODED, flagged; never guessed | - |
| a row holding several names, with a Description, Legal Values or Conditions cell that labels every name (`MASK: ...` / `VALUE: ...`, or the full names) | each name gets its own text from that cell; unlabelled cells stay shared | as the text |
| an option worded as a standard UDB code (`Writable`/`Read-write`/`RW` -> `rw`; `Read only 0`/`RO0`/`read-only zero` -> `read-only-0`; `Read only 1`/`RO1` -> `read-only-1`; `Little/Big endian`, `dynamic` -> `little`/`big`/`dynamic`; case-insensitive) | that code, in the sheet's order; every mapping flagged, other options kept as written and flagged. Code sets from UDB cadd46e: 29 of 30 `*_TYPE`, 5 of 5 `*_ENDIANNESS` | as the row |
| `XLEN bit ...`, `SXLEN bit ...` | integer; flagged (width depends on a runtime value) | guess |
| empty, or anything else | empty schema; flagged. The reviewer rejects these files | missing / guess |

Text such as `not in {0, 1}`, `except 0, 1` or `{- 1, 2}` is not read as a list (it would mean the opposite).

Not encoded on purpose (flagged as questions, never guessed):
- WARL codes for a CSR field: `{ro1,ro2}`, `{ro1, ro2, rw}`, `ro0` in Conditions. The sheet does not say what each code means as a parameter value.
- A comparison on an XLEN in Conditions (`MXLEN>32 then {0,1} else {0}`): a rule on the values, not on when the parameter exists.
- `bit K must be 0` in Conditions with a non-array Legal Values: the parameter looks per-bit, but the number of bits is not given.
- Text after `boolean` (`Boolean, but must be false if S is absent`): written as a boolean, the rest flagged (it belongs in a requirements block).
- A series with `...`: `0, 1, 2 ... 31` (steps of 1, explicit last value) is the range 0..31; `8, 16, 32 ... 256` (doubling) is that enum; any
  other series with an end is not encoded; a series with no end (`2, 4, 8, ...`) writes only the values given and is flagged as a guess.

## definedBy (which extension defines the parameter), in this order
1. **Normative Rule Tag.** If the tag names a rule in `data/normative_rule_defs/` marked implementation-defined, the extension comes from that rule.
   A base-ISA rule (instance RV32I or Any) is written as extension I and flagged. Stray tabs and spaces in the tag are removed first.
2. **Conditions text.** Capitalised words are candidate extension names. Each one is checked against UDB's real extension files
   (`spec/std/isa/ext`, 184 names); prose words (`Applies`, `Pointer-masking`) are dropped and flagged. `U-mode`, `S-mode`, `M-mode` become U, S, Sm.
   Parameter-style words (`FOO_BAR`, `True`) are never taken as extensions; the row is flagged NOT ENCODED.
   - one extension -> `{extension: {name: X}}`
   - "A and B" -> `allOf` (flagged: confirm it does not mean either)
   - "any of A, B" -> `anyOf`; several names with no and/or wording -> `anyOf`, flagged
   - "A but not B", "except B", "without B", "unless B", "B not implemented": B is left out and the row is flagged (an exclusion would need
     noneOf), also inside an "any of" group; an "If B unimplemented then ..." clause is a value rule, not an exclusion
   With a tag, extensions named only in Conditions are not used; they are flagged so a person can check them.
3. **Nothing usable** -> extension I, flagged "very likely wrong".

Conditions on XLEN become a parameter condition: `SXLEN = 64` -> `{param: {name: SXLEN, includes: 64}}` (SXLEN, UXLEN, VSXLEN, VUXLEN are
arrays of supported values), `MXLEN = 32` -> `{param: {name: MXLEN, equal: 32}}` (one integer), joined with the extension by `allOf`.
`NAME = value` on another real UDB parameter becomes `{param: {name, equal: value}}` the same way. When the cell also has `or`, `|`, `||`,
`unless`, `not` or `except` in the same clause (clauses are split at `;` and brackets, so a bracketed note does not count), no such condition
is written (as allOf it could mean the opposite); the row is flagged NOT ENCODED. `≤` / `≥` / `<` / `>` on an XLEN is a value rule, flagged.
UDB has no HSXLEN parameter; the real hypervisor files use SXLEN for the same condition, so `HSXLEN = 64` is written as SXLEN (flagged).

## Example (real output, `generated_params/HGATP_MODE_SV39X4.yaml`)
```yaml
---
$schema: param_schema.json#
kind: parameter
name: HGATP_MODE_SV39X4
long_name: HGATP_MODE_SV39X4
description: Whether G-stage address translation supports the Sv39x4 translation mode
schema:
  type: boolean
definedBy:
  allOf:
  - extension:
      name: H
  - param:
      name: SXLEN
      includes: 64
```

## The optional Claude step
Off by default. With `--llm cached|claude` and the default policy `fill-gaps` (since 2026-12-01), Claude's answer is used only for a field the rules left empty and never replaces a
rule's answer (`--llm-policy when-unsure`, the earlier default, replaces a field the rules above flagged
as a guess; a field the rules read with confidence, and an extension that came from a Normative Rule Tag, are never replaced. Every answer is
validated against `param_schema.json`; an invalid answer is dropped and the rules' draft is kept. Prompt: `prompts/v1/system.md`.
With `--llm cached` a saved answer is used only when the row's own cells are the same as when it was answered (a fingerprint of name,
description, Legal Values, Conditions, tag): when the sheet changes a row, its old answer is not replayed (Nov sheet: 19 replayed, 6 stale).

## Checks after writing
1. `param_schema.json` (UDB's own schema). Weak: an empty schema passes.
2. The reviewer (`scripts/agents/reviewer.py`): the real UDB file where the sheet names one; naming conventions learned from UDB each run
   (when at least 95% of at least 5 parameters with the same name ending share one schema kind: every `*_IMPLEMENTED` is a boolean,
   every `*_WIDTH` an integer range); `anyOf` anywhere in definedBy (rare in UDB: 7 of 318); empty schema -> reject.
3. The evaluator (`scripts/score_vs_udb.py`): definedBy and schema compared with the real file (order inside anyOf/allOf ignored).
