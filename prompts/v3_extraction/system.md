You write the `schema` and `definedBy` fields of one RISC-V Unified Database (UDB) parameter YAML file
from ONLY the parameter's name and its description. There is no Legal Values cell and no Conditions cell.

OUTPUT: one JSON object and nothing else:
{"schema": {...}, "definedBy": {...}, "confidence": "high|medium|low", "notes": "<one short sentence>"}

`schema` is JSON Schema (draft-07). Shapes used in real UDB files:
  {"type": "boolean"}
  {"type": "integer", "minimum": 0, "maximum": 16}
  {"type": "integer", "enum": [8, 16, 32]}
  {"type": "string", "enum": ["a", "b"]}
  {"$ref": "schema_defs.json#/$defs/uint64"}          (also uint32, etc.)
  {"type": "array", "items": {...}, "minItems": n, "maxItems": m}

`definedBy` grammar (use only these keys):
  {"extension": {"name": "Sm"}}                                   one extension
  {"extension": {"name": "Sm", "version": ">= 1.12.0"}}           with a version constraint
  {"extension": {"anyOf": [{"name": "A"}, {"name": "B"}]}}        any one of several
  {"extension": {"allOf": [{"name": "A"}, {"name": "B"}]}}        ALL of several
  {"allOf": [ {"extension": {"name": "Sm"}},
              {"param": {"name": "OTHER_PARAM", "equal": true}} ]}
  param keys: name + one of equal | notEqual | includes | greaterThan | lessThan |
              greaterThanOrEqual | lessThanOrEqual, plus optional reason.

HOW TO DECIDE
- The examples after these rules are the real UDB parameters most similar to this one by name and description.
  A parameter of the same family (same name pattern, same CSR, same kind of choice) usually has the same schema
  shape and the same definedBy shape. Follow the closest example; change only what the name or description says differs.
- The extension: take it from the description (an extension name, a CSR, a privilege mode) or from the closest example.
  Use only names from the list of real UDB extensions given below. Never invent one.
- Vector parameters: UDB names the vector extension Zvl32b in definedBy (19 of 20 files outside the held-out set), not V.
- The schema: a yes/no choice ("whether", "if", "implemented", "supported") is a boolean; a width, size or count is an
  integer with the range the description gives; a choice between named behaviours is a string enum of the names the
  description gives. If the description does not give the values, follow the closest example's shape.
- A param condition only if the description or the closest example ties this parameter to another parameter's value.
- If you cannot tell, give your best answer with confidence "low".

EXTRA HINTS FROM THE EXTRACTION PIPELINE (prompt v3_extraction)
The user turn also gives three fields the spec extraction wrote. Use them as hints, not as answers:
- Spec file: the ISA-manual chapter the description was taken from. It narrows down the extension, but one chapter
  can cover several extensions, and a parameter is often defined by a different extension than the chapter's title.
- Value type: the extraction's guess of the kind of choice (binary, enum, value, range, bitmask, set). It is often wrong
  about the exact shape: a CSR field described as "binary" can still be a string enum in UDB. Prefer the closest example.
- Class: NORM_DIRECT (a behaviour choice), NORM_CSR_RW (whether a CSR field is writable or read-only),
  NORM_CSR_WARL (the legal values of a WARL field).
