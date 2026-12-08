"""Recheck the W890E 0603 FSP package registration, five fields, and Recovery form titles."""

import argparse
import hashlib
import json
import struct
import uuid

from board_inventory import BOARDS, ROOT
from hii_binding import sections
from hii_packages import walk_list
from inspect_parameters import ifr_rows, span


BOARD = "asus-pro-ws-w890e-sage-se"
CAP_SHA256 = "c7b12934cd0904a9cd4cfca53f656931bd5164e3bc30b99b043c2c2cb39a92d1"
GATES = {0x0A: "SuppressIf", 0x19: "GrayOutIf", 0x1E: "DisableIf"}
CODE_LENGTHS = {
    0x4DB: 7, 0x4E4: 7, 0x5A2: 2, 0x5F3: 7, 0x5FA: 7, 0x601: 5, 0x606: 7,
    0x60D: 5, 0x8B4: 3, 0x941: 4, 0x945: 3, 0x955: 5, 0x969: 7,
    0x97C: 5, 0x981: 7, 0x996: 2,
}


def require(condition, detail):
    if not condition:
        raise ValueError(f"W890E runtime binding: {detail}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def guid(data):
    return str(uuid.UUID(bytes_le=data)).upper()


def u16(data, pos):
    return struct.unpack_from("<H", data, pos)[0]


def u32(data, pos):
    return struct.unpack_from("<I", data, pos)[0]


def unique(items, description):
    matches = list(items)
    require(len(matches) == 1, f"expected one {description}, found {len(matches)}")
    return matches[0]


def current_sources(index, entry):
    """Use the new index's paths. The published path is only a historical line reference."""
    module = unique((m for m in index["modules"] if m["sha256"] == entry["module_sha256"]), "module digest")
    origin = next((o for o in module["origins"] if o.get("ffs_guid") == entry["ffs_guid"]
                   and (ROOT / o["path"]).is_file()), None)
    require(origin is not None, "missing original FFS payload")
    binary = (ROOT / origin["path"]).read_bytes()
    require(digest(binary) == module["sha256"], "original module SHA-256")
    text = unique((t for t in module["texts"] if t["sha256"] == entry["source_sha256"]
                   and t["language"].lower() == "en-us" and t["format"] == "uefi"), "English rendering")
    path = ROOT / text["path"]
    require(digest(path.read_bytes()) == text["sha256"], "English rendering SHA-256")
    return module, binary, text, path


def package(module, binary, text, published):
    kind = published["kind"]
    require(kind in ("string", "form"), "unexpected package kind")
    item = unique((p for p in module["packages"] if p["kind"] == kind and p["format"] == "uefi"
                   and p["index"] == text[kind + "_index"]), f"indexed {kind} package")
    start, size = item["offset"], item["length"]
    require(0 <= start and 4 <= size and start + size <= len(binary), f"{kind} package bounds")
    original = binary[start:start + size]
    header = u32(original, 0)
    require(header >> 24 == {"form": 2, "string": 4}[kind] and header & 0xFFFFFF == size,
            f"{kind} binary header")
    actual = dict(kind=kind, module_offset=start, length=size, sha256=digest(original))
    require(published == actual, f"{kind} package identity")
    return item


def english_tokens(binary, item):
    """The two published English packages use consecutive SIBT_STRING_UCS2 blocks."""
    start = item["offset"]
    data = binary[start:start + item["length"]]
    pos = u32(data, 4)
    require(47 <= pos < len(data) and data[46:pos].split(b"\0", 1)[0].lower() == b"en-us",
            "English string package language")
    tokens = {0: ""}
    while pos < len(data) and data[pos] == 0x14:
        first = pos + 1
        pos = first
        while pos + 2 <= len(data) and data[pos:pos + 2] != b"\0\0":
            pos += 2
        require(pos + 2 <= len(data), "unterminated UCS-2 block")
        tokens[len(tokens)] = data[first:pos].decode("utf-16le")
        pos += 2
    require(pos == len(data) - 1 and data[pos] == 0, "unsupported or incomplete English string package")
    return tokens


def rip_target(binary, segs, pos, prefix):
    require(binary[pos:pos + len(prefix)] == prefix, f"instruction at {pos:#x}")
    raw, base, _, _ = unique((s for s in segs if s[3] and s[0] <= pos
                              and pos + len(prefix) + 4 <= s[0] + s[2]), "executable section")
    end = pos + len(prefix) + 4
    target = base + end - raw + struct.unpack_from("<i", binary, end - 4)[0]
    raw, base, _, _ = unique((s for s in segs if s[1] <= target < s[1] + s[2]), "target PE section")
    return raw + target - base


def verify_registration(binary, document, form, strings):
    sites = document["code_evidence"]
    require(len(sites) == len(CODE_LENGTHS) and {s["module_offset"] for s in sites} == CODE_LENGTHS.keys(),
            "incomplete registration witness")
    for site in sites:
        pos = site["module_offset"]
        opcode = bytes.fromhex(site["opcode"])
        require(len(opcode) == CODE_LENGTHS[pos] and binary[pos:pos + len(opcode)] == opcode,
                f"registration bytes at {pos:#x}")
    segs = sections(binary)

    def target(pos, opcode):
        return rip_target(binary, segs, pos, bytes.fromhex(opcode))

    for pos, opcode, item in [(0x5F3, "4c8d0d", form), (0x5FA, "4c8d05", strings)]:
        ref = target(pos, opcode)
        require(ref == item["offset"] - 4 and u32(binary, ref) == item["length"] + 4, "package argument")
    pos = target(0x606, "488d0d")
    require(guid(binary[pos:pos + 16]) == document["package_list_guid"], "package list GUID argument")
    pos = target(0x4E4, "488d0d")
    require(guid(binary[pos:pos + 16]) == "EF9FC172-A1B2-4693-B327-6D32FC416042", "HII Database GUID")
    require(target(0x4DB, "4c8d05") == target(0x981, "488b05"), "HII Database interface pointer")
    require(target(0x60D, "e8") == 0x8B4 and target(0x955, "e8") == target(0x97C, "e8") == 0x400,
            "package-list builder and copy calls")
    for pos, expected in [(0x5A2, "33db"), (0x601, "48895c2420"), (0x941, "488d570483ed04"),
                          (0x996, "ff10")]:
        expected = bytes.fromhex(expected)
        require(binary[pos:pos + len(expected)] == expected, f"registration operation at {pos:#x}")
    end = target(0x969, "488d15")
    require(binary[end:end + 4] == b"\x04\x00\x00\xdf", "EFI_HII_PACKAGE_END")


def declaration(raw, line, offset, fs):
    if raw[0] == 0x24:
        kind, name, size, sid, attrs, variable_guid = (
            "VarStore", raw[22:], u16(raw, 20), u16(raw, 18), None, guid(raw[2:18]))
    else:
        kind, name, size, sid, attrs, variable_guid = (
            "VarStoreEfi", raw[26:], u16(raw, 24), u16(raw, 2), u32(raw, 20), guid(raw[4:20]))
    require(name.endswith(b"\0"), "unterminated VarStore name")
    return dict(kind=kind, guid=variable_guid, size=size, sid=sid, name=name[:-1].decode("ascii"),
                attrs=attrs, line=line, module_offset=offset, formset_guid=fs)


def form_contents(path, binary, item, tokens, wanted):
    rows = list(ifr_rows(path, binary))
    cursor = item["offset"] + 4
    stack, stores, questions, refs = [], {}, {}, []
    formsets, forms = {}, {}
    for index, row in enumerate(rows):
        offset, raw, line = row["offset"], row["raw"], row["line"]
        require(cursor == offset, "IFR rendering skips or overlaps an opcode")
        cursor += len(raw)
        op = raw[0]
        if op == 0x29:
            require(stack, "unmatched IFR END")
            stack.pop()
            continue
        frame = {}
        fs = next((s["fs"] for s in reversed(stack) if "fs" in s), None)
        form_id = next((s["form"] for s in reversed(stack) if "form" in s), None)
        conditions = [s["gate"] for s in stack if "gate" in s]
        gates = [g["line"] for g in conditions]
        if op == 0x0E:
            frame["fs"] = guid(raw[2:18])
            formsets[frame["fs"]] = tokens[u16(raw, 18)]
        elif op == 0x01:
            frame["form"] = u16(raw, 2)
            forms[fs, frame["form"]] = tokens[u16(raw, 4)]
        elif op in (0x24, 0x26):
            st = declaration(raw, line, offset, fs)
            stores[fs, st["sid"]] = st
        elif op in GATES:
            last = span(rows, index + 1)
            frame["gate"] = dict(kind=GATES[op], line=line, module_offset=offset,
                                 first_line=rows[index + 1]["line"], last_line=rows[last]["line"],
                                 predicate_hex=b"".join(r["raw"] for r in rows[index + 1:last + 1]).hex())
        elif op == 0x0F and len(raw) == 15:
            refs.append(dict(line=line, module_offset=offset, source_form=form_id, target=u16(raw, 13),
                             formset_guid=fs, prompt=tokens[u16(raw, 2)], gates=gates, raw=raw.hex()))
        elif offset in wanted:
            require(op in (0x05, 0x07) and fs is not None and form_id is not None, "expected OneOf or Numeric")
            width = 1 << (raw[13] & 3)
            require(len(raw) == 14 + 3 * width, "question's encoded numeric range")
            limits = [int.from_bytes(raw[i:i + width], "little") for i in range(14, len(raw), width)]
            sid, selector, prompt_token = u16(raw, 8), u16(raw, 10), u16(raw, 2)
            st = stores[fs, sid]
            require(selector + width <= st["size"], "field exceeds declared VarStore size")
            q = dict(prompt=tokens[prompt_token], kind="OneOf" if op == 5 else "Numeric", module_offset=offset,
                     line=line, opcode=raw.hex(), formset_guid=fs, form_title=forms[fs, form_id],
                     form_id=form_id, question_id=u16(raw, 6), prompt_token=prompt_token, store_id=sid,
                     selector_raw=selector, width_bytes=width, question_flags=raw[12],
                     callback_flag=bool(raw[12] & 4), limits=limits, options=[], defaults=[], store=st,
                     byte_offset=selector, conditions=conditions)
            questions[offset] = q
            frame["question"] = q
        elif op in (0x09, 0x5B):
            owner = next((s["question"] for s in reversed(stack) if "question" in s), None)
            if owner is not None:
                first = 6 if op == 0x09 else 5
                field_type = raw[first - 1]
                require(field_type in (0, 1, 2, 3, 4), "unsupported option or default encoding")
                width = 1 if field_type == 4 else 1 << field_type
                require(first + width <= len(raw), "truncated option or default")
                value = int.from_bytes(raw[first:first + width], "little")
                if op == 0x09:
                    owner["options"].append(dict(line=line, prompt=tokens[u16(raw, 2)], value=value,
                                                 flags=raw[4], gates=gates, opcode=raw.hex()))
                else:
                    owner["defaults"].append(dict(line=line, default_id=u16(raw, 2), value=value,
                                                  gates=gates, opcode=raw.hex()))
        if raw[1] & 0x80:
            stack.append(frame)
    require(not stack and cursor == item["offset"] + item["length"], "IFR package bounds or scope balance")
    require(set(questions) == wanted, "missing published question")
    for q in questions.values():
        q["local_ref"] = [r for r in refs if r["formset_guid"] == q["formset_guid"] and r["target"] == q["form_id"]]
    return questions, formsets, forms, stores


def factory_fields(cap, board):
    copies = []
    for record in board["default_sources"]["stddefaults_instances"]:
        if record["cap_offset"] is None:
            continue
        start = int(record["cap_offset"], 0)
        parent = cap[start:start + u16(cap, start + 4)]
        require(digest(parent) == record["sha256"] and parent.startswith(b"NVAR")
                and parent[11:23] == b"StdDefaults\0", "factory StdDefaults record")
        body = parent[23:]
        pos = 0
        variables = {}
        while body[pos:pos + 4] == b"NVAR":
            size = u16(body, pos + 4)
            require(size >= 13 and pos + size <= len(body) and body[pos + 9] in (0x82, 0x83),
                    "factory child bounds or attributes")
            guid_pos = len(body) - 16 * (1 + body[pos + 10])
            require(guid_pos >= pos + size, "factory GUID table overlaps child")
            name_end = body.index(b"\0", pos + 11, pos + size)
            name = body[pos + 11:name_end].decode("ascii")
            value = body[name_end + 1:pos + size]
            key = guid(body[guid_pos:guid_pos + 16]), name, len(value)
            require(key not in variables, "duplicate factory variable identity")
            variables[key] = value
            pos += size
        require(len(variables) == record["child_count"], "factory child count")
        copies.append(variables)
    require(len(copies) == 2 and copies[0] == copies[1], "two direct factory copies disagree")
    return copies[0]


def verify_recovery(index, entry):
    module, binary, text, path = current_sources(index, entry)
    form = package(module, binary, text, entry["form_pkg"])
    strings = package(module, binary, text, entry["en_us_pkg"])
    start = entry["list_module_offset"]
    length = u32(binary, start + 16)
    owner = walk_list(binary, start, start + length)
    require(owner and length == entry["list_length"] and owner["guid"] == entry["list_guid"], "Recovery package list")
    members = {(p["type"], p["offset"], p["length"]) for p in owner["packages"]}
    require((2, form["offset"], form["length"]) in members and (4, strings["offset"], strings["length"]) in members,
            "Recovery form and English package ownership")
    _, formsets, forms, stores = form_contents(path, binary, form, english_tokens(binary, strings), set())
    st = entry["store"]
    require(stores[st["formset_guid"], st["sid"]] == st, "Recovery's 7-byte Setup")
    require(formsets[st["formset_guid"]] == entry["formset_title"] == "Recovery" and
            forms[st["formset_guid"], 1] == entry["form_1_title"] == "Flashing...", "Recovery English titles")
    excluded = unique((p for p in module["packages"] if p["kind"] == "string" and p["format"] == "uefi" and
                       p.get("language", "").lower() == "en-us" and p["offset"] == entry["separate_string_offset"]),
                      "separate English package")
    require((4, excluded["offset"], excluded["length"]) not in members, "unexpected Recovery language member")
    other_tokens = english_tokens(binary, excluded)
    require(other_tokens.get(3) == "Select Storage Device" and 12 not in other_tokens, "separate four-token family")
    segs = sections(binary)
    require(rip_target(binary, segs, 0x5F83, b"\x4c\x8d\x05") == excluded["offset"] - 4,
            "separate string package registration argument")
    list_guid = rip_target(binary, segs, 0x5F8D, b"\x48\x8d\x0d")
    require(guid(binary[list_guid:list_guid + 16]) == "70E1A818-0BE1-4449-BFD4-9EF68C7F02A9"
            and binary[0x5F8A:0x5F8D] == b"\x45\x33\xc9" and rip_target(binary, segs, 0x5F96, b"\xe8") == 0x546C,
            "separate string-only registration")


def replay_runtime_bindings(board_slug):
    """Return the count of verified supplemental questions. No supplemental file gives zero."""
    require(board_slug in BOARDS, "unknown board slug")
    folder = ROOT / "boards" / board_slug
    published = folder / "maps/runtime-bindings.json"
    if not published.is_file():
        return 0
    document = load(published)
    index = load(ROOT / "work" / board_slug / "ifr/index.json")
    board = load(folder / "board.yaml")
    require(board_slug == BOARD and document["schema_version"] == 1, "unsupported supplemental map")
    require(board["board_slug"] == index["board_slug"] == document["board_slug"] == board_slug, "board identity")
    require(board["baseline"]["cap_sha256"] == index["cap_sha256"] == document["cap_sha256"] == CAP_SHA256,
            "OEM CAP pin mismatch")
    cap = (ROOT / index["cap"]).read_bytes()
    require(digest(cap) == CAP_SHA256, "original CAP changed")
    factory = factory_fields(cap, board)
    module, binary, text, path = current_sources(index, document)
    require(document["language"].lower() == "en-us" and len(document["packages"]) == 2, "FSP package count or language")
    checked = {p["kind"]: package(module, binary, text, p) for p in document["packages"]}
    require(set(checked) == {"form", "string"}, "FSP must bind one form and one English package")
    verify_registration(binary, document, checked["form"], checked["string"])
    records = document["records"]
    wanted = {r["module_offset"] for r in records}
    require(len(records) == len(wanted) == 5, "expected five distinct FSP question records")
    actual, _, _, _ = form_contents(path, binary, checked["form"], english_tokens(binary, checked["string"]), wanted)
    for row in records:
        q = actual[row["module_offset"]]
        require(row["module_sha256"] == module["sha256"] and q["formset_guid"] == document["formset_guid"],
                "question module or FormSet pin")
        st = q["store"]
        value = factory.get((st["guid"], st["name"], st["size"]))
        off = q["byte_offset"]
        q["matching_stddefaults_raw"] = None if value is None else value[off:off + q["width_bytes"]].hex()
        for key, observed in q.items():
            require(key in row and row[key] == observed, f"question {q['module_offset']:#x} field {key}")
        require(row["hardware"] == "UNVERIFIED_ON_HW", "hardware status")
    verify_recovery(index, document["corrected_recovery_form"])
    return len(wanted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", required=True, choices=BOARDS)
    args = parser.parse_args()
    print(f"{args.board}: {replay_runtime_bindings(args.board)} code-bound questions verified")
