#!/usr/bin/env python3
"""
The one place that decides HOW this repo talks to Claude. Every script that can call Claude uses it: pipeline.py (structurer role) and
generate_udb_yaml_from_sheet.py through llm_structurer.py, benchmark_description_only.py, probe_name_only.py, candidates_ai_drafts.py.

  --llm off     no Claude at all (the default for the sheet pipeline)
  --llm cached  replay saved answers; no key, no login, no cost. Reproduces every published Claude number.
  --llm api     the Anthropic API; needs ANTHROPIC_API_KEY (alias: claude)
  --llm cli     `claude -p --output-format json`, the Claude Code login on this machine; no API key (alias: claude-cli)
  --llm auto    api if ANTHROPIC_API_KEY is set, else cli if `claude` is on PATH, else cached if saved answers exist for this prompt, else off
  --dry-run N   run N items, print the estimated time and cost of the full run, and stop

Settings (environment variables; see .env.example):
  CLAUDE_MODEL        model id. api default: claude-sonnet-4-6 (the model of the saved sheet answers); cli default: Claude Code's own default.
                      MODEL_ID is still read as an older name for it.
  CLAUDE_EFFORT       low | medium | high | xhigh | max. Part of the cli cache key. Scripts that published numbers at "high" default to it.
                      Order: --effort, then CLAUDE_EFFORT, then the script's default. Claude Code exports its OWN CLAUDE_EFFORT into every
                      shell it starts, so inside a Claude Code session (CLAUDECODE=1) the inherited value is ignored; use --effort there.
  CLAUDE_MAX_WORKERS  parallel calls (default 4)
  CLAUDE_BIN          the `claude` command (tests use a stand-in)
The API key is only ever read from ANTHROPIC_API_KEY and is never printed, logged or saved; the cli backend removes it from its subprocess.

Both backends return the same (text, info) shape and llm_structurer.ask() saves the same answer file for both, with _meta: backend, model,
effort, tokens, cost_usd and cost_source, seconds, attempts. So --llm cached replays answers from either.
"""
import json, os, shutil, subprocess, tempfile, time
from pathlib import Path

MODES = ("off", "cached", "api", "cli", "auto")
ALIASES = {"claude": "api", "claude-cli": "cli"}
CHOICES = list(MODES) + list(ALIASES)
DEFAULT_API_MODEL = "claude-sonnet-4-6"
# USD per million tokens (input, output, cache read) from the Claude API model table, cached 2026-10-06. Used only for the API backend's
# cost estimate (the cli reports its own total_cost_usd). None = not in the table: cache reads are then priced as input (an upper bound).
PRICES = {"claude-sonnet-4-6": (3.00, 15.00, None), "claude-opus-5-5": (4.00, 20.00, 0.20), "claude-sonnet-5-5": (2.00, 10.00, 0.20),
          "claude-haiku-5-5": (0.10, 0.50, None), "claude-opus-5": (5.00, 25.00, None), "claude-sonnet-5": (2.00, 10.00, None)}
PRICE_SOURCE = "Claude API model table (cached 2026-10-06)"


def normalise(mode):
    return ALIASES.get(mode, mode)


EFFORT = None            # set by configure(): the effort every backend of this run uses
_EFFORT_NOTE = ""


def env_effort(env=None):
    """CLAUDE_EFFORT from the user's environment, or None. Inside Claude Code (CLAUDECODE=1) it is Claude Code's own setting: ignored."""
    env = os.environ if env is None else env
    if env.get("CLAUDECODE") == "1":
        return None
    return env.get("CLAUDE_EFFORT") or None


def configure(args, effort_default=None, env=None):
    """Resolve the effort once per run: --effort, else CLAUDE_EFFORT (not Claude Code's), else the script's default."""
    global EFFORT, _EFFORT_NOTE
    env = os.environ if env is None else env
    EFFORT = getattr(args, "effort", None) or env_effort(env) or effort_default
    _EFFORT_NOTE = ("; CLAUDE_EFFORT from the Claude Code session ignored (use --effort)"
                    if env.get("CLAUDECODE") == "1" and env.get("CLAUDE_EFFORT") and not getattr(args, "effort", None) else "")
    return EFFORT


def add_arguments(ap, default="off", effort_default=None):
    """--llm, --dry-run and --effort on an argparse parser (same names in every script). Call configure(args, effort_default) after parsing."""
    ap.add_argument("--llm", choices=CHOICES, default=default,
                    help="off | cached | api | cli | auto (aliases: claude = api, claude-cli = cli). See HOW_TO_RUN.md, 'Choosing a Claude backend'.")
    ap.add_argument("--dry-run", type=int, default=0, metavar="N", help="run N items, print the estimated time and cost of the full run, stop")
    ap.add_argument("--effort", default=None,
                    help="cli/api effort (low|medium|high|xhigh|max); default: CLAUDE_EFFORT" + (f", else {effort_default}" if effort_default else ""))


def settings(mode, env=None):
    env = os.environ if env is None else env
    model = env.get("CLAUDE_MODEL") or env.get("MODEL_ID") or (DEFAULT_API_MODEL if mode == "api" else None)
    try:
        workers = max(1, int(env.get("CLAUDE_MAX_WORKERS") or 4))
    except ValueError:
        workers = 4
    return {"model": model, "effort": EFFORT if EFFORT is not None else env_effort(env), "max_workers": workers}


def _has_saved(dirs):
    for d in dirs or ():
        d = Path(d)
        if d.is_dir() and any(p.suffix in (".json", ".txt") for p in d.iterdir()):
            return str(d)
    return None


def choose(mode, saved_dirs=(), env=None, which=shutil.which, printer=print):
    """(resolved mode, reason). Prints one line 'LLM backend: <mode> (<reason>)'. Never prints the key, only whether it is set.
    An explicit api/cli that cannot work stops with a message saying what is missing."""
    env = os.environ if env is None else env
    want = normalise(mode)
    cli_path = which(env.get("CLAUDE_BIN", "claude"))
    has_key = bool(env.get("ANTHROPIC_API_KEY"))
    saved = _has_saved(saved_dirs)
    if want == "auto":
        if has_key:
            got, why = "api", "auto: ANTHROPIC_API_KEY is set"
        elif cli_path:
            got, why = "cli", f"auto: ANTHROPIC_API_KEY not set; `claude` found at {cli_path}"
        elif saved:
            got, why = "cached", f"auto: no ANTHROPIC_API_KEY and no `claude` on PATH; saved answers in {saved}"
        else:
            got, why = "off", "auto: no ANTHROPIC_API_KEY, no `claude` on PATH, no saved answers for this prompt"
    else:
        got, why = want, f"--llm {mode}"
        if got == "api" and not has_key:
            raise SystemExit("--llm api needs ANTHROPIC_API_KEY (read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY), "
                             "or use --llm cli (Claude Code login) or --llm cached (saved answers)")
        if got == "cli" and not cli_path:
            raise SystemExit(f"--llm cli needs the `claude` command on PATH (Claude Code); not found: {env.get('CLAUDE_BIN', 'claude')}")
        if got == "cached" and saved_dirs and not saved:
            why += " (warning: no saved answers found; every row keeps the rules' draft)"
    s = settings(got, env)
    if got in ("api", "cli"):
        why += f"; model {s['model'] or 'Claude Code default'}" + (f", effort {s['effort']}" if s["effort"] else "") + f", {s['max_workers']} workers"
    why += _EFFORT_NOTE if got in ("api", "cli") else ""
    printer(f"LLM backend: {got} ({why})")
    return got, why


class ApiBackend:
    """Anthropic API. The key comes from ANTHROPIC_API_KEY (the SDK reads it); it is never passed around or saved."""
    def __init__(self, model=None, effort=None):
        try:
            import anthropic
        except ImportError:
            raise SystemExit("pip install anthropic   (needed for --llm api)")
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise SystemExit("Set ANTHROPIC_API_KEY first (read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY), or use --llm cli / --llm cached")
        self.client = anthropic.Anthropic()
        self.model, self.effort = model or DEFAULT_API_MODEL, effort
        self.label = self.model                 # part of the answer cache key: unchanged from before this module existed

    def __call__(self, system, msgs):
        kw = {"model": self.model, "max_tokens": 2000, "system": system, "messages": msgs}
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        resp = self.client.messages.create(**kw)      # no temperature: the current API version rejects it
        u = resp.usage
        tok = {"input": u.input_tokens, "output": u.output_tokens,
               "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0, "cache_creation": getattr(u, "cache_creation_input_tokens", 0) or 0}
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text"), \
            {"model": self.model, "effort": self.effort, "tokens": tok, "cost_usd": api_cost(self.model, tok), "cost_source": PRICE_SOURCE}


def api_cost(model, tok):
    p = PRICES.get(model)
    if p is None:
        return None
    pin, pout, pcache = p
    return round((tok["input"] + tok.get("cache_creation", 0)) * pin / 1e6 + tok["output"] * pout / 1e6
                 + tok.get("cache_read", 0) * (pcache if pcache is not None else pin) / 1e6, 6)


class CliBackend:
    """`claude -p --output-format json` in a subprocess: the Claude Code login, no API key (removed from the subprocess), tools off,
    an empty working folder (no CLAUDE.md). A retry turn is sent as one prompt."""
    def __init__(self, model=None, effort=None, timeout=900):
        self.cmd = os.environ.get("CLAUDE_BIN", "claude")
        self.model, self.effort, self.timeout = model, effort, timeout
        self.label = "claude-cli:" + (model or "default") + (f":effort-{effort}" if effort else "")   # unchanged cache-key label
        self.cwd = tempfile.mkdtemp(prefix="claude_cli_")
        self.env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}

    @staticmethod
    def render(msgs):
        if len(msgs) == 1:
            return msgs[0]["content"]
        return "\n\n".join(("YOUR EARLIER ANSWER:\n" if m["role"] == "assistant" else "") + m["content"] for m in msgs)

    def __call__(self, system, msgs):
        cmd = [self.cmd, "-p", "--output-format", "json", "--system-prompt", system, "--tools", "", "--no-session-persistence"]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        r = subprocess.run(cmd, input=self.render(msgs), capture_output=True, text=True, cwd=self.cwd, env=self.env, timeout=self.timeout)
        if r.returncode != 0:
            raise RuntimeError(f"claude -p exited {r.returncode}: {(r.stderr or r.stdout)[:300]}")
        out = json.loads(r.stdout)
        if out.get("is_error") or out.get("subtype") != "success":
            raise RuntimeError(f"claude -p returned an error: {str(out.get('result'))[:300]}")
        used = list((out.get("modelUsage") or {}).keys())
        u = out.get("usage") or {}
        tok = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
               "cache_read": u.get("cache_read_input_tokens", 0), "cache_creation": u.get("cache_creation_input_tokens", 0)}
        return out.get("result") or "", {"model": used[0] if used else self.label, "effort": self.effort, "tokens": tok,
                                         "cost_usd": out.get("total_cost_usd"), "cost_source": "claude -p total_cost_usd",
                                         "duration_ms": out.get("duration_ms")}


def make(mode, effort=None):
    """A backend object for api or cli (settings from the environment; effort overrides CLAUDE_EFFORT when given)."""
    mode = normalise(mode)
    s = settings(mode)
    eff = effort or s["effort"]
    if mode == "api":
        return ApiBackend(s["model"], eff)
    if mode == "cli":
        return CliBackend(s["model"], eff)
    raise ValueError(f"no backend for mode {mode!r}")


class Meter:
    """Totals of the NEW calls of a run (saved/cached answers cost nothing)."""
    def __init__(self):
        self.calls, self.failed, self.seconds, self.cost, self.cost_known = 0, 0, 0.0, 0.0, True
        self.tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0}
        self.models, self.sources = set(), set()

    def add(self, info):
        if not info:
            return
        if info.get("src") == "failed":
            self.failed += 1
            return
        if info.get("src") != "fresh":
            return
        self.calls += 1
        self.seconds += info.get("seconds") or 0
        for k in self.tokens:
            self.tokens[k] += (info.get("tokens") or {}).get(k, 0) or 0
        if info.get("cost_usd") is None:
            self.cost_known = False
        else:
            self.cost += info["cost_usd"]
        if info.get("model"):
            self.models.add(str(info["model"]))
        if info.get("cost_source"):
            self.sources.add(info["cost_source"])

    def summary(self):
        return {"new_calls": self.calls, "failed_calls": self.failed, "seconds_in_calls": round(self.seconds, 1), "tokens": dict(self.tokens),
                "cost_usd": round(self.cost, 4) if self.cost_known else None, "cost_source": sorted(self.sources), "models": sorted(self.models)}


def dry_run_report(meter, done, total, wall_seconds, workers, label="items"):
    """Print the estimate for the full run from a dry run of `done` items (uses only the new calls it made)."""
    s = meter.summary()
    if not s["new_calls"]:
        print(f"DRY RUN: {done} {label} in {wall_seconds:.0f} s, no new calls (all answers already saved). "
              f"A full run of {total} would call Claude only for rows without a saved answer.")
        return s
    per_s, per_c = s["seconds_in_calls"] / s["new_calls"], (s["cost_usd"] / s["new_calls"]) if s["cost_usd"] is not None else None
    new_share = s["new_calls"] / max(done, 1)
    est_calls = round(total * new_share)
    print(f"DRY RUN: {done} {label}, {s['new_calls']} new calls, {wall_seconds:.0f} s wall, {per_s:.1f} s per call"
          + (f", ${per_c:.4f} per call ({', '.join(s['cost_source'])})" if per_c is not None else ", cost unknown for this model") + ".")
    print(f"DRY RUN estimate for the full run ({total} {label}, about {est_calls} new calls at the same share, {workers} workers): "
          f"about {est_calls * per_s / workers / 60:.0f} min" + (f", about ${est_calls * per_c:.2f}" if per_c is not None else "")
          + ". No answers were saved and no result files were written.")
    return s


def manifest_block(mode, reason, meter=None, prompt=None, effort=None):
    s = settings(mode)
    return {"backend": mode, "chosen_because": reason, "model": s["model"] if mode in ("api", "cli") else None,
            "effort": effort or s["effort"], "max_workers": s["max_workers"], "prompt": prompt,
            **({"usage": meter.summary()} if meter is not None else {})}


def write_manifest(out_dir, block, key="llm"):
    """Merge {key: block} into <out_dir>/run_manifest.json (created if missing)."""
    p = Path(out_dir) / "run_manifest.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d[key] = block
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
    return p
