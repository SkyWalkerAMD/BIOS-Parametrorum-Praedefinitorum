"""Local FlashBack pair staging, rollback, envelope and collision regressions."""

import concurrent.futures
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".tmp-codex" / "tmp"
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from bios_patcher.output import OutputDirectory, output_directory
from scripts import stage_flashback as flash
from scripts.inspect_capsule import APTIO_SIGNED


HERO = "asus-rog-maximus-z790-hero"
CREATOR = "asus-proart-z790-creator-wifi"


def board_meta(slug):
    return json.loads((ROOT / "boards" / slug / "board.yaml").read_bytes())


class LocalTest(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="w2-pair-test-")
        self.tmp = Path(tmp.name)
        self.addCleanup(tmp.cleanup)


class PairGuards(LocalTest):
    def test_held_board_precedes_input_output_and_pair_flags(self):
        with patch.object(flash, "ROOT", self.tmp / "missing-repo"):
            with self.assertRaisesRegex(ValueError, "HOLD_SHORT_NAME_CONFLICT"):
                flash.stage(flash.HELD_BOARD, "absent.CAP", None, "..", recovery_sha256="missing")
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_both_sidecars_required_and_output_root_protected(self):
        for sidecar, recovery, recovery_side in ((None, "r.CAP", "r.sha256"),
                                                ("a.sha256", None, "r.sha256"),
                                                ("a.sha256", "r.CAP", None)):
            with self.subTest(sidecar=sidecar, recovery=recovery, recovery_side=recovery_side):
                with self.assertRaisesRegex(ValueError, "Paired staging requires"):
                    flash.stage(HERO, "absent.CAP", sidecar, self.tmp / "run",
                                recovery_cap=recovery, recovery_sha256=recovery_side)
        with patch.dict(os.environ, {"BIOS_TEST_LOCAL_OEM": ""}):
            for output in (ROOT / "out", self.tmp / "run", ROOT / "boards"):
                with self.subTest(output=output):
                    with self.assertRaises(ValueError):
                        flash.stage(HERO, "absent.CAP", "a.sha256", output,
                                    recovery_cap="r.CAP", recovery_sha256="r.sha256")
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_readback_covers_guid_length_and_second_half_of_header(self):
        # Short text-only data for the envelope reader. It contains no firmware
        # payload, signature, flash map, board-identification or short-name record.
        data = bytearray((b"NONFLASHABLE ENVELOPE TEST RECORD\n" * 160)[:5000])
        struct.pack_into("<16sIII", data, 0, uuid.UUID(APTIO_SIGNED).bytes_le, 4096, 65537, len(data))
        pinned = {"cap_bytes": len(data), "payload_cap_range": [4096, len(data)],
                  "capsule_flags": 65537, "cap_sha256": hashlib.sha256(data).hexdigest()}
        fixture = self.tmp / "envelope-only.fixture"
        fixture.write_bytes(data)
        with fixture.open("rb") as stream:
            observed = flash.verify_copy(stream, pinned, "UNUSED.CAP", [])
        self.assertEqual(observed, data[:4096])
        with fixture.open("rb") as stream, self.assertRaisesRegex(ValueError, "entire verified original header"):
            flash.verify_copy(stream, pinned, "UNUSED.CAP", [], observed[:2048])
        for field, start, replacement, message in (
            ("guid", 0, bytes(16), "GUID"), ("header", 16, struct.pack("<I", 2048), "header size"),
            ("flags", 20, bytes(4), "flags"), ("total", 24, struct.pack("<I", len(data) - 1), "image length"),
            ("upper_header", 3000, b"\0", "Staged bytes"), ("body", 4500, b"\0", "Staged bytes"),
            ("append", len(data), b"x", "byte count"),
        ):
            with self.subTest(field=field):
                changed = data.copy()
                changed[start:start + len(replacement)] = replacement
                fixture.write_bytes(changed)
                with fixture.open("rb") as stream, self.assertRaisesRegex(ValueError, message):
                    flash.verify_copy(stream, pinned, "UNUSED.CAP", [])
        fixture.write_bytes(data[:-1])
        with fixture.open("rb") as stream, self.assertRaisesRegex(ValueError, "byte count"):
            flash.verify_copy(stream, pinned, "UNUSED.CAP", [])

    def test_directory_publish_refuses_even_empty_existing_directory(self):
        with output_directory(ROOT, self.tmp) as parent:
            parent.make_directory("existing")
            with parent.temporary_tree() as (tmp, info, created):
                with parent.child(tmp, info) as pending:
                    with pending.temporary() as (part, stream):
                        stream.write(b"NONFLASHABLE TRANSACTION FIXTURE\n")
                        created["receipt.txt"] = (pending.publish(part, stream, "receipt.txt"), None)
                with self.assertRaises(OSError):
                    parent.publish_directory(tmp, info, "existing")
        self.assertEqual([path.name for path in self.tmp.iterdir()], ["existing"])
        self.assertEqual(list((self.tmp / "existing").iterdir()), [])


@unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1", "requires local pinned OEM CAPs")
class PairWithOriginals(LocalTest):
    def setUp(self):
        super().setUp()
        meta = board_meta(HERO)
        self.cap = ROOT / meta["baseline"]["cap_path"]
        self.digest = meta["baseline"]["cap_sha256"]
        self.name = meta["flashback_name"]
        self.side = self.tmp / "target.sha256"
        self.side.write_bytes(f"{self.digest}  {self.cap.name}\n".encode())
        self.recovery = self.tmp / "recovery-original.CAP"
        shutil.copyfile(self.cap, self.recovery)
        self.recovery_side = self.tmp / "recovery.sha256"
        self.recovery_side.write_bytes(f"{self.digest}  {self.recovery.name}\r\n".encode())
        self.run_dir = self.tmp / "paired-run"

    def stage(self):
        return flash.stage(HERO, self.cap, self.side, self.run_dir,
                           recovery_cap=self.recovery, recovery_sha256=self.recovery_side)

    def cli(self, code):
        args = [sys.executable, "-B", str(ROOT / "scripts" / "stage_flashback.py"), "--board", HERO,
                "--cap", str(self.cap), "--sha256", str(self.side), "--recovery-cap", str(self.recovery),
                "--recovery-sha256", str(self.recovery_side), "--out-dir", str(self.run_dir)]
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=90)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        return json.loads(proc.stdout if code == 0 else proc.stderr)

    def test_two_real_originals_manifest_exact_retry_and_collision(self):
        first = self.cli(0)
        self.assertEqual(first["status"], "STAGED_OEM_PAIR")
        manifest_path = self.run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        self.assertEqual(first["media"], manifest["media"])
        self.assertEqual(manifest["flashback_name"], self.name)
        with self.cap.open("rb") as stream:
            header = stream.read(4096)
        for slot, role, source in (("A", "target", self.cap), ("B", "recovery", self.recovery)):
            row = manifest["media"][slot]
            self.assertEqual((row["role"], row["input_name"]), (role, source.name))
            copy = self.run_dir / row["staged_file"]
            self.assertEqual(copy, self.run_dir / slot / self.name)
            with copy.open("rb") as stream:
                self.assertEqual(stream.read(4096), header)
                stream.seek(0)
                self.assertEqual(flash.digest_stream(stream), self.digest)
            self.assertEqual((row["header_size"], row["header_sha256"], row["capsule_guid"]),
                             (4096, hashlib.sha256(header).hexdigest(), APTIO_SIGNED))
            self.assertEqual((row["cap_bytes"], row["declared_image_size"], row["cap_sha256"]),
                             (source.stat().st_size, source.stat().st_size, self.digest))
            for key in ("sidecar_verified", "payload_signature_verified", "key_signature_verified"):
                self.assertIs(row[key], True)
        contents = [manifest_path, self.run_dir / "A" / self.name, self.run_dir / "B" / self.name]
        before = [(path.stat().st_ino, path.stat().st_mtime_ns) for path in contents]
        self.assertEqual(self.cli(0)["status"], "ALREADY_STAGED_PAIR")
        self.assertEqual(before, [(path.stat().st_ino, path.stat().st_mtime_ns) for path in contents])
        (self.run_dir / "B" / self.name).unlink()
        foreign = self.run_dir / "operator-notes.txt"
        foreign.write_bytes(b"preserve")
        self.assertEqual(self.cli(2)["status"], "STAGING_REFUSED")
        self.assertEqual(foreign.read_bytes(), b"preserve")
        self.assertFalse((self.run_dir / "B" / self.name).exists())

    def test_refuses_recovery_sidecar_wrong_board_and_changed_input_after_preflight(self):
        self.recovery_side.write_bytes(self.side.read_bytes())
        self.assertIn("Checksum", self.cli(2)["reason"])
        self.assertFalse(self.run_dir.exists())
        self.recovery = ROOT / board_meta(CREATOR)["baseline"]["cap_path"]
        self.recovery_side.write_bytes(f"{self.digest}  {self.recovery.name}\n".encode())
        self.assertIn("SHA-256 mismatch", self.cli(2)["reason"])
        self.assertFalse(self.run_dir.exists())
        self.recovery = self.tmp / "recovery-original.CAP"
        self.recovery_side.write_bytes(f"{self.digest}  {self.recovery.name}\n".encode())
        original = flash.copy_original

        def swapped(source, output, size):
            if source == self.recovery:
                output.write(b"NONFLASHABLE SOURCE-REPLACEMENT TEST\n")
                output.flush()
            else:
                original(source, output, size)

        with patch.object(flash, "copy_original", side_effect=swapped):
            with self.assertRaisesRegex(ValueError, "byte count"):
                self.stage()
        self.assertFalse(self.run_dir.exists())
        self.assertEqual(list(self.tmp.glob(".bios-pair-*")), [])

    def test_cancel_and_io_failures_leave_no_partial_pair(self):
        original = flash.copy_original
        for error in (KeyboardInterrupt(), OSError("simulated interrupted copy")):
            def interrupted(source, stream, size):
                if source == self.recovery:
                    stream.write(b"NONFLASHABLE INTERRUPTED TRANSACTION\n")
                    raise error
                original(source, stream, size)

            with self.subTest(error=type(error).__name__), patch.object(flash, "copy_original", interrupted):
                with self.assertRaises(type(error)):
                    self.stage()
                self.assertFalse(self.run_dir.exists())
                self.assertEqual(list(self.tmp.glob(".bios-pair-*")), [])

    def test_cancel_immediately_after_rename_and_retry_at_commit_point(self):
        publish = OutputDirectory.publish

        def interrupt_member(directory, part, stream, name):
            result = publish(directory, part, stream, name)
            if directory.path.name == "B":
                raise KeyboardInterrupt
            return result

        with patch.object(OutputDirectory, "publish", interrupt_member), self.assertRaises(KeyboardInterrupt):
            self.stage()
        self.assertFalse(self.run_dir.exists())
        self.assertEqual(list(self.tmp.glob(".bios-pair-*")), [])
        install = OutputDirectory.publish_directory

        def interrupt_after_commit(directory, tmp, info, name):
            install(directory, tmp, info, name)
            raise KeyboardInterrupt

        with patch.object(OutputDirectory, "publish_directory", interrupt_after_commit):
            with self.assertRaises(KeyboardInterrupt):
                self.stage()
        self.assertEqual(self.stage()["status"], "ALREADY_STAGED_PAIR")
        self.assertEqual(list(self.tmp.glob(".bios-pair-*")), [])

    def test_both_inputs_require_their_own_two_positive_signature_results(self):
        verify = flash.verify_original
        for rejected, key in ((self.cap, "payload_signature"), (self.recovery, "key_signature")):
            seen = []

            def suppress(slug, path, *, root):
                seen.append(path)
                result = verify(slug, path, root=root)
                if path == rejected:
                    result[key] = {**result[key], "verified": False}
                return result

            with self.subTest(key=key), patch.object(flash, "verify_original", suppress):
                with self.assertRaisesRegex(ValueError, "OEM original verification"):
                    self.stage()
                self.assertEqual(seen, [self.cap] if rejected == self.cap else [self.cap, self.recovery])
                self.assertFalse(self.run_dir.exists())

    def test_exact_retry_refuses_an_output_as_its_own_source(self):
        # Keep the same input basename and sidecar on retry so the physical-file
        # check is the deciding condition. No filesystem aliases are created.
        target = self.tmp / self.name
        shutil.copyfile(self.cap, target)
        self.cap = target
        self.side.write_bytes(f"{self.digest}  {self.name}\n".encode())
        self.assertEqual(self.stage()["status"], "STAGED_OEM_PAIR")
        self.cap = self.run_dir / "A" / self.name
        with self.assertRaisesRegex(ValueError, "independent files"):
            self.stage()
        with self.cap.open("rb") as stream:
            self.assertEqual(flash.digest_stream(stream), self.digest)

    def test_concurrent_publish_has_one_winner_then_verified_retry(self):
        # Force both valid preparations up to the same kernel publication call.
        barrier = threading.Barrier(2, timeout=40)
        publish = OutputDirectory.publish_directory

        def simultaneous(parent, tmp, info, name):
            barrier.wait()
            return publish(parent, tmp, info, name)

        with patch.object(OutputDirectory, "publish_directory", simultaneous):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(self.stage) for _ in range(2)]
                statuses = sorted(f.result(timeout=90)["status"] for f in futures)
        self.assertEqual(statuses, ["ALREADY_STAGED_PAIR", "STAGED_OEM_PAIR"])
        self.assertEqual(list(self.tmp.glob(".bios-pair-*")), [])
        self.assertEqual({path.name for path in self.run_dir.iterdir()}, {"A", "B", "manifest.json"})


if __name__ == "__main__":
    unittest.main()
