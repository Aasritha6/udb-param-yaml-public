"""The scorer behind the headline numbers (scripts/score_vs_udb.py): a definedBy or schema that differs must count as DIFF, a match as OK,
and the order inside anyOf / allOf must not matter. Synthetic fixtures only. Run: python tests/test_score.py"""
import json, subprocess, sys, tempfile
from pathlib import Path
import openpyxl, yaml

ROOT = Path(__file__).resolve().parent.parent / "scripts"
HEAD = ["Master list pointer", "Assessment", "Name", "Description/Concept", "Normative Rule Tag", "Legal Values", "Conditions", "Current UDB name"]
EXT = lambda *n: {"extension": {"allOf": [{"name": x} for x in n]}} if len(n) > 1 else {"extension": {"name": n[0]}}


def file(d, name, schema, defined_by):
    yaml.safe_dump({"$schema": "param_schema.json#", "kind": "parameter", "name": name, "long_name": name, "description": "d",
                    "schema": schema, "definedBy": defined_by}, open(Path(d) / f"{name}.yaml", "w"), sort_keys=False)


def score(rows, ours, real):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); gen, udb = d / "gen", d / "udb"; gen.mkdir(); udb.mkdir()
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Parms"; ws.append(HEAD)
        for i, (name, udb_name) in enumerate(rows):
            ws.append([f"U{i:03d}", "Yes", name, "d", None, "boolean", "Sm supported", udb_name])
        wb.save(d / "s.xlsx")
        for args in ours: file(gen, *args)
        for args in real: file(udb, *args)
        r = subprocess.run([sys.executable, "score_vs_udb.py", "--xlsx", d / "s.xlsx", "--generated", gen, "--udb-params", udb, "-o", d / "o"],
                           cwd=ROOT, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return json.load(open(d / "o" / "score.json"))


def test_match_and_differ_are_counted():
    s = score([("A_PARAM", "A_REAL"), ("B_PARAM", "B_REAL"), ("C_PARAM", "C_REAL")],
              [("A_PARAM", {"type": "boolean"}, EXT("Sm")),                 # both match
               ("B_PARAM", {"type": "boolean"}, EXT("S")),                  # definedBy differs
               ("C_PARAM", {"type": "integer"}, EXT("Sm"))],                # schema differs
              [("A_REAL", {"type": "boolean"}, EXT("Sm")), ("B_REAL", {"type": "boolean"}, EXT("Sm")),
               ("C_REAL", {"type": "boolean"}, EXT("Sm"))])
    assert (s["compared"], s["definedBy"], s["schema"], s["both"]) == (3, 2, 2, 1), s
    by = {r["name"]: r for r in s["rows"]}
    assert by["B_PARAM"]["definedBy_match"] is False and by["C_PARAM"]["schema_match"] is False and by["A_PARAM"]["definedBy_match"]


def test_order_inside_allof_does_not_matter():
    s = score([("D_PARAM", "D_REAL")], [("D_PARAM", {"type": "boolean"}, EXT("Zicbom", "Sm"))],
              [("D_REAL", {"type": "boolean"}, EXT("Sm", "Zicbom"))])
    assert s["both"] == 1, s


def test_row_without_udb_name_is_not_scored():
    s = score([("E_PARAM", None), ("F_PARAM", "F_REAL")], [("E_PARAM", {"type": "boolean"}, EXT("Sm")), ("F_PARAM", {"type": "boolean"}, EXT("Sm"))],
              [("F_REAL", {"type": "boolean"}, EXT("Sm"))])
    assert s["compared"] == 1 and any(n == "E_PARAM" for n, _ in s["not_scored"]), s


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_") and callable(v):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")
