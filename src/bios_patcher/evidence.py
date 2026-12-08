"""Replay pinned functional profile choices from OEM forms and English string bytes."""

import hashlib
import json
from pathlib import Path

from scripts.hii_binding import paired_packages
from scripts.hii_packages import package_lists, pair_status, ucs2_english_tokens

from .raw_ifr import evaluate_conditions, parse_forms_package


def _unique(values, subject):
    values = list(values)
    if len(values) != 1:
        raise ValueError(f"Expected one {subject}, found {len(values)}")
    return values[0]


def _packages(binary, module, offset):
    packages = module["packages"]
    forms = _unique((p for p in packages if p["kind"] == "form" and p["format"] == "uefi"
                     and p["offset"] + 4 <= offset < p["offset"] + p["length"]), "containing form package")
    lists = package_lists(binary)
    code_bindings = None
    matches = []
    for strings in packages:
        if (strings["kind"], strings["format"], strings.get("language", "").lower()) != ("string", "uefi", "en-us"):
            continue
        status, _ = pair_status(lists, forms, strings)
        if status == "same_declared_list":
            matches.append((strings, status))
        elif status == "unknown":
            if code_bindings is None:
                code_bindings = paired_packages(binary, packages)
            if (forms["index"], strings["index"]) in code_bindings:
                matches.append((strings, "paired_x64_call"))
    strings, binding = _unique(matches, "byte-bound English string package")
    parsed = parse_forms_package(binary, offset=forms["offset"])
    if parsed.length != forms["length"]:
        raise ValueError("Form package length differs from its pinned module index")
    return parsed, ucs2_english_tokens(binary, strings), binding


def replay_profile_settings(profile, *, root):
    """Read immutable OEM question and option bytes. Supports the two functional PoC choices."""
    root = Path(root).resolve()
    board = profile["board_slug"]
    catalog = json.loads((root / "schemas/parameter_catalog.yaml").read_bytes())
    if board not in catalog["boards"] or profile["profile"] != "poc-safe-func":
        raise ValueError("Expected a reviewed board and its functional PoC")
    pin = catalog["boards"][board]
    raw_map = (root / "boards" / board / "maps/verified.json").read_bytes()
    if (hashlib.sha256(raw_map).hexdigest() != pin["map_sha256"]
            or (profile["bios_version"], profile["cap_sha256"]) != (pin["bios_version"], pin["cap_sha256"])):
        raise ValueError("Profile or board map differs from the catalog pin")
    rows = json.loads(raw_map)["records"]
    folder = (root / "work" / board).resolve()
    index = json.loads((folder / "ifr/index.json").read_bytes())
    if (index["board_slug"], index["cap_sha256"]) != (board, pin["cap_sha256"]):
        raise ValueError("Original extraction index identity differs")
    targets = {"Wait For 'F1' If Error": "Disabled", "Restore AC Power Loss": "Power On"}
    proof = []
    loaded = {}
    for desired in profile["settings"]:
        digest, offset = desired["module_sha256"], desired["module_offset"]
        row = _unique((r for r in rows if (r["module_sha256"], r["module_offset"]) == (digest, offset)), "pinned map row")
        if digest not in loaded:
            module = _unique((m for m in index["modules"] if m["sha256"] == digest), "original module")
            origin = next((o for o in module["origins"] if o.get("ffs_guid") == row["ffs_guid"]), None)
            if origin is None:
                raise ValueError("Original module has no corresponding FFS identity")
            path = (root / origin["path"]).resolve()
            if not path.is_relative_to(folder):
                raise ValueError("Extracted module is outside its board evidence directory")
            binary = path.read_bytes()
            if hashlib.sha256(binary).hexdigest() != digest:
                raise ValueError("Original module digest differs")
            loaded[digest] = module, binary
        module, binary = loaded[digest]
        parsed, tokens, binding = _packages(binary, module, offset)
        q = _unique((q for q in parsed.questions if q.offset == offset), "raw IFR question")
        prompt = tokens.get(q.prompt_id)
        if (q.kind != "OneOf" or prompt not in targets or prompt != row["prompt"]
                or q.formset_guid.upper() != row["formset_guid"].upper() or q.form_id != row["form_id"]
                or (q.question_id, q.varstore_id, q.varstore_info, q.width_bytes) !=
                   (row["question_id"], row["store_id"], row["selector_raw"], row["width_bytes"])
                or binary[offset:offset + (binary[offset+1] & 0x7f)].hex() != row["opcode"]):
            raise ValueError("Raw IFR question disagrees with the functional map")
        choice = _unique((o for o in q.options if type(o.value.literal) is int
                          and o.value.literal == desired["value_encoded"]), "raw numeric OneOf option")
        if tokens.get(choice.text_id) != targets.pop(prompt):
            raise ValueError("Raw English choice differs from the requested function")
        if evaluate_conditions(q.conditions, {}) is not True or evaluate_conditions(choice.conditions, {}) is not True:
            raise ValueError("Functional question or choice has an unresolved guard")
        proof.append(dict(prompt=prompt, option=tokens[choice.text_id], value_encoded=choice.value.literal,
                          module_sha256=digest, question_offset=offset, option_offset=choice.offset,
                          formset_guid=q.formset_guid, form_id=q.form_id, question_id=q.question_id,
                          prompt_token=q.prompt_id, option_token=choice.text_id, string_binding=binding))
    if targets:
        raise ValueError("Functional profile did not prove both requested choices")
    return {"verified": True, "scope": "raw OEM declaration and option encoding", "settings": proof}
