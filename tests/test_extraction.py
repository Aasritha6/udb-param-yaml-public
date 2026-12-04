"""Unit tests for scripts/extraction_to_yaml.py (fixture rows, no Claude call). Run from udb-param-yaml/:
    python tests/test_extraction.py"""
import csv, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import extraction_to_yaml as E

KNOWN = {"I", "Sm", "Smctr", "Smstateen", "Zawrs"}


def test_read_rows():
    f = os.path.join(tempfile.mkdtemp(), "p.csv")
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["parameter_name", "excerpt", "adoc_file", "value_type", "validation"])
        w.writerow([" mctr_x ", "An  implementation\n may", "smctr.adoc", "binary", "KEEP"])    # cleaned to MCTR_X
        w.writerow(["DUP", "a", "x.adoc", "binary", "KEEP"]); w.writerow(["DUP", "b", "x.adoc", "binary", "KEEP"])
        w.writerow(["1BAD", "c", "x.adoc", "binary", "KEEP"]); w.writerow(["NO_TEXT", "", "x.adoc", "binary", "KEEP"])
    rows, skipped = E.read_rows(f)
    assert [r["name"] for r in rows] == ["MCTR_X"] and rows[0]["excerpt"] == "An implementation may", rows
    assert {s[0] for s in skipped} == {"DUP", "1BAD", "NO_TEXT"}, skipped


def test_chapter_and_value_type_rules():
    assert E.chapter_extension("smctr.adoc", KNOWN) == ("Smctr", "file name")
    assert E.chapter_extension("zawrs.adoc", KNOWN) == ("Zawrs", "file name")
    assert E.chapter_extension("machine.adoc", KNOWN) == ("Sm", "chapter table")
    assert E.chapter_extension("cmo.adoc", KNOWN) == (None, "")            # several extensions: not guessed
    assert E.chapter_extension("supervisor.adoc", KNOWN) == (None, "")     # S not a known extension here: never written
    s, d, fl = E.rules_draft({"value_type": "binary", "adoc_file": "smctr.adoc", "validation": "KEEP"}, KNOWN)
    assert s == {"type": "boolean"} and d == {"extension": {"name": "Smctr"}} and not any(f.startswith("extraction [") for f in fl)
    s, d, fl = E.rules_draft({"value_type": "enum", "adoc_file": "cmo.adoc", "validation": "FRAGMENT"}, KNOWN)
    assert s == {} and d == {"extension": {"name": "I"}}, (s, d)
    assert any("NOT ENCODED" in f and f.startswith("legal_values") for f in fl) and any("NOT ENCODED" in f and f.startswith("conditions") for f in fl)
    assert any(f.startswith("extraction [FRAGMENT]") for f in fl)


def test_batches_never_show_a_parameter_its_own_file():
    import make_answer_batches as M
    ex = lambda names: "\n".join('{"name": "%s"}' % n for n in names)
    prompts = [{"name": "ALPHA_ONE", "system": "S" + ex(["BRAVO_TWO"])}, {"name": "BRAVO_TWO", "system": "S" + ex(["CHARLIE_THREE"])},
               {"name": "CHARLIE_THREE", "system": "S" + ex(["ZULU_NINE"])}, {"name": "DELTA_FOUR", "system": "S" + ex(["ZULU_NINE"])}]
    batches, exn = M.group(prompts, 10)
    for b in batches:
        assert not M.leaks(b, exn), [p["name"] for p in b]
    where = {p["name"]: i for i, b in enumerate(batches) for p in b}
    assert where["ALPHA_ONE"] != where["BRAVO_TWO"] and where["BRAVO_TWO"] != where["CHARLIE_THREE"], where     # A shows B's file, B shows C's
    assert M.leaks(prompts, exn) == ["BRAVO_TWO", "CHARLIE_THREE"]                                    # one big batch would leak these two
    sib = [{"name": "MSTATEEN_AIA_TYPE", "system": "S" + ex(["ZULU_NINE"])}, {"name": "Q_Q", "system": "S" + ex(["HSTATEEN_AIA_TYPE"])}]
    bs, exs = M.group(sib, 10)
    assert len(bs) == 2 and not any(M.leaks(b, exs) for b in bs), bs                 # a sibling's real file counts as a leak too


if __name__ == "__main__":
    test_read_rows(); print("ok  test_read_rows")
    test_chapter_and_value_type_rules(); print("ok  test_chapter_and_value_type_rules")
    test_batches_never_show_a_parameter_its_own_file(); print("ok  test_batches_never_show_a_parameter_its_own_file")
    print("PASS: 3 tests")
