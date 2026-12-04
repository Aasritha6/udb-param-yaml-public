"""Documentation check: every repo path README.md, HOW_TO_RUN.md and the skill name exists, every script they tell you to run exists,
every phase script has a docstring, the vendored James files are present, and names.py is the same file as in udb-param-sheet-sync.  Run: python tests/test_docs.py"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent          # udb-param-yaml/
DOCS = ["README.md", "HOW_TO_RUN.md", "YAML_RULES.md"]  # ACCURACY_IMPROVEMENT.md is a history log; old runs are not in the public copy
FUTURE = {"prompts/v2/"}                              # named in the docs as the place for the next version
TOP = ("scripts/", "data/", "generated_params/", "results/", "tests/", "docs/", "prompts/", ".claude/")


def repo_paths(text):
    """Backticked paths that point inside the repo (inputs next to it, ../..., and outputs, out/..., are not checked)."""
    for m in re.findall(r"`([^`\s]+)`", text):
        p = m.rstrip(".,:;")
        if p.startswith(TOP) or re.fullmatch(r"[A-Z_]+\.md", p):
            yield p


def test_top_level_docs_exist():
    for d in DOCS:
        assert (REPO / d).is_file(), f"{d} is missing"


def test_paths_named_in_docs_exist():
    for d in DOCS:
        for p in repo_paths((REPO / d).read_text(encoding="utf-8")):
            if "<" in p or "*" in p or p in FUTURE:      # patterns such as prompts/<version>/ or yaml/*
                continue
            if re.fullmatch(r"[A-Z_]+\.md", p):
                assert (REPO / p).exists() or (REPO / "docs" / p).exists() or p in ("PIPELINE_REPORT.md", "REVIEW_VERDICTS.md", "SCORE.md",
                       "YAML_READINESS.md", "STATUS.md", "SYNC_REPORT.md", "UDB_CHANGES.md", "ROUTE_COMPARISON.md", "RESULTS_LOG.md",
                       "GROUNDTRUTH_YAML_REPORT.md", "LLM_POLICY_COMPARISON.md"), f"{d} names {p} but it does not exist"
                continue
            assert (REPO / p).exists(), f"{d} names {p!r} but it is not in the repo"


def test_commands_name_real_scripts():
    for d in DOCS:
        for s in re.findall(r"python (scripts/[\w/]+\.py|tests/[\w/]+\.py)", (REPO / d).read_text(encoding="utf-8")):
            assert (REPO / s).is_file(), f"{d} runs {s} but it does not exist"


def test_scripts_have_a_usage_docstring():
    for p in sorted((REPO / "scripts").glob("*.py")):
        head = p.read_text(encoding="utf-8")[:800]
        assert '"""' in head, f"{p.name} has no docstring explaining what it does"


def test_vendored_james_files_have_origin_notes():
    for n in ("export_params_to_udb.py", "shared_utils.py", "ORIGIN.md", "SHA256SUMS"):
        assert (REPO / "scripts" / "james_route" / "original" / n).exists(), n


def latest_pipeline_yaml():
    """The newest results/run_<date>/pipeline/yaml/ (dates sort as text): the kept run that generated_params/ must equal."""
    runs = sorted(p for p in (REPO / "results").glob("run_*/pipeline/yaml") if any(p.glob("*.yaml")))
    assert runs, "no results/run_*/pipeline/yaml/ folder"
    return runs[-1]


def test_generated_params_are_the_latest_run():
    latest = latest_pipeline_yaml()
    gen = sorted(p.name for p in (REPO / "generated_params").glob("*.yaml"))
    run = sorted(p.name for p in latest.glob("*.yaml"))
    assert gen and gen == run, f"generated_params/ and {latest.relative_to(REPO)} differ"
    for n in gen:
        assert (REPO / "generated_params" / n).read_bytes() == (latest / n).read_bytes(), f"{n} differs from {latest.relative_to(REPO)}"


def test_names_py_same_as_in_udb_param_sheet_sync():
    other = REPO.parent / "udb-param-sheet-sync" / "scripts" / "names.py"
    if not other.exists():                      # the other repo is not checked out here: nothing to compare
        print("    (udb-param-sheet-sync not next to this repo; names.py not compared)")
        return
    assert (REPO / "scripts" / "names.py").read_bytes() == other.read_bytes(), \
        "scripts/names.py differs from udb-param-sheet-sync/scripts/names.py: change both or neither"


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


def test_headline_numbers_match_the_kept_run():
    """README.md and FINAL_REPORT.md must quote the score and verdicts of the latest kept run (results/run_*/pipeline), not older ones."""
    import json
    run = latest_pipeline_yaml().parent
    sc = json.load(open(run / "score" / "score.json"))
    v = (run / "REVIEW_VERDICTS.md").read_text(encoding="utf-8")
    acc, rev, rej = (re.search(rf"{k} (\d+)", v).group(1) for k in ("accept", "review", "reject"))
    n = len(list(run.glob("yaml/*.yaml")))
    score = f"{sc['definedBy']}/{sc['compared']} / {sc['schema']}/{sc['compared']} / "
    for doc in ("README.md", "FINAL_REPORT.md"):
        t = (REPO / doc).read_text(encoding="utf-8")
        assert score in t and f"{sc['both']}/{sc['compared']}" in t, f"{doc} does not quote the kept run's score {score}{sc['both']}"
        assert f"{acc} / {rev} / {rej}" in t, f"{doc} does not quote the kept run's verdicts {acc} / {rev} / {rej}"
        assert f"{n} -> {n}" in t, f"{doc} does not quote the kept run's file count {n}"


if __name__ == "__main__":
    main()
