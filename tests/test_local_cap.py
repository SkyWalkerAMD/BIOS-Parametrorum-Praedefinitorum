"""Read-only CAP comparison checks, with opt-in replay against nine private OEM originals."""

import contextlib
import hashlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from scripts import verify_local_cap as capcheck
from scripts.board_inventory import BOARDS


HERO = "asus-rog-maximus-z790-hero"
SCRATCH = ROOT / ".tmp-codex" / "tmp"


class LocalCapTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="w2-capcheck-", dir=SCRATCH)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.file = self.folder / "comparison.testdata"
        # Opaque, non-firmware bytes for the file-comparison unit tests.
        note = b"NOT A FIRMWARE FILE. INERT COMPARISON FIXTURE. "
        size = 4303
        raw = bytearray((note * size)[:size])
        struct.pack_into("<III", raw, 16, 4096, 7, size)
        self.original = bytes(raw)

    def model(self, candidate, profile=None):
        self.file.write_bytes(candidate)
        pin = {"version": "unit-test", "cap_sha256": hashlib.sha256(self.original).hexdigest()}
        with patch.object(capcheck, "_pinned_original", return_value=(self.original, pin)):
            result = capcheck.verify(HERO, self.file, profile)
        self.assertEqual(self.file.read_bytes(), candidate)
        return result

    def test_corruptions_keep_the_identity_and_profile_gates_closed(self):
        sample = self.original
        damaged_payload = sample[:-1] + bytes([sample[-1] ^ 1])
        damaged_header = sample[:4095] + bytes([sample[4095] ^ 1]) + sample[4096:]
        damaged_both = bytes([sample[0] ^ 1]) + sample[1:-1] + bytes([sample[-1] ^ 1])
        for data, count, prefix, whole_header in [
            (damaged_payload, 1, True, True), (damaged_header, 1, True, False),
            (damaged_both, 2, False, False), (damaged_payload + b"-trailing-", 11, True, True),
            (sample[:2048], len(sample) - 2048, True, False),
            (sample[:10], len(sample) - 10, False, False),
        ]:
            with self.subTest(count=count, length=len(data)):
                with patch.object(capcheck, "_profile_choices", side_effect=AssertionError("unexpected replay")):
                    row, code = self.model(data, profile=self.folder / "unused.yaml")
                self.assertEqual((code, row["status"]), (1, "APPROVED_BASELINE_MISMATCH"))
                self.assertEqual(row["candidate"]["sha256"], hashlib.sha256(data).hexdigest())
                comp = row["comparison"]
                self.assertEqual(comp["changed_bytes"], count)
                self.assertEqual(comp["first_2048_bytes_match"], prefix)
                self.assertEqual(comp["entire_original_header_matches"], whole_header)
                self.assertEqual(comp["size_matches"], len(data) == len(sample))
                self.assertFalse(comp["whole_image_identical"])
                self.assertFalse(comp["sha256_matches"])
                self.assertEqual(comp["protected_and_remaining_bytes"], "NOT_ESTABLISHED")
                self.assertEqual(row["profile"]["status"], "NOT_REPLAYED_FOR_DIFFERENT_IMAGE")
                self.assertEqual(row["authentication"]["candidate_embedded_signatures"], "NOT_REVALIDATED")
                self.assertEqual(row["hardware"]["effective_defaults"], "UNVERIFIED_ON_HW")
                self.assertFalse(row["hardware"]["hardware_writes_authorized"])
                self.assertNotIn("offset", json.dumps(row).lower())
                self.assertNotIn("changes", comp)

    def test_short_and_malformed_header_fields(self):
        for cut in (0, 15, 16, 19, 20, 23, 24, 27):
            with self.subTest(cut=cut):
                report, code = self.model(self.original[:cut])
                self.assertEqual(code, 1)
                header = report["candidate"]["header"]
                for field, length in (("guid", 16), ("header_size", 20), ("flags", 24), ("declared_image_size", 28)):
                    self.assertEqual(header[field] is not None, cut >= length)
                self.assertIsNone(report["candidate"]["reference_header_span_sha256"])
                self.assertFalse(report["comparison"]["declared_image_size_matches_candidate"])
        for offset, field in ((16, "header_size_matches"), (20, "flags_match"),
                              (24, "declared_image_size_matches_candidate")):
            header = bytearray(self.original)
            struct.pack_into("<I", header, offset, 0xfffffff0)
            report, code = self.model(bytes(header))
            self.assertEqual(code, 1)
            self.assertFalse(report["comparison"][field])
            self.assertFalse(report["comparison"]["entire_original_header_matches"])
            self.assertEqual(report["candidate"]["reference_header_span_sha256"], hashlib.sha256(header[:4096]).hexdigest())

    def test_cross_chunk_counts_and_bounded_reads(self):
        size = 137
        left = bytes(range(size))
        right = bytes(value ^ 1 if index % 12 == 0 else value for index, value in enumerate(left)) + b"new"
        self.file.write_bytes(right)
        open_input = capcheck.open_regular_input

        @contextlib.contextmanager
        def guarded(path):
            with open_input(path) as source:
                class Reader:
                    def read(inner_self, amount):
                        self.assertTrue(0 < amount <= 11)
                        return source.read(amount)

                    def fileno(inner_self):
                        return source.fileno()

                yield Reader()

        with patch.object(capcheck, "CHUNK_BYTES", 11), patch.object(capcheck, "open_regular_input", guarded):
            observed_size, digest, count, prefix = capcheck._compare(self.file, left, 32)
        self.assertEqual((observed_size, count), (len(right), 15))
        self.assertEqual(digest, hashlib.sha256(right).hexdigest())
        self.assertEqual(prefix, right[:32])

    def test_directory_device_and_fifo_are_rejected(self):
        paths = [self.folder, Path(os.devnull)]
        if hasattr(os, "mkfifo"):
            fifo = self.folder / "input.fifo"
            os.mkfifo(fifo)
            paths.append(fifo)
        for path in paths:
            with self.subTest(path=path), self.assertRaises((OSError, ValueError)):
                capcheck._compare(path, self.original, 4096)
        self.assertFalse(self.file.exists())

    def test_replaced_or_changed_snapshot_is_rejected(self):
        self.file.write_bytes(b"first inode")
        other = self.folder / "replacement"
        other.write_bytes(b"second file")
        with self.file.open("rb") as stream:
            before = os.fstat(stream.fileno())
            with self.assertRaisesRegex(ValueError, "changed"):
                capcheck._check_snapshot(other, stream, before)
        with self.file.open("ab") as stream:
            stream.write(b" length changed")
        with self.file.open("rb") as stream, self.assertRaisesRegex(ValueError, "changed"):
            capcheck._check_snapshot(self.file, stream, before)

    def test_bad_profiles_report_separate_file_identity(self):
        path = self.folder / "bad.yaml"
        for content in (b'{"profile":"a","profile":"b"}', b"[]", b"x" * (capcheck.CHUNK_BYTES + 1)):
            with self.subTest(length=len(content)):
                path.write_bytes(content)
                report, code = self.model(self.original, path)
                self.assertEqual((code, report["status"]), (2, "VERIFICATION_INCOMPLETE"))
                self.assertTrue(report["comparison"]["whole_image_identical"])
                self.assertEqual(report["profile"]["status"], "PROFILE_CHECK_INCOMPLETE")
                self.assertEqual(path.read_bytes(), content)

    @unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1",
                         "set BIOS_TEST_LOCAL_OEM=1 with the nine pinned originals and their local IFR evidence")
    def test_nine_originals_and_eighteen_raw_choices(self):
        for board in BOARDS:
            with self.subTest(board=board):
                directory = ROOT / "boards" / board
                baseline = json.loads((directory / "board.yaml").read_bytes())["baseline"]
                cap = ROOT / baseline["cap_path"]
                captured = io.StringIO()
                with contextlib.redirect_stdout(captured):
                    code = capcheck.main(["--board", board, "--cap", str(cap), "--profile",
                                          str(directory / "profiles/poc-safe-func.yaml")])
                report = json.loads(captured.getvalue())
                self.assertEqual((code, report["status"]), (0, "IDENTICAL_TO_PINNED_ORIGINAL"))
                self.assertEqual(report["original"], report["candidate"])
                self.assertEqual(report["original"]["sha256"], baseline["cap_sha256"])
                self.assertEqual(report["original"]["header"]["header_size"], 4096)
                self.assertEqual(report["comparison"]["changed_bytes"], 0)
                self.assertEqual(report["comparison"]["protected_and_remaining_bytes"], "IDENTICAL_BY_WHOLE_FILE_COMPARISON")
                self.assertEqual(report["authentication"]["candidate_embedded_signatures"], "VERIFIED_BY_EXACT_IDENTITY")
                self.assertEqual(report["hardware"]["boot"], "UNVERIFIED_ON_HW")
                self.assertEqual(report["profile"]["status"], "ORIGINAL_RAW_OPTIONS_VERIFIED")
                self.assertEqual(len(report["profile"]["settings"]), 2)
                self.assertNotIn("offset", captured.getvalue().lower())

    @unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1", "requires the pinned HERO original")
    def test_real_header_with_blank_payload_and_truncated_header(self):
        baseline = json.loads((ROOT / "boards" / HERO / "board.yaml").read_bytes())["baseline"]
        original = ROOT / baseline["cap_path"]
        with original.open("rb") as stream:
            header = stream.read(4096)
            nonzero_payload_bytes = sum(len(piece) - piece.count(0) for piece in iter(
                lambda: stream.read(1024 * 1024), b""))
        self.assertGreater(nonzero_payload_bytes, 0)
        # This negative control contains a blank payload and cannot contain runnable firmware.
        with self.file.open("wb") as stream:
            stream.write(header)
            stream.truncate(original.stat().st_size)
        report, code = capcheck.verify(HERO, self.file)
        self.assertEqual((code, report["status"]), (1, "APPROVED_BASELINE_MISMATCH"))
        self.assertTrue(report["comparison"]["entire_original_header_matches"])
        self.assertTrue(report["comparison"]["size_matches"])
        self.assertEqual(report["comparison"]["changed_bytes"], nonzero_payload_bytes)
        self.assertEqual(report["authentication"]["candidate_embedded_signatures"], "NOT_REVALIDATED")
        self.file.write_bytes(header[:27])
        report, code = capcheck.verify(HERO, self.file)
        self.assertEqual((code, report["comparison"]["changed_bytes"]), (1, original.stat().st_size - 27))
        self.assertIsNone(report["candidate"]["header"]["declared_image_size"])


if __name__ == "__main__":
    unittest.main()
