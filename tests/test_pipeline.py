"""The role-based pipeline (pipeline.py + agents/) on a tiny synthetic sheet and UDB tree (test fixtures, not data):
  - it runs end to end and writes every report;
  - its YAML files are byte-identical to the plain generator's (same code);
  - the reviewer's verdicts follow its rules (real-file match, empty schema, learned conventions, rare anyOf);
  - a results-log line is written only when asked.
Run: python tests/test_pipeline.py"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent / "scripts"          # the scripts live in udb-param-yaml/scripts
sys.path.insert(0, str(ROOT))
from agents.reviewer import close_udb_name, derive_conventions, review_draft          # noqa: E402

def make_udb(d):
    """A minimal UDB tree: the real param_schema.json shape is not needed for these checks, so a permissive schema is used."""
    (d / "spec/schemas").mkdir(parents=True)
    (d / "spec/schemas/param_schema.json").write_text(json.dumps({"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"}))
    (d / "spec/std/isa/param").mkdir(parents=True)
    (d / "spec/std/isa/ext").mkdir(parents=True)
    for e in ("Sm", "S", "H"):
        (d / f"spec/std/isa/ext/{e}.yaml").write_text(f"name: {e}\nkind: extension\n")
    real = {"KNOWN_PARAM": "schema: {type: boolean}\ndefinedBy: {extension: {name: Sm}}"}
    for i in range(6):                                                   # 6 boolean *_IMPLEMENTED parameters -> a learnable convention
        real[f"THING{i}_IMPLEMENTED"] = "schema: {type: boolean}\ndefinedBy: {extension: {name: Sm}}"
    for n, body in real.items():
        (d / f"spec/std/isa/param/{n}.yaml").write_text(f"name: {n}\nkind: parameter\nlong_name: x\ndescription: x\n{body}\n")


def make_sheet(path):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
    ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"])
    ws.append(["Yes", "KNOWN_PARAM", "d", None, "boolean", "Sm extension implemented", "KNOWN_PARAM"])   # matches the real file
    ws.append(["Yes", "NEW_IMPLEMENTED", "d", None, "range(0,4)", "Sm extension implemented", None])      # breaks the _IMPLEMENTED convention
    ws.append(["Yes", "NO_VALUES", "d", None, None, "Sm extension implemented", None])                    # empty schema -> reject
    ws.append(["No", "NOT_A_YES_ROW", "d", None, "boolean", "Sm", None])
    wb.save(path)


def test_pipeline_end_to_end_and_identical_to_plain_generator():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); udb = d / "udb"; make_udb(udb); sheet = d / "s.xlsx"; make_sheet(sheet)
        plain = d / "plain"
        r = subprocess.run([sys.executable, str(ROOT / "generate_udb_yaml_from_sheet.py"), "--xlsx", str(sheet), "--schema-dir", str(udb / "spec/schemas"),
                            "--udb-params", str(udb / "spec/std/isa/param"), "--assessment", "Yes", "-o", str(plain)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        out = d / "out"
        r = subprocess.run([sys.executable, str(ROOT / "pipeline.py"), "--xlsx", str(sheet), "--udb", str(udb), "-o", str(out), "--compare-with", str(plain)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "3 files" in r.stdout and "3/3 identical to the plain generator" in r.stdout, r.stdout
        for f in ("PIPELINE_REPORT.md", "run_manifest.json", "REVIEW_VERDICTS.md", "REVIEW_VERDICTS.csv", "readiness/YAML_READINESS.md",
                  "score/SCORE.md", "yaml/REVIEW_NEEDED.txt", "stages/01_reader.json", "stages/05_evaluator.json"):
            assert (out / f).is_file(), f
        verdict = {row.split(",")[0]: row.split(",")[1] for row in (out / "REVIEW_VERDICTS.csv").read_text().splitlines()[1:]}
        assert verdict == {"KNOWN_PARAM": "accept", "NEW_IMPLEMENTED": "review", "NO_VALUES": "reject"}, verdict
        man = json.loads((out / "run_manifest.json").read_text())
        assert man["metrics"]["compared"] == 1 and man["metrics"]["both"] == 1 and man["llm"] == "off" and man["sheet_sha256_12"]
        r = subprocess.run([sys.executable, str(ROOT / "results_to_xlsx.py"), "--run", str(out), "--udb", str(udb), "-o", str(out / "R.xlsx")],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        rows = {x[0]: x for x in openpyxl.load_workbook(out / "R.xlsx").active.iter_rows(min_row=2, values_only=True)}
        assert set(rows) == {"KNOWN_PARAM", "NEW_IMPLEMENTED", "NO_VALUES"}
        assert rows["KNOWN_PARAM"][1] == "accept" and rows["KNOWN_PARAM"][8] == "yes" and rows["KNOWN_PARAM"][9] == "yes"
        assert rows["NO_VALUES"][1] == "reject" and rows["NO_VALUES"][8] == "-"          # no real file: nothing to compare


def test_reviewer_rules():
    params = {f"A{i}_IMPLEMENTED": {"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}} for i in range(6)}
    params["X_ANY"] = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"anyOf": [{"name": "A"}, {"name": "B"}]}}}
    conv = derive_conventions(params)
    assert conv["suffix_rules"]["IMPLEMENTED"][0] == "boolean"
    ok = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}}
    assert review_draft("NEW_IMPLEMENTED", ok, [], conv)[0] == "accept"                                      # provisional accept
    assert review_draft("NEW_IMPLEMENTED", dict(ok, schema={"type": "integer", "minimum": 0, "maximum": 3}), [], conv)[0] == "review"
    assert review_draft("ANY", dict(ok, definedBy={"extension": {"anyOf": [{"name": "A"}, {"name": "B"}]}}), [], conv)[0] == "review"
    assert review_draft("EMPTY", dict(ok, schema={}), [], conv)[0] == "reject"
    assert review_draft("SOMETHING", ok, ["legal_values [guess]: x"], conv)[0] == "review"                   # the rules guessed
    real = {"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}}
    v, why = review_draft("SOMETHING", ok, ["legal_values [guess]: x"], conv, real)
    assert v == "accept" and "matches the real UDB file" in why[0]                                           # a real match beats a guess flag


def test_reviewer_flags_a_name_one_letter_from_a_real_udb_name():
    """MCOUNTINIBIT_IMPLEMENTED (sheet typo) was accepted as 'provisional' although UDB has MCOUNTINHIBIT_IMPLEMENTED."""
    names = ["MCOUNTINHIBIT_IMPLEMENTED", "MCONTEXT_IMPLEMENTED", "HPM_COUNTER3_WIDTH"]
    assert close_udb_name("MCOUNTINIBIT_IMPLEMENTED", names) == "MCOUNTINHIBIT_IMPLEMENTED"
    assert close_udb_name("MCOUNTINHIBIT_IMPLEMENTED", names) is None        # the real name itself is not a typo of anything
    assert close_udb_name("HPM_COUNTER03_WIDTH", names) is None              # zero padding is the same name, not a typo
    assert close_udb_name("RST_ADDR", names) is None


def test_results_log_only_when_asked():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); udb = d / "udb"; make_udb(udb); sheet = d / "s.xlsx"; make_sheet(sheet)
        log = ROOT.parent / "results" / "RESULTS_LOG.md"
        backup = log.read_bytes() if log.exists() else None
        try:
            subprocess.run([sys.executable, str(ROOT / "pipeline.py"), "--xlsx", str(sheet), "--udb", str(udb), "-o", str(d / "o1")], check=True, capture_output=True)
            before = log.read_text() if log.exists() else ""
            subprocess.run([sys.executable, str(ROOT / "pipeline.py"), "--xlsx", str(sheet), "--udb", str(udb), "-o", str(d / "o2"),
                            "--log-results", "--note", "unit-test line"], check=True, capture_output=True)
            after = log.read_text()
            assert "unit-test line" not in before and after.count("unit-test line") == 1
        finally:
            if backup is None:
                log.unlink(missing_ok=True)
            else:
                log.write_bytes(backup)


def test_dry_run_stop_is_not_an_error():
    """--dry-run ends the pipeline on purpose: run_agents must pass DryRunDone through, not turn it into 'Pipeline stopped'."""
    from agents.base import Context, DryRunDone, PipelineError, run_agents
    class Stopper:
        name, role = "structurer", "test"
        def run(self, ctx):
            raise DryRunDone()
    try:
        run_agents([Stopper()], Context(xlsx="x", udb="y", out=Path(tempfile.mkdtemp())))
    except DryRunDone:
        pass
    except PipelineError as e:
        raise AssertionError(f"dry run reported as an error: {e}")
    else:
        raise AssertionError("DryRunDone must reach pipeline.py")


def test_audit_findings():
    """Each case below was a confirmed bug found by an independent review (docs/CODE_REVIEW.md)."""
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); udb = d / "udb"; make_udb(udb)
        (udb / "spec/std/isa/param/OTHER_REAL.yaml").write_text("name: OTHER_REAL\nkind: parameter\nlong_name: x\ndescription: x\n"
                                                              "schema: {type: integer, minimum: 0, maximum: 9}\ndefinedBy: {extension: {name: H}}\n")
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Params2"                     # a tab not called Parms
        ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"])
        ws.append(["Yes", "FOO", "d", None, "boolean", "Sm extension implemented", "KNOWN_PARAM"])
        ws.append(["No", "FOO", "d", None, "boolean", "Sm", "OTHER_REAL"])                 # a No row with the same name must not win
        ws.append(["Yes", "NEWLINE_NAME\n", "d", None, "boolean", "Sm extension implemented", "KNOWN_PARAM\n"])
        ws.append(["Yes", "ANY_INSIDE", "d", None, "boolean", "Any of S, H when SXLEN = 64", None])
        sheet = d / "s.xlsx"; wb.save(sheet)
        log = ROOT.parent / "results" / "RESULTS_LOG.md"
        backup = log.read_bytes() if log.exists() else None
        try:
            r = subprocess.run([sys.executable, str(ROOT / "pipeline.py"), "--xlsx", str(sheet), "--sheet", "Params2", "--udb", str(udb), "-o", str(d / "o"),
                                "--log-results", "--note", "line one\nline two"], capture_output=True, text=True)
            assert r.returncode == 0, r.stdout + r.stderr                                    # --sheet reached the evaluator too
            rows = {x.split(",")[0]: x.split(",") for x in (d / "o" / "REVIEW_VERDICTS.csv").read_text().splitlines()[1:]}
            assert rows["FOO"][1] == "accept" and rows["FOO"][2] == "KNOWN_PARAM", rows["FOO"]          # not compared with OTHER_REAL
            assert rows["NEWLINE_NAME"][2] == "KNOWN_PARAM", rows["NEWLINE_NAME"]                       # same file as the evaluator
            assert rows["ANY_INSIDE"][1] == "review" and "anyOf" in ",".join(rows["ANY_INSIDE"]), rows["ANY_INSIDE"]
            last = log.read_text().splitlines()[-1]
            assert "line one line two" in last and last.startswith("| ") and last.endswith(" |")      # one physical line
        finally:
            if backup is None:
                log.unlink(missing_ok=True)
            else:
                log.write_bytes(backup)


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
