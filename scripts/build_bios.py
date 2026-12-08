"""Verify a board, review its profile and record the outcome of the local build request."""

import argparse
import hashlib
import itertools
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from bios_patcher.output import local_output_path, output_directory, regular_input
from bios_patcher.evidence import replay_profile_settings
from bios_patcher.profiles import load_profile, validate_profile
from bios_patcher.roundtrip import verify_original
from scripts.board_inventory import BOARDS


def review(args):
    report = {
        "schema_version": 1,
        "board_slug": args.board,
        "profile": None,
        "profile_canonical_sha256": None,
        "bios_version": None,
        "input_sha256": None,
        "original_proof": None,
        "profile_review": None,
        "raw_ifr_evidence": None,
        "write_boundary": None,
        "status": "INPUT_REJECTED",
        "reason": None,
        "failed_check": None,
        "output_cap": None,
        "output_sha256": None,
        "changed_ffs": None,
        "changed_bytes": None,
        "changed_ranges": None,
        "cap_bytes_written": 0,
        "hardware": "UNVERIFIED_ON_HW",
    }
    check = "profile"
    try:
        profile = load_profile(regular_input(args.profile))
        if not isinstance(profile, dict) or profile.get("board_slug") != args.board:
            raise ValueError("Profile board_slug must exactly match --board")
        if type(profile.get("schema_version")) is not int or profile["schema_version"] != 2:
            raise ValueError("Build requests require a Wave 2 profile (schema_version=2)")
        plan = validate_profile(profile, root=ROOT, allow_unsafe_oc_defaults=args.allow_unsafe_oc_defaults,
                                risk_statement=args.risk_statement)
        if (plan["board_slug"] != args.board or plan["mode"] != "review-only"
                or plan["baseline"] != profile["bios_version"]):
            raise ValueError("Profile review identity does not match the request")
        canonical = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                               allow_nan=False).encode("utf-8")
        report["profile_canonical_sha256"] = hashlib.sha256(canonical).hexdigest()
        report["profile"] = profile["profile"]
        report["bios_version"] = profile["bios_version"]
        # A local-date suggestion for a possible future filename is not an output of this build.
        report["profile_review"] = {key: value for key, value in plan.items() if key != "proposed_stem"}

        check = "pinned_original"
        original = verify_original(args.board, regular_input(args.base_cap), root=ROOT)
        if (original["verified"] is not True or original["board_slug"] != args.board
                or original["version"] != profile["bios_version"]
                or original["cap_sha256"] != profile["cap_sha256"]):
            raise ValueError("Verified OEM bytes and reviewed profile have different pins")
        report["original_proof"] = original
        report["input_sha256"] = original["cap_sha256"]

        if profile["profile"] == "poc-safe-func" and profile["settings"]:
            check = "raw_ifr_evidence"
            replay = replay_profile_settings(profile, root=ROOT)
            if replay.get("verified") is not True:
                raise ValueError("Raw IFR question and option verification is incomplete")
            report["raw_ifr_evidence"] = replay

        check = "write_boundary"
        identity = json.loads((ROOT / "boards" / args.board / "board.yaml").read_text(encoding="utf-8"))
        if (identity["board_slug"] != args.board or identity["model"] != BOARDS[args.board][0]
                or identity["baseline"]["cap_sha256"] != original["cap_sha256"]
                or identity["baseline"]["version"] != original["version"]):
            raise ValueError("Board write-boundary record does not match the verified original")
        boundary = identity.get("wave2_boundary")
        if (not isinstance(boundary, dict) or boundary.get("custom_build_allowed") is not False
                or boundary.get("report") != f"work/{args.board}/reports/W2_write_boundary.json"
                or not boundary.get("fv_main_verdict") or not boundary.get("nvram_verdict")):
            raise ValueError("Board has no matching reviewed write-boundary record in this release")
        report["write_boundary"] = boundary
        report["status"] = "NO_AUTHORIZED_BUILD"
        report["reason"] = (
            "The original and profile were verified. This release has no approved route "
            "for producing a changed OEM capsule for this board and version."
        )
        return report, 3
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        if check == "raw_ifr_evidence":
            report["status"] = "RAW_IFR_UNAVAILABLE" if isinstance(error, FileNotFoundError) else "RAW_IFR_REJECTED"
        elif check == "write_boundary":
            report["status"] = "BOUNDARY_REJECTED"
        report["failed_check"] = check
        report["reason"] = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
        return report, 2


def save_report(out_dir, board, report):
    data = (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    base = out_dir / board
    for number in itertools.count(1):
        folder = base if number == 1 else base / f"run-{number:04d}"
        with output_directory(ROOT, folder) as directory:
            if directory.regular_exists("diff_report.json"):
                continue
            with directory.temporary() as (tmp_name, stream):
                stream.write(data)
                try:
                    directory.publish(tmp_name, stream, "diff_report.json")
                except FileExistsError:
                    continue  # A concurrent request published its complete report first.
            return (folder / "diff_report.json").relative_to(ROOT).as_posix()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--board", choices=BOARDS, required=True)
    parser.add_argument("--profile", type=Path, required=True, help="Pinned JSON-compatible YAML profile.")
    parser.add_argument("--base-cap", type=Path, required=True, help="Exact OEM CAP to verify.")
    parser.add_argument("--out-dir", type=Path, required=True,
                        help="Report root under this checkout's out/ or .tmp-codex/tmp/.")
    parser.add_argument("--allow-unsafe-oc-defaults", action="store_true",
                        help="Request review of unsafe OC defaults with a risk statement.")
    parser.add_argument("--risk-statement", help="Written acknowledgement for unsafe OC review.")
    args = parser.parse_args(argv)
    try:
        out_dir = local_output_path(ROOT, args.out_dir)
        report, code = review(args)
        report_path = save_report(out_dir, args.board, report)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "REPORT_FAILED", "reason": str(error),
                          "diff_report": None, "output_cap": None}), file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "reason": report["reason"], "diff_report": report_path,
                      "changed_ffs": None, "changed_bytes": None, "output_sha256": None}, ensure_ascii=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
