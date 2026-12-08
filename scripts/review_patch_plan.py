"""Review the two pinned Setup profiles. Check the private JSON by default."""

import argparse
import hashlib
import json
import os
import struct
import sys
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path, PurePosixPath
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from bios_patcher.evidence import _packages
from bios_patcher.output import OutputDirectory, _hold_windows_directory, open_regular_input, regular_input
from bios_patcher.profiles import _invalid_constant, _unique_object, load_profile, validate_profile
from bios_patcher.raw_ifr import _operations, evaluate_conditions
from bios_patcher.roundtrip import verify_original
from scripts.board_inventory import BOARDS

REPORT = "W2_patch_plan.json"
PUBLISHED = "docs/WAVE2_RESULTS.json"
SOURCE_SCOPE = "decompressed declaration"
COMPONENTS = {"FV_MAIN", "Setup", "AMITSE", "AmdCbsForm", "StdDefaults", "MfgDefaults", "FV_NVRAM"}
UINT_TYPES = {0: "UINT8", 1: "UINT16", 2: "UINT32", 3: "UINT64"}


def _one(items, description):
    items = list(items)
    if len(items) != 1:
        raise ValueError(f"Expected one {description}, found {len(items)}")
    return items[0]


def _input(root, relative, parent):
    path = PurePosixPath(relative)
    if ("\\" in relative or ":" in relative or path.is_absolute() or ".." in path.parts
            or not path.is_relative_to(parent)):
        raise ValueError(f"Invalid board evidence path: {relative}")
    target = root / path
    if target.resolve() != target:
        raise ValueError(f"Linked board evidence path: {relative}")
    return regular_input(target)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _guards(conditions):
    return {
        "clear_without_device_observations": evaluate_conditions(conditions, {}),
        "predicates": [
            {"kind": guard.kind, "active_without_device_observations": guard.evaluate({}),
             "instruction_opcodes": [op[0] for op in guard.expression.instructions] if guard.expression else None,
             "referenced_question_ids": list(guard.expression.question_ids) if guard.expression else None}
            for guard in conditions
        ],
    }


def _choice(option, tokens):
    if option.value.type_code not in UINT_TYPES or type(option.value.literal) is not int:
        raise ValueError("Expected an unsigned integer OneOf choice")
    return {"label": tokens[option.text_id], "value_encoded": option.value.literal,
            "type": UINT_TYPES[option.value.type_code], "conditions": _guards(option.conditions)}


def _default(question, tokens, class_id):
    """Read independent IFR_DEFAULT and option-default evidence, retaining ambiguity."""
    unknown = {"value_encoded": None, "label": None, "evidence": [], "reason": None}
    flag = {0: 0x10, 1: 0x20}[class_id]
    groups = (
        ("EFI_IFR_DEFAULT", [d for d in question.defaults if d.default_id == class_id]),
        ("EFI_IFR_ONE_OF_OPTION flag", [o for o in question.options if o.flags & flag]),
    )
    for kind, declarations in groups:
        usable = [d for d in declarations if evaluate_conditions(d.conditions, {}) is not False]
        if not usable:
            continue
        evidence = []
        for d in usable:
            value = d.value.evaluate({})
            value_type = UINT_TYPES.get(d.value.type_code)
            if d.value.type_code == 8 and d.value.expression:
                value_type = "EFI_IFR_VALUE expression"
            evidence.append({"kind": kind, "type": value_type, "conditions": _guards(d.conditions)})
            if (value_type is None or type(value) is not int
                    or evaluate_conditions(d.conditions, {}) is not True):
                return {**unknown, "evidence": evidence, "reason": "Guard or typed default is unresolved."}
        values = {d.value.evaluate({}) for d in usable}
        if len(values) != 1:
            return {**unknown, "evidence": evidence, "reason": "Conflicting declarations in this default class."}
        value = values.pop()
        matches = [o for o in question.options if o.value.type_code in UINT_TYPES
                   and o.value.literal == value and evaluate_conditions(o.conditions, {}) is True]
        label = tokens[matches[0].text_id] if len(matches) == 1 else None
        return {"value_encoded": value, "label": label, "evidence": evidence, "reason": None}
    return {**unknown, "reason": "No applicable declaration for this default class in this question."}


def _form_names_and_stores(binary, parsed, tokens):
    titles, stores = defaultdict(list), defaultdict(list)
    scopes = []
    for i, op in enumerate(_operations(binary, parsed.offset + 4, parsed.offset + parsed.length)):
        while scopes and scopes[-1][0] <= i:
            scopes.pop()
        raw = op.raw
        if op.opcode == 0x0e:
            scopes.append((op.end, str(UUID(bytes_le=raw[2:18]))))
        elif scopes:
            formset = scopes[-1][1]
            if op.opcode == 0x01:
                form_id, title_id = struct.unpack_from("<HH", raw, 2)
                titles[formset, form_id].append(tokens.get(title_id))
            elif op.opcode == 0x24 and len(raw) >= 23:  # EFI_IFR_VARSTORE
                store_id, size = struct.unpack_from("<HH", raw, 18)
                name = raw[22:].split(b"\0", 1)[0].decode("ascii")
                stores[formset, store_id].append(("VarStore", str(UUID(bytes_le=raw[2:18])), name, size))
            elif op.opcode == 0x26 and len(raw) >= 27:  # sized EFI_IFR_VARSTORE_EFI
                store_id = int.from_bytes(raw[2:4], "little")
                size = int.from_bytes(raw[24:26], "little")
                name = raw[26:].split(b"\0", 1)[0].decode("ascii")
                stores[formset, store_id].append(("VarStoreEfi", str(UUID(bytes_le=raw[4:20])), name, size))
    return titles, stores


class DeclarationReader:
    """Each selected English/package binding is checked against hash-pinned module bytes."""

    def __init__(self, root, board, index, rows):
        self.root, self.board, self.index = root, board, index
        self.rows = {(r["module_sha256"], r["module_offset"]): (i, r) for i, r in enumerate(rows)}
        if len(self.rows) != len(rows):
            raise ValueError("Duplicate declaration coordinates in board map")
        self.modules, self.packages, self.observed = {}, {}, {}

    def read(self, requested):
        digest, offset = requested["module_sha256"], requested["module_offset"]
        number, row = self.rows[digest, offset]
        if number in self.observed:
            return self.observed[number]
        key = digest, row["ffs_guid"]
        if key not in self.modules:
            module = _one((m for m in self.index["modules"] if m["sha256"] == digest), "indexed module")
            origin = next((o for o in module["origins"] if o["ffs_guid"] == row["ffs_guid"]), None)
            if origin is None:
                raise ValueError("Pinned module has no matching FFS identity")
            path = _input(self.root, origin["path"], f"work/{self.board}")
            binary = path.read_bytes()
            if _hash(binary) != digest:
                raise ValueError("Decompressed module hash differs from the pinned map")
            self.modules[key] = module, binary
        module, binary = self.modules[key]
        package = _one((p for p in module["packages"] if (p["kind"], p["format"]) == ("form", "uefi")
                        and p["offset"] + 4 <= offset < p["offset"] + p["length"]), "containing forms package")
        package_key = digest, package["offset"]
        if package_key not in self.packages:
            parsed, tokens, binding = _packages(binary, module, offset)
            titles, stores = _form_names_and_stores(binary, parsed, tokens)
            self.packages[package_key] = {q.offset: q for q in parsed.questions}, tokens, binding, titles, stores
        questions, tokens, binding, titles, stores = self.packages[package_key]
        q = questions[offset]
        form = _one(titles[q.formset_guid, q.form_id], "declaring form title")
        raw_store = _one(stores[q.formset_guid, q.varstore_id], "declaring logical VarStore")
        store = row["store"]
        if (q.kind != "OneOf" or row["kind"] != q.kind or q.bit_varstore or not row["within_declared_store"]
                or q.varstore_info + q.width_bytes > raw_store[3]
                or (tokens[q.prompt_id], form, q.formset_guid.upper(), q.form_id, q.question_id, q.varstore_id,
                    q.varstore_info, q.width_bytes, q.question_flags, q.prompt_id) !=
                   (row["prompt"], row["form_title"], row["formset_guid"].upper(), row["form_id"],
                    row["question_id"], row["store_id"], row["selector_raw"], row["width_bytes"],
                    row["question_flags"], row["prompt_token"])
                or raw_store != (store["kind"], store["guid"].lower(), store["name"], store["size"])
                or binary[offset:offset + (binary[offset + 1] & 0x7f)].hex() != row["opcode"]):
            raise ValueError(f"Raw declaration disagrees with pinned map record {number}")
        evidence = {
            "map_record": f"/records/{number}", "source_scope": SOURCE_SCOPE,
            "module_sha256": digest, "ffs_guid": row["ffs_guid"], "english_string_binding": binding,
            "formset_guid": q.formset_guid, "form_id": q.form_id, "setup_form": form,
            "question_id": q.question_id, "setup_question": tokens[q.prompt_id], "kind": q.kind,
            "logical_varstore": {"id": q.varstore_id, "kind": raw_store[0], "guid": raw_store[1],
                                 "name": raw_store[2], "declared_size_bytes": raw_store[3],
                                 "question_width_bytes": q.width_bytes},
            "question_conditions": _guards(q.conditions), "callback_flag": bool(q.question_flags & 4),
            "oem_standard_default": _default(q, tokens, 0), "oem_manufacturing_default": _default(q, tokens, 1),
            "active_device_value": None,
        }
        self.observed[number] = evidence, q, tokens
        return self.observed[number]


def _profile(root, slug, name, reader, map_digest, expected_profile):
    relative = f"boards/{slug}/profiles/{name}.yaml"
    path = _input(root, relative, f"boards/{slug}/profiles")
    raw = path.read_bytes()
    digest = _hash(raw)
    if (relative, digest) != expected_profile:
        raise ValueError(f"Profile differs from the published {name} pin")
    profile = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    if (profile["schema_version"], profile["board_slug"], profile["profile"]) != (2, slug, name):
        raise ValueError("Wrong profile identity")
    validated = validate_profile(profile, root=root)
    if validated["map_sha256"] != map_digest:
        raise ValueError("Profile map pin differs")
    settings = []
    for setting, reviewed in zip(profile["settings"], validated["settings"], strict=True):
        row, q, tokens = reader.read(setting)
        option = _one((o for o in q.options if o.value.type_code in UINT_TYPES
                       and o.value.literal == setting["value_encoded"]), "requested typed OneOf option")
        choice = _choice(option, tokens)
        if (row["question_conditions"]["clear_without_device_observations"] is not True
                or choice["conditions"]["clear_without_device_observations"] is not True
                or row["oem_standard_default"]["value_encoded"] != reviewed["standard_default_encoded"]
                or choice["label"] not in validated["manual_setup"]["settings"][len(settings)]["declared_options"]):
            raise ValueError(f"Selected choice does not match its raw declaration: {row['setup_question']}")
        settings.append({"map_record": row["map_record"], "setup_form": row["setup_form"],
                         "setup_question": row["setup_question"], "requested_choice": choice,
                         "operational_effect": reviewed["operational_effect"]})
    categories = []
    for category in profile["categories"]:
        result = {k: v for k, v in category.items() if k != "baseline"}
        baseline = category["baseline"]
        result.update(baseline=None, baseline_status="NO_BASELINE_CITED_BY_PROFILE")
        if baseline is not None:
            row, _, _ = reader.read(baseline)
            standard = row["oem_standard_default"]
            if standard["value_encoded"] != baseline["value_encoded"]:
                raise ValueError(f"Raw standard default differs for {category['id']}")
            result.update(baseline={"map_record": row["map_record"], "value_encoded": standard["value_encoded"],
                                    "label": standard["label"]}, baseline_status="OEM_STANDARD_DECLARATION")
        categories.append(result)
    if name == "oc-template" and (settings or any(c["enabled"] for c in categories)):
        raise ValueError("Expected an unselected OC template")
    return {"path": relative, "sha256": digest, "settings": settings,
            "categories": categories, "mode": profile["mode"]}


def _original(root, slug, meta):
    base = meta["baseline"]
    cap = _input(root, base["cap_path"], f"bios_raw/{slug}")
    if cap.parent != root / "bios_raw" / slug or cap.suffix.lower() != ".cap":
        raise ValueError("Expected the exact board's local OEM CAP")
    proof = verify_original(slug, cap, root=root)
    length = proof["cap_bytes"]
    header_size, end = proof["payload_cap_range"]
    with open_regular_input(cap) as stream:
        header = stream.read(header_size)
    declared_header, flags, declared_image = struct.unpack_from("<III", header, 16)
    if (len(header), declared_header, flags, declared_image, end) != (
            header_size, header_size, proof["capsule_flags"], length, length):
        raise ValueError("Original CAP geometry disagrees with its verified signature evidence")
    measured = {
        "cap_sha256": proof["cap_sha256"], "capsule_guid": str(UUID(bytes_le=header[:16])),
        "header_size_bytes": header_size, "image_size_bytes": length, "header_sha256": _hash(header),
        "prefix_2048_sha256": _hash(header[:2048]), "payload_signature": "VERIFIED_EMBEDDED_KEY",
        "secondary_signature": "VERIFIED_EMBEDDED_KEY", "secondary_signed_object": proof["key_signature"]["message_kind"],
        "modified_capsule_signature": None,
    }
    project = meta["flashback_project"]
    if (measured != project["original_capsule"] or not proof["verified"]
            or not proof["payload_signature"]["verified"] or not proof["key_signature"]["verified"]
            or project["modified_cap_available"] is not False
            or (project["configuration_plan"], project["configuration_plan_mode"]) !=
               (f"work/{slug}/reports/{REPORT}", "READ_ONLY")):
        raise ValueError("Original CAP proof differs from the exact board's FlashBack project metadata")
    return {**measured, "payload_size_bytes": length - header_size, "capsule_flags": flags,
            "independent_oem_trust_anchor": proof["independent_oem_trust_anchor"],
            "hardware_acceptance": proof["hardware_acceptance"],
            "pi_volume_headers_verified": proof["structural_checks"]["volume_header_checksums_verified"]}


def _protected(root, slug, meta, original, published):
    path = f"work/{slug}/reports/W2_write_boundary.json"
    boundary = meta["wave2_boundary"]
    boundary_digest = published["boundary_evidence_sha256"]
    if (boundary["report"] != path or published["boundary_evidence"] != path or len(boundary_digest) != 64
            or any(c not in "0123456789abcdef" for c in boundary_digest)
            or boundary["custom_build_allowed"] is not False or published["custom_build_allowed"] is not False
            or published["flashable_patch_plan"] is not False or boundary["objects"] != published["objects"]
            or set(boundary["objects"]) != COMPONENTS):
        raise ValueError("Published protected-component evidence differs from the board")
    try:
        receipt = _input(root, path, f"work/{slug}/reports").read_bytes()
    except FileNotFoundError:
        source = None
    else:
        if _hash(receipt) != boundary_digest:
            raise ValueError("Private boundary report differs from the published digest")
        source = json.loads(receipt)
        cap_pin = source.get("cap_sha256") or source["inputs"]["cap_sha256"]
        if ((source["board_slug"], source["bios_version"], cap_pin) !=
                (slug, meta["baseline"]["version"], original["cap_sha256"])
                or source["custom_build_allowed"] is not False or set(source["objects"]) != COMPONENTS):
            raise ValueError("Private protected-component identity or coverage differs")
    verdicts = {key: boundary[key] for key in ("fv_main_verdict", "nvram_verdict")}
    if any(published[k] != value or (source is not None and source[k] != value)
           or meta["flashback_project"]["boot_verification"][k] != value
           for k, value in verdicts.items()):
        raise ValueError("Conflicting published/protected coverage verdict")
    intel = BOARDS[slug][2].startswith("Intel ")
    projection = published["protected_component_evidence"]
    components = {"capsule_header": "ORIGINAL_HASH_VERIFIED", "certificate_and_signatures": "ORIGINAL_SIGNATURES_VERIFIED"}
    if intel:
        # Only inventory component types in the original. No component extent is exported.
        image = _input(root, meta["baseline"]["cap_path"], f"bios_raw/{slug}")
        length, header = original["image_size_bytes"], original["header_size_bytes"]
        with open_regular_input(image) as stream:
            stream.seek(header + 16)
            signature, flmap0 = struct.unpack("<II", stream.read(8))
            frba = (flmap0 >> 16 & 0xff) * 16
            if signature != 0x0ff0a55a or frba + 16 > 4096:
                raise ValueError("Expected a bounded Intel flash descriptor")
            stream.seek(header + frba)
            for slot, value in enumerate(struct.unpack("<4I", stream.read(16))):
                name = ("FD", "BIOS", "ME", "GbE")[slot]
                lo, hi = value & 0x7fff, (value >> 16) & 0x7fff
                if lo <= hi and (hi + 1) * 4096 > length - header:
                    raise ValueError("Descriptor region exceeds original payload")
                components[name] = "ALLOCATED_IN_DESCRIPTOR" if lo <= hi else "NO_ALLOCATION_IN_DESCRIPTOR"
            stream.seek(-0x40, os.SEEK_END)
            address = int.from_bytes(stream.read(8), "little")
            table = length - (2**32 - address)
            if not header <= table <= length - 16:
                raise ValueError("Original FIT pointer is out of bounds")
            stream.seek(table)
            first = stream.read(16)
            count = int.from_bytes(first[8:11], "little")
            if first[:8] != b"_FIT_   " or not 1 <= count <= (length - table) // 16:
                raise ValueError("Invalid referenced FIT")
            types = {first[14] & 0x7f} | {entry & 0x7f for entry in stream.read(16 * (count - 1))[14::16]}
        components["FIT"] = "REFERENCED_TABLE_READ"
        components["KM"] = "FIT_REFERENCE_PRESENT" if 11 in types else "NO_REFERENCE_IN_THIS_FIT"
        components["BPM"] = "FIT_REFERENCE_PRESENT" if 12 in types else "NO_REFERENCE_IN_THIS_FIT"
        components["IBB"] = "UNKNOWN"
        if 12 in types and 11 in types:
            if source is None:
                if projection["IBB"] not in ("DIGEST_REPLAY_IN_BOARD_REPORT", "UNKNOWN"):
                    raise ValueError("Unknown published IBB evidence classification")
                components["IBB"] = projection["IBB"]
            else:
                bg = source.get("boot_guard", {})
                if (bg.get("expected_and_recomputed_ibb_digests") and bg.get("ibb_descriptors")
                        and bg["KM"]["embedded_signature_verified"] is True and bg["BPM"]["embedded_signature_verified"] is True):
                    components["IBB"] = "DIGEST_REPLAY_IN_BOARD_REPORT"
        components.update(PSP="NOT_APPLICABLE", PSB="NOT_APPLICABLE", APCB="NOT_APPLICABLE")
    else:
        components.update(dict.fromkeys(("FD", "ME", "GbE", "FIT", "KM", "BPM", "IBB"), "NOT_APPLICABLE"))
        if source is None:
            if (projection["PSP"] not in ("DIRECTORIES_IN_BOARD_REPORT", "UNKNOWN") or
                    projection["APCB"] not in ("FACTORY_OBJECTS_IN_BOARD_REPORT", "UNKNOWN")):
                raise ValueError("Unknown published AMD evidence classification")
            directories = projection["PSP"] == "DIRECTORIES_IN_BOARD_REPORT"
            apcb = projection["APCB"] == "FACTORY_OBJECTS_IN_BOARD_REPORT"
        else:
            amd = source.get("amd_psp_psb") or source.get("amd_platform") or source["platform_authentication"]
            directories = amd.get("reachable_directories") or amd.get("directories") or amd.get("hashed_directory_objects")
            apcb = amd.get("factory_apcb") or amd.get("apcb_declared_contents") or amd.get("apcb")
        components.update(PSP="DIRECTORIES_IN_BOARD_REPORT" if directories else "UNKNOWN",
                          PSB="DEVICE_POLICY_UNKNOWN", APCB="FACTORY_OBJECTS_IN_BOARD_REPORT" if apcb else "UNKNOWN")
    if components != projection:
        raise ValueError("Protected component classifications differ from the published projection")
    return {"policy": "Preserve all OEM components and device-specific data.", "writes_requested": False,
            "image_component_evidence": components, "board_object_evidence": boundary["objects"],
            "evidence_scope": "FD denotes the Intel Flash Descriptor (IFD). Original CAP signatures are measured "
                              "on every board. On Intel boards the referenced FIT and descriptor region types are "
                              "also read. The published board projection records the IBB digest, PSP directory and "
                              "APCB classifications. The optional private receipt is pinned by SHA-256.",
            "published_projection": PUBLISHED, "board_boundary_report": path,
            "board_boundary_report_sha256": boundary_digest, **verdicts, "live_hardware_enforcement": None,
            "device_identifiers": {"policy": "PRESERVE", "site_values": None}, "recovery_on_device": None}


def board_plan(slug, *, root=ROOT):
    if slug not in BOARDS:
        raise ValueError("Unknown board")
    root = Path(root).resolve(strict=True)
    directory = f"boards/{slug}"
    meta = load_profile(_input(root, f"{directory}/board.yaml", directory))
    original = _original(root, slug, meta)
    release = json.loads(_input(root, PUBLISHED, "docs").read_bytes())
    published = _one((r for r in release["boards"] if r["board_slug"] == slug), "published board projection")
    if ((published["model"], published["oem_version"], published["oem_cap_sha256"],
         published["declared_header_bytes"], published["original_image_bytes"]) !=
            (meta["model"], meta["baseline"]["version"], original["cap_sha256"],
             original["header_size_bytes"], original["image_size_bytes"])):
        raise ValueError("Published board/version/original geometry pin differs")
    protected = _protected(root, slug, meta, original, published)
    catalog = json.loads(_input(root, "schemas/parameter_catalog.yaml", "schemas").read_bytes())
    pin = catalog["boards"][slug]
    map_path = f"{directory}/maps/verified.json"
    raw = _input(root, map_path, directory).read_bytes()
    mapping = json.loads(raw)
    index_path = f"work/{slug}/ifr/index.json"
    index = json.loads(_input(root, index_path, f"work/{slug}/ifr").read_bytes())
    if ((pin["map_path"], pin["map_sha256"], pin["bios_version"]) != (map_path, _hash(raw), meta["baseline"]["version"])
            or any(obj["board_slug"] != slug for obj in (index, mapping, meta))
            or any(obj["cap_sha256"] != original["cap_sha256"] for obj in (index, mapping, pin))):
        raise ValueError("Board, map, or decompressed evidence pins disagree")
    reader = DeclarationReader(root, slug, index, mapping["records"])
    profiles = {}
    for name, key in (("poc-safe-func", "poc_profile"), ("oc-template", "oc_template")):
        profile_pin = published[key], published[key + "_sha256"]
        profiles[name] = _profile(root, slug, name, reader, pin["map_sha256"], profile_pin)
    return {
        "schema_version": 1, "board_slug": slug, "model": meta["model"], "bios_version": pin["bios_version"],
        "status": "READ_ONLY_CONFIGURATION_EVIDENCE", "flashable_patch_plan": False, "source_scope": SOURCE_SCOPE,
        "original_capsule": original, "protected_components": protected,
        "map_path": map_path, "map_sha256": pin["map_sha256"], "ifr_index_path": index_path,
        "profiles": profiles, "declarations": [reader.observed[i][0] for i in sorted(reader.observed)],
        "physical_write_locations": None, "byte_edits": None, "changed_bytes": None, "output_sha256": None,
        "reason": "Setup declarations describe menu selections. Physical edit locations, an authorized signed "
                  "custom image and device acceptance have no evidence in this review.",
        "hardware": "UNVERIFIED_ON_HW",
    }


@contextmanager
def _reports(root, slug, *, create):
    if slug not in BOARDS:
        raise ValueError("Unknown board")
    root = Path(root).resolve(strict=True)
    current, fd = root, None
    with ExitStack() as stack:
        for part in (None, "work", slug, "reports"):
            if part:
                current = current / part
            if create and part == "reports":
                try:
                    os.mkdir(current if os.name == "nt" else part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            if os.name == "nt":
                _hold_windows_directory(current, stack)
            else:
                fd = os.open(part or current, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, fd)
                if os.fstat(fd).st_dev != root.stat().st_dev:
                    raise ValueError("Report directory is on a different filesystem")
        yield OutputDirectory(current, fd)


def review_report(root, slug, document, *, write):
    """Compare canonical bytes or atomically replace only this board's fixed JSON basename."""
    if document["board_slug"] != slug or document["flashable_patch_plan"] is not False:
        raise ValueError("Invalid configuration review document identity")
    data = (json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with _reports(root, slug, create=write) as directory:
        if directory.regular_exists(REPORT):
            with directory.open_read(REPORT) as stream:
                if stream.read(len(data) + 1) == data:
                    return
        if not write:
            raise ValueError(f"Missing or stale work/{slug}/reports/{REPORT}")
        with directory.temporary() as (name, stream):
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            info = os.fstat(stream.fileno())
            stream.close()
            if not os.path.samestat(info, directory._stat(name)):
                raise ValueError("Report temporary file changed before publication")
            os.replace(directory._entry(name), directory._entry(REPORT), src_dir_fd=directory.fd, dst_dir_fd=directory.fd)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--board", required=True, choices=[*BOARDS, "all"])
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="write the private JSON under each selected board")
    mode.add_argument("--check", action="store_true", help="recompute and compare the private JSON (default)")
    args = cli.parse_args(argv)
    for slug in BOARDS if args.board == "all" else [args.board]:
        try:
            document = board_plan(slug)
            review_report(ROOT, slug, document, write=args.write)
        except (OSError, ValueError, KeyError, TypeError, struct.error) as error:
            print(f"{slug}: {error}", file=sys.stderr)
            return 1
        print(f"{slug} {document['bios_version']}: {'recorded' if args.write else 'verified'} read-only Setup plan")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
