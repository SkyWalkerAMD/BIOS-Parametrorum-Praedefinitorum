"""Run the public release scanner against a disposable Git checkout."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://github.com/SkyWalkerAMD/BIOS-Parametrorum-Praedefinitorum.git"


def git(directory, env, *args):
    result = subprocess.run(["git", *args], cwd=directory, env=env, check=True, capture_output=True)
    return result.stdout


def put(directory, name, data):
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def prepare_checkout(directory):
    # Copy candidate source and docs only. A developer's local OEM inputs and output stay outside the fixture.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    account = "qa-fixture-" + "account-name"
    scratch = str(directory.parent)
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=os.pathsep.join(map(str, (directory, directory / "src"))),
               TEMP=scratch, TMP=scratch, TMPDIR=scratch, USERNAME=account)
    public_paths = (".gitattributes", ".gitignore", "README.md", "boards", "docs", "schemas", "scripts",
                    "src", "tests", "passwd/README.md")
    names = git(ROOT, env, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", *public_paths)
    for entry in names.split(b"\0"):
        if entry:
            name = entry.decode("utf-8")
            source = ROOT / name
            if source.is_symlink() or not source.is_file():
                raise ValueError(f"Expected a regular public source file: {name}")
            destination = directory / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    git(directory, env, "init", "--quiet", "--initial-branch=main", "--template=")
    if Path(git(directory, env, "rev-parse", "--show-toplevel").decode().strip()).resolve() != directory.resolve():
        raise AssertionError("Fixture Git root did not match its temporary directory")
    git(directory, env, "remote", "add", "origin", ORIGIN)
    put(directory, ".git/info/exclude", b"/.tmp-codex/\n")
    return env


def audit(directory, env):
    result = subprocess.run([sys.executable, "-B", "scripts/audit_repository.py"], cwd=directory,
                            env=env, capture_output=True, check=False)
    if not result.stdout:
        raise AssertionError(result.stderr.decode("utf-8", errors="replace"))
    return result.returncode, json.loads(result.stdout)


class RepositoryGate(unittest.TestCase):
    def test_public_checkout_and_contaminated_files(self):
        scratch = ROOT / ".tmp-codex" / "tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch, prefix="repository-gate-") as folder:
            directory = Path(folder)
            env = prepare_checkout(directory)
            put(directory, "passwd/README.md", "公开说明。\n".encode())
            put(directory, "docs/gate-example.md", b"[Overview](../passwd/README.md)\n"
                b"[Reference](https://example.invalid:8443/doc?rev=2#source)\n")
            put(directory, "docs/gate-size-limit.txt", b"x" * 4_999_999 + b"\n")
            put(directory, "docs/gate-escapes.json", json.dumps({"relative": r"\first\second", "pattern": r"\d\w"}).encode())
            put(directory, "docs/gate-regex.txt", rb"\\d\w+" + b"\n")

            # An ignored private file has no place in the candidate list until someone force-adds it.
            marker = b"Synthetic repository test.\n"
            forced = ("work/gate-fixture.txt", "out/gate-fixture.json", "bios_raw/gate-fixture.txt",
                      ".tmp-codex/tmp/gate-fixture.txt", "passwd/gate-private.txt", "docs/gate-extension.CAP")
            for name in forced:
                put(directory, name, marker)
            hidden = git(directory, env, "check-ignore", "--no-index", "--", *forced).decode().splitlines()
            self.assertCountEqual(hidden, forced)
            eligible = git(directory, env, "ls-files", "--others", "--exclude-standard", "--", "passwd/README.md",
                           "docs/gate-example.md", "docs/gate-size-limit.txt").decode().splitlines()
            self.assertCountEqual(eligible, ("passwd/README.md", "docs/gate-example.md", "docs/gate-size-limit.txt"))
            code, clean = audit(directory, env)
            self.assertEqual((code, clean["problems"]), (0, []))
            self.assertFalse(clean["local_evidence_checked"])

            git(directory, env, "add", "--force", "--", *forced)
            diagnostics = [f"Excluded/missing file in review set: {name}" for name in forced[:-1]]
            diagnostics.append(f"Binary or oversized file: {forced[-1]}")
            separator = bytes([92])
            share = separator * 2 + b"example-host" + separator + b"example-share"
            cases = {
                "docs/passwd/README.md": (marker, "Excluded/missing file in review set: "),
                "_tmp-release-fixture/private.txt": (marker, "Excluded/missing file in review set: "),
                "docs/gate-oversize.txt": (b"x" * 5_000_001, "Binary or oversized file: "),
                "docs/gate-raw.IfR.TxT": (marker, "Binary or oversized file: "),
                "docs/gate-crlf.txt": (b"line\r\n", "Non-LF or binary content: "),
                "docs/gate-nul.txt": (b"line\0\n", "Non-LF or binary content: "),
                "docs/gate-utf8.txt": (b"bad \xff\n", "Invalid UTF-8: "),
                "docs/gate-trailing.txt": (b"line \n", "Trailing whitespace: "),
                "docs/gate-eof.txt": (b"line\n\n", "Extra blank line at EOF: "),
                "docs/gate-credential.txt": (b"ghp" + b"_" + b"z" * 32 + b"\n", "Potential credential in "),
                "docs/gate-auth-url.txt": (b"https" + b"://fixture" + b":example" + b"@example.invalid/\n",
                                           "Potential credential in "),
                "docs/gate-drive.txt": (b"Q" + b":" + bytes([92]) + b"sample\n", "Local drive path in "),
                "docs/gate-forward-drive.txt": (b"q" + b":" + b"/sample\n", "Local drive path in "),
                "docs/gate-share.txt": (share + b"\n", "Local UNC path in "),
                "docs/gate-share.json": (json.dumps({"source": share.decode()}).encode(), "Local UNC path in "),
            }
            if os.name == "nt":
                cases["docs/gate-account.txt"] = (env["USERNAME"].upper().encode() + b"\n", "Local account name in ")
            for name, (data, diagnostic) in cases.items():
                put(directory, name, data)
                diagnostics.append(diagnostic + name)
            git(directory, env, "add", "--force", "--", "docs/passwd/README.md", "_tmp-release-fixture/private.txt",
                "docs/gate-raw.IfR.TxT")
            code, rejected = audit(directory, env)
            self.assertEqual(code, 1)
            self.assertCountEqual(rejected["problems"], diagnostics)
            self.assertEqual(rejected["git_visible_files"] - clean["git_visible_files"], len(diagnostics))

    def test_staged_and_working_files(self):
        scratch = ROOT / ".tmp-codex" / "tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch, prefix="repository-gate-") as folder:
            directory = Path(folder)
            env = prepare_checkout(directory)
            existing = "docs/gate-index-existing.txt"
            added = "docs/gate-index-addition.txt"
            put(directory, existing, b"Original public bytes.\n")
            git(directory, env, "add", "--all")
            code, unborn = audit(directory, env)
            self.assertEqual((code, unborn["problems"]), (0, []))
            git(directory, env, "-c", "user.name=Fixture", "-c", "user.email=qa@example.invalid", "commit",
                "--quiet", "--no-gpg-sign", "-m", "Local scanner fixture")

            token = b"ghp" + b"_" + b"x" * 32 + b"\n"
            for name in (existing, added):
                put(directory, name, token)
                git(directory, env, "add", "--", name)
                # Matching lengths make a size-only comparison insufficient.
                put(directory, name, b"z" * (len(token) - 1) + b"\n")
            oversized = "docs/gate-index-size.txt"
            put(directory, oversized, b"x" * 5_000_001)
            git(directory, env, "add", "--", oversized)
            put(directory, oversized, b"Small public file.\n")
            linked = "docs/gate-index-link.txt"
            put(directory, linked, b"synthetic-target\n")
            blob = git(directory, env, "hash-object", "-w", linked).decode().strip()
            git(directory, env, "update-index", "--add", "--cacheinfo", f"120000,{blob},{linked}")
            code, divergent = audit(directory, env)
            self.assertEqual(code, 1)
            self.assertCountEqual(divergent["problems"], [
                f"Staged content differs from reviewed file: {existing}", f"Staged content differs from reviewed file: {added}",
                f"Binary or oversized staged file: {oversized}", f"Non-regular staged file: {linked}"])

            git(directory, env, "reset", "--mixed", "--quiet", "HEAD")
            code, unstaged = audit(directory, env)
            self.assertEqual((code, unstaged["problems"]), (0, []))


if __name__ == "__main__":
    unittest.main()
