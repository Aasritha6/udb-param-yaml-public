"""UNIT TEST ONLY, not a result. Checks the Claude step's code paths with a stand-in `anthropic` module (no network, no real answers).
Checks: JSON parsing, schema validation, one retry on an invalid answer, caching.
Run:  python tests/test_llm_plumbing.py ../riscv-unified-db/spec/schemas ../riscv-unified-db/spec/std/isa/param"""
import sys, types, json, tempfile, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
if len(sys.argv) < 3:
    print("SKIP: needs two paths, e.g. python tests/test_llm_plumbing.py ../riscv-unified-db/spec/schemas ../riscv-unified-db/spec/std/isa/param")
    sys.exit(0)
schema_dir, udb_params = sys.argv[1], sys.argv[2]
calls = []
BAD = '```json\n{"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "H", "bogus": 1}}}\n```'
GOOD = json.dumps({"schema": {"type": "boolean"}, "confidence": "high", "notes": "test",
    "definedBy": {"allOf": [{"extension": {"name": "H"}}, {"param": {"name": "SXLEN", "includes": 64}}]}})
class _Msg:  # mimics anthropic response (text + usage)
    def __init__(s, t):
        s.content = [types.SimpleNamespace(type="text", text=t)]
        s.usage = types.SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0)
class _Client:
    def __init__(s): s.messages = s
    def create(s, **kw):
        calls.append(kw); return _Msg(BAD if len(calls) == 1 else GOOD)
sys.modules["anthropic"] = types.SimpleNamespace(Anthropic=_Client)
os.environ["ANTHROPIC_API_KEY"] = "test"
import generate_udb_yaml_from_sheet as eng, llm_structurer as L
v = eng.get_validator(schema_dir)
d = tempfile.mkdtemp()
f = L.make_structurer("claude", udb_params, d, v)
raw = {"name": "TEST_PARAM", "description": "d", "legal_values": "boolean", "conditions": "H and SXLEN = 64", "tag": None}
base = {"json-schema": {"type": "boolean"}, "impl-defs": [{"kind": "extension", "instances": ["H"]}]}
ov, note = f(raw, base)
assert ov and ov["definedBy"]["allOf"], "valid answer should be accepted"
assert len(calls) == 2, "invalid first answer must trigger exactly one retry"
ov2, note2 = f(raw, base)
assert len(calls) == 2 and "cached" in note2, "second call must come from the cache"
assert all("temperature" not in kw for kw in calls), "no temperature: the current API version rejects it"
meta = json.load(open(next(Path(d).glob("TEST_PARAM.*.json"))))["_meta"]
assert meta["backend"] == "api" and meta["tokens"] == {"input": 2000, "output": 200, "cache_read": 0, "cache_creation": 0}, meta
assert meta["cost_usd"] == round(2000 * 3 / 1e6 + 200 * 15 / 1e6, 6) and meta["model"] == "claude-sonnet-4-6", meta   # both attempts counted
print("PASS: parse OK, retry-on-invalid OK, cache OK"); print(note)

# --- cached mode: replays an answer that was really saved by an earlier run (no API, no stand-in)
d2 = tempfile.mkdtemp()
json.dump({"schema": {"type": "boolean"}, "definedBy": {"extension": {"name": "Sm"}}, "confidence": "high", "notes": "saved"}, open(os.path.join(d2, "SOME_PARAM.abc123.json"), "w"))
fc = L.make_structurer("cached", udb_params, d2, v)
ov3, note3 = fc({"name": "SOME_PARAM", "description": "d", "legal_values": "boolean", "conditions": "Sm", "tag": None}, base)
assert ov3 is None and "different cells" in note3, note3            # a saved answer whose key is not this prompt's is stale: not replayed
fr = L.make_structurer("cached", udb_params, d, v)                    # the answer the first run really saved for TEST_PARAM ...
ov5, note5 = fr(raw, base)
assert ov5 and ov5["definedBy"]["allOf"] and "saved answer" in note5, note5            # ... is replayed for the same row
ov6, note6 = fr(dict(raw, legal_values="integer 0..7"), base)
assert ov6 is None and "different cells" in note6, note6            # the row's cells changed (as MXLEN did between two sheets): not replayed
import json as _j
sv = next(Path(d).glob("TEST_PARAM.*.json")); a = _j.load(open(sv)); assert a["_meta"]["cells_sha"] == L.cells_sha(raw), a["_meta"]
fe = L.make_structurer("cached", udb_params, d, v, exclude={"ASID_WIDTH", "CACHE_BLOCK_SIZE"})   # other examples (as after a UDB update) ...
ov7, note7 = fe(raw, base)
assert ov7 and "saved answer" in note7, note7                         # ... same cells: still the same question, replayed
ov4, note4 = fc({"name": "OTHER", "description": "d", "legal_values": "x", "conditions": "y", "tag": None}, base)
assert ov4 is None and "no saved Claude answer" in note4
print("PASS: cached mode replays saved answers and keeps the rules draft when there is none")

# --- claude-cli backend: a stand-in `claude` command (a small script), so the real subprocess path runs; no login, no network
d3 = tempfile.mkdtemp()
fake = os.path.join(d3, "fake_claude.py")
log = os.path.join(d3, "calls.jsonl")
open(fake, "w").write(f'''#!{sys.executable}
import sys, os, json
args = sys.argv[1:]
prompt = sys.stdin.read()
n = sum(1 for _ in open({log!r})) if os.path.exists({log!r}) else 0
open({log!r}, "a").write(json.dumps({{"args": args, "prompt": prompt, "cwd": os.getcwd(), "has_key": "ANTHROPIC_API_KEY" in os.environ}}) + "\\n")
res = {BAD!r} if n == 0 else {GOOD!r}
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": res, "total_cost_usd": 0.0, "duration_ms": 5,
                  "modelUsage": {{"stand-in-model": {{}}}}}}))
''')
os.chmod(fake, 0o755)
os.environ["CLAUDE_BIN"] = fake
os.environ["ANTHROPIC_API_KEY"] = "must-not-reach-the-cli"
os.environ["CLAUDE_EFFORT"] = "high"
os.environ.pop("CLAUDECODE", None)       # a user's own shell (inside Claude Code the inherited CLAUDE_EFFORT is ignored: test_llm_backend.py)
d4 = tempfile.mkdtemp()
fcli = L.make_structurer("claude-cli", udb_params, d4, v)
ov5, note5 = fcli(raw, base)
cl = [json.loads(x) for x in open(log)]
assert ov5 and ov5["definedBy"]["allOf"], note5
assert len(cl) == 2, "invalid first answer must trigger exactly one retry"
a0 = cl[0]["args"]
assert a0[:3] == ["-p", "--output-format", "json"] and "--system-prompt" in a0 and a0[a0.index("--tools") + 1] == "", a0
assert L.SYSTEM in a0[a0.index("--system-prompt") + 1], "same system prompt as the API backend"
assert a0[a0.index("--effort") + 1] == "high", "CLAUDE_EFFORT is passed as --effort"
assert "Parameter name: TEST_PARAM" in cl[0]["prompt"] and "That is not valid" in cl[1]["prompt"], "retry carries the validator's complaint"
assert not any(c["has_key"] for c in cl), "the API key must not be passed to the CLI (it uses the Claude Code login)"
assert not os.path.exists(os.path.join(cl[0]["cwd"], "CLAUDE.md")) and cl[0]["cwd"] != os.getcwd(), "runs in an empty folder"
saved = list(Path(d4).glob("TEST_PARAM.*.json"))
assert len(saved) == 1 and json.load(open(saved[0]))["_meta"]["model"] == "stand-in-model"
ov6, note6 = fcli(raw, base)
assert len([1 for _ in open(log)]) == 2 and "cached" in note6, "second call must come from the cache"
ov7, note7 = L.make_structurer("cached", udb_params, d4, v)(raw, base)
assert ov7 == ov5 and "saved answer" in note7, "--llm cached replays what claude-cli saved"
print("PASS: claude-cli backend: argv, no API key, empty folder, retry, saved answer replayed by cached")

# --- --dry-run: the first N rows are sent but nothing is saved, so a dry run never changes what --llm cached replays
d5 = tempfile.mkdtemp()
import llm_backend as LB
meter = LB.Meter()
fdry = L.make_structurer("cli", udb_params, d5, v, meter=meter, limit=1)
ov8, note8 = fdry(raw, base)
ov9, note9 = fdry(dict(raw, name="SECOND"), base)
assert ov8 and "dry run" in note9 and ov9 is None, (note8, note9)
assert not list(Path(d5).glob("*.json")), "a dry run must not save answers"
assert meter.summary()["new_calls"] == 1
print("PASS: dry run sends only N rows and saves nothing")
