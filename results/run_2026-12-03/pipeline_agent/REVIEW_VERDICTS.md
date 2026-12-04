# Reviewer verdicts

accept 8 | review 20 | reject 4  (of 32 files)

Naming conventions learned from the real UDB checkout (319 parameters; suffix: schema kind, agreeing/members): _BEHAVIOR: enum 5/5; _CHECK: boolean 6/6; _EN: array 5/5; _ENDIANNESS: enum 5/5; _IMPL: boolean 6/6; _IMPLEMENTED: boolean 29/29; _INTR_IMPL: boolean 6/6; _LEGAL_VALUES: array 5/5; _MODE_ENDIANNESS: enum 5/5; _SOFTWARE_CHECK: boolean 6/6; _TRANSLATION: boolean 8/8; _TYPE: enum 30/30; _VALUES: array 5/5; _WIDTH: integer-range 39/39; _WRITABLE: boolean 10/10

definedBy shapes in real UDB: {'single-ext': 192, 'param-cond': 73, 'allOf-ext': 44, 'version': 7, 'anyOf-ext': 3}; extensions joined with anyOf anywhere: 9, with allOf anywhere: 44

## reject

- SENVCFG_CBIE_LEGAL: empty schema: no real UDB parameter has one; the Legal Values cell could not be read
- HENVCFG_CBIE_LEGAL: empty schema: no real UDB parameter has one; the Legal Values cell could not be read
- MHARTID: empty schema: no real UDB parameter has one; the Legal Values cell could not be read
- VFREDUSUM_NODE_ROUNDING_PRECISION: empty schema: no real UDB parameter has one; the Legal Values cell could not be read

## review

- MARCHID_VALUE: differs from the real UDB file in: definedBy, schema | the rules had to guess: definedBy, schema
- SSTATEEN0_JVT: differs from the real UDB file in: definedBy, schema | the rules had to guess: definedBy, schema
- CACHE_BLOCK_SIZE: differs from the real UDB file in: schema | anyOf over extensions: only 9 of 319 real UDB parameters use it (44 use allOf); check the text really means 'any one of' | the rules had to guess: schema
- MCONFIGPTR_VALUE: differs from the real UDB file in: definedBy | the rules had to guess: schema
- MCOUNTINHIBIT_MASK: the rules had to guess: schema
- MCOUNTINHIBIT_VALUE: the rules had to guess: schema
- ELEN: differs from the real UDB file in: schema
- MENVCFG_CBIE_LEGAL: differs from the real UDB file in: definedBy, schema | the rules had to guess: definedBy, schema
- RST_ADDR: the rules had to guess: schema
- HINT_XLEN_REDUCTION_BEHAVIOR: the sheet points to Unverified, which UDB does not have | convention: 5 of the 5 UDB parameters ending _BEHAVIOR use a enum schema; this draft is boolean | the rules had to guess: definedBy
- MXLEN: differs from the real UDB file in: schema | the rules had to guess: schema
- XSTATUS_SXLEN: differs from the real UDB file in: schema | the rules had to guess: definedBy, schema
- XSTATUS_UXLEN: differs from the real UDB file in: schema | the rules had to guess: definedBy, schema
- SUPPORTED_PMLEN_SMMPM7: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- SUPPORTED_PMLEN_SMMPM16: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- SUPPORTED_PMLEN_SMNPM7: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- SUPPORTED_PMLEN_SMNPM16: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- SUPPORTED_PMLEN_SSNPM7: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- SUPPORTED_PMLEN_SSNPM16: the sheet points to PMLEN, which UDB does not have | the rules had to guess: definedBy
- VLEN: differs from the real UDB file in: definedBy, schema

## accept

- ASIDLEN: matches the real UDB file (definedBy and schema)
- HGATP_MODE_SV32X4: matches the real UDB file (definedBy and schema)
- HGATP_MODE_SV39X4: matches the real UDB file (definedBy and schema)
- HGATP_MODE_SV48X4: matches the real UDB file (definedBy and schema)
- HGATP_MODE_SV57X5: matches the real UDB file (definedBy and schema)
- NUM_PMP_ENTRIES: matches the real UDB file (definedBy and schema)
- VSXLEN: matches the real UDB file (definedBy and schema)
- VUXLEN: matches the real UDB file (definedBy and schema)

