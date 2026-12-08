"""Compare a local regular CAP file with the selected board's pinned ASUS original."""

import argparse
import hashlib
import json
import os
import struct
import sys
from pathlib import Path
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from bios_patcher.evidence import replay_profile_settings
from bios_patcher.output import open_regular_input
from bios_patcher.profiles import _invalid_constant, _unique_object, validate_profile
from scripts.board_inventory import BOARDS
from scripts.verify_capsule_signatures import measure_pinned_bytes


CHUNK_BYTES = 1024 * 1024
PINNED_CAP_SIZES = (4096 + 32 * 2**20, 4096 + 64 * 2**20)


def _check_snapshot(path, stream, before):
    after = os.fstat(stream.fileno())
    named = Path(path).lstat()
    revisions = {(info.st_size, info.st_mtime_ns) for info in (before, after, named)}
    # Windows Python can expose different ctime semantics on lstat and fstat.
    if (len(revisions) != 1 or before.st_ctime_ns != after.st_ctime_ns
            or not os.path.samestat(before, after) or not os.path.samestat(after, named)):
        raise ValueError("Input changed during verification")


def _read_bounded(path, *, limit, exact=None):
    with open_regular_input(path) as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > limit or (exact is not None and before.st_size != exact):
            raise ValueError("File size is outside the expected bounds")
        raw = stream.read(before.st_size + 1)
        _check_snapshot(path, stream, before)
        if len(raw) != before.st_size:
            raise ValueError("File length changed during verification")
        return raw


def _pinned_original(board):
    meta = json.loads((ROOT / "boards" / board / "board.yaml").read_bytes())
    published = json.loads((ROOT / "docs" / "CAPSULE_SIGNATURES.json").read_bytes())["boards"]
    if [row["board_slug"] for row in published] != list(BOARDS):
        raise ValueError("Published signature inventory is incomplete or out of order")
    pin = next(row for row in published if row["board_slug"] == board)
    base = meta["baseline"]
    board_identity = (meta["model"], base["version"], base["cap_sha256"])
    published_identity = (pin["model"], pin["version"], pin["cap_sha256"])
    if pin["cap_bytes"] not in PINNED_CAP_SIZES or board_identity != published_identity:
        raise ValueError("Board metadata disagrees with the published original")
    relative = Path(base["cap_path"])
    if relative.parent != Path("bios_raw", board) or relative.suffix.lower() != ".cap":
        raise ValueError("Original path is outside the exact board directory")
    raw = _read_bounded(ROOT / relative, limit=max(PINNED_CAP_SIZES), exact=pin["cap_bytes"])
    if measure_pinned_bytes(board, raw, meta) != pin:
        raise ValueError("Original signature measurements disagree with the published evidence")
    return raw, pin


def _header(prefix):
    def word(end):
        return struct.unpack_from("<I", prefix, end - 4)[0] if len(prefix) >= end else None

    return {
        "guid": str(UUID(bytes_le=prefix[:16])) if len(prefix) >= 16 else None,
        "header_size": word(20),
        "flags": word(24),
        "declared_image_size": word(28),
    }


def _compare(path, original, header_size):
    """Count positional mismatches in the overlap plus all missing or additional tail bytes."""
    with open_regular_input(path) as stream:
        before = os.fstat(stream.fileno())
        size = before.st_size
        changed = abs(size - len(original))
        digest = hashlib.sha256()
        prefix = bytearray()
        position = 0
        while position < size:
            block = stream.read(min(CHUNK_BYTES, size - position))
            if not block:
                raise ValueError("Candidate ended before its measured file size")
            digest.update(block)
            if len(prefix) < header_size:
                prefix.extend(block[:header_size - len(prefix)])
            expected = original[position:position + len(block)]
            overlap = block[:len(expected)]
            if overlap != expected:
                changed += sum(a != b for a, b in zip(overlap, expected))
            position += len(block)
        if stream.read(1):
            raise ValueError("Candidate exceeds its measured file size")
        _check_snapshot(path, stream, before)
    return size, digest.hexdigest(), changed, bytes(prefix)


def _profile_choices(board, path):
    # Use the same duplicate-key and numeric rules as the profile CLI, parsing the
    # bytes from our checked descriptor so a second open cannot substitute a file.
    profile = json.loads(_read_bounded(path, limit=CHUNK_BYTES).decode("utf-8-sig"),
                         object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    if (not isinstance(profile, dict) or profile.get("board_slug") != board
            or profile.get("schema_version") != 2 or profile.get("profile") != "poc-safe-func"):
        raise ValueError("Expected this board's version 2 functional PoC profile")
    plan = validate_profile(profile, root=ROOT)
    replay = replay_profile_settings(profile, root=ROOT)
    if replay["verified"] is not True:
        raise ValueError("Original raw menu choice replay is incomplete")
    settings = []
    for claim, setting in zip(replay["settings"], plan["settings"], strict=True):
        if (claim["module_sha256"], claim["question_offset"], claim["value_encoded"]) != (
                setting["module_sha256"], setting["module_offset"], setting["value_encoded"]):
            raise ValueError("Pinned menu evidence and the profile identify different settings")
        standard = setting["standard_default_encoded"]
        settings.append({
            "question": claim["prompt"], "available_choice": claim["option"],
            "reviewed_standard_default_matches_choice": (
                standard == claim["value_encoded"] if standard is not None else None),
        })
    return {
        "status": "ORIGINAL_RAW_OPTIONS_VERIFIED",
        "option_source": "DIGEST_PINNED_ORIGINAL_EXTRACTION",
        "standard_default_source": "REVIEWED_MAP_STANDARD_CLASS", "settings": settings,
    }


def verify(board, cap, profile=None):
    if board not in BOARDS:
        raise ValueError("Unknown board")
    original, pin = _pinned_original(board)
    original_header = _header(original[:28])
    header_size = original_header["header_size"]
    size, sha256, changed, prefix = _compare(cap, original, header_size)
    observed_header = _header(prefix)
    identical = changed == 0 and size == len(original) and sha256 == pin["cap_sha256"]
    report = {
        "schema_version": 1, "board_slug": board, "pinned_bios_version": pin["version"],
        "status": "IDENTICAL_TO_PINNED_ORIGINAL" if identical else "APPROVED_BASELINE_MISMATCH",
        "original": {
            "bytes": len(original), "sha256": pin["cap_sha256"], "header": original_header,
            "reference_header_span_sha256": hashlib.sha256(original[:header_size]).hexdigest(),
        },
        "candidate": {
            "bytes": size, "sha256": sha256, "header": observed_header,
            "reference_header_span_sha256": (
                hashlib.sha256(prefix).hexdigest() if len(prefix) == header_size else None),
        },
        "comparison": {
            "whole_image_identical": identical,
            "size_matches": size == len(original), "sha256_matches": sha256 == pin["cap_sha256"],
            "guid_matches": observed_header["guid"] == original_header["guid"],
            "header_size_matches": observed_header["header_size"] == header_size,
            "flags_match": observed_header["flags"] == original_header["flags"],
            "declared_image_size_matches_candidate": observed_header["declared_image_size"] == size,
            "first_2048_bytes_match": prefix[:2048] == original[:2048],
            "entire_original_header_matches": prefix == original[:header_size],
            "changed_bytes": changed,
            "protected_and_remaining_bytes": (
                "IDENTICAL_BY_WHOLE_FILE_COMPARISON" if identical else "NOT_ESTABLISHED"),
        },
        "authentication": {
            "original_payload_signature_replayed": True, "original_key_signature_replayed": True,
            "candidate_embedded_signatures": (
                "VERIFIED_BY_EXACT_IDENTITY" if identical else "NOT_REVALIDATED"),
            "independent_oem_trust_anchor": "NOT_ESTABLISHED",
        },
        "profile": {"status": "NOT_REQUESTED"},
        "hardware": {
            "effective_defaults": "UNVERIFIED_ON_HW", "actual_spi_readback": "UNVERIFIED_ON_HW",
            "boot": "UNVERIFIED_ON_HW", "update_channel_acceptance": "UNVERIFIED_ON_HW",
            "live_platform_protection": "UNVERIFIED_ON_HW",
            "hardware_writes_authorized": False,
        },
    }
    if profile is not None:
        if not identical:
            report["profile"] = {"status": "NOT_REPLAYED_FOR_DIFFERENT_IMAGE"}
        else:
            try:
                report["profile"] = _profile_choices(board, profile)
            except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
                # Keep the independently observed CAP result when optional evidence is missing.
                report["profile"] = {"status": "PROFILE_CHECK_INCOMPLETE", "reason": str(error)}
                report["status"] = "VERIFICATION_INCOMPLETE"
                return report, 2
    return report, 0 if identical else 1


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--board", required=True, choices=BOARDS)
    cli.add_argument("--cap", required=True, type=Path, help="local regular candidate file")
    cli.add_argument("--profile", type=Path, help="optional functional PoC to replay on an exact original")
    args = cli.parse_args(argv)
    try:
        report, code = verify(args.board, args.cap, args.profile)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        report, code = {"schema_version": 1, "board_slug": args.board,
                        "status": "VERIFICATION_INCOMPLETE", "reason": str(error)}, 2
    print(json.dumps(report, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
