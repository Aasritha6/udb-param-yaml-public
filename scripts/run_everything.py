#!/usr/bin/env python3
"""
ONE command that runs everything and tells you whether it works.

    cd ~/parm/udb-param-yaml
    python scripts/run_everything.py

This repo is the sheet -> UDB YAML half. The UDB -> sheet half (new UDB parameters, git history, CSR aliases) is
~/parm/udb-param-sheet-sync, with its own run_everything.py.

It expects (change with the options below):
    ../SHEET.xlsx                    the Parm SIG sheet snapshot
    ../riscv-unified-db              git clone --depth 1 https://github.com/riscv/riscv-unified-db
Optional (a step is SKIPPED, not failed, if missing):
    ../ground_truth.json             the mentor's answer key
    ../attachments/james_params_regenerated.json

Everything is written to ../attachments/udb-param-yaml/run_YYYY-MM-DD/ (next to this repo, not inside it), with STATUS.md as the one-page summary.
Nothing here calls the Anthropic API and nothing is simulated: every number comes from your sheet, the real UDB
files and the real scripts. (The Claude step has not been run; it is not part of this.)
"""
import argparse, datetime, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent            # udb-param-yaml/scripts (every script runs from here)
sys.path.insert(0, str(HERE))
from paths import WORKSPACE, RULE_DEFS, SAVED_ANSWERS, TESTS, RUNS   # noqa: E402


def run(cmd, cwd=HERE):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


PATH_ARGS = ("sheet", "udb", "gt", "james", "review")


def resolve_paths(a):
    """Every path option as an absolute path: the steps run with cwd scripts/, so a relative path given from the repo would break them."""
    for k in PATH_ARGS:
        setattr(a, k, str(Path(getattr(a, k)).expanduser().resolve()))
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default=str(WORKSPACE / "SHEET.xlsx"))
    ap.add_argument("--udb", default=str(WORKSPACE / "riscv-unified-db"))
    ap.add_argument("--gt", default=str(WORKSPACE / "ground_truth.json"))
    ap.add_argument("--james", default=str(WORKSPACE / "attachments" / "james_params_regenerated.json"))
    ap.add_argument("--review", default=str(HERE.parent / "data" / "reviews" / "review.yaml"),
                    help="reviewer's written answers applied to a local copy of the sheet first (apply_review.py)")
    ap.add_argument("--no-review", action="store_true", help="use the sheet exactly as it is")
    a = resolve_paths(ap.parse_args())

    for need, label in ((a.sheet, "sheet"), (a.udb + "/spec/schemas", "UDB clone")):
        if not Path(need).exists():
            sys.exit(f"Missing {label}: {need}\nSee the top of scripts/run_everything.py for what to put where.")

    out = RUNS / f"run_{datetime.date.today()}"
    out.mkdir(parents=True, exist_ok=True)
    params = a.udb + "/spec/std/isa/param"
    schemas = a.udb + "/spec/schemas"
    py = sys.executable
    results = []   # (step, status, headline, expected)

    def step(name, cmd, headline_re, expected, skip_reason=None, ok_codes=(0,)):
        name = f"{len(results) + 1}. {name}"
        if skip_reason:
            results.append((name, "SKIPPED", skip_reason, expected)); return ""
        code, text = run(cmd)
        (out / f"{re.sub(r'[^a-z0-9]+', '_', name.lower())}.log").write_text(text, encoding="utf-8")
        m = re.search(headline_re, text, re.M)
        if code in ok_codes and m:
            results.append((name, "OK", m.group(0).strip(), expected))
        else:
            tail = " | ".join(text.strip().splitlines()[-2:]) or "no output"
            results.append((name, "FAILED", tail[:200], expected))
        return text

    gen_dir = out / "yaml_yes_rows"
    if not a.no_review and Path(a.review).exists():
        reviewed = str(out / "SHEET_reviewed_DO_NOT_SEND.xlsx")
        step("Reviewer's written answers (data/reviews/review.yaml) applied to a LOCAL COPY of the sheet; every sheet step below reads that copy",
             [py, "apply_review.py", "--xlsx", a.sheet, "--review", a.review, "-o", reviewed],
             r"REVIEW APPLIED: \d+ cells changed", "REVIEW APPLIED: 20 cells changed")
        a.sheet = reviewed
    step("Sheet (Yes rows) to UDB YAML + schema check",
         [py, "generate_udb_yaml_from_sheet.py", "--xlsx", a.sheet, "--sheet", "Parms", "--rule-defs", str(RULE_DEFS),
          "--schema-dir", schemas, "--udb-params", params, "--assessment", "Yes", "--llm", "off", "-o", str(gen_dir)],
         r"Validated: \d+/\d+ valid", "Validated: 32/32 valid")
    step("Score vs real UDB files",
         [py, "score_vs_udb.py", "--xlsx", a.sheet, "--generated", str(gen_dir), "--udb-params", params,
          "--assessment", "Yes", "-o", str(out / "score")],
         r"compared \d+ \| definedBy \d+/\d+ \| schema \d+/\d+ \| both \d+/\d+",
         "compared 20 | definedBy 14/20 | schema 10/20 | both 9/20")
    step("Role-based pipeline: reader -> structurer -> writer -> reviewer -> evaluator -> reporter (files identical to step 1)",
         [py, "pipeline.py", "--xlsx", a.sheet, "--udb", a.udb, "-o", str(out / "pipeline"), "--compare-with", str(gen_dir)],
         r"PIPELINE: .*", "PIPELINE: 32 files, 32/32 pass the schema, 32/32 identical to the plain generator | vs real UDB: definedBy 14/20, schema 10/20, both 9/20 | reviewer: 9 accept, 19 review, 4 reject")
    gt_ok = Path(a.gt).exists()
    step("ground_truth.json vs real UDB",
         [py, "compare_groundtruth_vs_udb.py", "--gt", a.gt, "--udb", params],
         r"\d+\s+definedBy exact.*", "205  definedBy exact (from defined_by.raw)",
         skip_reason=None if gt_ok else f"no file at {a.gt}")
    step("ground_truth.json -> one YAML file per parameter, checked against UDB (the mentor's ask)",
         [py, "groundtruth_to_yaml.py", "--gt", a.gt, "--udb", a.udb, "-o", str(out / "groundtruth_yaml")],
         r"\d+\s+identical to the real file", "89  identical to the real file",
         skip_reason=None if gt_ok else f"no file at {a.gt}")
    step("Benchmark of the reader: rows derived from every ground_truth.json parameter still in UDB (tests the reader, not the sheet)",
         [py, "benchmark_groundtruth.py", "--gt", a.gt, "--udb", a.udb, "-o", str(out / "benchmark_groundtruth")],
         r"BENCHMARK: .*", "BENCHMARK: 225 parameters still in UDB, 225 files, 225/225 pass the schema, definedBy 213/225, schema 198/225, both 193/225 (UDB 5d1ded1f 2026-11-19); dev both 129/150, held-out both 64/75",
         skip_reason=None if gt_ok else f"no file at {a.gt}")

    desc_saved = Path(__file__).resolve().parent.parent / "data" / "saved_claude_answers_desc_only"
    step("Description-only benchmark: name + description only, rules vs Claude v1 / v2 / v3 (saved real answers, no call)",
         [py, "benchmark_description_only.py", "--gt", a.gt, "--udb", a.udb, "-o", str(out / "desc_only"), "--methods", "rules,v1,v2,v3", "--llm", "cached"],
         r"DESC-ONLY v3: .*", "DESC-ONLY v3: dev definedBy 133/150, schema 125/150, both 115/150; held-out definedBy 65/75, schema 63/75, both 58/75",
         skip_reason=None if gt_ok and desc_saved.is_dir() else "no ground_truth.json or no saved description-only answers")

    unseen_file = str(Path(__file__).resolve().parent.parent / "data" / "unseen_names.txt")
    step("Unseen parameters (added to UDB after 2026-07-01): v3, siblings excluded, no unseen file as an example, name + description only (saved real answers, no call)",
         [py, "benchmark_description_only.py", "--gt", a.gt, "--udb", a.udb, "-o", str(out / "desc_only_unseen"), "--methods", "v3", "--llm", "cached",
          "--exclude-family", "sibling", "--param-names", unseen_file, "--pool-exclude", unseen_file, "--allow-missing"],
         r"DESC-ONLY v3 unseen: .*", "DESC-ONLY v3 unseen: definedBy 24/85, schema 54/85, both 18/85; 0 rows with a sibling example (0 both right), 85 without (18 both right); examples that are self or held-out: 0",
         skip_reason=None if gt_ok and desc_saved.is_dir() else "no ground_truth.json or no saved description-only answers")
    import udb_native_validate
    _udb_env, _udb_why = udb_native_validate.find_tools(a.udb)
    step("Optional: UDB's own validation (./do test:schema checks, in a temporary copy of the UDB tree) on generated_params/",
         [py, "udb_native_validate.py", "--udb", a.udb, "-o", str(out / "udb_native")],
         r"UDB NATIVE: .*", "UDB NATIVE: 32 files, UDB schema check (test:schema) 32/32 accepted; idl_type 24/32 (6 ours only, 2 same on UDB's own file); definedBy condition 22/32 (18/28 without the 4 empty-schema files) (UDB 5d1ded1f 2026-11-19)",
         skip_reason=None if _udb_env is not None else f"UDB tools missing: {_udb_why}")

    step("YAML readiness: which Yes rows need cells filled in, and what to write",
         [py, "yaml_readiness.py", "--xlsx", a.sheet, "--schema-dir", schemas, "-o", str(out / "yaml_readiness")],
         r"YAML READINESS: .*", "YAML READINESS: 8 of 32 files need nothing more from the sheet; 7 needs: Conditions; 10 needs: Conditions + Legal Values; 7 needs: Legal Values")
    saved = SAVED_ANSWERS
    agent_saved = Path(__file__).resolve().parent.parent / "data" / "saved_agent_answers"
    step("AI agent writer (tool-using loop, prompt agent_v2, saved real answers, no call): rules | agent alone | agent + rules cross-check vs the real UDB files",
         [py, "agent_writer.py", "--xlsx", a.sheet, "--udb", a.udb, "-o", str(out / "agent_writer"), "--llm", "cached"],
         r"AGENT WRITER: .*", "AGENT WRITER: rules 14/20 / 10/20 / 9/20 / agent alone 12/20 / 6/20 / 6/20 / agent + rules 14/20 / 10/20 / 9/20 / fields empty 9 (null 9, rejected 0), not run 6 / disagree 2 (agent kept 0) / evidence rejections 0 / repairs 1, turns 124 / new calls 0, cost $0.0",
         skip_reason=None if agent_saved.is_dir() else "no data/saved_agent_answers folder")
    step("Claude: rules vs real saved answers vs Claude-only-where-unsure (no API call)",
         [py, "compare_llm_policies.py", "--xlsx", a.sheet, "--udb", a.udb, "-o", str(out / "llm_policy")],
         r"LLM POLICY: .*", "LLM POLICY: rules only 14/20 definedBy 10/20 schema | Claude on every row 11/20 definedBy 8/20 schema | Claude only where the rules guessed 14/20 definedBy 8/20 schema | Claude only where the rules gave nothing 14/20 definedBy 10/20 schema | Claude answers replayed 15, stale 8",
         skip_reason=None if saved.is_dir() else "no data/saved_claude_answers folder")
    step("James route: his exporter, original vs patched, vs the direct writer",
         [py, "james_route/run_james_route.py", "--xlsx", a.sheet, "--udb", a.udb, "-o", str(out / "james_route")]
         + (["--james-json", a.james] if Path(a.james).exists() else []),
         r"ROUTE CHECK: .*", "ROUTE CHECK: James original 21/32 identical to the direct writer, definedBy 9/20; with the patch 31/32 identical, definedBy 13/20; on James's own input 93/93 files byte-identical original vs patched")
    step("Candidates expert-confirmed rows -> AI DRAFTS (v3, siblings excluded; saved real answers, no call; for human review)",
         [py, "candidates_ai_drafts.py", "--xlsx", a.sheet, "--udb", a.udb, "-o", str(out / "candidates_ai_drafts"), "--llm", "cached"],
         r"CANDIDATES AI DRAFTS: .*", "CANDIDATES AI DRAFTS: 37 drafted of 37 expert-confirmed rows; param_schema.json 37/37; UDB own validation 37/37; reviewer accept 0 / review 37 / reject 0",
         skip_reason=None if (Path(__file__).resolve().parent.parent / "data" / "saved_claude_answers_candidates").is_dir() else "no saved Candidates answers")
    step("Extracted parameters (extraction pipeline output, data/extraction_ishaan_v3) -> YAML -> checked against UDB (rules only, no Claude)",
         [py, "extraction_to_yaml.py", "--udb", a.udb, "-o", str(out / "extraction")],
         r"EXTRACTION -> YAML .*", "EXTRACTION -> YAML (rules only (no Claude)): 199 files, 199/199 valid; reviewer accept 0 / review 120 / reject 79; vs UDB: compared 71 | definedBy 32/71 | schema 31/71 | both 24/71")
    step("Extracted parameters -> YAML with Claude v3 (saved real answers from Claude Code agents, leak-free batches; no call)",
         [py, "extraction_to_yaml.py", "--udb", a.udb, "-o", str(out / "extraction_ai"), "--llm", "cached", "--prompt", "v3"],
         r"EXTRACTION -> YAML .*", "EXTRACTION -> YAML (Claude prompt v3 (--llm cached)): 199 files, 199/199 valid; reviewer accept 0 / review 199 / reject 0; vs UDB: compared 71 | definedBy 53/71 | schema 56/71 | both 43/71")
    step("Extracted parameters: every saved Claude run, the 3-run vote, and the name-only memory check",
         [py, "score_extraction_runs.py", "--udb", a.udb],
         r"EXTRACTION RUNS: .*", "EXTRACTION RUNS: 7 runs; v3 s1 (sibling-free) both 43/71; name only 41/71; without memory v3 s1 6/30")
    step("Candidates tab -> draft YAML (expert-confirmed rows; skeletons, not finished files)",
         [py, "candidates_to_draft_yaml.py", "--xlsx", a.sheet, "-o", str(out / "candidates_expert_confirmed"), "--schema-dir", schemas],
         r"Validated: \d+/\d+ valid", "Validated: 37/37 valid")
    step("Unit tests: generator fixes",
         [py, str(TESTS) + "/test_generator.py"], r"PASS: \d+ tests", "PASS: 36 tests")
    step("Unit tests: role-based pipeline and reviewer (identical files, verdict rules, results log)",
         [py, str(TESTS) + "/test_pipeline.py"], r"PASS: \d+ tests", "PASS: 6 tests")
    step("Unit tests: bad inputs stop with a clear message",
         [py, str(TESTS) + "/test_inputs.py"], r"PASS: \d+ tests", "PASS: 6 tests")
    step("Unit tests: James route (originals untouched, patch is one small hunk, byte-identical output when the new fields are unused)",
         [py, str(TESTS) + "/test_james_route.py"], r"PASS: \d+ tests", "PASS: 6 tests")
    step("Unit tests: zero-padded names (names.py; the sync tests are in udb-param-sheet-sync)",
         [py, str(TESTS) + "/test_names.py"], r"PASS: \d+ tests", "PASS: 1 tests")
    step("Unit tests: YAML readiness",
         [py, str(TESTS) + "/test_readiness.py"], r"PASS: \d+ tests", "PASS: 1 tests")
    step("Unit tests: Candidates adapter",
         [py, str(TESTS) + "/test_candidates.py"], r"PASS: \d+ tests", "PASS: 2 tests")
    step("Unit tests: benchmark (rendering real files as sheet text, failure types, fixture run)",
         [py, str(TESTS) + "/test_benchmark.py"], r"PASS: \d+ tests", "PASS: 8 tests")
    step("Documentation check: every path and script the docs name exists; generated_params/ = the latest run; names.py same as in udb-param-sheet-sync",
         [py, str(TESTS) + "/test_docs.py"], r"PASS: \d+ tests", "PASS: 8 tests")
    step("Unit tests: description-only benchmark (retrieval never shows the answer or a held-out file)",
         [py, str(TESTS) + "/test_desc_only.py"], r"PASS: \d+ tests", "PASS: 9 tests")
    step("Unit tests: unseen-parameter list (new after the cutoff, renames and names already in spec/ dropped)",
         [py, str(TESTS) + "/test_unseen.py"], r"PASS: \d+ tests", "PASS: 1 tests")
    step("Unit tests: Candidates AI drafts (row selection: clean names, duplicates and bad names not drafted)",
         [py, str(TESTS) + "/test_candidates_ai.py"], r"PASS: \d+ tests", "PASS: 1 tests")
    step("Unit tests: extracted parameters -> YAML (row cleaning, spec-chapter and value_type rules)",
         [py, str(TESTS) + "/test_extraction.py"], r"PASS: \d+ tests", "PASS: 3 tests")
    step("Unit tests: reviewer's answers applied to a local copy (shared sheet never overwritten)",
         [py, str(TESTS) + "/test_review.py"], r"PASS: \d+ tests", "PASS: 2 tests")
    step("Unit tests: UDB native validation wrapper (stand-in bundle; skips when tools are missing; checkout untouched)",
         [py, str(TESTS) + "/test_udb_native.py"], r"PASS: \d+ tests", "PASS: 2 tests")
    step("Unit tests: Claude backend choice (off/cached/api/cli/auto with stand-ins; key never printed; effort order; dry-run estimate)",
         [py, str(TESTS) + "/test_llm_backend.py"], r"PASS: \d+ tests", "PASS: 7 tests")
    step("Unit tests: AI agent writer guards (stand-in backend, never the API; name hidden, evidence, names, values, logic words, repair loop, cross-check, replay)",
         [py, str(TESTS) + "/test_agent_writer.py"], r"PASS: \d+ tests", "PASS: 15 tests")
    step("Unit test: Claude step code paths (stand-in API, not a result)",
         [py, str(TESTS) + "/test_llm_plumbing.py", schemas, params], r"PASS: parse OK.*", "PASS: parse OK, retry-on-invalid OK, cache OK")

    ok = sum(1 for r in results if r[1] == "OK"); bad = [r for r in results if r[1] == "FAILED"]
    lines = [f"# Status {datetime.date.today()}", "",
             f"{ok} of {len(results)} steps OK, {sum(1 for r in results if r[1] == 'SKIPPED')} skipped, {len(bad)} failed.", "",
             "| step | result | what it printed | seen in my test run (2026-12-08: Nov sheet + the reviewer's 12-08 answers, UDB 5d1ded1f) |", "|---|---|---|---|"]
    lines += [f"| {n} | {s} | {h.replace('|', '/')} | {e.replace('|', '/')} |" for n, s, h, e in results]
    lines += ["", "A number that differs from the last column is not an error by itself: your sheet or UDB checkout may be from a different day.",
              "If a step FAILED, open its .log file in this folder.", "",
              "Files here: pipeline/PIPELINE_REPORT.md and pipeline/REVIEW_VERDICTS.md (the six roles and the reviewer's verdicts), yaml_readiness/YAML_READINESS.md (+ .csv: what to write in which cell), groundtruth_yaml/GROUNDTRUTH_YAML_REPORT.md, score/SCORE.md, yaml_yes_rows/REVIEW_NEEDED.txt,"
              " james_route/ROUTE_COMPARISON.md, benchmark_groundtruth/BENCHMARK.md, desc_only/DESC_ONLY_BENCHMARK.md, udb_native/UDB_NATIVE_CHECK.md, extraction/ and extraction_ai/EXTRACTION_RESULTS.md (+ RESULTS.xlsx)."]
    (out / "STATUS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[: 6 + len(results)]))
    print(f"\nFull report: {out / 'STATUS.md'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
