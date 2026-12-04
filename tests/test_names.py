"""Zero-padded names (HPM_COUNTER03_WIDTH) must be treated as the same parameter as UDB's HPM_COUNTER3_WIDTH (names.py, used by the score
and the reviewer). names.py is an identical copy of udb-param-sheet-sync/scripts/names.py; the sync and history tests are there.
Run: python tests/test_names.py"""
import subprocess, sys, tempfile
from pathlib import Path
import openpyxl

ROOT = Path(__file__).resolve().parent.parent / "scripts"          # the scripts live in udb-param-yaml/scripts
sys.path.insert(0, str(ROOT))
from names import canon_name


def test_canonical_form():
    assert canon_name("HPM_COUNTER03_WIDTH") == "HPM_COUNTER3_WIDTH" == canon_name("HPM_COUNTER3_WIDTH")
    for same in ("HPM_COUNTER10_WIDTH", "MSTATEEN0_SE0_TYPE", "SV39X4_TRANSLATION", "ASID_WIDTH"):
        assert canon_name(same) == same


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print("ok ", t.__name__)
    print(f"PASS: {len(tests)} tests")


if __name__ == "__main__":
    main()
