"""Replay embedded RSA-PSS signatures on the pinned ASUS capsules, using only Python 3.10+."""

import argparse
import hashlib
import hmac
import json
import struct
import sys
from pathlib import Path

if __package__:
    from .board_inventory import BOARDS, ROOT
    from .inspect_capsule import APTIO_SIGNED, guid
else:
    from board_inventory import BOARDS, ROOT
    from inspect_capsule import APTIO_SIGNED, guid


REPORT = ROOT / "docs" / "CAPSULE_SIGNATURES.json"
RSA_CERT = "a7717414-c616-4977-9420-844712a735bf"
SHA256_GUID = "51aa59de-fdf2-4ea3-bc63-875fb7842ee9"
LAYOUT_RECORD = struct.Struct("<QIIII")
RSA_BYTES = 256
EXPONENT = 65537
HASH_BYTES = 32
SALT_BYTES = 8


def verifies_pss(modulus, signature, digest):
    """RFC 8017 sections 8.1.2 and 9.1.2, restricted to the parameters of these CAPs."""
    n = int.from_bytes(modulus, "big")
    s = int.from_bytes(signature, "big")
    if (len(modulus) != RSA_BYTES or n.bit_length() != RSA_BYTES * 8
            or len(signature) != RSA_BYTES or s >= n or len(digest) != HASH_BYTES):
        return False
    encoded = pow(s, EXPONENT, n).to_bytes(RSA_BYTES, "big")
    # With a 2048-bit modulus, emBits is 2047. The top bit of maskedDB must be zero.
    if encoded[0] & 0x80 or encoded[-1] != 0xbc:
        return False
    masked = encoded[:-HASH_BYTES - 1]
    h = encoded[-HASH_BYTES - 1:-1]
    mask = bytearray()
    for counter in range((len(masked) + HASH_BYTES - 1) // HASH_BYTES):
        mask.extend(hashlib.sha256(h + counter.to_bytes(4, "big")).digest())
    db = bytearray(a ^ b for a, b in zip(masked, mask))
    db[0] &= 0x7f
    prefix = bytes(len(db) - SALT_BYTES - 1) + b"\x01"
    if db[:-SALT_BYTES] != prefix:
        return False
    expected = hashlib.sha256(bytes(8) + digest + db[-SALT_BYTES:]).digest()
    return hmac.compare_digest(h, expected)


def spki_fingerprint(modulus):
    """SHA-256 of DER SubjectPublicKeyInfo for this 2048-bit modulus and exponent 65537."""
    # Canonical, fixed-size DER for rsaEncryption with NULL parameters, a positive
    # 257-octet INTEGER (including its sign octet), and a three-octet exponent.
    prefix = bytes.fromhex("30820122300d06092a864886f70d01010105000382010f003082010a0282010100")
    return hashlib.sha256(prefix + bytes(modulus) + bytes.fromhex("0203010001")).hexdigest()


def signature_evidence(data, modulus_start, digest):
    signature_start = modulus_start + RSA_BYTES
    end = signature_start + RSA_BYTES
    modulus = data[modulus_start:signature_start]
    signature = data[signature_start:end]
    if not verifies_pss(modulus, signature, digest):
        raise ValueError(f"embedded signature at CAP 0x{signature_start:x} failed")
    return {
        "verified": True,
        "message_sha256": digest.hex(),
        "modulus_cap_range": [modulus_start, signature_start],
        "modulus_sha256": hashlib.sha256(modulus).hexdigest(),
        "public_key_spki_der_sha256": spki_fingerprint(modulus),
        "signature_cap_range": [signature_start, end],
        "signature_sha256": hashlib.sha256(signature).hexdigest(),
    }


def read_layout(data, rom_start, layout_start):
    """Use payload-relative offsets for bytes and preserve the record order for hashing."""
    segments = []
    for index, pos in enumerate(range(layout_start, rom_start - LAYOUT_RECORD.size + 1,
                                      LAYOUT_RECORD.size)):
        fields = LAYOUT_RECORD.unpack_from(data, pos)
        if not any(fields):
            if not segments:
                raise ValueError("empty selected payload")
            return segments, index, pos + LAYOUT_RECORD.size
        _, offset, size, _, attributes = fields
        start = rom_start + offset
        end = start + size
        if not size or end > len(data):
            raise ValueError(f"out-of-bounds ROM layout record {index}")
        if attributes & 0x200:
            segments.append({"record_index": index, "cap_range": [start, end]})
    raise ValueError("missing ROM layout terminator")


def measure(board, cap_path=None):
    meta = json.loads((ROOT / "boards" / board / "board.yaml").read_text(encoding="utf-8"))
    if cap_path is None:
        cap_path = (ROOT / meta["baseline"]["cap_path"]).resolve()
        if cap_path.parent != (ROOT / "bios_raw" / board).resolve():
            raise ValueError(f"baseline CAP path belongs to a different board: {board}")
    if cap_path.stat().st_size not in (4096 + 32 * 2**20, 4096 + 64 * 2**20):
        raise ValueError(f"unexpected baseline CAP size for {board}")
    return measure_pinned_bytes(board, cap_path.read_bytes(), meta)


def measure_pinned_bytes(board, raw, meta):
    """Replay both signatures on the same in-memory bytes used by other readers."""
    if meta["board_slug"] != board or meta["model"] != BOARDS[board][0]:
        raise ValueError(f"board identity mismatch for {board}")
    baseline = meta["baseline"]
    if len(raw) not in (4096 + 32 * 2**20, 4096 + 64 * 2**20):
        raise ValueError(f"unexpected baseline CAP size for {board}")
    cap_sha = hashlib.sha256(raw).hexdigest()
    if cap_sha != baseline["cap_sha256"].lower():
        raise ValueError(f"original CAP SHA-256 mismatch for {board}")
    header, flags, declared, rom, layout = struct.unpack_from("<IIIHH", raw, 16)
    cert_size, revision, cert_type = struct.unpack_from("<IHH", raw, 32)
    if (guid(raw, 0) != APTIO_SIGNED or declared != len(raw) or rom != header
            or header != 4096 or flags not in (0x10001, 0x10005)
            or (cert_size, revision, cert_type) != (1080, 0x200, 0xef1)
            or layout != 32 + cert_size or guid(raw, 40) != RSA_CERT
            or guid(raw, 56) != SHA256_GUID or guid(raw, 584) != SHA256_GUID):
        raise ValueError(f"unexpected pinned Aptio header for {board}")

    data = memoryview(raw)
    segments, count, layout_end = read_layout(data, rom, layout)
    message = hashlib.sha256()
    selected_bytes = 0
    for segment in segments:
        start, end = segment["cap_range"]
        message.update(data[start:end])
        selected_bytes += end - start
    # The pinned layouts have disjoint selected records. Count unique covered bytes
    # only after checking that property. Keep the hash in the original record order.
    last_end = rom
    for start, end in sorted(segment["cap_range"] for segment in segments):
        if start < last_end:
            raise ValueError("selected payload ranges overlap")
        last_end = end
    selected_only = message.digest()
    message.update(data[layout:layout_end])
    payload = signature_evidence(data, 0x48, message.digest())
    payload.update({
        "selected_records": segments,
        "selected_record_count": len(segments),
        "selected_payload_bytes": selected_bytes,
        "payload_bytes_outside_this_message": len(data) - rom - selected_bytes,
        "layout_cap_range_including_terminator": [layout, layout_end],
        "layout_sha256": hashlib.sha256(data[layout:layout_end]).hexdigest(),
        "layout_nonterminal_records": count,
        "message_bytes": selected_bytes + layout_end - layout,
    })

    candidates = {
        "first_certificate_record": (0x20, 0x248),
        "first_public_modulus": (0x48, 0x148),
    }
    matched = []
    rejected = []
    for kind, (start, end) in candidates.items():
        digest = hashlib.sha256(data[start:end]).digest()
        candidate = {"message_kind": kind, "message_cap_range": [start, end]}
        if verifies_pss(data[0x258:0x358], data[0x358:0x458], digest):
            candidate.update(signature_evidence(data, 0x258, digest))
            matched.append(candidate)
        else:
            candidate.update({"message_sha256": digest.hex(), "verified": False})
            rejected.append(candidate)
    if len(matched) != 1:
        raise ValueError(f"expected exactly one verified key message for {board}")
    whole_payload = hashlib.sha256(data[rom:]).digest()
    controls = []
    for kind, digest in (("selected_payload_without_layout", selected_only),
                         ("whole_contiguous_payload", whole_payload)):
        if verifies_pss(data[0x48:0x148], data[0x148:0x248], digest):
            raise ValueError(f"unexpectedly accepted control message {kind} for {board}")
        controls.append({"message_kind": kind, "message_sha256": digest.hex(), "verified": False})
    return {
        "board_slug": board, "model": meta["model"], "version": baseline["version"],
        "cap_sha256": cap_sha, "cap_bytes": len(data), "capsule_flags": flags,
        "payload_cap_range": [rom, len(data)],
        "payload_signature": payload, "key_signature": matched[0],
        "negative_controls": {"payload_signature": controls, "key_signature": rejected[0]},
        "independent_oem_trust_anchor": None, "hardware_acceptance": "UNVERIFIED_ON_HW",
    }


def verify_published(boards, cap_path=None):
    published = json.loads(REPORT.read_text(encoding="utf-8"))
    rows = published["boards"]
    if [row["board_slug"] for row in rows] != list(BOARDS):
        raise ValueError("the published table must list every board once in inventory order")
    expected = {row["board_slug"]: row for row in rows}
    result = []
    for board in boards:
        observed = measure(board, cap_path)
        if observed != expected[board]:
            raise ValueError(f"published measurements differ for {board}")
        result.append(observed)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--board", choices=BOARDS, help="verify one board (default: all nine)")
    cli.add_argument("--cap", type=Path, help="path to a copy of the pinned original for --board")
    cli.add_argument("--json", action="store_true", help="print all reconstructed per-board evidence")
    args = cli.parse_args()
    if args.cap is not None and args.board is None:
        cli.error("--cap requires --board")
    try:
        rows = verify_published([args.board] if args.board else BOARDS, args.cap)
    except (OSError, ValueError, KeyError, TypeError) as error:
        cli.exit(1, f"Verification failed: {error}\n")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print(f"{row['board_slug']} {row['version']}  payload + {row['key_signature']['message_kind']}  PASS")
        print(f"{len(rows) * 2} embedded signatures verified on {len(rows)} original CAP(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
