"""Read EFI_HII_PACKAGE_LIST_HEADER and its size-delimited packages directly from leaf bytes."""

import re
import struct
import uuid


END = re.compile(rb"\x04\x00\x00\xdf")
FIRST_TYPE = re.compile(rb"[\x01-\xde\xe0-\xff]")


def walk_list(data, start, end):
    records = []
    pos = start + 20
    while pos + 4 <= end:
        header = struct.unpack_from("<I", data, pos)[0]
        size, kind = header & 0xffffff, header >> 24
        if size < 4 or pos + size > end:
            return None
        item = {"offset": pos, "length": size, "type": kind}
        if kind == 4:
            if size >= 47:
                header_size, string_info = struct.unpack_from("<II", data, pos + 4)
                item.update(header_bytes=header_size, string_info_offset=string_info)
                if 47 <= header_size <= size:
                    terminator = data.find(b"\x00", pos + 46, pos + header_size)
                    if terminator >= 0:
                        label = data[pos + 46:terminator]
                        item["language"] = label.decode("ascii", errors="backslashreplace")
                        item["language_name_id"] = struct.unpack_from("<H", data, pos + 44)[0]
        records.append(item)
        pos += size
        if kind == 0xdf:
            if size == 4 and pos == end and any(r["type"] in (2, 4) for r in records):
                return {"guid": str(uuid.UUID(bytes_le=data[start:start + 16])).upper(),
                        "offset": start, "length": end - start, "packages": records}
            return None
    return None


def package_lists(data):
    """Require the declared full list length, a continuous package chain, and an exact END."""
    ends = {m.end() for m in END.finditer(data)}
    if not ends:
        return []
    results = []
    for match in FIRST_TYPE.finditer(data, 23, max(ends) - 4):
        start = match.start() - 23
        length = struct.unpack_from("<I", data, start + 16)[0]
        if length >= 28 and start + length in ends:
            record = walk_list(data, start, start + length)
            if record:
                results.append(record)
    return results


def pair_status(lists, form, strings):
    def owners(record, kind):
        return {item["offset"] for item in lists for pkg in item["packages"]
                if pkg["type"] == kind and pkg["offset"] == record["offset"] and pkg["length"] == record["length"]}
    if form["format"] != "uefi" or strings["format"] != "uefi":
        return "unknown", []
    first, second = owners(form, 2), owners(strings, 4)
    if first and second and not first.intersection(second):
        return "different_declared_lists", []
    if len(first) == len(second) == 1 and first == second:
        return "same_declared_list", sorted(first)
    return "unknown", []


def ucs2_english_tokens(binary, item):
    """Decode the continuous SIBT_STRING_UCS2 layout used by the reviewed English packages."""
    start, size = item["offset"], item["length"]
    if start < 0 or size < 48 or size > len(binary) - start:
        raise ValueError("Invalid English HII package bounds")
    data = binary[start:start + size]
    header, header_size, info = struct.unpack_from("<III", data)
    if (header != ((4 << 24) | size) or not 47 <= header_size <= info < size
            or data[46:header_size].split(b"\0", 1)[0].lower() != b"en-us"):
        raise ValueError("Invalid English HII package header")
    tokens = {0: ""}
    pos = info
    while pos < size and data[pos] == 0x14:
        first = pos + 1
        pos = first
        while pos + 2 <= size and data[pos:pos + 2] != b"\0\0":
            pos += 2
        if pos + 2 > size:
            raise ValueError("Unterminated UCS-2 HII string")
        tokens[len(tokens)] = data[first:pos].decode("utf-16-le")
        pos += 2
    if pos != size - 1 or data[pos] != 0:
        raise ValueError("Unsupported or incomplete HII string block")
    return tokens
