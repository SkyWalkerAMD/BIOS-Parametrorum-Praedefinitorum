"""Verify Wave 2 board decisions and both profiles per exact OEM version."""

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from bios_patcher.evidence import replay_profile_settings
from bios_patcher.profiles import load_profile, validate_profile
from scripts.board_inventory import BOARDS
from scripts.check_map_links import validate as validate_map_links


def check_deployment(identity, signature, local_evidence):
    board = identity["board_slug"]
    item = identity["flashback_project"]
    cap = item["original_capsule"]
    base = identity["baseline"]
    size, total = signature["payload_cap_range"]
    if (item["target_channel"] != "USB BIOS FlashBack" or item["official_short_name"] != identity["flashback_name"]
            or item["automatic_oem_staging_allowed"] != identity["automatic_flashback_rename_allowed"]
            or item["custom_image_hardware_acceptance"] != "UNVERIFIED_ON_HW"
            or item["configuration_plan_mode"] != "READ_ONLY"
            or cap["cap_sha256"] != base["cap_sha256"] or cap["header_size_bytes"] != size
            or cap["image_size_bytes"] != total or cap["secondary_signed_object"] != signature["key_signature"]["message_kind"]):
        raise ValueError(f"FlashBack identity or original capsule geometry differs: {board}")
    if local_evidence:
        with (ROOT / base["cap_path"]).open("rb") as stream:
            header = stream.read(size)
            length = stream.seek(0, 2)
        if (len(header) != size or length != total or struct.unpack_from("<I", header, 16)[0] != size
                or struct.unpack_from("<I", header, 24)[0] != length
                or str(uuid.UUID(bytes_le=header[:16])) != cap["capsule_guid"]
                or hashlib.sha256(header).hexdigest() != cap["header_sha256"]
                or hashlib.sha256(header[:2048]).hexdigest() != cap["prefix_2048_sha256"]):
            raise ValueError(f"Original complete header/length verification failed: {board}")


def review(local_evidence=False):
    validate_map_links(ROOT)
    published = json.loads((ROOT / "docs/CAPSULE_SIGNATURES.json").read_bytes())["boards"]
    signatures = {row["board_slug"]: row for row in published}
    summary = json.loads((ROOT / "docs/WAVE2_RESULTS.json").read_bytes())
    rows = {row["board_slug"]: row for row in summary["boards"]}
    if len(summary["boards"]) != len(BOARDS) or rows.keys() != BOARDS.keys():
        raise ValueError("Wave 2 summary board coverage differs from the inventory")
    results = {}
    objects = {"FV_MAIN", "Setup", "AMITSE", "AmdCbsForm", "StdDefaults", "MfgDefaults", "FV_NVRAM"}
    for slug in BOARDS:
        directory = ROOT / "boards" / slug
        identity = json.loads((directory / "board.yaml").read_bytes())
        check_deployment(identity, signatures[slug], local_evidence)
        decision = identity["wave2_boundary"]
        row = rows[slug]
        if (row["oem_cap_sha256"] != identity["baseline"]["cap_sha256"] or row["oem_flashback_name"] != identity["flashback_name"]
                or row["declared_header_bytes"] != identity["flashback_project"]["original_capsule"]["header_size_bytes"]
                or row["objects"] != decision["objects"] or row["modified_capsule_signature"] is not None
                or row["output_sha256"] is not None or row["changed_bytes"] is not None):
            raise ValueError(f"Published artifact or boundary summary differs: {slug}")
        if (set(decision["objects"]) != objects or any(not decision["objects"][key] for key in objects)
                or decision["fv_main_verdict"] not in {"FV_MAIN_OUTSIDE_IBB", "FV_MAIN_INSIDE_IBB", "NEEDS_HW_CHECK"}
                or decision["nvram_verdict"] not in {"NVRAM_OUTSIDE_IBB", "NVRAM_INSIDE_IBB", "NEEDS_HW_CHECK"}
                or decision["hardware"] != "UNVERIFIED_ON_HW" or decision["custom_build_allowed"] is not False):
            raise ValueError(f"Incomplete or unsupported Wave 2 decision for {slug}")
        for name in ("poc-safe-func", "oc-template"):
            profile = load_profile(directory / "profiles" / (name + ".yaml"))
            if profile["profile"] != name or profile["board_slug"] != slug:
                raise ValueError(f"Wrong profile identity: {slug}/{name}")
            validate_profile(profile, root=ROOT)
            if name == "poc-safe-func":
                if len(profile["settings"]) != 2:
                    raise ValueError(f"Expected two functional settings: {slug}")
                if local_evidence:
                    replay_profile_settings(profile, root=ROOT)
            elif len(profile["categories"]) != 9 or profile["settings"] or any(c["enabled"] for c in profile["categories"]):
                raise ValueError(f"Expected a disabled nine-category template: {slug}")
        results[slug] = {"profiles": 2, "settings": 2, "template_categories": 9, "raw_replayed": local_evidence}
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--local-evidence", action="store_true")
    try:
        result = review(cli.parse_args().local_evidence)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    print(json.dumps(result, indent=2))
