"""Unit test for scripts/find_unseen_params.py on a small throwaway git repo (no network). Run from udb-param-yaml/:
    python tests/test_unseen.py
Checks the three rules: new file after the cutoff (kept), renamed older file (dropped), name already in spec/ before (dropped)."""
import os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import find_unseen_params as F


def _commit(repo, date, msg):
    env = dict(os.environ, GIT_AUTHOR_DATE=f"{date}T12:00:00", GIT_COMMITTER_DATE=f"{date}T12:00:00",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", repo, "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", repo, "commit", "-q", "-m", msg], check=True, env=env)


def test_three_rules():
    repo = tempfile.mkdtemp()
    subprocess.run(["git", "init", "-q", repo], check=True)
    p = Path(repo) / F.PARAM_DIR; p.mkdir(parents=True)
    (Path(repo) / "spec/std/isa/ext").mkdir(parents=True)
    (p / "OLD_ONE.yaml").write_text("name: OLD_ONE\n")
    (p / "MOVED_OLD.yaml").write_text("name: MOVED_OLD\nlong text so git sees a rename\n" * 5)
    (Path(repo) / "spec/std/isa/ext/X.yaml").write_text("params: [LIVED_IN_EXT]\n")
    _commit(repo, "2026-06-01", "before")
    (p / "BRAND_NEW.yaml").write_text("name: BRAND_NEW\n")
    (p / "LIVED_IN_EXT.yaml").write_text("name: LIVED_IN_EXT\n")
    os.rename(p / "MOVED_OLD.yaml", p / "MOVED_NEW.yaml")
    _commit(repo, "2026-08-01", "after")
    base, head, keep, dropped = F.find(repo, "2026-07-01")
    assert [n for n, _ in keep] == ["BRAND_NEW"], keep
    assert dict(dropped).keys() == {"LIVED_IN_EXT", "MOVED_NEW"}, dropped
    assert "renamed" in dict(dropped)["MOVED_NEW"] and "already in spec" in dict(dropped)["LIVED_IN_EXT"]


if __name__ == "__main__":
    test_three_rules(); print("ok  test_three_rules"); print("PASS: 1 tests")
