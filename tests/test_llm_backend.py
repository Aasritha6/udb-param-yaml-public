"""Unit tests for scripts/llm_backend.py (stand-ins only: no network, no real key, no real `claude`). Run from udb-param-yaml/:
    python tests/test_llm_backend.py
They test the backend choice, settings, aliases, the key never being printed, effort order, cost and the dry-run estimate; not a result."""
import argparse, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import llm_backend as B

KEY = "sk-ant-TEST-never-print-me"
CLI = lambda path: (lambda cmd: path)            # stand-in for shutil.which


def _choose(mode, env, which=CLI(None), saved=()):
    lines = []
    got = B.choose(mode, saved_dirs=saved, env=env, which=which, printer=lines.append)
    assert len(lines) == 1 and KEY not in lines[0], lines        # one line, never the key
    return got[0], lines[0]


def test_auto_prefers_api_then_cli_then_cached_then_off():
    saved = Path(tempfile.mkdtemp()); (saved / "X.abc.json").write_text("{}")
    empty = Path(tempfile.mkdtemp())
    assert _choose("auto", {"ANTHROPIC_API_KEY": KEY}, CLI("/usr/bin/claude"))[0] == "api"
    m, line = _choose("auto", {}, CLI("/usr/bin/claude"))
    assert m == "cli" and "/usr/bin/claude" in line and "not set" in line, line
    m, line = _choose("auto", {}, CLI(None), saved=[empty, saved])
    assert m == "cached" and str(saved) in line, line
    assert _choose("auto", {}, CLI(None), saved=[empty])[0] == "off"
    m, line = _choose("auto", {"ANTHROPIC_API_KEY": KEY})
    assert "ANTHROPIC_API_KEY is set" in line                   # says THAT it is set, not what it is


def test_explicit_modes_and_aliases():
    assert _choose("claude", {"ANTHROPIC_API_KEY": KEY})[0] == "api"
    assert _choose("claude-cli", {}, CLI("/x/claude"))[0] == "cli"
    assert _choose("cached", {})[0] == "cached"
    for mode, env, which in (("api", {}, CLI(None)), ("cli", {}, CLI(None))):
        try:
            _choose(mode, env, which)
        except SystemExit as e:
            assert KEY not in str(e) and ("ANTHROPIC_API_KEY" in str(e) or "claude" in str(e)), e
        else:
            raise AssertionError(f"--llm {mode} without what it needs must stop")


def test_settings_from_env_and_defaults():
    assert B.settings("api", {})["model"] == B.DEFAULT_API_MODEL and B.settings("cli", {})["model"] is None
    s = B.settings("cli", {"CLAUDE_MODEL": "claude-opus-5-5", "CLAUDE_MAX_WORKERS": "7"})
    assert s["model"] == "claude-opus-5-5" and s["max_workers"] == 7
    assert B.settings("api", {"MODEL_ID": "m-old"})["model"] == "m-old"          # the older variable name still works
    assert B.settings("cli", {"CLAUDE_MAX_WORKERS": "x"})["max_workers"] == 4


def test_effort_order_and_claude_code_session():
    ns = lambda e=None: argparse.Namespace(effort=e)
    assert B.configure(ns("max"), "high", env={"CLAUDE_EFFORT": "low"}) == "max"            # --effort wins
    assert B.configure(ns(), "high", env={"CLAUDE_EFFORT": "low"}) == "low"                 # then the user's CLAUDE_EFFORT
    assert B.configure(ns(), "high", env={}) == "high"                                     # then the script's default
    # inside Claude Code, CLAUDE_EFFORT is Claude Code's own setting: ignored, and the line says so
    assert B.configure(ns(), "high", env={"CLAUDE_EFFORT": "medium", "CLAUDECODE": "1"}) == "high"
    m, line = _choose("cli", {"CLAUDE_EFFORT": "medium", "CLAUDECODE": "1"}, CLI("/x/claude"))
    assert "ignored" in line and "effort high" in line, line
    B.configure(ns(), None, env={})


def test_cost_meter_and_dry_run_estimate():
    tok = {"input": 1_000_000, "output": 100_000, "cache_read": 0, "cache_creation": 0}
    assert B.api_cost("claude-sonnet-4-6", tok) == 3.0 + 1.5 and B.api_cost("unknown-model", tok) is None
    m = B.Meter()
    for _ in range(4):
        m.add({"src": "fresh", "seconds": 10, "cost_usd": 0.05, "tokens": {"input": 100, "output": 10}, "model": "x", "cost_source": "s"})
    m.add({"src": "cached"}); m.add({"src": "failed"})
    s = m.summary()
    assert (s["new_calls"], s["failed_calls"], s["seconds_in_calls"], s["cost_usd"], s["tokens"]["input"]) == (4, 1, 40, 0.2, 400), s
    out = []
    import builtins
    real = builtins.print
    builtins.print = lambda *a, **k: out.append(" ".join(map(str, a)))
    try:
        B.dry_run_report(m, 4, 40, 45, 4, "rows")
    finally:
        builtins.print = real
    assert "about 40 new calls" in out[1] and "about $2.00" in out[1] and "about 2 min" in out[1], out   # 40 x 10 s / 4 workers


def test_manifest_merge():
    d = Path(tempfile.mkdtemp())
    (d / "run_manifest.json").write_text('{"date": "x"}')
    B.write_manifest(d, B.manifest_block("cached", "--llm cached", B.Meter(), "v3"))
    import json
    j = json.loads((d / "run_manifest.json").read_text())
    assert j["date"] == "x" and j["llm"]["backend"] == "cached" and j["llm"]["usage"]["new_calls"] == 0, j


def test_cached_picks_by_key_and_stops_when_unsure():
    """--llm cached with two saved answers for one name: the one whose key matches this prompt, not the newest file; none or both -> stop."""
    import hashlib, json, os, time
    import llm_structurer as L
    d = Path(tempfile.mkdtemp())
    ans = lambda t: {"schema": {"type": t}, "definedBy": {"extension": {"name": "Sm"}}, "_meta": {"backend": "claude-cli", "model": "m", "effort": "high"}}
    key = lambda sysm: hashlib.sha1((L.PROMPT_VERSION + "claude-cli:default:effort-high" + sysm + "u").encode()).hexdigest()[:10]
    (d / f"FOO.{key('A')}.json").write_text(json.dumps(ans("boolean")))
    time.sleep(0.01)
    (d / f"FOO.{key('B')}.json").write_text(json.dumps(ans("integer")))          # newer file, other prompt
    r, note, _ = L.ask("cached", "FOO", "A", "u", None, d)
    assert r["schema"] == {"type": "boolean"}, (r, note)
    r, _, _ = L.ask("cached", "FOO", "B", "u", None, d)
    assert r["schema"] == {"type": "integer"}
    try:
        L.ask("cached", "FOO", "C", "u", None, d)
    except SystemExit as e:
        assert "2 saved answers for FOO" in str(e), e
    else:
        raise AssertionError("no matching key among several answers must stop")
    one = Path(tempfile.mkdtemp()); (one / "BAR.0000000000.json").write_text(json.dumps(ans("boolean")))
    assert L.ask("cached", "BAR", "anything", "u", None, one)[0]["schema"] == {"type": "boolean"}    # one answer: replayed as before


if __name__ == "__main__":
    n = 0
    for k, v in sorted(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok ", k)
    print(f"PASS: {n} tests")
