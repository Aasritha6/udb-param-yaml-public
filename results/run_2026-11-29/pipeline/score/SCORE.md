# Score vs real UDB

Rows compared: **20**  |  definedBy match: **13/20**  |  schema match: **9/20**  |  both: **8/20**

Also: requirements block in the real file 13/20, ours matches it 0/13 (requirements match incl. both absent 7/20)  |  description match 1/20  |  full file identical 0/20 (key order, anyOf/allOf order and whitespace in strings ignored)

| our name | UDB file | definedBy | schema | requirements | description | identical |
|---|---|---|---|---|---|---|
| MARCHID_VALUE | ARCH_ID_VALUE | DIFF | DIFF | real only | DIFF | no |
| SSTATEEN0_JVT | SSTATEEN_JVT_TYPE | DIFF | DIFF | real only | DIFF | no |
| ASIDLEN | ASID_WIDTH | OK | OK | real only | DIFF | no |
| CACHE_BLOCK_SIZE | CACHE_BLOCK_SIZE | OK | DIFF | both absent | DIFF | no |
| MCONFIGPTR_VALUE | CONFIG_PTR_ADDRESS | DIFF | OK | real only | DIFF | no |
| ELEN | ELEN | OK | DIFF | both absent | OK | no |
| MENVCFG_CBIE_LEGAL | FORCE_UPGRADE_CBO_INVAL_TO_FLUSH | DIFF | DIFF | both absent | DIFF | no |
| SENVCFG_CBIE_LEGAL | FORCE_UPGRADE_CBO_INVAL_TO_FLUSH | DIFF | DIFF | both absent | DIFF | no |
| HENVCFG_CBIE_LEGAL | FORCE_UPGRADE_CBO_INVAL_TO_FLUSH | DIFF | DIFF | both absent | DIFF | no |
| HGATP_MODE_SV32X4 | SV32X4_TRANSLATION | OK | OK | real only | DIFF | no |
| HGATP_MODE_SV39X4 | SV39X4_TRANSLATION | OK | OK | real only | DIFF | no |
| HGATP_MODE_SV48X4 | SV48X4_TRANSLATION | OK | OK | real only | DIFF | no |
| HGATP_MODE_SV57X5 | SV57X4_TRANSLATION | OK | OK | real only | DIFF | no |
| NUM_PMP_ENTRIES | NUM_PMP_ENTRIES | OK | OK | both absent | DIFF | no |
| MXLEN | MXLEN | OK | DIFF | real only | DIFF | no |
| XSTATUS_SXLEN | SXLEN | OK | DIFF | real only | DIFF | no |
| XSTATUS_UXLEN | UXLEN | OK | DIFF | real only | DIFF | no |
| VLEN | VLEN | DIFF | DIFF | both absent | DIFF | no |
| VSXLEN | VSXLEN | OK | OK | real only | DIFF | no |
| VUXLEN | VUXLEN | OK | OK | real only | DIFF | no |

## Differences (ours vs real)

### MARCHID_VALUE  (vs ARCH_ID_VALUE)
- definedBy ours: `{"extension": {"name": "I"}}`
- definedBy real: `{"allOf": [{"extension": {"name": "Sm"}}, {"param": {"equal": true, "name": "MARCHID_IMPLEMENTED", "reason"...`
- schema ours: `{"$ref": "schema_defs.json#/$defs/uint64"}`
- schema real: `{"allOf": [{"$ref": "schema_defs.json#/$defs/uint64"}, {"not": {"const": 0}}]}`
### SSTATEEN0_JVT  (vs SSTATEEN_JVT_TYPE)
- definedBy ours: `{"extension": {"allOf": [{"name": "Zcmt"}, {"name": "Ssstateen"}]}}`
- definedBy real: `{"allOf": [{"extension": {"name": "Zcmt"}}, {"extension": {"name": "S"}}, {"extension": {"anyOf": [{"name":...`
- schema ours: `{"enum": ["read-only-1", "rw", "Copy (of mstateen.JVT)"], "type": "string"}`
- schema real: `{"enum": ["rw", "read-only-0", "read-only-1"], "type": "string"}`
### CACHE_BLOCK_SIZE  (vs CACHE_BLOCK_SIZE)
- schema ours: `{"enum": [2, 4, 8], "type": "integer"}`
- schema real: `{"enum": [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072, 26214...`
### MCONFIGPTR_VALUE  (vs CONFIG_PTR_ADDRESS)
- definedBy ours: `{"extension": {"name": "Sm"}}`
- definedBy real: `{"extension": {"name": "Sm", "version": ">= 1.12.0"}}`
### ELEN  (vs ELEN)
- schema ours: `{"enum": [8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536], "type": "integer"}`
- schema real: `{"description": "An unsigned power of 2 that is at least 8. The ISA states no maximum; the\nabsolute upper ...`
### MENVCFG_CBIE_LEGAL  (vs FORCE_UPGRADE_CBO_INVAL_TO_FLUSH)
- definedBy ours: `{"extension": {"allOf": [{"name": "Zicbom"}, {"name": "Sm"}]}}`
- definedBy real: `{"extension": {"name": "Zicbom"}}`
- schema ours: `{"enum": ["read-only-0", "read-only-1", "rw"], "type": "string"}`
- schema real: `{"type": "boolean"}`
### SENVCFG_CBIE_LEGAL  (vs FORCE_UPGRADE_CBO_INVAL_TO_FLUSH)
- definedBy ours: `{"extension": {"allOf": [{"name": "Zicbom"}, {"name": "S"}]}}`
- definedBy real: `{"extension": {"name": "Zicbom"}}`
- schema ours: `{}`
- schema real: `{"type": "boolean"}`
### HENVCFG_CBIE_LEGAL  (vs FORCE_UPGRADE_CBO_INVAL_TO_FLUSH)
- definedBy ours: `{"extension": {"allOf": [{"name": "Zicbom"}, {"name": "H"}]}}`
- definedBy real: `{"extension": {"name": "Zicbom"}}`
- schema ours: `{}`
- schema real: `{"type": "boolean"}`
### MXLEN  (vs MXLEN)
- schema ours: `{"enum": ["ro1", "ro2"], "type": "string"}`
- schema real: `{"enum": [32, 64], "type": "integer"}`
### XSTATUS_SXLEN  (vs SXLEN)
- schema ours: `{"enum": ["ro1", "ro2", "rw"], "type": "string"}`
- schema real: `{"items": {"enum": [32, 64]}, "maxItems": 2, "minItems": 1, "type": "array", "uniqueItems": true}`
### XSTATUS_UXLEN  (vs UXLEN)
- schema ours: `{"enum": ["ro1", "ro2", "rw"], "type": "string"}`
- schema real: `{"items": {"enum": [32, 64]}, "maxItems": 2, "minItems": 1, "type": "array", "uniqueItems": true}`
### VLEN  (vs VLEN)
- definedBy ours: `{"extension": {"name": "V"}}`
- definedBy real: `{"extension": {"name": "Zvl32b"}}`
- schema ours: `{"enum": [8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536], "type": "integer"}`
- schema real: `{"enum": [32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536], "type": "integer"}`

## Not scored
- MCOUNTINHIBIT_MASK: no 'Current UDB name' in sheet (new parameter, nothing to score against)
- MCOUNTINHIBIT_VALUE: no 'Current UDB name' in sheet (new parameter, nothing to score against)
- RST_ADDR: no 'Current UDB name' in sheet (new parameter, nothing to score against)
- MHARTID: no 'Current UDB name' in sheet (new parameter, nothing to score against)
- VFREDUSUM_NODE_ROUNDING_PRECISION: no 'Current UDB name' in sheet (new parameter, nothing to score against)
- HINT_XLEN_REDUCTION_BEHAVIOR: UDB has no file Unverified.yaml
- SUPPORTED_PMLEN_SMMPM7: UDB has no file PMLEN.yaml
- SUPPORTED_PMLEN_SMMPM16: UDB has no file PMLEN.yaml
- SUPPORTED_PMLEN_SMNPM7: UDB has no file PMLEN.yaml
- SUPPORTED_PMLEN_SMNPM16: UDB has no file PMLEN.yaml
- SUPPORTED_PMLEN_SSNPM7: UDB has no file PMLEN.yaml
- SUPPORTED_PMLEN_SSNPM16: UDB has no file PMLEN.yaml
