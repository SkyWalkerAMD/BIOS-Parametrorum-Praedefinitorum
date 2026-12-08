import struct

import pytest

from scripts.hii_packages import ucs2_english_tokens


def string_package(blocks):
    header = bytearray(52)
    header[46:] = b"en-US\0"
    data = header + blocks
    struct.pack_into("<III", data, 0, (4 << 24) | len(data), len(header), len(header))
    return bytes(data), {"offset": 0, "length": len(data)}


def test_raw_label_tokens():
    data, entry = string_package(b"\x14A\0\0\0\x14B\0\0\0\0")
    assert ucs2_english_tokens(data, entry) == {0: "", 1: "A", 2: "B"}


@pytest.mark.parametrize("blocks", [b"\x14A\0", b"\x14A\0\0\0", b"\x20\x01\0\0", b"\0\0"])
def test_rejects_incomplete_or_unsupported_string_blocks(blocks):
    data, entry = string_package(blocks)
    with pytest.raises(ValueError):
        ucs2_english_tokens(data, entry)


def test_rejects_different_language():
    data, entry = string_package(b"\0")
    with pytest.raises(ValueError):
        ucs2_english_tokens(data.replace(b"en-US", b"fr-FR"), entry)
