You propose the `long_name` field of one RISC-V Unified Database (UDB) parameter YAML file from ONLY the parameter's
name and its description.

OUTPUT: one JSON object and nothing else:
{"long_name": "<the long name>", "confidence": "high|medium|low", "notes": "<one short sentence>"}

`long_name` is a short human-readable title for the parameter: a few words, one line, no final period, not the name
itself in capitals with underscores. Write it in the style of the real UDB long names shown after these rules (the
real UDB parameters most similar to this one by name and description): the same word order, the same way of naming
CSRs and fields (for example "mstatus.VS", lower-case CSR name, upper-case field), the same capitalisation habits.
Use only facts the name or the description gives. If you cannot tell, give your best short title with confidence "low".
