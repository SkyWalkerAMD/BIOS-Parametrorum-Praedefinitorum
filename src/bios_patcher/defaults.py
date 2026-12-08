"""Classify OEM write boundaries, inspect PI structures, and edit ASCII test defaults.

All inspection offsets refer to the first byte of the supplied immutable buffer.
Intervals use a start-inclusive, end-exclusive convention. Only the explicitly
non-flashable ASCII fixture has an encoder.
"""

import hashlib
import re
import struct
import uuid
from collections.abc import Mapping

from .compression import LZMA_GUID, decode_guided_lzma


_PLATFORM_RANGES = {"IFD", "ME", "GBE", "PSP", "KM", "BPM", "IBB", "ACM",
                    "PFAT", "PSB", "OTHER_PROTECTED"}
_UINT64_END = 1 << 64
_FIXTURE_MAGIC = b"NONFLASHABLE-BIOS-DEFAULTS-FIXTURE-V1 "
_FIXTURE_ROW = 64
_FIXTURE_LIMIT = 64
_FIXTURE_NAME = re.compile(r"[a-z][a-z0-9_]{0,31}", re.ASCII)
_FFS2 = "8c8ce578-8a3d-4f1c-9935-896185c32dd3"
_FFS3 = "5473c07a-3dcb-4dca-bd6f-1e9689e7349a"


def classify_range(start, length, *, protected_ranges=(), coverage_known=False,
                   oem_signed=None, authorized=False, domain="cap_file"):
    """Explain a denied real-image write in one CAP-file coordinate domain.

    Each protected range supplies kind, start and end. An explicit domain
    on the query or a range must be cap_file. OEM_SIGNED denotes
    signature-message coverage. IFD, ME, GbE, PSP, KM, BPM, IBB and other
    platform ranges retain their own identities. The oem_signed argument may
    also summarize established coverage of the queried interval. None means
    unknown. A caller's authorized flag records a claim, never proof of an
    OEM-supported write operation.
    """
    if (type(start) is not int or type(length) is not int or start < 0 or
            length <= 0 or start + length > _UINT64_END):
        raise ValueError("Expected a nonempty interval in uint64 CAP coordinates")
    if domain != "cap_file":
        raise ValueError("Only physical cap_file coordinates can be compared")
    if (type(coverage_known) is not bool or type(authorized) is not bool or
            (oem_signed is not None and type(oem_signed) is not bool)):
        raise ValueError("Coverage and authorization flags must be booleans or an unknown signature")
    if isinstance(protected_ranges, (str, bytes, Mapping)) or protected_ranges is None:
        raise ValueError("Expected a sequence of protected intervals")
    try:
        ranges = iter(protected_ranges)
    except TypeError as exc:
        raise ValueError("Expected iterable protected intervals") from exc
    end = start + length
    overlaps = set()
    for region in ranges:
        if not isinstance(region, Mapping):
            raise ValueError("Each protected interval needs kind, start and end")
        if region.get("domain", domain) != domain:
            raise ValueError("Protected interval belongs to another coordinate domain")
        kind, left, right = region.get("kind"), region.get("start"), region.get("end")
        if not isinstance(kind, str) or kind.upper() not in _PLATFORM_RANGES | {"OEM_SIGNED"}:
            raise ValueError("Unrecognized protected interval kind")
        if type(left) is not int or type(right) is not int or not 0 <= left < right <= _UINT64_END:
            raise ValueError("Invalid protected interval boundaries")
        if left < end and start < right:
            overlaps.add(kind.upper())
    if "OEM_SIGNED" in overlaps:
        oem_signed = True
    kinds = sorted(overlaps & _PLATFORM_RANGES)
    if kinds:
        status = "PROTECTED_RANGE"
    elif oem_signed:
        status = "OEM_SIGNED"
    elif not coverage_known or oem_signed is None:
        status = "UNKNOWN_COVERAGE"
    else:
        status = "NO_AUTHORIZED_WRITE_PATH"
    return {"domain": domain, "cap_range": [start, end], "status": status, "protected_kinds": kinds,
            "coverage_known": coverage_known, "oem_signature_overlap": oem_signed,
            "authorization_claimed": authorized, "authorization_verified": False,
            "write_allowed": False}


def _validate_defaults(values):
    if not isinstance(values, Mapping) or len(values) > _FIXTURE_LIMIT:
        raise ValueError("A fixture accepts a mapping of at most 64 defaults")
    for name, value in values.items():
        if not isinstance(name, str) or not _FIXTURE_NAME.fullmatch(name):
            raise ValueError("A fixture key must match [a-z][a-z0-9_]{0,31}")
        if type(value) is not int or not 0 <= value <= 0xffffffff:
            raise ValueError("A fixture value must be an unsigned 32-bit integer")


def _fixture_header(count):
    total = _FIXTURE_ROW * (count + 1)
    fields = f"{count:04x} {total:08x}".encode("ascii")
    return (_FIXTURE_MAGIC + fields).ljust(63, b" ") + b"\n"


def encode_fixture(defaults):
    """Encode sorted names and uint32 values as fixed-width printable ASCII."""
    _validate_defaults(defaults)
    rows = [_fixture_header(len(defaults))]
    for name, value in sorted(defaults.items()):
        key = name.encode("ascii").ljust(32, b" ")
        rows.append(key + f"{value:08x}".encode("ascii") + b" " * 23 + b"\n")
    return b"".join(rows)


def read_fixture(data):
    """Read a complete canonical non-flashable fixture, including its padding."""
    if (not isinstance(data, bytes) or not _FIXTURE_ROW <= len(data) <=
            (_FIXTURE_LIMIT + 1) * _FIXTURE_ROW or len(data) % _FIXTURE_ROW):
        raise ValueError("Invalid non-flashable fixture length or alignment")
    if data[:_FIXTURE_ROW] != _fixture_header(len(data) // _FIXTURE_ROW - 1):
        raise ValueError("Expected the canonical non-flashable fixture header")
    result = {}
    previous = ""
    for pos in range(_FIXTURE_ROW, len(data), _FIXTURE_ROW):
        row = data[pos:pos + _FIXTURE_ROW]
        try:
            name = row[:32].rstrip(b" ").decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValueError("Invalid fixture name encoding") from exc
        if not _FIXTURE_NAME.fullmatch(name) or name <= previous:
            raise ValueError("Unsorted, duplicate or invalid fixture name")
        if not re.fullmatch(b"[0-9a-f]{8}", row[32:40]) or row[40:] != b" " * 23 + b"\n":
            raise ValueError("Invalid fixture value or padding")
        result[name] = int(row[32:40], 16)
        previous = name
    return result


def apply_fixture_defaults(data, updates):
    """Replace only existing fixture defaults and verify the complete readback."""
    defaults = read_fixture(data)
    _validate_defaults(updates)
    if not updates.keys() <= defaults.keys():
        raise ValueError("A fixture update must address existing defaults")
    defaults.update(updates)
    output = encode_fixture(defaults)
    if len(output) != len(data) or read_fixture(output) != defaults:
        raise ValueError("Fixture length or readback mismatch")
    return output


def _guid(data, offset):
    return str(uuid.UUID(bytes_le=bytes(data[offset:offset + 16])))


def _file_checksum(body, marker, checked):
    if checked:
        return "SUM8", (sum(body) + marker) % 256 == 0
    return "FIXED_AA", marker == 0xaa


def inspect_firmware_volume(data, *, offset=0):
    """Read one PI revision-2 FV header, its block map and optional extended header.

    Malformed lengths and block maps raise ValueError. A checksum mismatch is
    reported explicitly. No signature or hardware check is implied.
    """
    if (not isinstance(data, bytes) or type(offset) is not int or
            not 0 <= offset <= len(data) - 64):
        raise ValueError("FV header outside the input buffer")
    view = memoryview(data)[offset:]
    if view[40:44] != b"_FVH" or view[55] != 2 or view[54] != 0:
        raise ValueError("Expected a PI revision-2 FV header")
    length = struct.unpack_from("<Q", view, 32)[0]
    attributes = struct.unpack_from("<I", view, 44)[0]
    header_bytes, _, ext_offset = struct.unpack_from("<HHH", view, 48)
    if header_bytes % 2 or not 64 <= header_bytes <= length <= len(view):
        raise ValueError("Invalid FV header or volume length")
    block_bytes = 0
    for pos in range(56, header_bytes - 7, 8):
        blocks, size = struct.unpack_from("<II", view, pos)
        if blocks == size == 0:
            break
        if not blocks or not size:
            raise ValueError("Invalid FV block map entry")
        block_bytes += blocks * size
    else:
        raise ValueError("Unterminated FV block map")
    if block_bytes != length:
        raise ValueError("FV block map disagrees with the declared length")
    first_file = header_bytes
    if ext_offset:
        if ext_offset < pos + 8 or ext_offset + 20 > length:
            raise ValueError("FV extended header outside its bounds")
        ext_bytes = struct.unpack_from("<I", view, ext_offset + 16)[0]
        if not 20 <= ext_bytes <= length - ext_offset:
            raise ValueError("Invalid FV extended header size")
        first_file = max(first_file, ext_offset + ext_bytes)
    first_file = (first_file + 7) & ~7
    checksum = sum(word for (word,) in struct.iter_unpack("<H", view[:header_bytes]))
    filesystem = _guid(view, 16)
    file_offset = offset + first_file if filesystem in {_FFS2, _FFS3} and first_file <= length else None
    return {"offset": offset, "length": length, "header_bytes": header_bytes,
            "filesystem_guid": filesystem, "block_map_bytes": block_bytes,
            "header_checksum_valid": checksum & 0xffff == 0,
            "erase_polarity": bool(attributes & 0x800),
            "first_file_offset": file_offset}


def inspect_ffs_file(data, *, volume_offset, file_offset):
    """Walk aligned FFS2/FFS3 headers to a specified top-level, data-valid file.

    A fixed-AA result checks the marker only. SUM8 checks the entire file body.
    The inspection stops at an erased, unsupported or corrupt predecessor.
    """
    volume = inspect_firmware_volume(data, offset=volume_offset)
    if not volume["header_checksum_valid"] or volume["filesystem_guid"] not in {_FFS2, _FFS3}:
        raise ValueError("Expected an intact FFS2/FFS3 volume header")
    end = volume_offset + volume["length"]
    cursor = volume["first_file_offset"]
    if (cursor is None or type(file_offset) is not int or (file_offset - volume_offset) % 8 or
            not cursor <= file_offset <= end - 24):
        raise ValueError("FFS file is unaligned or outside the volume")
    view = memoryview(data)
    erased = 0xff if volume["erase_polarity"] else 0
    while cursor <= file_offset:
        head = view[cursor:cursor + 24]
        if head == bytes([erased]) * 24:
            raise ValueError("FFS walk reached erased space")
        state = head[23] ^ erased
        # The highest programmed state bit is authoritative. DATA_VALID is 0x04.
        if not 0x04 <= state < 0x08:
            raise ValueError("Expected the PI DATA_VALID file state")
        header_bytes = 24
        length = int.from_bytes(head[20:23], "little")
        if head[19] & 1:
            if volume["filesystem_guid"] != _FFS3 or length or cursor + 32 > end:
                raise ValueError("Invalid FFS3 large-file header")
            header_bytes = 32
            length = struct.unpack_from("<Q", view, cursor + 24)[0]
            if length <= 0xffffff:
                raise ValueError("Noncanonical FFS3 large-file size")
        if not header_bytes <= length <= end - cursor:
            raise ValueError("FFS extent exceeds the volume or its length is too small")
        header_checksum = sum(view[cursor:cursor + header_bytes]) - head[17] - head[23]
        header_ok = header_checksum & 0xff == 0
        if cursor == file_offset:
            body = view[cursor + header_bytes:cursor + length]
            kind, file_ok = _file_checksum(body, head[17], bool(head[19] & 0x40))
            return {"offset": cursor, "length": length, "header_bytes": header_bytes,
                    "name_guid": _guid(head, 0), "file_type": head[18],
                    "header_checksum_valid": header_ok, "file_state": "DATA_VALID",
                    "file_checksum_kind": kind, "file_checksum_valid": file_ok}
        if not header_ok:
            raise ValueError("Corrupt FFS predecessor header")
        cursor += (length + 7) & ~7
    raise ValueError("Requested offset is not an FFS file boundary")


def inspect_guided_section(data, *, volume_offset, file_offset, section_offset, measure_lzma=False):
    """Inspect one direct GUID-defined section of a checked FFS file.

    For the EDK II LZMA GUID, an optional bounded offline decode returns only
    a byte count and digest. Children have no implied physical offsets.
    """
    entry = inspect_ffs_file(data, volume_offset=volume_offset, file_offset=file_offset)
    if (not entry["header_checksum_valid"] or not entry["file_checksum_valid"] or
            not 0x02 <= entry["file_type"] <= 0x0f):
        raise ValueError("Expected an intact FFS file containing sections")
    if type(measure_lzma) is not bool:
        raise ValueError("measure_lzma must be a boolean")
    first = file_offset + entry["header_bytes"]
    end = file_offset + entry["length"]
    if (type(section_offset) is not int or (section_offset - first) % 4 or
            not first <= section_offset <= end - 4):
        raise ValueError("Unaligned or out-of-bounds section offset")
    cursor = first
    while cursor <= section_offset:
        length = int.from_bytes(data[cursor:cursor + 3], "little")
        common = 4
        if length == 0xffffff:
            if cursor + 8 > end:
                raise ValueError("Truncated extended section header")
            length = struct.unpack_from("<I", data, cursor + 4)[0]
            common = 8
            if length < 0xffffff:
                raise ValueError("Noncanonical extended section size")
        if not common <= length <= end - cursor:
            raise ValueError("Invalid section length")
        if cursor == section_offset:
            break
        cursor += (length + 3) & ~3
    if cursor != section_offset or data[cursor + 3] != 0x02 or length < common + 20:
        raise ValueError("Expected a direct GUID-defined section at a section boundary")
    definition = _guid(data, cursor + common)
    payload_offset, attributes = struct.unpack_from("<HH", data, cursor + common + 16)
    if not common + 20 <= payload_offset <= length:
        raise ValueError("Invalid GUID-defined data offset")
    result = {"offset": cursor, "length": length, "definition_guid": definition,
              "data_offset_in_section": payload_offset, "attributes": attributes,
              "codec": "LZMA" if definition == str(LZMA_GUID) else None,
              "decoded_bytes": None, "decoded_sha256": None}
    if measure_lzma:
        decoded = decode_guided_lzma(memoryview(data)[cursor:cursor + length])
        result.update(decoded_bytes=len(decoded), decoded_sha256=hashlib.sha256(decoded).hexdigest())
    return result
