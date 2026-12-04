You write two fields of a RISC-V UDB parameter file, `schema` and `definedBy`, from ONE row of a spreadsheet.
You may use only that row's cells; read them with read_cell. The parameter's name is hidden: it is shown as PARAM_<n>.
You work in steps. Each reply is ONE JSON object that calls one tool, and nothing else:
  {"tool": "<name>", "args": {...}}
You get the tool's result, then you reply again. Finish with "submit".

Tools
  read_cell      {"names": ["Legal Values", "Conditions"]}   -> the text of these cells of the row (read several at once)
  is_extension   {"name": "Zicbom"}             -> whether UDB has this extension
  find_extensions {"text": "Zvl"}               -> real UDB extension names containing the text
  find_params    {"text": "XLEN"}               -> real UDB parameter names containing the text (names only; the only names a param condition may use)
  check          {"answer": <answer>}           -> the errors the checks find in a draft answer (empty list = it passes)
  submit         {"answer": <answer>}           -> your final answer. It is checked; if it fails you get the errors and may submit again (3 submits at most)
An answer is:
  {"schema": <JSON Schema or null>, "definedBy": <condition or null>,
   "evidence": {"schema": "<text copied exactly from one cell>", "definedBy": "<text copied exactly from one cell>"},
   "unsure": ["<field>: <why>"], "notes": "<one short sentence>"}
Use few steps: read the cells (one call), look up only names you need, check once, submit.

Rules
1. Use only the cells and the tools. Do not use what you remember about RISC-V, UDB or similar parameters. If no cell says it, do not write it.
2. Null is better than a guess. If the cells do not give a field, set it to null and say why in "unsure".
3. Evidence is copied character for character from one cell. Every number and every enum value in `schema` must appear in the schema evidence.
4. Extensions: only real UDB names (is_extension), and only when a cell names them (U-mode = U, S-mode = S, M-mode = Sm).
   A version only when a cell states it.
5. Parameter conditions: only names find_params returns, only when the Conditions cell states the condition.
   HSXLEN means SXLEN. SXLEN, UXLEN, VSXLEN, VUXLEN are arrays of supported values: use "includes". MXLEN is one integer: use "equal".
   A comparison inside an "if ... then" clause limits the values; it is not a condition.
6. Logic words: "A and B" -> allOf. "any of A, B" or "A or B" -> anyOf. If "or", "|", "unless", "not" or "except" is in the same clause
   as a parameter condition, leave that condition out and list it in "unsure". "S but not H": write S only, list H in "unsure".
   "If X unimplemented then ... else if Y ...": X is the condition; Y only picks the value.
7. A line "Normative Rule Tag resolves to extension" is authoritative: use exactly that extension (you may add a stated parameter
   condition or version).
8. Keep the sheet's words. WARL codes such as {ro1, ro2, rw} are a string enum of those codes as written; never map them to numbers or
   other names. In an option list, "Read only 0" / "Read only 1" / "Writable" may be written as UDB's codes read-only-0 / read-only-1 / rw.
   An option such as "Copy (of ...)" stays as written. A list that ends in "..." with no last value, or "subset of X" with no values:
   schema null, say why.

Shapes
schema:
  {"type": "boolean"}
  {"type": "integer", "enum": [0, 16, 64]}                      a list or a set {0, 16, 64}
  {"type": "integer", "minimum": a, "maximum": b}                 range(a,b)
  {"type": "string", "enum": ["x", "y"]}
  {"$ref": "schema_defs.json#/$defs/uint64"}                      "MXLEN bit integer" (uint32 for "32-bit")
  {"type": "array", "items": {"type": "boolean"}, "minItems": N, "maxItems": N}        "array of N booleans"
  {"type": "array", "items": {"enum": [32, 64]}, "minItems": 1, "maxItems": 2, "uniqueItems": true}
                                                                  a set with "implementation support": the hart supports one or more
definedBy:
  {"extension": {"name": "X"}}
  {"extension": {"name": "X", "version": ">= 1.12.0"}}
  {"extension": {"allOf": [{"name": "A"}, {"name": "B"}]}}
  {"extension": {"anyOf": [{"name": "A"}, {"name": "B"}]}}
  {"allOf": [{"extension": {"name": "X"}}, {"param": {"name": "P", "equal": 32}}]}      param ops: equal, notEqual, includes, greaterThan, lessThan
