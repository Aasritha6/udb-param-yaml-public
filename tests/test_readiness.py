"""yaml_readiness.py on a tiny synthetic workbook (test fixture): a complete row is 'ready', an empty Legal Values or Conditions cell is reported with what to write.
Run: python tests/test_readiness.py"""
import csv, subprocess, sys, tempfile
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parent.parent / "scripts"          # the scripts live in udb-param-yaml/scripts


def test_ready_and_needs():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); b = d / "s.xlsx"
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"
        ws.append(["Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"])
        ws.append(["Yes", "GOOD_ONE", "d", None, "boolean", "Sm extension implemented", None])
        ws.append(["Yes", "NO_LEGAL", "d", None, None, "Sm extension implemented", None])
        ws.append(["Yes", "NO_COND", "d", None, "boolean", None, None])
        wb.save(b)
        r = subprocess.run([sys.executable, str(ROOT / "yaml_readiness.py"), "--xlsx", str(b), "-o", str(d / "o")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        rows = {x["file"]: x for x in csv.DictReader(open(d / "o" / "YAML_READINESS.csv", newline=""))}
        assert rows["GOOD_ONE"]["status"] == "ready", rows["GOOD_ONE"]
        assert rows["NO_LEGAL"]["status"] == "needs: Legal Values" and "Legal Values:" in rows["NO_LEGAL"]["what to write"]
        assert rows["NO_COND"]["status"] == "needs: Conditions" and "extension" in rows["NO_COND"]["what to write"]
        assert "1 of 3 files need nothing more" in r.stdout, r.stdout


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
