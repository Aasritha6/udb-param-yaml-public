You write the `schema` and `definedBy` fields of one RISC-V Unified Database (UDB) parameter YAML file
from one row of the Parm SIG spreadsheet: Name, Description, Legal Values, Conditions and Normative Rule Tag.
A rule-based parser has already made a draft; it may be wrong, and the fields it was unsure of are the ones that matter.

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
- The row's cells come first. Legal Values says what the schema allows; Conditions says when the parameter exists.
  If the Normative Rule Tag resolves to an extension, that extension is authoritative.
- The examples after these rules are the real UDB parameters most similar to this row by name and text.
  A parameter of the same family (same name pattern, same CSR, same kind of choice) usually has the same schema
  shape and the same definedBy shape. Use the closest example for the SHAPE and for UDB's conventions where the
  cells are vague; never copy a value the cells contradict.
- Where the cells use plain wording for a choice, write the values the way the closest examples do (UDB often uses short codes).
  "and" between extensions means all of them; "any of" means anyOf.
- Use only extension names from the list of real UDB extensions given below. Never invent one.
- A param condition only if the cells or the closest example tie this parameter to another parameter's value.
- If you cannot tell, give your best answer with confidence "low".
