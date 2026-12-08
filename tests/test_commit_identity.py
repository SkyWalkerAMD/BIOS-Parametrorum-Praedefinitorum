import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
OWNER = "SkyWalkerAMD"
MAIL = "98302729+SkyWalkerAMD@users.noreply.github.com"
IDENTITY = ("-c", f"user.name={OWNER}", "-c", f"user.email={MAIL}")


@pytest.fixture
def checkout(tmp_path):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    hook = tmp_path / "hooks" / "commit-msg"
    hook.parent.mkdir()
    shutil.copyfile(ROOT / "scripts" / "hooks" / "commit-msg", hook)
    hook.chmod(0o755)

    def git(*args, overrides=None):
        return subprocess.run(["git", *args], cwd=tmp_path, env={**env, **(overrides or {})},
                              capture_output=True, text=True)

    git("init", "--quiet").check_returncode()
    for key, value in (("user.name", OWNER), ("user.email", MAIL), ("user.useConfigOnly", "true"),
                       ("commit.gpgsign", "false"), ("core.hooksPath", "hooks")):
        git("config", "--local", key, value).check_returncode()
    return git


def test_explicit_owner_can_commit(checkout):
    checkout(*IDENTITY, "commit", "--allow-empty", "-m", "Verify owner").check_returncode()
    entry = checkout("log", "-1", "--format=%an <%ae>|%cn <%ce>|%s")
    entry.check_returncode()
    assert entry.stdout.strip() == f"{OWNER} <{MAIL}>|{OWNER} <{MAIL}>|Verify owner"


@pytest.mark.parametrize(("options", "author", "message", "overrides", "reason"), [
    ((), (), "Missing command configuration", {}, "Pass -c user.name"),
    (IDENTITY[:2], (), "Missing command email", {}, "Pass -c user.email"),
    (IDENTITY[2:], (), "Missing command name", {}, "Pass -c user.name"),
    (("-c", "user.name=Other", *IDENTITY[2:]), (), "Wrong command name", {}, "Pass -c user.name"),
    (IDENTITY, ("--author=Other <other@example.invalid>",), "Wrong author", {}, "Unexpected GIT_AUTHOR_IDENT"),
    (IDENTITY, (), "Wrong committer", {"GIT_COMMITTER_EMAIL": "other@example.invalid"}, "Unexpected GIT_COMMITTER_IDENT"),
    (IDENTITY, (), "Review\n\nCo-authored-by: Other <other@example.invalid>", {}, "Remove the co-author line"),
    (IDENTITY, (), "Review\n\n  co-AUTHORED-by : Other <other@example.invalid>", {}, "Remove the co-author line"),
])
def test_disallowed_commit_keeps_branch_empty(checkout, options, author, message, overrides, reason):
    result = checkout(*options, "commit", "--allow-empty", *author, "-m", message, overrides=overrides)
    assert result.returncode != 0, result.stdout
    assert reason in result.stderr
    assert checkout("rev-parse", "--verify", "HEAD").returncode != 0
