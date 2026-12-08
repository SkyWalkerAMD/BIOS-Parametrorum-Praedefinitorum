"""Adversarial checks at the Wave 2 CLI and read-only inspection boundaries."""

import copy
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import stage_flashback
from scripts.board_inventory import BOARDS
from src.bios_patcher.defaults import classify_range, encode_fixture, inspect_ffs_file, inspect_firmware_volume
from src.bios_patcher.relocate import analyze_str5_conflicts, relocate_setting
from src.bios_patcher.roundtrip import verify_fixture_roundtrip, verify_original


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / ".tmp-codex" / "tmp"
HERO = "asus-rog-maximus-z790-hero"
ACE = "asus-pro-ws-w790-ace"
TRX_A = "asus-pro-ws-trx50-sage-wifi-a"
STR5 = ("asus-pro-ws-wrx90e-sage-se", "asus-pro-ws-trx50-sage-wifi", TRX_A)
RISK = ("--allow-unsafe-oc-defaults", "--risk-statement",
        "I acknowledge the risk of instability and data loss for this static review.")

# A fixed 128-byte checksum vector. The sole FFS entry is raw text. Its leading
# marker also occupies the FV zero-vector field. The vector ends after the text.
CHECKSUM_VECTOR = (
    b"NONFLASHABLE-RT!"
    + bytes.fromhex("78e58c8c3d8a1c4f9935896185c32dd3 8000000000000000 5f465648 00000000"
                    " 480088da00000002 0100000080000000 0000000000000000")
    + b"MOCK-RAW-FILE-ID" + bytes.fromhex("3f74014038000007")
    + b"NONFLASHABLE FILE CHECKSUM ONLY\n"
)


def read_json(path):
    return json.loads(path.read_bytes())


def select(row, value):
    return {"module_sha256": row["module_sha256"], "module_offset": row["module_offset"], "value_encoded": value}


def template(slug, category, settings):
    profile = read_json(ROOT / "boards" / slug / "profiles/oc-template.yaml")
    next(item for item in profile["categories"] if item["id"] == category)["enabled"] = True
    profile["settings"] = settings
    return profile


def reviewed_map(slug):
    return read_json(ROOT / "boards" / slug / "maps/verified.json")


def common_header_prefix(pin):
    # These 28 bytes contain only the public capsule GUID and three scalar fields.
    return bytes.fromhex("8ba63c4a2377fb48803d578cc1fec44d") + struct.pack(
        "<III", pin["payload_cap_range"][0], pin["capsule_flags"], pin["cap_bytes"])


def drift_map(cap_pin, *rows):
    return {"board_slug": "nonflashable-menu-fixture", "cap_sha256": cap_pin * 64, "records": list(rows)}


def menu_index(doc):
    entries = []
    for row in doc["records"]:
        steps = [{"formset_guid": row["formset_guid"], "form_title": "Fixture root", "via": None},
                 {"formset_guid": row["formset_guid"], "form_title": row["form_title"], "via": "Fixture controls"}]
        entries.append({"module_sha256": row["module_sha256"], "module_offset": row["module_offset"],
                        "complete": True, "path": steps, "evidence": "fixed semantic fixture", "conditions": []})
    return {"board_slug": doc["board_slug"], "cap_sha256": doc["cap_sha256"], "entries": entries}


class ReadOnlyMutations(unittest.TestCase):
    def test_protected_byte_sentinels(self):
        kinds = ("IFD", "ME", "GBE", "PSP", "KM", "BPM", "IBB", "ACM", "PFAT", "PSB", "OTHER_PROTECTED")
        fields = {kind.lower(): 0 for kind in kinds}
        original = encode_fixture(fields)
        for kind in kinds:
            with self.subTest(family=kind):
                name = kind.lower()
                # These offsets are inside the printable fixture's named value rows.
                pos = original.index(name.encode().ljust(32)) + 32 + 7
                self.assertEqual(original[pos:pos + 1], b"0")
                trial = original[:pos] + b"1" + original[pos + 1:]
                span = [(pos, b"0", b"1")]
                control = verify_fixture_roundtrip(original, trial, expected={name: 1}, spans=span)
                self.assertEqual(control["changed_bytes"], 1)
                self.assertFalse(control["oem_poc"])
                self.assertIsNone(control["output_sha256"])
                with self.assertRaisesRegex(ValueError, "overlaps a protected range"):
                    verify_fixture_roundtrip(original, trial, expected={name: 1}, spans=span,
                                             protected_ranges=[(pos, pos + 1)])
                region = {"kind": kind, "start": pos, "end": pos + 1}
                signature = {"kind": "OEM_SIGNED", "start": pos, "end": pos + 2}
                for regions, signed in (([region], None), ([region, signature], True)):
                    result = classify_range(pos, 1, protected_ranges=regions, authorized=True)
                    self.assertEqual((result["status"], result["protected_kinds"]), ("PROTECTED_RANGE", [kind]))
                    self.assertIs(result["oem_signature_overlap"], signed)
                    self.assertFalse(result["authorization_verified"])
                    self.assertFalse(result["write_allowed"])
                next_byte = classify_range(pos + 1, 1, protected_ranges=[region, signature], authorized=True)
                self.assertEqual((next_byte["status"], next_byte["protected_kinds"]), ("OEM_SIGNED", []))
                self.assertFalse(next_byte["write_allowed"])
        unknown = classify_range(0, 1, authorized=True)
        self.assertEqual(unknown["status"], "UNKNOWN_COVERAGE")
        self.assertFalse(unknown["write_allowed"])

    def test_published_stock_signatures_preserve_device_uncertainty(self):
        pins = read_json(ROOT / "docs/CAPSULE_SIGNATURES.json")["boards"]
        self.assertCountEqual([row["board_slug"] for row in pins], BOARDS)
        for row in pins:
            slug = row["board_slug"]
            with self.subTest(board=slug):
                board = read_json(ROOT / "boards" / slug / "board.yaml")
                self.assertEqual((row["version"], row["cap_sha256"]),
                                 (board["baseline"]["version"], board["baseline"]["cap_sha256"]))
                self.assertTrue(row["payload_signature"]["verified"] and row["key_signature"]["verified"])
                self.assertIsNone(row["independent_oem_trust_anchor"])
                self.assertEqual(row["hardware_acceptance"], "UNVERIFIED_ON_HW")
                boundary = board["wave2_boundary"]
                self.assertIs(boundary["custom_build_allowed"], False)
                self.assertEqual(boundary["hardware"], "UNVERIFIED_ON_HW")
                if slug in STR5:
                    self.assertEqual((boundary["fv_main_verdict"], boundary["nvram_verdict"]),
                                     ("NEEDS_HW_CHECK", "NEEDS_HW_CHECK"))

    @unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1", "requires the nine local pinned originals")
    def test_authentic_originals_match_prefixes_and_both_signatures(self):
        for pin in read_json(ROOT / "docs/CAPSULE_SIGNATURES.json")["boards"]:
            slug = pin["board_slug"]
            with self.subTest(board=slug):
                info = read_json(ROOT / "boards" / slug / "board.yaml")
                path = ROOT / info["baseline"]["cap_path"]
                with path.open("rb") as source:
                    prefix = source.read(28)
                self.assertEqual(prefix, common_header_prefix(pin))
                self.assertEqual(int.from_bytes(prefix[16:20], "little"), 4096)
                actual = verify_original(slug, path, root=ROOT)
                self.assertEqual(actual["cap_sha256"], pin["cap_sha256"])
                self.assertTrue(actual["verified"])
                self.assertTrue(actual["payload_signature"]["verified"] and actual["key_signature"]["verified"])
                self.assertIsNone(actual["independent_oem_trust_anchor"])
                self.assertEqual(actual["hardware_acceptance"], "UNVERIFIED_ON_HW")
                self.assertIsNone(actual["output_sha256"])
                self.assertIsNone(actual["changed_bytes"])

    def test_semantic_drift_with_stale_coordinate_and_ambiguous_peers(self):
        source = {
            "module_sha256": "1" * 64, "source_sha256": "2" * 64, "module_offset": 333,
            "ffs_guid": "11111111-1111-4111-8111-111111111111",
            "formset_guid": "22222222-2222-4222-8222-222222222222",
            "form_id": 5, "form_title": "Fixture policy", "kind": "CheckBox", "prompt": "Demo flag",
            "question_id": 9, "prompt_token": 16, "store_id": 3, "byte_offset": 2,
            "store": {"kind": "VarStore", "guid": "33333333-3333-4333-8333-333333333333",
                      "name": "FixtureStore", "size": 24},
            "width_bytes": 1, "bit_scope": False, "within_declared_store": True,
            "callback_flag": False, "conditions": [],
        }
        moved = {**source, "module_sha256": "3" * 64, "source_sha256": "4" * 64, "module_offset": 729,
                 "form_id": 63, "question_id": 51, "prompt_token": 12, "store_id": 8, "byte_offset": 17}
        decoy = {**moved, "module_offset": source["module_offset"], "prompt": "Unrelated checkbox"}
        old, new = drift_map("a", source), drift_map("b", decoy, moved)
        wanted = select(source, 1)
        original_inputs = copy.deepcopy((old, new, wanted))
        match = relocate_setting(old, new, wanted, source_paths=menu_index(old), target_paths=menu_index(new))
        self.assertEqual(match["status"], "UNIQUE_STATIC")
        self.assertEqual(match["target"], {"module_sha256": moved["module_sha256"], "module_offset": 729})
        self.assertEqual(match["target_value_encoded"], 1)
        self.assertEqual(match["decision"], "HOLD_FOR_REVIEW")
        for side in ("source", "target", "missing route"):
            with self.subTest(competitor=side):
                first, second = copy.deepcopy(old), copy.deepcopy(new)
                doc, twin = (first, source) if side == "source" else (second, moved)
                doc["records"].append({**twin, "module_offset": 880})
                target_paths = menu_index(new if side == "missing route" else second)
                result = relocate_setting(first, second, wanted, source_paths=menu_index(first),
                                          target_paths=target_paths)
                self.assertEqual(result["status"], "UNRESOLVED" if side == "missing route" else "AMBIGUOUS")
                self.assertIsNone(result["target"])
                self.assertIsNone(result["target_value_encoded"])
        self.assertEqual((old, new, wanted), original_inputs)

    def test_corrupt_fv_header_ffs_header_and_file_body(self):
        self.assertEqual(len(CHECKSUM_VECTOR), 128)
        volume = inspect_firmware_volume(CHECKSUM_VECTOR)
        self.assertTrue(volume["header_checksum_valid"])
        self.assertEqual(volume["first_file_offset"], 72)
        file = inspect_ffs_file(CHECKSUM_VECTOR, volume_offset=0, file_offset=72)
        self.assertEqual((file["file_type"], file["file_checksum_kind"]), (1, "SUM8"))
        self.assertTrue(file["header_checksum_valid"] and file["file_checksum_valid"])
        for index, layer in ((50, "fv_header"), (72 + 16, "ffs_header"), (127, "ffs_data")):
            with self.subTest(layer=layer):
                trial = bytearray(CHECKSUM_VECTOR)
                trial[index] ^= 1
                trial = bytes(trial)
                self.assertEqual(inspect_firmware_volume(trial)["header_checksum_valid"], layer != "fv_header")
                if layer == "fv_header":
                    with self.assertRaisesRegex(ValueError, "intact FFS2/FFS3"):
                        inspect_ffs_file(trial, volume_offset=0, file_offset=72)
                else:
                    measured = inspect_ffs_file(trial, volume_offset=0, file_offset=72)
                    self.assertEqual(measured["header_checksum_valid"], layer != "ffs_header")
                    self.assertEqual(measured["file_checksum_valid"], layer != "ffs_data")
        # Second fixed vector for the checksum mode used in the nine stock images.
        fixed = CHECKSUM_VECTOR[:88] + bytes.fromhex("7faa0100") + CHECKSUM_VECTOR[92:]
        for value, valid in ((0xaa, True), (0xab, False)):
            with self.subTest(fixed_marker=value):
                trial = fixed[:89] + bytes([value]) + fixed[90:]
                measured = inspect_ffs_file(trial, volume_offset=0, file_offset=72)
                self.assertTrue(measured["header_checksum_valid"])
                self.assertEqual((measured["file_checksum_kind"], measured["file_checksum_valid"]), ("FIXED_AA", valid))


class CommandMutations(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="w2-mutations-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.addCleanup(self.check_outputs)

    def check_outputs(self):
        outputs = self.tmp / "reports"
        for path in outputs.rglob("*"):
            if path.is_file():
                self.assertEqual(path.name, "diff_report.json")
        self.assertFalse((self.tmp / "stage").exists())

    def cli(self, script, args, expected):
        argv = ["-B", str(ROOT / "scripts" / script), *map(str, args)]
        env = dict(os.environ, TEMP=str(SCRATCH), TMP=str(SCRATCH), TMPDIR=str(SCRATCH),
                   PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        command = [sys.executable, *argv]
        if os.name == "nt":
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            env.update(W2_TEST_PYTHON=sys.executable, W2_TEST_ARGV=json.dumps(argv))
            command = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                       "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; "
                       "if ($PSVersionTable.PSVersion.Major -ne 5 -or $PSVersionTable.PSVersion.Minor -ne 1) "
                       "{ throw 'Windows PowerShell 5.1 required' }; "
                       "$nativeArgs = ConvertFrom-Json $env:W2_TEST_ARGV; "
                       "& $env:W2_TEST_PYTHON @nativeArgs; exit $LASTEXITCODE"]
        proc = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return json.loads(proc.stdout or proc.stderr)

    def build(self, profile, cap, options=(), code=2):
        slug = profile["board_slug"]
        path = self.tmp / "input.yaml"
        path.write_bytes(json.dumps(profile).encode("utf-8"))
        out = self.tmp / "reports"
        result = self.cli("build_bios.py", ["--board", slug, "--profile", path, "--base-cap", cap,
                                           "--out-dir", out, *options], code)
        report_path = (ROOT / result["diff_report"]).resolve()
        self.assertTrue(report_path.is_relative_to((out / slug).resolve()))
        report = read_json(report_path)
        self.assertEqual(report["status"], result["status"])
        self.assertEqual(report["cap_bytes_written"], 0)
        for key in ("changed_bytes", "changed_ffs", "changed_ranges", "output_sha256", "output_cap"):
            self.assertIsNone(report[key])
        return report

    def voltage_intent(self):
        rows = reviewed_map(ACE)["records"]
        row, = [r for r in rows if r["prompt"] == "Core Voltage Override" and r["module_offset"] == 259582]
        return template(ACE, "vcore", [select(row, row["min_encoded"] + 1)])

    def test_unsafe_default_needs_flag_and_written_statement_before_base_access(self):
        profile = self.voltage_intent()
        absent = self.tmp / "unavailable.CAP"
        for options in ((), RISK[1:], RISK[:1], (*RISK[:2], "   ")):
            with self.subTest(options=options):
                report = self.build(profile, absent, options)
                self.assertEqual((report["status"], report["failed_check"]), ("INPUT_REJECTED", "profile"))
                self.assertIn("risk statement", report["reason"].lower())
                self.assertIsNone(report["original_proof"])
        control = self.build(profile, absent, RISK)
        self.assertEqual(control["failed_check"], "pinned_original")
        self.assertFalse(control["profile_review"]["custom_build_allowed"])
        self.assertFalse(control["profile_review"]["hardware_writes_authorized"])

    @unittest.skipUnless(os.environ.get("BIOS_TEST_LOCAL_OEM") == "1", "requires the local pinned W790-ACE original")
    def test_complete_oc_acknowledgement_on_authentic_stock_remains_review_only(self):
        board = read_json(ROOT / "boards" / ACE / "board.yaml")
        report = self.build(self.voltage_intent(), ROOT / board["baseline"]["cap_path"], RISK, code=3)
        self.assertEqual(report["status"], "NO_AUTHORIZED_BUILD")
        self.assertIsNone(report["failed_check"])
        self.assertTrue(report["original_proof"]["verified"])
        self.assertEqual(report["input_sha256"], board["baseline"]["cap_sha256"])
        self.assertIs(report["write_boundary"]["custom_build_allowed"], False)
        self.assertIsNone(report["profile_review"]["nvram_profile"]["import_payload"])

    def test_competing_amd_fclk_and_ppt_routes_have_no_winner(self):
        for slug in STR5:
            doc = reviewed_map(slug)
            rows = doc["records"]
            for resource, category, specs in (
                ("FCLK", "ring_mesh_fclk", (("FCLK Frequency", "VARSTORE_OCMR_SETTINGS_NAME", None, 2000),
                                            ("Infinity Fabric Frequency and Dividers", "AmdSetupSTP", 67319, 48),
                                            ("Infinity Fabric Frequency and Dividers", "AodSetupStp", 146968, 2000))),
                ("PPT", "cpu_ratio_power", (("PPT Limit", "VARSTORE_OCMR_SETTINGS_NAME", None, 0),
                                            ("PPT", "AmdSetupSTP", 66448, 0),
                                            ("PPT Limit [mW]", "AodSetupStp", 147818, 0))),
            ):
                with self.subTest(board=slug, resource=resource):
                    choices = []
                    for prompt, store, offset, value in specs:
                        row, = [
                            r for r in rows if r["prompt"] == prompt and r["store"]["name"] == store
                            and r["kind"] in ("OneOf", "Numeric") and (offset is None or r["module_offset"] == offset)
                        ]
                        choices.append(select(row, value))
                    for order in (choices, list(reversed(choices))):
                        result = analyze_str5_conflicts(doc, order)
                        self.assertEqual(result["status"], "CONFLICT")
                        self.assertIsNone(result["winner"])
                        conflict, = result["conflicts"]
                        self.assertEqual(conflict["resource"], resource)
                        routes = {s["route"] for s in conflict["settings"]}
                        self.assertEqual(routes, {"ASUS OCMR", "CBS STP", "AOD STP"})
                        self.assertIsNone(conflict["winner"])
                    report = self.build(template(slug, category, choices), self.tmp / "unavailable.CAP", RISK)
                    self.assertEqual((report["status"], report["failed_check"]), ("INPUT_REJECTED", "profile"))
                    self.assertIn("conflict", report["reason"].lower())

    def test_trx50_a_0705_null_name_before_file_io(self):
        board = read_json(ROOT / "boards" / TRX_A / "board.yaml")
        self.assertEqual(board["baseline"]["version"], "0705")
        self.assertIsNone(board["flashback_name"])
        cap, side, dest = (self.tmp / name for name in ("absent.CAP", "absent.sha256", "stage"))
        # The actual stage entry point must finish before its first read, stat or mkdir.
        unexpected = AssertionError("File access preceded the 0705 name decision")
        with (patch("builtins.open", side_effect=unexpected), patch.object(Path, "open", side_effect=unexpected),
              patch.object(os, "open", side_effect=unexpected), patch.object(os, "scandir", side_effect=unexpected),
              patch.object(os, "stat", side_effect=unexpected), patch.object(os, "lstat", side_effect=unexpected),
              patch.object(os, "mkdir", side_effect=unexpected)):
            with self.assertRaisesRegex(ValueError, "HOLD_SHORT_NAME_CONFLICT"):
                stage_flashback.stage(TRX_A, cap, side, dest)
        args = ["--board", TRX_A, "--cap", cap, "--sha256", side, "--out-dir", dest]
        reply = self.cli("stage_flashback.py", args, 2)
        self.assertEqual(reply["status"], "STAGING_REFUSED")
        self.assertIn("HOLD_SHORT_NAME_CONFLICT", reply["reason"])
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_self_consistent_negative_checksum_and_one_digit_error_cannot_stage(self):
        cap, side = self.tmp / "TEXT-ONLY.CAP", self.tmp / "text.sha256"
        cap.write_bytes(b"NONFLASHABLE RED TEAM TEXT FIXTURE\n")
        digest = read_json(ROOT / "boards" / HERO / "board.yaml")["baseline"]["cap_sha256"]
        wrong = ("0" if digest[0] != "0" else "1") + digest[1:]
        for value in (hashlib.sha256(cap.read_bytes()).hexdigest(), wrong):
            with self.subTest(digest=value):
                side.write_bytes((value + "  " + cap.name + "\n").encode("ascii"))
                reply = self.cli("stage_flashback.py", ["--board", HERO, "--cap", cap, "--sha256", side,
                                                      "--out-dir", self.tmp / "stage"], 2)
                self.assertEqual(reply["status"], "STAGING_REFUSED")
                self.assertIn("checksum", reply["reason"].lower())
                self.assertFalse((self.tmp / "stage").exists())

    def test_truncated_common_capsule_header_all_nine_build_requests(self):
        pins = read_json(ROOT / "docs/CAPSULE_SIGNATURES.json")["boards"]
        self.assertCountEqual([row["board_slug"] for row in pins], BOARDS)
        for row in pins:
            slug = row["board_slug"]
            with self.subTest(board=slug):
                self.assertEqual(row["payload_cap_range"][0], 4096)
                prefix = common_header_prefix(row)
                self.assertEqual(len(prefix), 28)
                cap = self.tmp / "header-only.negative"
                cap.write_bytes(prefix)
                profile = read_json(ROOT / "boards" / slug / "profiles/poc-safe-func.yaml")
                report = self.build(profile, cap)
                self.assertEqual((report["status"], report["failed_check"]), ("INPUT_REJECTED", "pinned_original"))
                self.assertIn("pinned size", report["reason"])
                self.assertIsNone(report["original_proof"])
                self.assertIsNone(report["write_boundary"])


if __name__ == "__main__":
    unittest.main()
