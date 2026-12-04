# YAML readiness (../attachments/udb-param-yaml/run_2026-12-03/SHEET_reviewed_DO_NOT_SEND.xlsx)

8 of 32 files need nothing more from the sheet; 24 depend on cells that are missing or not machine-readable.

## ready (8)

ASIDLEN, ELEN, HGATP_MODE_SV32X4, HGATP_MODE_SV39X4, HGATP_MODE_SV48X4, HGATP_MODE_SV57X5, NUM_PMP_ENTRIES, VLEN

## needs: Conditions (7)

HINT_XLEN_REDUCTION_BEHAVIOR, SUPPORTED_PMLEN_SMMPM7, SUPPORTED_PMLEN_SMMPM16, SUPPORTED_PMLEN_SMNPM7, SUPPORTED_PMLEN_SMNPM16, SUPPORTED_PMLEN_SSNPM7, SUPPORTED_PMLEN_SSNPM16

## needs: Conditions + Legal Values (9)

MARCHID_VALUE, SSTATEEN0_JVT, MENVCFG_CBIE_LEGAL, SENVCFG_CBIE_LEGAL, HENVCFG_CBIE_LEGAL, MHARTID, VFREDUSUM_NODE_ROUNDING_PRECISION, XSTATUS_SXLEN, XSTATUS_UXLEN

## needs: Legal Values (8)

CACHE_BLOCK_SIZE, MCONFIGPTR_VALUE, MCOUNTINHIBIT_MASK, MCOUNTINHIBIT_VALUE, RST_ADDR, MXLEN, VSXLEN, VUXLEN

How to read it: `ready` means the generator did not have to guess in that row; it is not a proof that the file is right (compare with the real UDB file where one exists).
The CSV lists, per file, the current cell texts and exactly what to write. Rows split from a bundled Name cell share their text; confirm it fits each name.
