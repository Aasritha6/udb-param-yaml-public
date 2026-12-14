# When to use Claude's answer: a real comparison

## AI agent writer (2026-12-03): docs/AGENT.md

A tool-using agent writes every row under code guards (name hidden, quoted evidence, no UDB file shown); the rules are the cross-check.
Agent results, not the rules': on the 20 scored rows agent alone 13/20 definedBy, 8/20 schema, 7/20 both; agent + rules 13/9/8 (= rules).
Memory test on 34 unseen rows: name hidden 12/30/9, name shown 10/30/9. Not better than the rules; kept as a second reading.

## Now (2026-12-01): the hybrid is `--llm-policy fill-gaps` (the default policy; Claude itself stays off unless `--llm` is given)

Rules first. Claude writes a field only where the rules gave nothing: an empty schema, or a definedBy that is only the extension-I fallback
(Conditions empty, no extension-like word, or only words that are not UDB extensions). It never replaces a rule's answer, even a
doubtful one. Every field that ends up different from the rules' file is marked "llm: AI DRAFT for <fields>" in
REVIEW_NEEDED.txt. Why the change: on the Nov sheet `when-unsure` let Claude replace the VSXLEN and VUXLEN schemas that the rules had right.

Nov sheet + the reviewer's answers, UDB 5d1ded1f, saved answers (18 replayed, 6 stale), 20 scored rows:

2026-12-08 (after the reviewer's 12-08 answers, same saved answers): rules 14/10/9; fill-gaps 14/10/9 = rules, Claude fills the 2 empty schemas it can (rejects 4 -> 2); 15 answers replayed, 8 stale. The table below is from 2026-12-01.

| route | definedBy | schema | both |
|---|---|---|---|
| rules only | 13/20 | 9/20 | 8/20 |
| Claude on every row | 9/20 | 7/20 | 2/20 |
| when-unsure | 13/20 | 7/20 | 6/20 |
| fill-gaps | 13/20 | 9/20 | 8/20 |

fill-gaps equals the rules on these 20 rows WITH THESE SAVED ANSWERS. That is not guaranteed: 3 scored rows are gaps (MARCHID_VALUE's
definedBy is the I fallback; SENVCFG_ and HENVCFG_CBIE_LEGAL have an empty schema). MARCHID's saved answer happens to equal the fallback, and the two
CBIE answers are stale, so a fresh run will put AI drafts into those 3 scored files. In unscored files it fills gaps as drafts: with the saved
answers, MHARTID gets uint64 and VFREDUSUM_NODE_ROUNDING_PRECISION gets boolean (UDB's closest file is an enum, so that draft is likely wrong:
exactly why they are drafts). The 6 stale answers (rows whose cells changed, e.g. the CBIE "subset of" rows) need a fresh run:
`python scripts/pipeline.py --xlsx ../SHEET.xlsx --udb ../riscv-unified-db -o out/hybrid --llm cli` (Claude Code login, no API key).

The history below is kept as it was.

The Claude step (llm_structurer.py) asks Claude to turn a row's free-text Legal Values and Conditions into a schema and a definedBy. It was run for real on the 28 rows of the Oct 16 sheet
(model claude-sonnet-4-6, one call per row; answers saved in data/saved_claude_answers/). `--llm cached` replays those answers with no API call and no cost.
Scored against the real UDB files over the 20 rows that have a UDB name (`python scripts/compare_llm_policies.py ...`; UDB commit 71ad457a):

| route | definedBy | schema | both |
|---|---|---|---|
| rules only | 11/20 | 7/20 | 6/20 |
| Claude on every row (`--llm-policy always`) | 7/20 | 8/20 | 3/20 |
| Claude only where the rules guessed (`--llm-policy when-unsure`, the default until 2026-12-01) | 11/20 | 8/20 | 7/20 |

Update (UDB cadd46e2, 2026-10-31, same sheet, after a deterministic rule for set notation "{32, 64}"): rules only 11/20, 8/20, 7/20; Claude on every row 7/20, 8/20, 3/20;
Claude only where the rules guessed 11/20, 8/20, 7/20. The one field Claude used to win (MXLEN's schema) is now read by a rule, so on these 20 rows Claude adds nothing
measurable. It stays available (off by default) for cells the rules cannot read: with Claude the reviewer rejects 0 files instead of 5, because Claude fills the 5 empty schemas;
those 5 are unchecked guesses (no real file to compare with) and the reviewer marks every one for review. Logged in results/RESULTS_LOG.md.

Why: Claude on every row lost four rows (HGATP_MODE_SV32X4/39X4/48X4/57X5) where the rules were confident and right: Claude kept the sheet's name HSXLEN, which UDB does not have, and the rules had mapped it to SXLEN.
It won one row (MXLEN, schema). `when-unsure` keeps the rules' answer for a field unless the rules flagged that field as a guess (a `legal_values [...]` or a doubtful `conditions [...]` note),
so the confident, cross-checked result is never replaced by an unchecked one, and Claude still fills in where the rules gave up.
"conditions [tag found but not usable]" is not counted as doubt (it only explains why free text was used; a doubtful free-text parse has its own flag), and neither are "param condition added" and "prose mapped".

Be honest about what this shows: 20 rows, one Claude run, and the policy was written after seeing these rows, so the 11/20 and 7/20 are not an independent test. The only real gain from Claude on these rows is one schema.
The argument for the default is the design (do not overwrite checked results), not the number. Everything Claude chose is marked "llm [...]" in REVIEW_NEEDED.txt and must be checked against the spec.
To test properly: run the Claude step on rows it has not seen (new Yes rows, or the 228-parameter test in AGENT_HANDOFF.md "Next") before changing the policy again.

Update 2026-11-25: on the sheet, `--llm cached` replays a saved answer only for the exact prompt it answered (an independent review found the
Oct 16 answers being scored against the Nov sheet's changed cells, e.g. MXLEN). The numbers above are for the Oct 16 sheet; on the Nov sheet no
saved answer matches, so a fresh run (`--llm cli` or `--llm claude`) is needed to compare Claude with the rules there.
Correction (second review, same day): that first check compared the whole prompt, which includes examples from the UDB checkout, so it
refused every answer. It now compares a fingerprint of the row's own cells. Oct 16 sheet: the numbers above are reproduced again.
Nov sheet: 19 answers replay, 6 rows changed and are not replayed; Claude on every row 8/20 definedBy, 7/20 schema; rules 12/20, 9/20.
