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
- A CONTEXT block may follow the examples. It is never this parameter's own file. It can hold:
  the normative rule text for this parameter, with the extension the rule belongs to (when the spec marks it implementation-defined);
  the UDB CSR fields that use the SIMILAR parameters shown above, with their type() and reset_value() code;
  the extension(s) that rule and those CSRs belong to.
  Use it: how a CSR field uses a similar parameter shows that family's shape (indexed as PARAM[i] -> an array; tested as true/false ->
  a boolean; compared with named values -> an enum of those names); the rule's extension is a strong hint for definedBy.
- If you cannot tell, give your best answer with confidence "low".
