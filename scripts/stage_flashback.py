"""Stage one pinned OEM CAP or a local target/recovery pair under the verified FlashBack name."""

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from bios_patcher.output import local_output_path, open_regular_input, output_directory, regular_input
from bios_patcher.roundtrip import verify_original
from scripts.board_inventory import BOARDS
from scripts.inspect_capsule import APTIO_SIGNED, guid
from scripts.verify_baselines import digest_stream


HELD_BOARD = "asus-pro-ws-trx50-sage-wifi-a"
HELD_MESSAGE = "HOLD_SHORT_NAME_CONFLICT for TRX50-SAGE WIFI A 0705. No authorized FlashBack name is recorded."


def approved_name(board):
    if board == HELD_BOARD:
        raise ValueError(HELD_MESSAGE)
    if board not in BOARDS:
        raise ValueError("Unknown board")
    identity = json.loads((ROOT / "boards" / board / "board.yaml").read_text(encoding="utf-8"))
    name = identity["flashback_name"]
    if name is None:
        raise ValueError("No authorized FlashBack name for this board")
    if (identity["board_slug"] != board or identity["model"] != BOARDS[board][0]
            or identity["automatic_flashback_rename_allowed"] is not True
            or identity["flashback_conflict"] is not None
            or not isinstance(name, str) or not re.fullmatch(r"[A-Z0-9_]{1,8}\.CAP", name)):
        raise ValueError("Board record does not authorize a FlashBack name")

    channels = json.loads((ROOT / "docs" / "FLASH_CHANNELS.json").read_text(encoding="utf-8"))
    matches = [item for item in channels["boards"] if item["board_slug"] == board]
    if len(matches) != 1:
        raise ValueError("FlashBack allowlist has no unique record for this board")
    item = matches[0]
    record = item["flashback"]
    base = identity["baseline"]
    if (item["model"] != identity["model"] or item["baseline"]["version"] != base["version"]
            or item["baseline"]["cap_sha256"] != base["cap_sha256"]
            or record["automatic_rename_allowed"] is not True or record["conflict"] is not None
            or record["status"] != "VERIFIED_OEM_NAME"
            or any(record[key] != name for key in ("short_name", "release_note_name", "cap_name_record"))
            or item["channels"]["usb_bios_flashback"]["baseline_gate"] != "OEM_MATCHED_MEDIA"):
        raise ValueError("OEM model, version, digest or short-name evidence disagrees")
    offsets = record["cap_record_offsets"]
    if not isinstance(offsets, list) or not offsets or not all(
            isinstance(value, str) and re.fullmatch(r"0x[0-9A-Fa-f]{1,16}", value) for value in offsets):
        raise ValueError("Missing embedded short-name evidence")
    return name, base, [int(value, 16) for value in offsets]


def verify_sidecar(path, cap, pinned_hash):
    if cap.suffix.lower() != ".cap" or "\r" in cap.name or "\n" in cap.name:
        raise ValueError("Supply a CAP with a single-line filename")
    expected = (pinned_hash + "  " + cap.name).encode("utf-8")
    with open_regular_input(path) as stream:
        content = stream.read(len(expected) + 6)
    content = content.removeprefix(b"\xef\xbb\xbf")
    if content not in (expected, expected + b"\n", expected + b"\r\n"):
        raise ValueError("Checksum file must have exactly the pinned lowercase SHA-256, two spaces and the CAP filename")


def verify_copy(stream, proof, name, offsets, original_header=None):
    if os.fstat(stream.fileno()).st_size != proof["cap_bytes"]:
        raise ValueError("Staged byte count does not match the verified original")
    stream.seek(0)
    prefix = stream.read(28)
    if len(prefix) != 28 or guid(prefix, 0) != APTIO_SIGNED:
        raise ValueError("CAP has no matching signed Aptio capsule GUID")
    header_size, flags, declared_total = struct.unpack_from("<III", prefix, 16)
    if (proof["payload_cap_range"] != [header_size, declared_total]
            or flags != proof["capsule_flags"] or declared_total != proof["cap_bytes"]
            or not len(prefix) <= header_size <= declared_total):
        raise ValueError("Declared CAP header size, flags or image length disagrees with the pinned envelope")
    stream.seek(0)
    header = stream.read(header_size)
    if len(header) != header_size:
        raise ValueError("Original CAP header is truncated")
    if original_header is not None and header != original_header:
        raise ValueError("Staged CAP header differs from the entire verified original header")
    stream.seek(0)
    if digest_stream(stream) != proof["cap_sha256"]:
        raise ValueError("Staged bytes do not match the verified original")
    # These fields, indexed in FLASH_CHANNELS.json, are used by the OEM Renamer.
    for offset in offsets:
        if not 0x91 <= offset <= proof["cap_bytes"] - 12:
            raise ValueError("Embedded FlashBack name coordinate is out of range")
        stream.seek(offset - 0x91)
        if stream.read(9) != b"$BOOTEFI$":
            raise ValueError("Embedded FlashBack name record is missing")
        stream.seek(offset)
        if stream.read(12).split(b"\0", 1)[0] != name.encode("ascii"):
            raise ValueError("Embedded FlashBack name does not match the allowlist")
    return header


def copy_original(cap, output, expected_size):
    with open_regular_input(cap) as source:
        remaining = expected_size
        while remaining:
            chunk = source.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("Input CAP was truncated during copy")
            output.write(chunk)
            remaining -= len(chunk)
        if source.read(1):
            raise ValueError("Input CAP grew during copy")
    output.flush()


def verify_input(board, cap, sidecar, base):
    cap = regular_input(cap)
    verify_sidecar(sidecar or cap.with_suffix(".sha256"), cap, base["cap_sha256"])
    proof = verify_original(board, cap, root=ROOT)
    if (proof["verified"] is not True or proof["board_slug"] != board
            or proof["cap_sha256"] != base["cap_sha256"] or proof["version"] != base["version"]
            or type(proof["cap_bytes"]) is not int or proof["cap_bytes"] <= 0
            or proof["payload_signature"]["verified"] is not True
            or proof["key_signature"]["verified"] is not True):
        raise ValueError("Input did not pass the pinned OEM original verification")
    return cap, proof


def stage_single(board, cap, sidecar, destination, name, base, offsets):
    cap, proof = verify_input(board, cap, sidecar, base)
    with output_directory(ROOT, destination) as directory, directory.staging_lock():
        if any(entry != name for entry in directory.names() if entry.rstrip(" .").lower().endswith(".cap")):
            raise ValueError("Staging directory contains another CAP or a conflicting spelling")
        created = None
        if not directory.regular_exists(name):
            with directory.temporary() as (tmp_name, stream):
                copy_original(cap, stream, proof["cap_bytes"])
                verify_copy(stream, proof, name, offsets)
                created = directory.publish(tmp_name, stream, name)
        try:
            with directory.open_read(name) as final:
                verify_copy(final, proof, name, offsets)
        except BaseException:
            if created is not None:
                directory.discard_if_same(name, created)
            raise

    return {
        "status": "STAGED_OEM_ORIGINAL" if created is not None else "ALREADY_STAGED",
        "board_slug": board,
        "bios_version": proof["version"],
        "flashback_name": name,
        "staged_file": (destination / name).relative_to(ROOT).as_posix(),
        "staged_bytes": proof["cap_bytes"],
        "staged_sha256": proof["cap_sha256"],
        "sidecar_verified": True,
        "original_signatures_verified": True,
        "hardware": "UNVERIFIED_ON_HW",
    }


def check_pair(directory, manifest_bytes, proofs, headers, source_ids, name, offsets):
    if set(directory.names()) != {"A", "B", "manifest.json"}:
        raise ValueError("A paired run must contain exactly A, B and manifest.json")
    with directory.open_read("manifest.json") as stream:
        if stream.read(len(manifest_bytes) + 1) != manifest_bytes:
            raise ValueError("Existing pair manifest differs from the verified inputs")
    identities = set(source_ids)
    for slot in ("A", "B"):
        with directory.child(slot) as drive:
            if drive.names() != [name]:
                raise ValueError(f"Media {slot} must contain only the exact authorized filename")
            with drive.open_read(name) as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if identity in identities or info.st_nlink != 1:
                    raise ValueError("Target and recovery must be independent files copied from the inputs")
                identities.add(identity)
                verify_copy(stream, proofs[slot], name, offsets, headers[slot])


def stage_pair(board, inputs, destination, name, base, offsets):
    allowed = [ROOT / "out"]
    if os.environ.get("BIOS_TEST_LOCAL_OEM") == "1":
        allowed.append(ROOT / ".tmp-codex" / "tmp")
    if not any(path in destination.parents for path in allowed):
        raise ValueError("Choose a run directory below the checkout's out/ for paired staging")

    sources, proofs, headers, media = {}, {}, {}, {}
    source_ids = set()
    for slot, role, cap, sidecar in inputs:
        cap, proof = verify_input(board, cap, sidecar, base)
        with open_regular_input(cap) as stream:
            header = verify_copy(stream, proof, name, offsets)
            info = os.fstat(stream.fileno())
            source_ids.add((info.st_dev, info.st_ino))
        sources[slot], proofs[slot], headers[slot] = cap, proof, header
        media[slot] = {
            "role": role, "input_name": cap.name, "sidecar_name": Path(sidecar).name,
            "staged_file": f"{slot}/{name}", "cap_bytes": proof["cap_bytes"],
            "cap_sha256": proof["cap_sha256"], "capsule_guid": guid(header, 0),
            "header_size": len(header), "header_sha256": hashlib.sha256(header).hexdigest(),
            "declared_image_size": struct.unpack_from("<I", header, 24)[0], "sidecar_verified": True,
            "payload_signature_verified": proof["payload_signature"]["verified"],
            "key_signature_verified": proof["key_signature"]["verified"],
        }

    manifest = {
        "schema_version": 1, "board_slug": board, "bios_version": base["version"],
        "flashback_name": name, "media": media, "hardware": "UNVERIFIED_ON_HW",
        "media_plan": {"separate_devices": 2, "partition_style": "MBR", "filesystem": "FAT32",
                       "scope": "Operator media plan. This command writes local checkout files."},
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    status = "ALREADY_STAGED_PAIR"
    with output_directory(ROOT, destination.parent) as parent:
        if not parent.exists(destination.name):
            with parent.temporary_tree() as (tmp, info, created):
                with parent.child(tmp, info) as pending:
                    for slot, source in sources.items():
                        files = {}
                        slot_info = pending.make_directory(slot)
                        created[slot] = (slot_info, files)
                        with pending.child(slot, slot_info) as drive:
                            with drive.temporary() as (part, stream):
                                copy_original(source, stream, media[slot]["cap_bytes"])
                                verify_copy(stream, proofs[slot], name, offsets, headers[slot])
                                files[name] = (os.fstat(stream.fileno()), None)
                                drive.publish(part, stream, name)
                    with pending.temporary() as (part, stream):
                        stream.write(manifest_bytes)
                        created["manifest.json"] = (os.fstat(stream.fileno()), None)
                        pending.publish(part, stream, "manifest.json")
                    check_pair(pending, manifest_bytes, proofs, headers, source_ids, name, offsets)
                try:
                    parent.publish_directory(tmp, info, destination.name)
                    status = "STAGED_OEM_PAIR"
                except FileExistsError:
                    # A concurrent run may already have published. Verify its complete tree.
                    pass
        if status == "ALREADY_STAGED_PAIR":
            if destination.name not in parent.names():
                raise ValueError("Existing run uses a conflicting spelling")
            with parent.child(destination.name) as published:
                check_pair(published, manifest_bytes, proofs, headers, source_ids, name, offsets)
    return {**manifest, "status": status,
            "manifest": (destination / "manifest.json").relative_to(ROOT).as_posix()}


def stage(board, cap, sidecar, out_dir, *, recovery_cap=None, recovery_sha256=None):
    # A-0705 must be held before inspecting flags, inputs, output paths or previous runs.
    name, base, offsets = approved_name(board)
    destination = local_output_path(ROOT, out_dir)
    if recovery_cap is None and recovery_sha256 is None:
        return stage_single(board, cap, sidecar, destination, name, base, offsets)
    if sidecar is None or recovery_cap is None or recovery_sha256 is None:
        raise ValueError("Paired staging requires --sha256, --recovery-cap and --recovery-sha256")
    inputs = (("A", "target", cap, sidecar), ("B", "recovery", recovery_cap, recovery_sha256))
    return stage_pair(board, inputs, destination, name, base, offsets)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--board", choices=BOARDS, required=True)
    parser.add_argument("--cap", type=Path, required=True, help="Exact pinned OEM CAP.")
    parser.add_argument("--sha256", type=Path, metavar="FILE",
                        help="Target filename-bound checksum. In single mode, defaults to the CAP stem with .sha256.")
    parser.add_argument("--recovery-cap", type=Path, metavar="CAP",
                        help="Prepare A (target) and B (recovery) together using two verified pinned OEM CAPs.")
    parser.add_argument("--recovery-sha256", type=Path, metavar="FILE",
                        help="Recovery filename-bound checksum. Both sidecar flags are required for a pair.")
    parser.add_argument("--out-dir", type=Path, required=True,
                        help="Local staging folder. For a pair, choose a new run below the checkout's out/.")
    args = parser.parse_args(argv)
    try:
        receipt = stage(args.board, args.cap, args.sha256, args.out_dir,
                        recovery_cap=args.recovery_cap, recovery_sha256=args.recovery_sha256)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        print(json.dumps({"board_slug": args.board, "status": "STAGING_REFUSED",
                          "reason": str(error)}, ensure_ascii=True), file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
