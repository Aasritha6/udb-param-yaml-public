# Source of parameters.csv

Copied unchanged from Ishaan's extraction pipeline output:
https://github.com/ishaan-arora-1/riscv-unified-db, branch `lfx-v3-param-rework`, commit c05a53e0 (2026-08-10), file `param_extraction/data/parameters.csv`.
License: see parameters.csv.license (BSD-3-Clause-Clear, same as UDB).

199 rows, one per extracted parameter: spec file, line, excerpt, parameter_name, class, value_type, confidence, validation (KEEP / REVIEW_NO_MODAL / FRAGMENT).
71 of the names are real UDB parameter files at UDB 5d1ded1f, so those rows can be scored against UDB. The other 128 are new: drafts only.
Used by scripts/extraction_to_yaml.py.
