"""Offline defaults, write-boundary, and read-only PI format regression checks."""

import hashlib
import json
import unittest
from pathlib import Path

from src.bios_patcher import defaults


ROOT = Path(__file__).resolve().parents[1]
SLUG = "asus-rog-maximus-z790-hero"


class FixtureTests(unittest.TestCase):
    def test_layout_and_deterministic_output(self):
        values = {"startup": 0xffffffff, "pause_on_error": 0}
        data = defaults.encode_fixture(values)
        self.assertEqual(data, defaults.encode_fixture(dict(reversed(values.items()))))
        self.assertEqual(data[:64], b"NONFLASHABLE-BIOS-DEFAULTS-FIXTURE-V1 0002 000000c0".ljust(63) + b"\n")
        self.assertEqual(len(data), 192)
        self.assertTrue(all(32 <= char <= 126 or char == 10 for char in data))
        self.assertEqual(data[64:96].rstrip(), b"pause_on_error")
        self.assertEqual(data[96:104], b"00000000")
        self.assertEqual(data[160:168], b"ffffffff")
        self.assertEqual(defaults.read_fixture(data), values)

    def test_only_selected_value_changes_and_replay_is_idempotent(self):
        source = defaults.encode_fixture({"a": 0, "b": 7})
        updates = {"a": 0xffffffff}
        changed = defaults.apply_fixture_defaults(source, updates)
        self.assertEqual(len(source), len(changed))
        self.assertEqual([i for i, pair in enumerate(zip(source, changed)) if pair[0] != pair[1]],
                         list(range(96, 104)))
        self.assertEqual(defaults.read_fixture(source), {"a": 0, "b": 7})
        self.assertEqual(defaults.read_fixture(changed), {"a": 0xffffffff, "b": 7})
        self.assertEqual(defaults.apply_fixture_defaults(changed, updates), changed)
        self.assertEqual(defaults.apply_fixture_defaults(source, {}), source)
        with self.assertRaises(ValueError):
            defaults.apply_fixture_defaults(source, {"a": 2, "missing": 3})

    def test_fixture_limits_and_input_types(self):
        self.assertEqual(defaults.read_fixture(defaults.encode_fixture({})), {})
        full = {f"p{i}": i for i in range(64)}
        self.assertEqual(defaults.read_fixture(defaults.encode_fixture(full)), full)
        invalid = [dict(full, extra=0), [], {"x": True}, {"x": -1}, {"x": 1 << 32},
                   {"x": 1.0}, {"x": b"1"}, {"x" * 33: 1}, {"x\n": 1},
                   {"\u00e9": 1}, {"X": 1}, {"_": 1}, {1: 1}, {"": 1}]
        for value in invalid:
            with self.subTest(value=repr(value)[:40]), self.assertRaises(ValueError):
                defaults.encode_fixture(value)

    def test_rejects_malformed_rows_and_firmware_inputs(self):
        source = defaults.encode_fixture({"a": 10, "b": 11})
        valid_row = source[64:128]
        invalid = [source[:-1], source + b" ", b"MZ" + bytes(190), bytes(192),
                   source.replace(b"0002 ", b"0003 ", 1), source[:63] + b" " + source[64:],
                   source[:64] + valid_row * 2, source[:64] + source[128:] + valid_row,
                   source[:64] + b"\xff" + source[65:], source[:96] + b"0000000A" + source[104:],
                   source[:96] + b" 000000a" + source[104:], source[:104] + b"!" + source[105:],
                   source.replace(b"000000c0", b"00000080", 1)]
        for case, data in enumerate(invalid):
            with self.subTest(case=case), self.assertRaises(ValueError):
                defaults.apply_fixture_defaults(data, {})


class ProtectedRangeTests(unittest.TestCase):
    def test_protected_families_and_signature_overlap(self):
        for family in ("IFD", "ME", "GbE", "PSP", "KM", "BPM", "IBB", "ACM"):
            ranges = [{"kind": family, "start": 20, "end": 40},
                      {"kind": "OEM_SIGNED", "start": 30, "end": 50}]
            with self.subTest(family=family):
                result = defaults.classify_range(39, 2, protected_ranges=ranges, authorized=True)
                self.assertEqual(result["status"], "PROTECTED_RANGE")
                self.assertEqual(result["protected_kinds"], [family.upper()])
                self.assertIs(result["oem_signature_overlap"], True)
                self.assertFalse(result["write_allowed"])
                self.assertFalse(result["authorization_verified"])
                self.assertEqual(defaults.classify_range(40, 1, protected_ranges=ranges)["status"],
                                 "OEM_SIGNED")
                self.assertEqual(defaults.classify_range(0, 20, protected_ranges=ranges)["status"],
                                 "UNKNOWN_COVERAGE")

    def test_every_coverage_and_permission_combination_denies_writes(self):
        for known in (False, True):
            for signed in (None, False, True):
                for claim in (False, True):
                    with self.subTest(known=known, signed=signed, claim=claim):
                        result = defaults.classify_range(1, 4, coverage_known=known,
                                                         oem_signed=signed, authorized=claim)
                        self.assertFalse(result["write_allowed"])
                        self.assertEqual(result["authorization_claimed"], claim)
                        self.assertEqual(result["cap_range"], [1, 5])
        self.assertEqual(defaults.classify_range(0, 1, coverage_known=True, oem_signed=False,
                                                 authorized=True)["status"], "NO_AUTHORIZED_WRITE_PATH")
        self.assertEqual(defaults.classify_range(0, 1, oem_signed=True)["status"], "OEM_SIGNED")

    def test_malformed_or_mixed_domain_ranges_do_not_classify(self):
        for start, length in [(-1, 2), (0, 0), (True, 2), (2, False), (2**64 - 1, 2)]:
            with self.subTest(start=start, length=length), self.assertRaises(ValueError):
                defaults.classify_range(start, length)
        for region in [{}, {"kind": "UNKNOWN", "start": 0, "end": 2},
                       {"kind": "IFD", "start": 2, "end": 2},
                       {"kind": "IFD", "start": 0, "end": 2**64 + 1},
                       {"kind": "IBB", "start": 0, "end": 1, "domain": "decompressed"},
                       {"kind": "KM", "start": False, "end": 1}]:
            with self.subTest(region=region), self.assertRaises(ValueError):
                defaults.classify_range(20, 1, protected_ranges=[region])
        for kwargs in ({"domain": "spi_payload"}, {"coverage_known": 1}, {"oem_signed": 0},
                       {"authorized": "approved"}, {"protected_ranges": {}}, {"protected_ranges": None}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                defaults.classify_range(0, 1, **kwargs)

    def test_sum8_and_fixed_marker_with_plain_text(self):
        # In this ASCII vector, 65 + 66 + 125 = 256.
        self.assertEqual(defaults._file_checksum(b"AB", 125, True), ("SUM8", True))
        self.assertEqual(defaults._file_checksum(b"AC", 125, True), ("SUM8", False))
        self.assertEqual(defaults._file_checksum(b"AB", 0xaa, False), ("FIXED_AA", True))
        self.assertEqual(defaults._file_checksum(b"AB", 125, False), ("FIXED_AA", False))


class PinnedVolumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        board = json.loads((ROOT / "boards" / SLUG / "board.yaml").read_bytes())
        path = ROOT / board["baseline"]["cap_path"]
        if not path.is_file():
            raise unittest.SkipTest("Optional pinned Z790 HERO 3301 CAP is absent")
        cap = path.read_bytes()
        expected = "c93788ae4d460be219ba8d2c3fd13b39ac997252c3d2fb7ffbc3b96b656f6f96"
        if hashlib.sha256(cap).hexdigest() != expected or board["baseline"]["cap_sha256"] != expected:
            raise ValueError("Z790 HERO CAP or board manifest differs from the pinned test input")
        # Coordinates are relative to this isolated, read-only FV from the 3301 CAP.
        fv_offset, file_offset, section_offset = 0x1f01000, 0x1f843d8, 0x1f8442c
        cls.volume = cap[fv_offset:fv_offset + 0x100000]
        cls.file = file_offset - fv_offset
        cls.section = section_offset - fv_offset
        signatures = json.loads((ROOT / "docs/CAPSULE_SIGNATURES.json").read_bytes())
        board_signatures = next(b for b in signatures["boards"] if b["board_slug"] == SLUG)
        records = board_signatures["payload_signature"]["selected_records"]
        if not any(r["cap_range"][0] <= file_offset and file_offset + 0x653 <= r["cap_range"][1]
                   for r in records):
            raise ValueError("Reference FFS must be wholly inside the published OEM signature message")

    def test_pinned_volume_file_and_direct_guided_section(self):
        volume = defaults.inspect_firmware_volume(self.volume)
        self.assertEqual((volume["length"], volume["header_bytes"]), (0x100000, 72))
        self.assertEqual(volume["block_map_bytes"], 0x100000)
        self.assertTrue(volume["header_checksum_valid"])
        file = defaults.inspect_ffs_file(self.volume, volume_offset=0, file_offset=self.file)
        self.assertEqual(file["name_guid"], "8ed25add-7c2d-4326-9186-85ccf74c79f6")
        self.assertEqual(file["length"], 0x653)
        self.assertTrue(file["header_checksum_valid"])
        self.assertEqual((file["file_checksum_kind"], file["file_checksum_valid"]), ("FIXED_AA", True))
        guided = defaults.inspect_guided_section(
            self.volume, volume_offset=0, file_offset=self.file, section_offset=self.section, measure_lzma=True)
        self.assertEqual((guided["codec"], guided["length"], guided["data_offset_in_section"]),
                         ("LZMA", 0x5ff, 24))
        self.assertEqual(guided["decoded_bytes"], 2610)
        self.assertEqual(guided["decoded_sha256"], "3178902eecec39a8648f024fb44f3f35a874a538a3fff967b56a77754899a337")
        with self.assertRaises(ValueError):
            defaults.apply_fixture_defaults(self.volume, {})

    def test_volume_header_and_length_corruption(self):
        altered = bytearray(self.volume)
        altered[50] ^= 1
        self.assertFalse(defaults.inspect_firmware_volume(bytes(altered))["header_checksum_valid"])
        with self.assertRaises(ValueError):
            defaults.inspect_ffs_file(bytes(altered), volume_offset=0, file_offset=self.file)
        for pos, replacement in ((32, bytes(8)), (48, b"G\x00"), (52, b"\x01\x00"),
                                 (56, bytes(4)), (64, b"\x01\x00\x00\x00")):
            damaged = bytearray(self.volume)
            damaged[pos:pos + len(replacement)] = replacement
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                defaults.inspect_firmware_volume(bytes(damaged))
        with self.assertRaises(ValueError):
            defaults.inspect_firmware_volume(self.volume[:-1])

    def test_file_checksum_modes_alignment_and_bounds(self):
        for offset in (self.file + 1, self.file + 8, len(self.volume) - 8):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                defaults.inspect_ffs_file(self.volume, volume_offset=0, file_offset=offset)
        for delta, header_ok, file_ok in ((16, False, True), (17, True, False), (24, True, True)):
            damaged = bytearray(self.volume)
            damaged[self.file + delta] ^= 1
            result = defaults.inspect_ffs_file(bytes(damaged), volume_offset=0, file_offset=self.file)
            self.assertEqual((result["header_checksum_valid"], result["file_checksum_valid"]),
                             (header_ok, file_ok))
        damaged = bytearray(self.volume)
        damaged[self.file + 20:self.file + 23] = bytes(3)
        with self.assertRaises(ValueError):
            defaults.inspect_ffs_file(bytes(damaged), volume_offset=0, file_offset=self.file)
        damaged = bytearray(self.volume)
        damaged[self.file + 19] |= 1
        with self.assertRaises(ValueError):
            defaults.inspect_ffs_file(bytes(damaged), volume_offset=0, file_offset=self.file)
        first = defaults.inspect_firmware_volume(self.volume)["first_file_offset"]
        damaged = bytearray(self.volume)
        damaged[first + 16] ^= 1
        with self.assertRaises(ValueError):
            defaults.inspect_ffs_file(bytes(damaged), volume_offset=0, file_offset=self.file)

    def test_guided_section_declared_extent_and_alignment(self):
        for delta in (1, 4, 0x600):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                defaults.inspect_guided_section(self.volume, volume_offset=0, file_offset=self.file,
                                                section_offset=self.section + delta)
        for delta, replacement in ((0, bytes(3)), (20, b"\xff\xff"), (0, b"\xff\xff\xff\x02" + bytes(4))):
            damaged = bytearray(self.volume)
            start = self.section + delta
            damaged[start:start + len(replacement)] = replacement
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                defaults.inspect_guided_section(bytes(damaged), volume_offset=0, file_offset=self.file,
                                                section_offset=self.section)


class LocalInventoryTests(unittest.TestCase):
    def test_physical_header_inventory_for_nine_originals(self):
        source = ROOT / "work/global/capsule_headers.json"
        if not source.is_file():
            self.skipTest("Optional local physical FV inventory is absent")
        inventory = json.loads(source.read_bytes())
        self.assertEqual(len(inventory), 9)
        for item in inventory:
            slug = item["board_slug"]
            baseline = json.loads((ROOT / "boards" / slug / "board.yaml").read_bytes())["baseline"]
            path = ROOT / baseline["cap_path"]
            if not path.is_file():
                self.skipTest(f"Optional local OEM input absent for {slug}")
            data = path.read_bytes()
            with self.subTest(board=slug):
                self.assertEqual(hashlib.sha256(data).hexdigest(), baseline["cap_sha256"])
                self.assertEqual(item["cap_sha256"], baseline["cap_sha256"])
                self.assertTrue(item["linear_fvs"])
                for entry in item["linear_fvs"]:
                    volume = defaults.inspect_firmware_volume(data, offset=entry["cap_offset"])
                    self.assertTrue(volume["header_checksum_valid"])
                    self.assertEqual(volume["length"], entry["length"])
                    self.assertEqual(volume["block_map_bytes"], entry["length"])
                    self.assertEqual(volume["header_bytes"], entry["header_bytes"])
                    self.assertEqual(volume["filesystem_guid"], entry["filesystem"])

    def test_signed_ffs_samples_against_independent_uefiextract(self):
        receipt = ROOT / "work/global/reports/w2_core_defaults.json"
        if not receipt.is_file():
            self.skipTest("Optional local W2 sample inventory is absent")
        evidence = json.loads(receipt.read_bytes())["oem_inspection"]["samples"]
        signatures = json.loads((ROOT / "docs/CAPSULE_SIGNATURES.json").read_bytes())
        boards = {row["board_slug"]: row for row in signatures["boards"]}
        self.assertCountEqual([sample["board_slug"] for sample in evidence], boards.keys())
        for sample in evidence:
            slug = sample["board_slug"]
            baseline = json.loads((ROOT / "boards" / slug / "board.yaml").read_bytes())["baseline"]
            original = ROOT / baseline["cap_path"]
            unc = (ROOT / sample["uefiextract_unc_data"]).resolve()
            self.assertTrue(unc.is_relative_to((ROOT / "work" / slug / "unpacked").resolve()))
            if not original.is_file() or not unc.is_file():
                self.skipTest(f"Optional OEM CAP or extracted sample absent for {slug}")
            data = original.read_bytes()
            volume, file, section = (sample["volume_cap_offset"], sample["file_cap_offset"],
                                     sample["section_cap_offset"])
            with self.subTest(board=slug):
                self.assertEqual(hashlib.sha256(data).hexdigest(), baseline["cap_sha256"])
                self.assertEqual(sample["cap_sha256"], baseline["cap_sha256"])
                parsed = defaults.inspect_ffs_file(data, volume_offset=volume, file_offset=file)
                self.assertTrue(parsed["header_checksum_valid"] and parsed["file_checksum_valid"])
                self.assertEqual((parsed["name_guid"], parsed["length"], parsed["file_checksum_kind"]),
                                 (sample["file_guid"], sample["file_length"], "FIXED_AA"))
                records = boards[slug]["payload_signature"]["selected_records"]
                covered = [r["record_index"] for r in records if
                           r["cap_range"][0] <= file and file + parsed["length"] <= r["cap_range"][1]]
                self.assertEqual(covered, [sample["oem_payload_signature_record"]])
                actual = defaults.inspect_guided_section(data, volume_offset=volume, file_offset=file,
                                                        section_offset=section, measure_lzma=True)
                self.assertEqual(actual["length"], sample["section_length"])
                for directory, offset, size in ((unc.parent, section, actual["length"]),
                                                (unc.parent.parent, file, parsed["length"])):
                    expected = (directory / "header.bin").read_bytes() + (directory / "body.bin").read_bytes()
                    self.assertEqual(expected, data[offset:offset + size])
                self.assertEqual(hashlib.sha256(data[section:section + actual["length"]]).hexdigest(),
                                 sample["section_sha256"])
                decoded = unc.read_bytes()
                self.assertEqual((actual["decoded_bytes"], actual["decoded_sha256"]),
                                 (len(decoded), hashlib.sha256(decoded).hexdigest()))
                self.assertEqual((actual["decoded_bytes"], actual["decoded_sha256"]),
                                 (sample["decoded_bytes"], sample["decoded_sha256"]))


if __name__ == "__main__":
    unittest.main()
