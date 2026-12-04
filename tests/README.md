# tests/

Unit tests of code, not results. They use small synthetic sheets and UDB trees made inside each test (fixtures), and
`test_llm_plumbing.py` uses a stand-in for the Anthropic API, so it says nothing about how good the Claude step is.
`python scripts/run_everything.py` runs all of them; each file also runs alone: `python tests/test_generator.py`.

| file | what it pins |
|---|---|
| test_generator.py | the reading rules in YAML_RULES.md (and = allOf, split names, set notation, bad number lists ...) |
| test_pipeline.py | the six roles: same files as the plain generator, the reviewer's verdict rules, the results log, the six audit bugs |
| test_inputs.py | bad inputs stop with a clear message, never a silent wrong output (the sync script's test is in udb-param-sheet-sync) |
| test_james_route.py | James's original files untouched; the patch changes nothing for input that does not use it |
| test_names.py | zero-padded names (HPM_COUNTER03_WIDTH) equal UDB's spelling (names.py; the sync and history tests are in udb-param-sheet-sync) |
| test_readiness.py | the readiness report |
| test_candidates.py | the Candidates adapter |
| test_docs.py | every path README.md names exists |
| test_llm_plumbing.py | the Claude step's code paths (parse, retry on an invalid answer, cache) |
