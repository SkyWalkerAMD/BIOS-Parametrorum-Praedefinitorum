"""Verify pinned OEM capsules and independently read back non-flashable test records."""

import hashlib
import json
import os
import re
import stat
import struct
import uuid
from collections.abc import Mapping
from pathlib import Path

from scripts.board_inventory import BOARDS
from scripts.inspect_capsule import linear_volumes
from scripts.verify_capsule_signatures import REPORT, measure_pinned_bytes


_FFS_GUIDS = {
    uuid.UUID("8c8ce578-8a3d-4f1c-9935-896185c32dd3").bytes_le,
    uuid.UUID("5473c07a-3dcb-4dca-bd6f-1e9689e7349a").bytes_le,
}
_FIXTURE_HEADER = re.compile(rb"NONFLASHABLE-BIOS-DEFAULTS-FIXTURE-V1 ([0-9a-f]{4}) ([0-9a-f]{8}) *\n")
_FIXTURE_NAME = re.compile(rb"[a-z][a-z0-9_]{0,31}")
_FIXTURE_VALUE = re.compile(rb"([0-9a-f]{8}) {23}\n")


def _check_ffs(data, volume):
    """Check the live, ordinary-size FFS files present in the pinned PI revision 2 volumes."""
    base = volume["cap_offset"]
    end = base + volume["length"]
    header_size = volume["header_bytes"]
    if data[base + 55] != 2:
        raise ValueError("Unsupported firmware volume revision")
    attributes = struct.unpack_from("<I", data, base + 44)[0]
    erase = 0xff if attributes & 0x800 else 0
    ext = struct.unpack_from("<H", data, base + 52)[0]
    if ext:
        if ext < header_size or ext + 20 > volume["length"]:
            raise ValueError("Firmware volume extended header is outside its container")
        ext_size = struct.unpack_from("<I", data, base + ext + 16)[0]
        if ext_size < 20 or ext + ext_size > volume["length"]:
            raise ValueError("Firmware volume extended header has an invalid length")

    # The pinned extended headers are in ordinary FFS pad files. Include these
    # enclosing file headers, even though firmware starts file lookup after them.
    pos = base + ((header_size + 7) & ~7)
    erased_header = bytes([erase]) * 24
    headers = body_sums = fixed_markers = 0
    while pos + 24 <= end:
        file_header = data[pos:pos + 24]
        if file_header == erased_header:
            break
        if file_header[19] & 0x01:
            raise ValueError("Extended-size FFS files are outside the pinned parser's formats")
        size = int.from_bytes(file_header[20:23], "little")
        if size < 24 or pos + size > end:
            raise ValueError("FFS file length exceeds its firmware volume or truncates its header")
        if (file_header[23] ^ erase).bit_length() != 3:
            raise ValueError("Unsupported FFS file state in an original capsule")
        # PI header checksum treats State and IntegrityCheck.Checksum.File as zero.
        if (sum(file_header) - file_header[17] - file_header[23]) & 0xff:
            raise ValueError("FFS file header checksum failed")
        headers += 1
        if file_header[19] & 0x40:
            if (sum(memoryview(data)[pos + 24:pos + size]) + file_header[17]) & 0xff:
                raise ValueError("FFS file data checksum failed")
            body_sums += 1
        elif file_header[17] == 0xaa:
            fixed_markers += 1
        else:
            raise ValueError("FFS fixed file checksum marker failed")
        pos = base + ((pos - base + size + 7) & ~7)
    if pos < end and data.count(erase, pos, end) != end - pos:
        raise ValueError("Non-erased bytes follow the FFS file list")
    return {
        "file_header_checksums_verified": headers,
        "file_data_checksums_verified": body_sums,
        "fixed_file_checksum_fields_verified": fixed_markers,
    }


def _check_volumes(data):
    volumes = list(linear_volumes(data))
    offsets = {item["cap_offset"] for item in volumes}
    # linear_volumes only yields headers with a coherent size, block map and
    # 16-bit checksum. Reject a recognized filesystem header it skipped.
    pos = 0
    while (hit := data.find(b"_FVH", pos)) >= 0:
        pos = hit + 4
        base = hit - 40
        if base >= 0 and data[base + 16:base + 32] in _FFS_GUIDS and base not in offsets:
            raise ValueError("Recognized FFS volume failed its header bounds, checksum or block map")
    if not volumes:
        raise ValueError("No physically identifiable firmware volumes in the pinned capsule")
    for volume in volumes:
        base = volume["cap_offset"]
        if data[base + 16:base + 32] not in _FFS_GUIDS:
            raise ValueError("Unsupported filesystem in the pinned firmware volumes")
        volume.update(_check_ffs(data, volume))
    return {
        "volume_header_checksums_verified": len(volumes),
        "file_header_checksums_verified": sum(v["file_header_checksums_verified"] for v in volumes),
        "file_data_checksums_verified": sum(v["file_data_checksums_verified"] for v in volumes),
        "fixed_file_checksum_fields_verified": sum(v["fixed_file_checksum_fields_verified"] for v in volumes),
        "coordinates": "Byte 0 is the beginning of the CAP. Each volume occupies [cap_offset, cap_offset + length).",
        "scope": "Physically present PI volume headers and ordinary FFS2/FFS3 files. Compressed contents require separate extraction.",
        "volumes": volumes,
    }


def verify_original(board_slug, base_path, *, root):
    """Verify any copy against the board metadata and the checkout's published signature evidence."""
    if not isinstance(board_slug, str) or board_slug not in BOARDS:
        raise ValueError("Unknown board")
    meta = json.loads((Path(root) / "boards" / board_slug / "board.yaml").read_bytes())
    # The published pins travel with the verifier. An input directory or a
    # checksum sidecar alongside the CAP cannot supply the trusted reference.
    report = json.loads(REPORT.read_bytes())
    published = report.get("boards") if isinstance(report, dict) else None
    if (not isinstance(published, list) or not all(isinstance(row, dict) for row in published)
            or [row.get("board_slug") for row in published] != list(BOARDS)):
        raise ValueError("Published signature pin inventory is incomplete or out of order")
    pin = next(row for row in published if row["board_slug"] == board_slug)
    baseline = meta.get("baseline") if isinstance(meta, dict) else None
    if not isinstance(baseline, dict):
        raise ValueError("Board metadata is missing its baseline")
    if (meta.get("board_slug"), meta.get("model"), baseline.get("version"), baseline.get("cap_sha256")) != (
        board_slug, pin["model"], pin["version"], pin["cap_sha256"]
    ):
        raise ValueError("Board identity or baseline differs from the published pin")
    # Nonblocking open lets the descriptor check reject a FIFO before it waits
    # for a producer on platforms that provide one. Regular files read normally.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(base_path, flags), "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != pin["cap_bytes"]:
            raise ValueError("Base CAP must be a regular file of the pinned size")
        raw = source.read(pin["cap_bytes"] + 1)
    if len(raw) != pin["cap_bytes"]:
        raise ValueError("Base CAP size changed during the read")
    measured = measure_pinned_bytes(board_slug, raw, meta)
    if measured != pin:
        raise ValueError("Reconstructed embedded signatures or measurements differ from the published pin")
    return {
        **measured,
        "verified": True,
        "structural_checks": _check_volumes(raw),
        "changed_bytes": None,
        "output_sha256": None,
    }


def _read_fixture(data):
    """Independent decoder for the canonical, 64-byte, printable-ASCII test records."""
    if not isinstance(data, bytes) or not 64 <= len(data) <= 65 * 64:
        raise ValueError("Expected immutable non-flashable fixture bytes within the format limits")
    header = _FIXTURE_HEADER.fullmatch(data[:64])
    if not header:
        raise ValueError("Invalid non-flashable fixture header")
    count, length = (int(value, 16) for value in header.groups())
    if length != len(data) or length != (count + 1) * 64:
        raise ValueError("Fixture record count or declared length disagrees with its actual size")
    values = {}
    offsets = {}
    previous = b""
    for pos in range(64, length, 64):
        name = data[pos:pos + 32].rstrip(b" ")
        value = _FIXTURE_VALUE.fullmatch(data[pos + 32:pos + 64])
        if not _FIXTURE_NAME.fullmatch(name) or name <= previous or not value:
            raise ValueError("Invalid fixture record name, order, value or padding")
        previous = name
        key = name.decode("ascii")
        values[key] = int(value[1], 16)
        offsets[key] = pos + 32
    return values, offsets


def verify_fixture_roundtrip(original, candidate, *, expected, spans, protected_ranges=()):
    """Verify a non-flashable fixture readback and byte diff without writing a file.

    expected maps requested field names to unsigned 32-bit values. Each span is
    (start, exact_before_bytes, exact_after_bytes). Protected ranges are
    half-open (start, end) byte intervals from the beginning of the fixture.
    """
    before, positions = _read_fixture(original)
    if not isinstance(candidate, bytes):
        raise ValueError("Candidate fixture must be immutable bytes")
    if len(original) != len(candidate):
        raise ValueError("Fixture length changed")
    after, _ = _read_fixture(candidate)
    if not isinstance(expected, Mapping):
        raise ValueError("Expected settings must map fixture names to values")
    target = dict(before)
    allowed = []
    for name, value in expected.items():
        if name not in before or type(value) is not int or not 0 <= value <= 0xffffffff:
            raise ValueError("Unknown fixture field or invalid expected uint32 value")
        target[name] = value
        allowed.append((positions[name], positions[name] + 8))
    if after != target:
        raise ValueError("Independently decoded fixture fields differ from the requested readback")

    if not isinstance(protected_ranges, (list, tuple)) or not isinstance(spans, (list, tuple)):
        raise ValueError("Declared spans and protected ranges must be sequences")
    protected = []
    for item in protected_ranges:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("Invalid protected fixture interval")
        start, end = item
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(original):
            raise ValueError("Invalid protected fixture interval")
        protected.append((start, end))
    declared = []
    for item in spans:
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise ValueError("Each declared span needs a start and both expected byte strings")
        start, old, new = item
        if (type(start) is not int or not isinstance(old, bytes) or not isinstance(new, bytes)
                or not old or len(old) != len(new)):
            raise ValueError("Invalid declared fixture span or unequal byte lengths")
        end = start + len(old)
        if not any(first <= start and end <= last for first, last in allowed):
            raise ValueError("Declared span lies outside the requested fixture field values")
        if any(start < last and first < end for first, last in protected):
            raise ValueError("Declared fixture span overlaps a protected range")
        if original[start:end] != old or candidate[start:end] != new:
            raise ValueError("Declared fixture bytes disagree with the actual old or new bytes")
        declared.append((start, end))

    cursor = 0
    for start, end in sorted(declared):
        if start < cursor:
            raise ValueError("Overlapping declared fixture spans")
        if original[cursor:start] != candidate[cursor:start]:
            raise ValueError("Undeclared fixture bytes changed")
        cursor = end
    if original[cursor:] != candidate[cursor:]:
        raise ValueError("Undeclared fixture bytes changed")
    differences = [
        {"offset": offset, "before": old, "after": new}
        for offset, (old, new) in enumerate(zip(original, candidate)) if old != new
    ]
    return {
        "kind": "NONFLASHABLE_DEFAULTS_FIXTURE",
        "verified": True,
        "readback": after,
        "changed_bytes": len(differences),
        "byte_differences": differences,
        "original_sha256": hashlib.sha256(original).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
        "oem_poc": False,
        "output_sha256": None,
    }
