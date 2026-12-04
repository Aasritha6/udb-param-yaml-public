#!/usr/bin/env python3
"""
UDB's OWN validation of our generated parameter files, run in a temporary copy of the UDB tree (the real checkout is never written to).

    python scripts/udb_native_validate.py --udb ../riscv-unified-db --yaml-dir generated_params -o out/udb_native

How UDB validates its files: `./do test:schema` (Rakefile) resolves spec/ into gen/ (Udb::Yaml::Resolver checks every file against
its JSON schema there; one bad file stops the whole run) and then calls TopLevelDatabaseObject#validate on every object
(json_schemer, ECMA regexes). (`udb validate spec` would do the same, but at UDB cadd46e its cli.rb passes the global $resolver,
which is nil there, so it crashes; the Rakefile task sets $resolver.) This script:
  1. copies the UDB tree (no .git, node_modules, .venv, gen, big submodules) to a temporary folder and puts our files in its spec/std/isa/param/
  2. runs scripts/udb_native/validate_params.rb there with UDB's Ruby and gems (bundle exec), which calls the same validate per parameter
     and keeps going after a failure, plus two deeper checks UDB's tools rely on: idl_type (schema -> IDL type) and the definedBy condition
  3. runs the same checks on UDB's own files of the same names (a clean copy) as a control: a failure UDB's own file shares is UDB's, not ours.
Needs UDB's Ruby (mise, from the UDB checkout's .mise.toml) and its gems installed (SKIPPED otherwise; see HOW_TO_RUN.md).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time
import yaml
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRIVER = HERE / "udb_native" / "validate_params.rb"
IGNORE = shutil.ignore_patterns(".git", "node_modules", ".venv", "gen", "llvm-project", "riscv-isa-manual", "riscv-tests")


def find_tools(udb):
    """(env for bundle exec, None) or (None, reason it cannot run). Never runs `mise exec` (it would install npm/uv deps into the checkout)."""
    udb = Path(udb)
    if not (udb / "Gemfile").is_file() or not (udb / "Rakefile").is_file():
        return None, f"no UDB tree with Gemfile and Rakefile at {udb}"
    bindir = os.environ.get("UDB_RUBY_BIN")
    if not bindir:
        m = re.search(r'^\s*ruby\s*=\s*"([^"]+)"', (udb / ".mise.toml").read_text(encoding="utf-8") if (udb / ".mise.toml").exists() else "", re.M)
        if not m:
            return None, "no ruby version in the UDB checkout's .mise.toml"
        bindir = str(Path.home() / ".local/share/mise/installs/ruby" / m.group(1) / "bin")
    if not (Path(bindir) / "ruby").exists() or not (Path(bindir) / "bundle").exists():
        return None, f"UDB's Ruby not installed at {bindir} (run: cd {udb} && bin/mise install ruby)"
    env = dict(os.environ, PATH=bindir + os.pathsep + os.environ.get("PATH", ""), BUNDLE_LOCKFILE_CHECKSUMS="false", RUBY_YJIT_ENABLE="1",
               BUNDLE_GEMFILE=str(udb / "Gemfile"))
    r = subprocess.run(["bundle", "check"], cwd=udb, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        return None, f"UDB's gems are not installed (bundle check: {(r.stdout + r.stderr).strip()[:120]}); run: cd {udb} && bin/bundle install"
    return env, None


def _copy_tree(udb, dest):
    shutil.copytree(udb, dest, ignore=IGNORE, symlinks=True)
    return dest


def _run_driver(env, tree, names, timeout=1800):
    env = dict(env, BUNDLE_GEMFILE=str(tree / "Gemfile"))
    t0 = time.time()
    r = subprocess.run(["bundle", "exec", "ruby", str(DRIVER), str(tree)] + names, cwd=tree, env=env, capture_output=True, text=True, timeout=timeout)
    recs = {}
    for ln in r.stdout.splitlines():
        if ln.startswith("{"):
            d = json.loads(ln); recs[d["name"]] = d
    err = "\n".join(ln for ln in re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", r.stderr).splitlines()
                    if ln.strip() and not ln.lstrip().startswith("from ") and "info " not in ln)
    return recs, (r.returncode, err[:4000]), round(time.time() - t0, 1)


def run(udb, yaml_dir, out, env):
    udb, yaml_dir, out = Path(udb).resolve(), Path(yaml_dir), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(yaml_dir.glob("*.yaml"))
    names = [f.stem for f in files]
    commit = subprocess.run(["git", "-C", str(udb), "log", "-1", "--format=%h %ad", "--date=short"], capture_output=True, text=True).stdout.strip()
    work = Path(tempfile.mkdtemp(prefix="udb_native_"))
    try:
        ours_tree = _copy_tree(udb, work / "ours")
        replaced = [n for n in names if (ours_tree / "spec/std/isa/param" / f"{n}.yaml").exists()]
        for f in files:
            shutil.copy(f, ours_tree / "spec/std/isa/param" / f.name)
        ours, (rc, err), secs = _run_driver(env, ours_tree, names)
        real_names = [n for n in names if (udb / "spec/std/isa/param" / f"{n}.yaml").exists()]
        ctrl, (crc, cerr), csecs = _run_driver(env, _copy_tree(udb, work / "control"), real_names) if real_names else ({}, (0, ""), 0)
        # A file with an empty schema (a row the sheet does not give Legal Values for) breaks UDB's condition solver for EVERY file that
        # shares an extension with it (found 2026-11-25: 10 condition failures, all gone without the 7 empty-schema files). So the condition
        # is also checked in a tree without those files, to tell a file's own fault from that collateral one.
        empty = [f.stem for f in files if not (yaml.safe_load(open(f, encoding="utf-8")) or {}).get("schema")]
        clean = {}
        if empty and len(empty) < len(files):
            clean_tree = _copy_tree(udb, work / "without_empty")
            for f in files:
                if f.stem not in empty:
                    shutil.copy(f, clean_tree / "spec/std/isa/param" / f.name)
            clean, _, _ = _run_driver(env, clean_tree, [x for x in names if x not in empty])
    finally:
        shutil.rmtree(work, ignore_errors=True)

    resolve_failed = rc != 0 and len(ours) < len(names)
    rows = []
    for n in names:
        o, c = ours.get(n, {}), ctrl.get(n)
        rows.append({"name": n, "replaces_real_file": n in replaced,
                     "schema_check": o.get("schema_check", "not run: UDB stopped before this file (resolve failed)" if resolve_failed else "missing"),
                     "idl_type": o.get("idl_type", "-"), "condition": o.get("condition", "-"), "requirements": o.get("requirements", "-"),
                     "condition_without_empty": "(empty schema itself)" if n in empty else clean.get(n, {}).get("condition", "-"),
                     "udb_own_file": None if c is None else {k: c.get(k) for k in ("schema_check", "idl_type", "condition", "requirements")}})
    ok = lambda r, k: str(r[k]).startswith("OK")
    shared = lambda r, k: (not ok(r, k)) and r["udb_own_file"] and not str(r["udb_own_file"].get(k, "")).startswith("OK")
    n = len(rows)
    s = {"udb_commit": commit, "files": n, "resolve_failed": resolve_failed, "resolve_error": err if resolve_failed else "",
         "schema_ok": sum(ok(r, "schema_check") for r in rows), "idl_ok": sum(ok(r, "idl_type") for r in rows),
         "idl_fail_shared_with_udb_file": sum(bool(shared(r, "idl_type")) for r in rows),
         "condition_ok": sum(ok(r, "condition") for r in rows), "seconds": {"ours": secs, "control": csecs}, "rows": rows,
         "empty_schema": empty, "condition_ok_without_empty": sum(str(r["condition_without_empty"]).startswith("OK") for r in rows)}
    (out / "udb_native.json").write_text(json.dumps(s, indent=1), encoding="utf-8")

    first = lambda t: str(t).splitlines()[0][:160] if t else ""
    L = ["# UDB's own validation of our generated files", "",
         f"UDB {commit}, run in a temporary copy of the tree (the checkout is not written to). {n} files from `{yaml_dir}`;"
         f" {len(replaced)} of them replace a real UDB file of the same name in the copy.", "",
         "- schema check = what `./do test:schema` runs: UDB's resolver, then TopLevelDatabaseObject#validate (json_schemer). This is UDB's verdict.",
         "- idl_type = UDB turns the schema into an IDL type (its generators need it). condition = UDB builds definedBy and checks it can be true.",
         "  These two go beyond test:schema. 'UDB's own file' runs the same checks on the real file of that name: a failure it shares is UDB's.", ""]
    if resolve_failed:
        L += ["**UDB's resolver stopped on these files** (one bad file stops the whole run):", "", "```", err[:3000], "```", ""]
    L += [f"Schema check: **{s['schema_ok']}/{n} accepted**. idl_type: {s['idl_ok']}/{n} (of the {n - s['idl_ok']} failures, "
          f"{s['idl_fail_shared_with_udb_file']} fail the same way on UDB's own file). Condition: {s['condition_ok']}/{n}.", "",
          *([f"{len(empty)} files have an empty schema ({', '.join(empty)}). UDB's condition solver fails for every file that shares an extension "
             f"with such a file, so the condition is also checked without them: **{s['condition_ok_without_empty']}/{n - len(empty)}** "
             "(last column). A failure only in the 'condition' column is caused by the empty-schema files, not by that file.", ""] if empty else []),
          "requirements = only for a file with a requirements block: UDB compiles its idl() and checks it can be true.", "",
          "| file | schema check | idl_type | condition | requirements | UDB's own file (schema / idl / condition / requirements) | condition without the empty-schema files |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        c = r["udb_own_file"]
        L.append(f"| {r['name']} | {first(r['schema_check'])} | {first(r['idl_type'])} | {first(r['condition'])} | {first(r.get('requirements', '-'))} | "
                 + ("(no such file in UDB)" if c is None else " / ".join(first(c.get(k) or "-") for k in ("schema_check", "idl_type", "condition", "requirements")))
                 + f" | {first(r['condition_without_empty'])} |")
    (out / "UDB_NATIVE_CHECK.md").write_text("\n".join(L).replace("\n\n|", "\n\n|") + "\n", encoding="utf-8")
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--udb", required=True)
    ap.add_argument("--yaml-dir", default=str(HERE.parent / "generated_params"))
    ap.add_argument("-o", "--out", default="out/udb_native")
    a = ap.parse_args()
    env, why = find_tools(a.udb)
    if env is None:
        print(f"UDB NATIVE: SKIPPED: {why}")
        return
    s = run(a.udb, a.yaml_dir, a.out, env)
    n = s["files"]
    print(f"UDB NATIVE: {n} files, UDB schema check (test:schema) {s['schema_ok']}/{n} accepted"
          + (", RESOLVE FAILED" if s["resolve_failed"] else "")
          + f"; idl_type {s['idl_ok']}/{n} ({n - s['idl_ok'] - s['idl_fail_shared_with_udb_file']} ours only, {s['idl_fail_shared_with_udb_file']} same on UDB's own file)"
          + f"; definedBy condition {s['condition_ok']}/{n}"
          + (f" ({s['condition_ok_without_empty']}/{n - len(s['empty_schema'])} without the {len(s['empty_schema'])} empty-schema files)" if s["empty_schema"] else "")
          + f" (UDB {s['udb_commit']})")
    print(f"Report: {Path(a.out) / 'UDB_NATIVE_CHECK.md'}")


if __name__ == "__main__":
    main()
