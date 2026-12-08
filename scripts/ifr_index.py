"""Search decoded IFR with byte provenance, or enumerate package lists directly from the whole dump."""

import argparse
import hashlib
import json
import re
import struct
import sys
import uuid
from pathlib import Path

from extract_ifr import BOARD, collect_sources, verify_dump, verify_tree
from hii_packages import package_lists, pair_status
from prepare_tools import ROOT, sha256_files


ROW = re.compile(r"^0x([0-9a-fA-F]+):[ \t]+([A-Za-z0-9_]+)\b")
QUESTION_OPS = {0x05, 0x06, 0x07, 0x08, 0x0c, 0x0f, 0x1a, 0x1b, 0x1c, 0x23}
CONDITIONS = {0x0a: "SuppressIf", 0x19: "GrayOutIf", 0x1e: "DisableIf"}


def uefi_operations(data, form):
    pos = form["offset"] + 4
    end = form["offset"] + form["length"]
    if pos >= end or end > len(data):
        raise ValueError("Form package extends outside its source payload")
    operations = {}
    stack = []
    while pos < end:
        if pos + 2 > end:
            raise ValueError(f"Truncated opcode at 0x{pos:X}")
        opcode, size_and_scope = data[pos:pos + 2]
        size = size_and_scope & 0x7f
        if size < 2 or pos + size > end:
            raise ValueError(f"Invalid opcode size at 0x{pos:X}")
        operations[pos] = {"opcode": opcode, "size": size, "parent": stack[-1] if stack else None,
                           "end": pos}
        if opcode == 0x29 and stack:
            operations[stack.pop()]["end"] = pos
        elif size_and_scope & 0x80:
            stack.append(pos)
        pos += size
    if stack:
        raise ValueError("Unbalanced IFR scopes")
    return operations


def rendered_rows(path, valid_offsets=None):
    """Group multiline Help/Prompt strings, retaining physical line numbers in the source file."""
    current = None
    parts = []
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            match = ROW.match(line)
            offset = int(match[1], 16) if match else None
            if match and (valid_offsets is None or offset in valid_offsets):
                if current is not None:
                    yield (*current, number - 1, "".join(parts).rstrip("\n"))
                current = (offset, match[2], number)
                parts = []
            if current is not None:
                parts.append(line)
    if current is not None:
        yield (*current, number, "".join(parts).rstrip("\n"))


def byte_context(ops, data, offset):
    entry = ops[offset]
    raw = data[offset:offset + entry["size"]]
    result = {"opcode_bytes": raw.hex(" ").upper(), "conditions": []}
    if entry["opcode"] in QUESTION_OPS and len(raw) >= 13:
        prompt, help_id, question, store, info = struct.unpack_from("<5H", raw, 2)
        result["question_header"] = {"prompt_id": prompt, "help_id": help_id, "question_id": question,
                                     "varstore_id": store, "varstore_info_raw": info, "question_flags": raw[12]}
    parent = entry["parent"]
    while parent is not None:
        scope = ops[parent]
        if scope["opcode"] in CONDITIONS:
            expression = parent + scope["size"]
            result["conditions"].append({"kind": CONDITIONS[scope["opcode"]], "offset": parent,
                                         "scope_end_offset": scope["end"], "first_child_offset": expression,
                                         "first_child_end_offset": ops.get(expression, {}).get("end")})
        elif scope["opcode"] == 0x01 and scope["size"] >= 6:
            result["form_id"] = struct.unpack_from("<H", data, parent + 2)[0]
        elif scope["opcode"] == 0x0e and scope["size"] >= 18:
            result["formset_guid"] = str(uuid.UUID(bytes_le=data[parent + 2:parent + 18])).upper()
        parent = scope["parent"]
    result["conditions"].reverse()
    return result


def selected_module(origins, pattern):
    return not pattern or any(pattern.search(" ".join(str(v) for v in origin.values())) for origin in origins)


def inventory(index, module_pattern):
    listing = {module["sha256"]: module for module in index["modules"]}
    origins, _ = collect_sources(ROOT / index["dump"])
    for digest, occurrences in sorted(origins.items()):
        if not selected_module(occurrences, module_pattern):
            continue
        data = (ROOT / occurrences[0]["path"]).read_bytes()
        known = {(p["offset"], p["length"], p["kind"]): p["index"]
                 for p in listing.get(digest, {}).get("packages", []) if p["format"] == "uefi"}
        for group in package_lists(data):
            for package in group["packages"]:
                if package["type"] in (2, 4):
                    category = "form" if package["type"] == 2 else "string"
                    key = (package["offset"], package["length"], category)
                    package["ifrextractor_index"] = known.get(key)
            yield {"payload_sha256": digest, "origins": occurrences, "package_list": group}


def search(index, args, pattern, module_pattern):
    for module in index["modules"]:
        origins = module["origins"]
        if not module["texts"] or not selected_module(origins, module_pattern):
            continue
        data = (ROOT / origins[0]["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != module["sha256"]:
            raise ValueError(f"Payload SHA-256 mismatch: {origins[0]['path']}")
        lists = package_lists(data)
        packages = {(p["format"], p["kind"], p["index"]): p for p in module["packages"]}
        cached_ops = {}
        for text in module["texts"]:
            if args.language != "*" and text["language"].lower() != args.language.lower():
                continue
            fmt, form_id = text["format"], text["form_index"]
            form = packages[(fmt, "form", form_id)]
            strings = packages[(fmt, "string", text["string_index"])]
            status, owners = pair_status(lists, form, strings)
            if status == "different_declared_lists" and not args.all_pairings:
                continue
            if args.same_list_only and status != "same_declared_list":
                continue
            if fmt == "uefi" and form_id not in cached_ops:
                cached_ops[form_id] = uefi_operations(data, form)
            ops = cached_ops.get(form_id) if fmt == "uefi" else None
            source = ROOT / text["path"]
            if args.verify and sha256_files(source) != text["sha256"]:
                raise ValueError(f"Rendering SHA-256 mismatch: {text['path']}")
            for offset, opcode, line, last_line, rendered in rendered_rows(source, ops):
                if args.opcode and opcode.casefold() != args.opcode.casefold():
                    continue
                if not pattern.search(rendered):
                    continue
                record = {"path": text["path"], "line": line, "end_line": last_line, "offset": offset,
                          "opcode": opcode, "text": rendered, "payload_sha256": module["sha256"], "origins": origins,
                          "form_index": form_id, "string_index": text["string_index"], "language": text["language"],
                          "pairing": status, "package_list_offsets": owners}
                if ops is not None:
                    record.update(byte_context(ops, data, offset))
                yield record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", required=True)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--search", help="Case-insensitive regex over entire opcode records, including multiline Help.")
    actions.add_argument("--package-lists", action="store_true", help="Find bounded, END-terminated UEFI package lists in every terminal payload.")
    actions.add_argument("--verify-tree", action="store_true", help="Check the CAP SHA-256 and the size/CRC32 of each dump node against its report.")
    actions.add_argument("--resolve", help="Locate a rendering by its SHA-256, including after a fresh extraction.")
    parser.add_argument("--module", help="Regex over enclosing FFS GUID, UI name or source path.")
    parser.add_argument("--opcode", help="Exact rendered opcode, e.g. Numeric, OneOf or VarStore.")
    parser.add_argument("--language", default="en-US", help="Rendering language, or * for every language.")
    parser.add_argument("--same-list-only", action="store_true", help="Require both packages in the same declared package list.")
    parser.add_argument("--all-pairings", action="store_true", help="Include explicit cross-list renderings for tool audits.")
    parser.add_argument("--limit", type=int, help="Maximum JSON Lines records to emit.")
    parser.add_argument("--verify", action="store_true", help="Check rendering file SHA-256 before searching.")
    args = parser.parse_args()
    if not BOARD.fullmatch(args.board) or (args.limit is not None and args.limit < 1):
        parser.error("Invalid board slug or result limit")
    try:
        module_pattern = re.compile(args.module, re.I) if args.module else None
        path = ROOT / "work" / args.board / "ifr" / "index.json"
        index = json.loads(path.read_text(encoding="utf-8"))
        if index.get("board_slug") != args.board:
            raise ValueError("Index board mismatch")
        if args.verify_tree:
            cap_hash = sha256_files(ROOT / index["cap"])
            if cap_hash != index["cap_sha256"]:
                raise ValueError("OEM CAP SHA-256 mismatch")
            dump = ROOT / index["dump"]
            report = verify_dump(dump, cap_hash)
            check = verify_tree(dump, report)
            digest = sha256_files(report)
            matches = digest == index["uefi_report_sha256"]
            print(json.dumps({"cap_sha256": cap_hash, "report_sha256": digest,
                              "report_sha256_matches_index": matches, **check}))
            return 1 if check["failed_nodes"] or not matches else 0
        if args.resolve:
            wanted = args.resolve.lower()
            if not re.fullmatch(r"[0-9a-f]{64}", wanted):
                raise ValueError("--resolve requires a 64-character SHA-256")
            found = False
            for module in index["modules"]:
                for text in module["texts"]:
                    if text["sha256"] == wanted:
                        if sha256_files(ROOT / text["path"]) != wanted:
                            raise ValueError(f"Rendering SHA-256 mismatch: {text['path']}")
                        print(json.dumps({**text, "payload_sha256": module["sha256"]}))
                        found = True
            return 0 if found else 1
        rows = inventory(index, module_pattern) if args.package_lists else search(
            index, args, re.compile(args.search, re.I | re.S), module_pattern)
        for count, row in enumerate(rows, 1):
            sys.stdout.buffer.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            if args.limit and count >= args.limit:
                break
    except (OSError, ValueError, re.error) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
