"""Bounded, read-only extraction of one EDK II plain LZMA GUID-defined section."""

import lzma
import struct
from uuid import UUID


LZMA_GUID = UUID("ee4e5898-3914-4259-9d6e-dc7bd79403cf")
MAX_SECTION_BYTES = 64 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_DICTIONARY_BYTES = 32 * 1024 * 1024
DECODER_MEMORY_BYTES = 64 * 1024 * 1024

_EXTENDED_SIZE = 0xFFFFFF
_GUID_DEFINED = 0x02
_PROCESSING_REQUIRED = 0x01
_LZMA_HEADER_BYTES = 13


class GuidedLzmaError(ValueError):
    """The section is malformed or outside the supported extraction format."""


def decode_guided_lzma(
    section: bytes | bytearray | memoryview, *, max_output_bytes: int = MAX_OUTPUT_BYTES
) -> bytes:
    """Decode one exact section extent, including its PI common header.

    The section may use the large-section header. Only the plain LZMA GUID,
    processing-required attributes, zero header padding and a known LZMA-Alone
    output length are supported. The caller supplies the containing file's
    verified section boundary. Returned bytes carry no authentication verdict.
    """
    if type(max_output_bytes) is not int or not 0 <= max_output_bytes <= MAX_OUTPUT_BYTES:
        raise GuidedLzmaError(f"max_output_bytes must be an integer from 0 to {MAX_OUTPUT_BYTES}")
    if not isinstance(section, (bytes, bytearray, memoryview)):
        raise GuidedLzmaError("Expected a byte buffer containing exactly one GUID-defined section")
    view = memoryview(section)
    if view.ndim != 1 or view.itemsize != 1 or not view.c_contiguous:
        raise GuidedLzmaError("Expected a contiguous byte buffer")
    if view.nbytes > MAX_SECTION_BYTES:
        raise GuidedLzmaError("Section exceeds the encoded input limit")
    # Snapshot mutable inputs before checking fields that govern decoder allocation.
    if not isinstance(section, bytes):
        view = memoryview(bytes(view))

    if len(view) < 4 or view[3] != _GUID_DEFINED:
        raise GuidedLzmaError("Missing PI GUID-defined common section header")
    section_size = int.from_bytes(view[:3], "little")
    common_size = 4
    if section_size == _EXTENDED_SIZE:
        if len(view) < 8:
            raise GuidedLzmaError("Truncated extended common section header")
        section_size = struct.unpack_from("<I", view, 4)[0]
        common_size = 8
        if section_size < _EXTENDED_SIZE:
            raise GuidedLzmaError("Noncanonical extended section size")
    if section_size != len(view):
        raise GuidedLzmaError("Declared section size differs from the supplied extent")

    fixed_size = common_size + 20
    if section_size < fixed_size or view[common_size : common_size + 16] != LZMA_GUID.bytes_le:
        raise GuidedLzmaError("Missing EDK II plain LZMA section definition GUID")
    data_offset, attributes = struct.unpack_from("<HH", view, common_size + 16)
    if attributes != _PROCESSING_REQUIRED:
        raise GuidedLzmaError("Only the processing-required attribute is supported")
    if not fixed_size <= data_offset <= section_size - _LZMA_HEADER_BYTES:
        raise GuidedLzmaError("DataOffset leaves an invalid LZMA header extent")
    if any(view[fixed_size:data_offset]):
        raise GuidedLzmaError("Unsupported nonzero GUID-specific header fields")

    stream = view[data_offset:]
    properties, dictionary_bytes, output_bytes = struct.unpack_from("<BIQ", stream)
    position_group, literal_context_bits = divmod(properties, 9)
    position_bits, literal_position_bits = divmod(position_group, 5)
    if position_bits > 4 or literal_context_bits + literal_position_bits > 4:
        raise GuidedLzmaError("Unsupported LZMA1 literal or position properties")
    if not 4096 <= dictionary_bytes <= MAX_DICTIONARY_BYTES:
        raise GuidedLzmaError("LZMA dictionary outside the supported memory bounds")
    if output_bytes == 0xFFFFFFFFFFFFFFFF:
        raise GuidedLzmaError("EDK II LZMA requires a declared output size")
    if output_bytes > max_output_bytes:
        raise GuidedLzmaError("Declared LZMA output exceeds the output limit")

    try:
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=DECODER_MEMORY_BYTES)
        # One extra byte allows liblzma to finish at the exact limit or expose overflow.
        decoded = decoder.decompress(stream, max_length=output_bytes + 1)
    except lzma.LZMAError as exc:
        raise GuidedLzmaError("Invalid or unsupported LZMA-Alone stream") from exc
    if not decoder.eof or len(decoded) != output_bytes:
        raise GuidedLzmaError("Incomplete LZMA stream or wrong decoded length")
    if decoder.unused_data:
        raise GuidedLzmaError("Trailing bytes or concatenated LZMA streams")
    return decoded
