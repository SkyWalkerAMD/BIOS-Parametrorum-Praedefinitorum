"""Wave 2 command-line regressions. Set BIOS_TEST_LOCAL_OEM=1 to include stock CAP copies."""

import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".tmp-codex" / "tmp"
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from bios_patcher.output import local_output_path, output_directory
from scripts import stage_flashback
from scripts.board_inventory import BOARDS


HERO = "asus-rog-maximus-z790-hero"
CREATOR = "asus-proart-z790-creator-wifi"


def board_info(board):
    return json.loads((ROOT / "boards" / board / "board.yaml").read_bytes())


class Wave2CliTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="w2-cli-test-")
        self.tmp = Path(temp.name).resolve()
        self.assertEqual(self.tmp.parent, SCRATCH.resolve())
        self.addCleanup(temp.cleanup)

    def cli(self, script, *args, code):
        env = dict(os.environ, TEMP=str(SCRATCH), TMP=str(SCRATCH), TMPDIR=str(SCRATCH),
                   PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        command = [sys.executable, "-B", str(ROOT / "scripts" / (script + ".py")), *map(str, args)]
        proc = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout or proc.stderr

    def test_help_and_unknown_selector(self):
        self.assertIn("--base-cap", self.cli("build_bios", "--help", code=0))
        self.assertIn("--sha256", self.cli("stage_flashback", "--help", code=0))
        self.assertIn("invalid choice", self.cli("stage_flashback", "--board", "../other",
                      "--cap", "absent.CAP", "--out-dir", self.tmp, code=2))
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_held_board_precedes_all_input_and_output_access(self):
        reply = json.loads(self.cli("stage_flashback", "--board", stage_flashback.HELD_BOARD,
                           "--cap", "absent.CAP", "--sha256", "absent.sha256",
                           "--out-dir", self.tmp / ".." / "escape", code=2))
        self.assertIn("HOLD_SHORT_NAME_CONFLICT", reply["reason"])
        with patch.object(stage_flashback, "ROOT", self.tmp / "absent-repository"):
            with self.assertRaisesRegex(ValueError, "HOLD_SHORT_NAME_CONFLICT"):
                stage_flashback.approved_name(stage_flashback.HELD_BOARD)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_null_name_refused_before_channel_catalog(self):
        record = board_info(HERO)
        record["flashback_name"] = None
        folder = self.tmp / "boards" / HERO
        folder.mkdir(parents=True)
        (folder / "board.yaml").write_text(json.dumps(record), encoding="utf-8")
        with patch.object(stage_flashback, "ROOT", self.tmp):
            with self.assertRaisesRegex(ValueError, "No authorized FlashBack name"):
                stage_flashback.approved_name(HERO)

    def test_sidecar_and_original_are_independent_checks(self):
        cap = self.tmp / "NOT-FIRMWARE.CAP"
        cap.write_bytes(b"CLI TEST TEXT. THIS FILE IS NOT FIRMWARE.\n")
        output = self.tmp / "stage"
        pinned = board_info(HERO)["baseline"]["cap_sha256"]
        forged = hashlib.sha256(cap.read_bytes()).hexdigest()
        expected = pinned + "  " + cap.name
        for line in (forged + "  " + cap.name, pinned + "  other.CAP", expected + "\nextra"):
            with self.subTest(line=line):
                cap.with_suffix(".sha256").write_text(line, encoding="utf-8")
                reply = json.loads(self.cli("stage_flashback", "--board", HERO, "--cap", cap,
                                            "--out-dir", output, code=2))
                self.assertIn("Checksum", reply["reason"])
                self.assertFalse(output.exists())
        cap.with_suffix(".sha256").write_bytes((expected + "\r\n").encode())
        reply = json.loads(self.cli("stage_flashback", "--board", HERO, "--cap", cap,
                                    "--out-dir", output, code=2))
        self.assertIn("pinned size", reply["reason"])
        self.assertFalse(output.exists())

    def test_preserves_concurrent_refusals_and_null_diffs(self):
        profile = self.tmp / "wrong-board.yaml"
        profile.write_text(json.dumps({"board_slug": CREATOR}), encoding="utf-8")
        out = self.tmp / "reports"
        args = ("build_bios", "--board", HERO, "--profile", profile,
                "--base-cap", "absent.CAP", "--out-dir", out)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(self.cli, *args, code=2) for _ in range(4)]
            paths = [ROOT / json.loads(future.result())["diff_report"] for future in futures]
        self.assertEqual(len(set(paths)), 4)
        self.assertIn(out / HERO / "diff_report.json", paths)
        data = {path.read_bytes() for path in paths}
        self.assertEqual(len(data), 1)
        report = json.loads(data.pop())
        self.assertEqual((report["status"], report["failed_check"]), ("INPUT_REJECTED", "profile"))
        for key in ("output_cap", "output_sha256", "changed_ffs", "changed_bytes", "changed_ranges"):
            self.assertIsNone(report[key])
        self.assertEqual(report["cap_bytes_written"], 0)
        self.assertEqual(set(path for path in out.rglob("*") if path.is_file()), set(paths))

    def test_output_roots_and_atomic_no_replace(self):
        for requested in ("boards", "bios_raw", "work", "tools", ".git", "out/../escape", "out/NUL"):
            with self.subTest(path=requested):
                with self.assertRaises(ValueError):
                    local_output_path(self.tmp, self.tmp / requested)
        target = self.tmp / "output"
        with output_directory(ROOT, target) as directory:
            with directory.temporary() as (name, stream):
                stream.write(b"first text receipt")
                directory.publish(name, stream, "review.txt")
            with self.assertRaises(FileExistsError):
                with directory.temporary() as (name, stream):
                    stream.write(b"second text receipt")
                    directory.publish(name, stream, "review.txt")
        self.assertEqual([p.name for p in target.iterdir()], ["review.txt"])
        self.assertEqual((target / "review.txt").read_bytes(), b"first text receipt")

    @unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1",
                         "opt in with BIOS_TEST_LOCAL_OEM=1 and supply the eight pinned originals")
    def test_local_originals_stage_and_rehash(self):
        for slug in BOARDS:
            if slug == stage_flashback.HELD_BOARD:
                continue
            with self.subTest(board=slug):
                record = board_info(slug)
                cap = ROOT / record["baseline"]["cap_path"]
                digest = record["baseline"]["cap_sha256"]
                side = self.tmp / "input.sha256"
                side.write_bytes((digest + "  " + cap.name + "\n").encode("ascii"))
                dest = self.tmp / slug
                args = ("stage_flashback", "--board", slug, "--cap", cap,
                        "--sha256", side, "--out-dir", dest)
                staged = json.loads(self.cli(*args, code=0))
                final = dest / record["flashback_name"]
                self.assertEqual(staged["status"], "STAGED_OEM_ORIGINAL")
                self.assertEqual(hashlib.sha256(final.read_bytes()).hexdigest(), digest)
                self.assertEqual(json.loads(self.cli(*args, code=0))["status"], "ALREADY_STAGED")
                self.assertEqual([p.name for p in dest.iterdir()], [record["flashback_name"]])
                final.unlink()


if __name__ == "__main__":
    unittest.main()
