# UDB's own validation of our generated files

UDB 5d1ded1f 2026-11-19, run in a temporary copy of the tree (the checkout is not written to). 32 files from `./generated_params`; 7 of them replace a real UDB file of the same name in the copy.

- schema check = what `./do test:schema` runs: UDB's resolver, then TopLevelDatabaseObject#validate (json_schemer). This is UDB's verdict.
- idl_type = UDB turns the schema into an IDL type (its generators need it). condition = UDB builds definedBy and checks it can be true.
  These two go beyond test:schema. 'UDB's own file' runs the same checks on the real file of that name: a failure it shares is UDB's.

Schema check: **32/32 accepted**. idl_type: 24/32 (of the 8 failures, 2 fail the same way on UDB's own file). Condition: 22/32.

4 files have an empty schema (HENVCFG_CBIE_LEGAL, MHARTID, SENVCFG_CBIE_LEGAL, VFREDUSUM_NODE_ROUNDING_PRECISION). UDB's condition solver fails for every file that shares an extension with such a file, so the condition is also checked without them: **18/28** (last column). A failure only in the 'condition' column is caused by the empty-schema files, not by that file.

requirements = only for a file with a requirements block: UDB compiles its idl() and checks it can be true.

| file | schema check | idl_type | condition | requirements | UDB's own file (schema / idl / condition / requirements) | condition without the empty-schema files |
|---|---|---|---|---|---|---|
| ASIDLEN | OK | OK: Bits<5> | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| CACHE_BLOCK_SIZE | OK | OK: Bits<4> | OK: satisfiable | - | OK / OK: Bits<64> / OK: satisfiable / - | OK: satisfiable |
| ELEN | OK | OK: Bits<17> | OK: satisfiable | - | OK / OK: Bits<22> / OK: satisfiable / - | OK: satisfiable |
| HENVCFG_CBIE_LEGAL | OK | FAILED: RuntimeError: unhandled scalar schema: | OK: satisfiable | - | (no such file in UDB) | (empty schema itself) |
| HGATP_MODE_SV32X4 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| HGATP_MODE_SV39X4 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| HGATP_MODE_SV48X4 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| HGATP_MODE_SV57X5 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| HINT_XLEN_REDUCTION_BEHAVIOR | OK | OK: Boolean | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| MARCHID_VALUE | OK | OK: Bits<64> | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| MCONFIGPTR_VALUE | OK | OK: Bits<64> | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| MCOUNTINHIBIT_MASK | OK | FAILED: RuntimeError: TODO | OK: satisfiable | FAILED: RuntimeError: unhandled scalar schema: | (no such file in UDB) | OK: satisfiable |
| MCOUNTINHIBIT_VALUE | OK | FAILED: RuntimeError: TODO | OK: satisfiable | FAILED: RuntimeError: unhandled scalar schema: | (no such file in UDB) | OK: satisfiable |
| MENVCFG_CBIE_LEGAL | OK | OK: String | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| MHARTID | OK | FAILED: RuntimeError: unhandled scalar schema: | OK: satisfiable | - | (no such file in UDB) | (empty schema itself) |
| MXLEN | OK | OK: String | OK: satisfiable | - | OK / OK: Bits<7> / OK: satisfiable / OK: satisfiable | OK: satisfiable |
| NUM_PMP_ENTRIES | OK | OK: Bits<7> | OK: satisfiable | - | OK / OK: Bits<7> / OK: satisfiable / - | OK: satisfiable |
| RST_ADDR | OK | OK: Bits<128> | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| SENVCFG_CBIE_LEGAL | OK | FAILED: RuntimeError: unhandled scalar schema: | OK: satisfiable | - | (no such file in UDB) | (empty schema itself) |
| SSTATEEN0_JVT | OK | OK: String | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| SUPPORTED_PMLEN_SMMPM16 | OK | OK: Boolean | FAILED: definedBy can never be true | - | (no such file in UDB) | FAILED: definedBy can never be true |
| SUPPORTED_PMLEN_SMMPM7 | OK | OK: Boolean | FAILED: definedBy can never be true | - | (no such file in UDB) | FAILED: definedBy can never be true |
| SUPPORTED_PMLEN_SMNPM16 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| SUPPORTED_PMLEN_SMNPM7 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| SUPPORTED_PMLEN_SSNPM16 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| SUPPORTED_PMLEN_SSNPM7 | OK | OK: Boolean | FAILED: RuntimeError: unhandled scalar schema: | - | (no such file in UDB) | FAILED: RuntimeError: Cannot determine max width for register file 'X' |
| VFREDUSUM_NODE_ROUNDING_PRECISION | OK | FAILED: RuntimeError: unhandled scalar schema: | OK: satisfiable | - | (no such file in UDB) | (empty schema itself) |
| VLEN | OK | OK: Bits<17> | OK: satisfiable | - | OK / OK: Bits<17> / OK: satisfiable / - | OK: satisfiable |
| VSXLEN | OK | FAILED: RuntimeError: TODO | OK: satisfiable | - | OK / FAILED: RuntimeError: TODO / OK: satisfiable / OK: satisfiable | OK: satisfiable |
| VUXLEN | OK | FAILED: RuntimeError: TODO | OK: satisfiable | - | OK / FAILED: RuntimeError: TODO / OK: satisfiable / OK: satisfiable | OK: satisfiable |
| XSTATUS_SXLEN | OK | OK: String | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
| XSTATUS_UXLEN | OK | OK: String | OK: satisfiable | - | (no such file in UDB) | OK: satisfiable |
