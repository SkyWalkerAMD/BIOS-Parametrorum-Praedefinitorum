"""Read-only OEM replays and two fixed, non-firmware compression fixtures."""

import hashlib
import json
import lzma
import re
import struct
import unittest
from pathlib import Path
from unittest import mock
from uuid import UUID

from src.bios_patcher import compression, defaults


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_TAG = b"NON-FIRMWARE-LZMA-CODEC-TEST/v1\n"
# Independent hashes of UEFIExtract NE A77 unc_data.bin, at the absolute CAP
# offsets of the corresponding outer sections. No compressed contents are stored.
PHYSICAL_CASES = (
    ("asus-rog-maximus-z790-hero", 0x12D1090,
     "3847d10c2ab794cedee769ed496381a94b9b7671b1114c9ad78d21a34b709e23"),
    ("asus-proart-z790-creator-wifi", 0x12D1090,
     "e3cd507e878e77cb782e29bc10ed50e78c7ad9df6d43d8ec6b2798e9c1aeed48"),
    ("asus-pro-ws-w790e-sage-se", 0x3181090,
     "297b5675ef4d5d2ac38d634a364239c6b9f96a10ee46f85bd2b3f4d325be5dea"),
    ("asus-pro-ws-w790-ace", 0x3181090,
     "cbb1b88720763acc493fce49b7f3d5a9cf33eae1cbe9e611882dc9ed3aa56ba6"),
    ("asus-pro-ws-w890e-sage-se", 0x1841090,
     "1ba6822d5c3bc1aec5ad206ff11f641ab1ad563e9a7b2536f2e386e29ef2ca90"),
    ("asus-pro-ws-w890-sage", 0x1841090,
     "1d1211567e7dea37ea912b3475661a3bdafccd87a7155248947fb8aea6f0a62d"),
    ("asus-pro-ws-wrx90e-sage-se", 0x10EA0B8,
     "05e1c842cd7153570b80e4b029df8ba6410f6c944bad8c2124975e44ed3cf5ab"),
    ("asus-pro-ws-trx50-sage-wifi", 0x10EA1F8,
     "e9a10b4984544830b2524d087b557cc2867c3c0b4c38a48acbd61ca66962a222"),
    ("asus-pro-ws-trx50-sage-wifi-a", 0x10EA1F8,
     "73bf165a053b9c7e6e4a392aabc6207739c83f1940aef4fd2c519b6752e99a47"),
)


def fixture_payload(large=False):
    if large:
        # Fixed high-entropy test data makes the *compressed* extent large enough
        # to require a real PI extended header. Its prefix identifies the fixture.
        return FIXTURE_TAG + hashlib.shake_256(FIXTURE_TAG).digest(1 << 24)
    return FIXTURE_TAG + b"sample,observed\nroom,21\n" * 8


def encode_fixed_fixture(payload, *, large=False):
    """Only the two fixed QA payloads can pass this test encoder."""
    if payload != fixture_payload(large):
        raise ValueError("This encoder accepts only the fixed non-firmware fixtures")
    filters = [{
        "id": lzma.FILTER_LZMA1, "dict_size": 65536, "lc": 3, "lp": 0, "pb": 2,
        "mode": lzma.MODE_FAST, "mf": lzma.MF_HC3, "nice_len": 32, "depth": 4,
    }]
    stream = lzma.compress(payload, format=lzma.FORMAT_ALONE, filters=filters)
    # Python writes the unknown-length sentinel. The EDK II format declares
    # the exact uncompressed length in the same eight-byte field.
    stream = stream[:5] + len(payload).to_bytes(8, "little") + stream[13:]
    data_offset = 28 if large else 24
    size = data_offset + len(stream)
    if large:
        if size < 0xFFFFFF:
            raise AssertionError("Extended fixture must exceed the normal size field")
        common = b"\xff\xff\xff\x02" + struct.pack("<I", size)
    else:
        common = size.to_bytes(3, "little") + b"\x02"
    guid = bytes.fromhex("98584eee143959429d6edc7bd79403cf")
    return common + guid + struct.pack("<HH", data_offset, 1) + stream


def replace_field(section, offset, field):
    return section[:offset] + field + section[offset + len(field):]


def normal_extent(section):
    return len(section).to_bytes(3, "little") + section[3:]


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class GuidedLzmaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = fixture_payload()
        cls.section = encode_fixed_fixture(cls.payload)

    def test_normal_fixture_reencoding_is_deterministic(self):
        decoded = compression.decode_guided_lzma(self.section, max_output_bytes=len(self.payload))
        self.assertEqual(decoded, self.payload)
        self.assertTrue(decoded.startswith(FIXTURE_TAG))
        self.assertEqual(encode_fixed_fixture(decoded), self.section)
        with self.assertRaises(ValueError):
            encode_fixed_fixture(b"arbitrary input")

    def test_real_size_extended_fixture_reencoding_is_deterministic(self):
        payload = fixture_payload(large=True)
        section = encode_fixed_fixture(payload, large=True)
        self.assertGreaterEqual(len(section), 1 << 24)
        self.assertEqual(section[:4], b"\xff\xff\xff\x02")
        self.assertEqual(int.from_bytes(section[4:8], "little"), len(section))
        decoded = compression.decode_guided_lzma(section, max_output_bytes=len(payload))
        self.assertEqual(decoded, payload)
        self.assertEqual(encode_fixed_fixture(decoded, large=True), section)

    def test_truncated_or_noncanonical_common_headers(self):
        invalid = (
            b"", b"\x04\x00\x00", b"\x04\x00\x00\x02",
            b"\xff\xff\xff\x02", b"\xff\xff\xff\x02\xff\xff\x00",
            b"\xff\xff\xff\x02\x08\x00\x00\x00",
            b"\xff\xff\xff\x02\x00\x00\x00\x01",
            self.section[:-1], self.section + b"\x00", self.section + self.section,
        )
        for index, data in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(data)

    def test_wrong_section_identity_offset_and_attributes(self):
        x86_guid = UUID("d42ae6bd-1352-4bfb-909a-ca72a6eae889")
        invalid_fields = (
            (3, b"\x01"),                       # EFI_SECTION_COMPRESSION
            (4, compression.LZMA_GUID.bytes),   # GUID in network byte order
            (4, x86_guid.bytes_le),             # Requires a different decoder
            (20, struct.pack("<H", 23)),         # Overlaps the PI header
            (20, struct.pack("<H", len(self.section) - 12)),
            (20, b"\xff\xff"), (22, b"\0\0"),
            (22, b"\x02\0"), (22, b"\x03\0"), (22, b"\x05\0"),
        )
        for offset, value in invalid_fields:
            with self.subTest(offset=offset, value=value), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(replace_field(self.section, offset, value))

    def test_data_offset_skips_only_supported_header_padding(self):
        padded = self.section[:24] + bytes(8) + self.section[24:]
        padded = normal_extent(replace_field(padded, 20, struct.pack("<H", 32)))
        self.assertEqual(compression.decode_guided_lzma(padded), self.payload)
        with self.assertRaises(compression.GuidedLzmaError):
            compression.decode_guided_lzma(replace_field(padded, 24, b"META"))

    def test_rejects_unknown_lengths_properties_dictionaries_and_bad_streams(self):
        invalid_fields = (
            (24, b"\xff"), (24, b"\x08"),  # Invalid properties or unsupported lc+lp
            (25, bytes(4)), (25, struct.pack("<I", compression.MAX_DICTIONARY_BYTES + 1)),
            (29, b"\xff" * 8), (29, struct.pack("<Q", compression.MAX_OUTPUT_BYTES + 1)),
            (29, struct.pack("<Q", len(self.payload) - 1)),
            (29, struct.pack("<Q", len(self.payload) + 1)),
            (37, b"\xff"),  # Corrupt the range coder initialization
        )
        for offset, value in invalid_fields:
            with self.subTest(offset=offset, value=value), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(replace_field(self.section, offset, value))

    def test_stream_must_end_at_exact_section_boundary(self):
        for stop in range(4, len(self.section)):
            with self.subTest(length=stop), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(normal_extent(self.section[:stop]))
        for suffix in (b"\0", self.section[24:]):
            with self.subTest(suffix_size=len(suffix)), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(normal_extent(self.section + suffix))

    def test_input_output_and_decoder_limits_are_enforced(self):
        for limit in (-1, True, 2.5, None, 0, len(self.payload) - 1, compression.MAX_OUTPUT_BYTES + 1):
            with self.subTest(limit=limit), self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(self.section, max_output_bytes=limit)
        with mock.patch.object(compression, "MAX_SECTION_BYTES", len(self.section) - 1):
            with self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(self.section)
        with mock.patch.object(compression, "DECODER_MEMORY_BYTES", 1024):
            with self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(self.section)

    def test_buffer_contract(self):
        for valid in (bytearray(self.section), memoryview(self.section)):
            self.assertEqual(compression.decode_guided_lzma(valid), self.payload)
        for invalid in ("text", 65, memoryview(self.section)[::2]):
            with self.assertRaises(compression.GuidedLzmaError):
                compression.decode_guided_lzma(invalid)


class PinnedSectionReplayTests(unittest.TestCase):
    def test_local_originals_against_independent_extractor_hashes(self):
        for board, offset, expected_digest in PHYSICAL_CASES:
            with self.subTest(board=board):
                board_doc = json.loads((ROOT / "boards" / board / "board.yaml").read_bytes())
                pin = board_doc["baseline"]
                path = ROOT / pin["cap_path"]
                if not path.is_file():
                    self.skipTest(f"Local OEM CAP required for {board} replay")
                self.assertEqual(file_digest(path), pin["cap_sha256"])
                with path.open("rb") as source:
                    source.seek(offset)
                    size = int.from_bytes(source.read(3), "little")
                    self.assertTrue(24 < size < 0xFFFFFF)
                    source.seek(offset)
                    section = source.read(size)
                self.assertEqual(len(section), size)
                for replay in range(2):
                    with self.subTest(replay=replay + 1):
                        decoded = compression.decode_guided_lzma(section)
                        self.assertEqual(hashlib.sha256(decoded).hexdigest(), expected_digest)
                self.assertEqual(file_digest(path), pin["cap_sha256"])

    def test_local_extractor_bytes_and_enclosing_ffs(self):
        fv = "* 4F1C52D3-D824-4D2A-A2F0-EC40C23C5916"
        ffs = "* 9E21FD93-9C72-4C15-8C4B-E77F1DB2D792"
        guided = "0 EE4E5898-3914-4259-9D6E-DC7BD79403CF"
        for board, offset, expected_digest in PHYSICAL_CASES:
            with self.subTest(board=board):
                unpacked = ROOT / "work" / board / "unpacked"
                if not unpacked.is_dir():
                    self.skipTest(f"Local UEFIExtract tree required for {board}")
                locations = []
                # AMD has a direct volume. The Intel tree has a BIOS region.
                for prefix in ("*.dump/*/", "*.dump/*/*/"):
                    locations.extend(unpacked.glob(prefix + "/".join((fv, ffs, guided))))
                self.assertEqual(len(locations), 1)
                section_dir = locations[0]
                bases = []
                for item in (section_dir.parent.parent, section_dir.parent, section_dir):
                    info = (item / "info.txt").read_text(encoding="utf-8")
                    addresses = re.findall(r"^Base: ([0-9A-F]+)h$", info, flags=re.MULTILINE)
                    self.assertEqual(len(addresses), 1)
                    bases.append(int(addresses[0], 16))
                self.assertEqual(bases[2], offset)
                pin = json.loads((ROOT / "boards" / board / "board.yaml").read_bytes())["baseline"]
                original = (ROOT / pin["cap_path"]).read_bytes()
                self.assertEqual(hashlib.sha256(original).hexdigest(), pin["cap_sha256"])
                extracted = (section_dir / "header.bin").read_bytes() + (section_dir / "body.bin").read_bytes()
                section = original[offset:offset + len(extracted)]
                self.assertEqual(section, extracted)
                decoded = (section_dir / "unc_data.bin").read_bytes()
                self.assertEqual(compression.decode_guided_lzma(section), decoded)
                self.assertEqual(hashlib.sha256(decoded).hexdigest(), expected_digest)
                measured = defaults.inspect_guided_section(
                    original, volume_offset=bases[0], file_offset=bases[1],
                    section_offset=bases[2], measure_lzma=True,
                )
                self.assertEqual(measured["decoded_bytes"], len(decoded))
                self.assertEqual(measured["decoded_sha256"], expected_digest)


if __name__ == "__main__":
    unittest.main()
