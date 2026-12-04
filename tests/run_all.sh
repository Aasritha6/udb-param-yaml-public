#!/usr/bin/env bash
# Runs every unit test the way scripts/run_everything.py runs them. From udb-param-yaml/:  bash tests/run_all.sh [path to riscv-unified-db]
# Needs the UDB clone for test_llm_plumbing.py (default ../riscv-unified-db); without it that one test prints SKIP.
cd "$(dirname "$0")/.." || exit 1
UDB="${1:-../riscv-unified-db}"
fail=0
for t in tests/test_*.py; do
  if [ "$t" = "tests/test_llm_plumbing.py" ] && [ -d "$UDB/spec/schemas" ]; then
    out=$(python "$t" "$UDB/spec/schemas" "$UDB/spec/std/isa/param" 2>&1)
  else
    out=$(python "$t" 2>&1)
  fi
  if [ $? -eq 0 ]; then echo "OK    $t  $(echo "$out" | grep -E '^(PASS|SKIP)' | head -1)"; else echo "FAIL  $t"; echo "$out" | tail -5; fail=1; fi
done
exit $fail
