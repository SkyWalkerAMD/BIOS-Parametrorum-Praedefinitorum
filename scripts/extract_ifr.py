"""Read an OEM CAP, unpack with UEFIExtract NE, and inventory HII with IFRExtractor-RS."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from prepare_tools import LOCK, ROOT, checked_tools, locked_tools, sha256_files


BOARD = re.compile(r"asus-[a-z0-9]+(?:-[a-z0-9]+)*\Z")
PACKAGE_HEADER = re.compile(r"^(UEFI|Framework) HII (form|string) packages:(?: none)?$")
PACKAGE = re.compile(r"Index: (\d+), Offset: (0x[0-9A-Fa-f]+), Length: (0x[0-9A-Fa-f]+), (.*)")
LANGUAGE = re.compile(r"[A-Za-z0-9_-]+(?:;[A-Za-z0-9_-]+)*\Z")
RENDERING = re.compile(r"body\.bin\.(\d+)\.(\d+)\.(.+)\.(uefi|framework)\.ifr\.txt\Z")


def relative(path):
    return path.relative_to(ROOT).as_posix()


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                     dir=path.parent, delete=False) as output:
        json.dump(data, output, indent=2, ensure_ascii=False)
        output.write("\n")
    os.replace(output.name, path)


def run(tool, arguments, cwd, timeout):
    temp = ROOT / ".tmp-codex" / "tmp"
    env = dict(os.environ, TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    result = subprocess.run([str(tool), *map(str, arguments)], cwd=cwd, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    return result.returncode, result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")


def verify_dump(dump, cap_hash):
    parts = [dump / name for name in ("header.bin", "body.bin", "tail.bin") if (dump / name).is_file()]
    if not parts or sha256_files(*parts) != cap_hash:
        raise ValueError(f"Root dump header/body/tail SHA-256 does not match the CAP: {dump}")
    report = dump.with_name(dump.name.removesuffix(".dump") + ".report.txt")
    if not report.is_file():
        raise ValueError(f"Missing UEFIExtract report: {report}")
    return report


def verify_tree(dump, report):
    """Compare every dumped node's intact header/body/tail with its UEFIExtract report row."""
    rows = [line.split("|", 5) for line in report.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.count("|") >= 5]
    if not rows or "CRC32" not in rows[0][4]:
        raise ValueError(f"Unrecognized UEFIExtract report: {report}")
    rows = rows[1:]
    checked = 0
    failures = 0
    examples = []
    for directory, children, files in os.walk(dump):
        children.sort(key=lambda name: (int(name.partition(" ")[0]), name))
        path = Path(directory)
        size, crc = 0, 0
        for name in ("header.bin", "body.bin", "tail.bin"):
            if name in files:
                with (path / name).open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        size += len(chunk)
                        crc = zlib.crc32(chunk, crc)
        if checked >= len(rows):
            matches = False
        else:
            row = rows[checked]
            matches = ("info.txt" in files and size == int(row[3], 16) and crc == int(row[4], 16))
        if not matches:
            failures += 1
            if len(examples) < 10:
                examples.append({"path": relative(path), "report_line": checked + 2,
                                 "actual_bytes": size, "actual_crc32": f"{crc:08X}"})
        checked += 1
    failures += max(len(rows) - checked, 0)
    return {"report_nodes": len(rows), "dump_nodes": checked, "failed_nodes": failures, "examples": examples}


def unpack(cap, cap_hash, base, tool):
    for completed in sorted(base.glob(f"{cap_hash[:16]}*/unpack.json")):
        candidate = completed.parent / "image.cap.dump"
        try:
            report = verify_dump(candidate, cap_hash)
            verification = verify_tree(candidate, report)
            manifest = json.loads(completed.read_text(encoding="utf-8"))
            if (not verification["failed_nodes"] and isinstance(manifest, dict) and manifest.get("cap_sha256") == cap_hash
                    and manifest.get("report_sha256") == sha256_files(report)):
                return candidate, report, verification
        except (OSError, ValueError):
            continue
    if shutil.disk_usage(base).free < max(1024**3, cap.stat().st_size * 16):
        raise OSError("Insufficient project-drive space for the full UEFIExtract tree")
    # A failed or interrupted attempt retains its log and cannot block a clean retry.
    destination = Path(tempfile.mkdtemp(dir=base, prefix=cap_hash[:16] + "-"))
    dump = destination / "image.cap.dump"
    input_copy = destination / "image.cap"
    try:
        shutil.copyfile(cap, input_copy)
        code, log = run(tool, ["image.cap", "all"], destination, 1200)
        (destination / "uefiextract.log").write_text(log, encoding="utf-8", newline="\n")
        if code:
            raise RuntimeError(f"UEFIExtract returned {code}: {relative(destination / 'uefiextract.log')}")
        report = verify_dump(dump, cap_hash)
        verification = verify_tree(dump, report)
        if not verification["failed_nodes"]:
            write_json(destination / "unpack.json", {"cap_sha256": cap_hash, "report_sha256": sha256_files(report)})
        return dump, report, verification
    finally:
        input_copy.unlink(missing_ok=True)


def collect_sources(dump):
    """Visit every node. Identify the enclosing FFS from its metadata, without a filename allow-list."""
    by_hash = defaultdict(list)
    modules = {}
    counts = Counter()
    for directory, children, files in os.walk(dump):
        children.sort()
        node = Path(directory)
        info = node / "info.txt"
        module = modules.get(node.parent)
        if info.name in files:
            counts["dump_info_nodes"] += 1
            metadata = {}
            for line in info.read_text(encoding="utf-8", errors="replace").splitlines():
                key, separator, value = line.partition(": ")
                if separator:
                    metadata.setdefault(key, value)
            if metadata.get("Type") == "File":
                module = {"ffs_guid": metadata.get("File GUID"), "ffs_name": metadata.get("Text"),
                          "ffs_info": relative(info)}
                counts["ffs_files"] += 1
        if children:
            modules[node] = module
            continue
        counts["terminal_nodes"] += 1
        for name in ("body.bin", "unc_data.bin", "uncompressed.bin"):
            if name not in files:
                continue
            body = node / name
            if body.stat().st_size:
                counts["terminal_payloads"] += 1
                by_hash[sha256_files(body)].append({"path": relative(body), **(module or {})})
    counts["unique_payloads"] = len(by_hash)
    return by_hash, counts


def read_packages(listing):
    packages = []
    section = None
    for line in listing.splitlines():
        header = PACKAGE_HEADER.fullmatch(line)
        if header:
            section = (header[1].lower(), header[2])
            continue
        row = PACKAGE.fullmatch(line)
        if row and section:
            item = {"format": section[0], "kind": section[1], "index": int(row[1]),
                    "offset": int(row[2], 16), "length": int(row[3], 16)}
            if section[1] == "string":
                language = re.fullmatch(r"Language: (.*), Total strings: (\d+)", row[4])
                if not language:
                    raise ValueError(f"Unrecognized string package: {line}")
                item.update(language=language[1], string_count=int(language[2]))
            packages.append(item)
    return packages


def write_opcode_listing(directory, data, form):
    """Retain exact opcodes even if a form has no recognized co-resident string package."""
    fmt = form["format"]
    start = form["offset"] + (4 if fmt == "uefi" else 6)
    end = form["offset"] + form["length"]
    if start >= end or end > len(data):
        raise ValueError("Form package points outside its source payload")
    path = directory / f"{fmt}-form-{form['index']}-opcodes.tsv"
    with path.open("w", encoding="ascii", newline="\n") as stream:
        stream.write("payload_offset\topcode_bytes\n")
        while start < end:
            if start + 2 > end:
                raise ValueError(f"Truncated {fmt} IFR opcode at 0x{start:X}")
            length = data[start + 1] & (0x7f if fmt == "uefi" else 0xff)
            if length < 2 or start + length > end:
                raise ValueError(f"Invalid {fmt} IFR opcode size at 0x{start:X}")
            stream.write(f"0x{start:X}\t{data[start:start + length].hex(' ').upper()}\n")
            start += length
    form["opcode_listing"] = relative(path)
    form["opcode_listing_sha256"] = sha256_files(path)


def inspect_payload(task):
    digest, origins, output, tool = task
    body = ROOT / origins[0]["path"]
    result = {"sha256": digest, "origins": origins, "packages": [], "texts": [], "errors": []}
    try:
        code, listing = run(tool, [body, "list"], output, 180)
        if code == 2 and listing.strip() == "No IFR data found":
            return None
        directory = output / digest[:24]
        directory.mkdir()
        log = directory / "packages.txt"
        log.write_text(listing, encoding="utf-8", newline="\n")
        result["package_listing"] = relative(log)
        if code:
            raise ValueError(f"IFRExtractor-RS list returned {code}")
        packages = read_packages(listing)
        if not packages:
            raise ValueError("IFRExtractor-RS returned an unrecognized package list")
        result["packages"] = packages
        forms = [p for p in packages if p["kind"] == "form"]
        if not forms:
            return result
        data = body.read_bytes()
        for form in forms:
            write_opcode_listing(directory, data, form)
        pairs = [(form, strings) for form in forms for strings in packages
                 if strings["kind"] == "string" and strings["format"] == form["format"]]
        if not pairs:
            return result
        if any(not LANGUAGE.fullmatch(strings["language"]) for _, strings in pairs):
            raise ValueError("Unusable string-package language in output filename; raw forms retained")
        alias = directory / "body.bin"
        alias.write_bytes(data)
        try:
            # Fallback languages retain their own rendering. English verbose mode adds opcode bytes.
            modes = []
            english = {("uefi", "en-US"), ("framework", "eng")}
            if any((s["format"], s["language"]) not in english for _, s in pairs):
                modes.append("all")
            if any((s["format"], s["language"]) in english for _, s in pairs):
                modes.append("verbose")
            if not modes:
                modes.append("all")
            for mode in modes:
                code, detail = run(tool, ["body.bin", mode], directory, 300)
                if code:
                    result["errors"].append(f"{mode} returned {code}: {detail[:1000]}")
        finally:
            alias.unlink(missing_ok=True)
        rendered = set()
        for path in sorted(directory.glob("*.ifr.txt")):
            match = RENDERING.fullmatch(path.name)
            if not match:
                raise ValueError(f"Unexpected rendering name: {path.name}")
            text = path.read_bytes().replace(b"\r\n", b"\n")
            if not text.startswith(b"Program version:") or digest.encode() not in text.split(b"\n", 1)[0]:
                raise ValueError(f"Unexpected rendering header: {path.name}")
            if b"\r" in text:
                text = text.replace(b"\r", b"\n")
            path.write_bytes(text)
            rendered.add((match[4], int(match[1]), int(match[2])))
            result["texts"].append({"path": relative(path), "format": match[4], "form_index": int(match[1]),
                                    "string_index": int(match[2]), "language": match[3],
                                    "lines": text.count(b"\n"), "sha256": hashlib.sha256(text).hexdigest()})
        missing = [(f["format"], f["index"], s["index"]) for f, s in pairs
                   if (f["format"], f["index"], s["index"]) not in rendered]
        if missing:
            result["errors"].append(f"Missing renderings for {len(missing)} form/string pairs")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result["errors"].append(str(exc))
    return result


def extract(args):
    if not BOARD.fullmatch(args.board):
        raise ValueError("Invalid board slug")
    raw_board = (ROOT / "bios_raw" / args.board).resolve()
    cap = args.cap.resolve(strict=True)
    if cap.suffix.lower() != ".cap" or not cap.is_relative_to(raw_board):
        raise ValueError("The input must be a CAP under bios_raw/<board>/")
    inputs = checked_tools()
    cap_hash = sha256_files(cap)
    if args.expected_sha256 and cap_hash != args.expected_sha256.lower():
        raise ValueError("CAP SHA-256 mismatch")
    base = ROOT / "work" / args.board
    trees = base / "unpacked"
    ifrs = base / "ifr"
    for directory in (trees, ifrs, ROOT / ".tmp-codex" / "tmp"):
        directory.mkdir(parents=True, exist_ok=True)
    if args.dump:
        dump = args.dump.resolve(strict=True)
        if not dump.is_relative_to(trees.resolve()) or not dump.name.endswith(".dump"):
            raise ValueError("The reused .dump must be under work/<board>/unpacked/")
        report = verify_dump(dump, cap_hash)
        verification = verify_tree(dump, report)
    else:
        dump, report, verification = unpack(cap, cap_hash, trees, inputs["uefiextract"])
    output = Path(tempfile.mkdtemp(dir=ifrs, prefix=cap_hash[:16] + "-"))
    sources, counts = collect_sources(dump)
    report_nodes = verification["report_nodes"]
    errors = []
    if not counts["terminal_payloads"] or counts["dump_info_nodes"] != report_nodes:
        errors.append(f"Report/tree mismatch: {report_nodes} report nodes, {counts['dump_info_nodes']} info files, "
                      f"{counts['terminal_payloads']} terminal payloads.")
    if verification["failed_nodes"]:
        errors.append(f"{verification['failed_nodes']} dump nodes failed UEFIExtract size/CRC32 verification.")
    tasks = ((digest, origins, output, inputs["ifrextractor"]) for digest, origins in sorted(sources.items()))
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        modules = [module for module in pool.map(inspect_payload, tasks) if module is not None]
    counts["report_nodes"] = report_nodes
    counts["modules_with_packages"] = sum(bool(m["packages"]) for m in modules)
    counts["form_packages"] = sum(p["kind"] == "form" for m in modules for p in m["packages"])
    counts["string_packages"] = sum(p["kind"] == "string" for m in modules for p in m["packages"])
    counts["text_renderings"] = sum(len(m["texts"]) for m in modules)
    counts["payload_errors"] = sum(bool(m["errors"]) for m in modules)
    result = {
        "schema_version": 1, "board_slug": args.board, "cap": relative(cap), "cap_sha256": cap_hash,
        "dump": relative(dump), "uefi_report": relative(report), "uefi_report_sha256": sha256_files(report),
        "dump_origin": "caller_supplied_tree" if args.dump else "locked_uefiextract",
        "toolchain_lock_sha256": sha256_files(LOCK), "tool_releases": {k: v["release"] for k, v in locked_tools().items()},
        "scope": "All nonempty terminal UEFIExtract body/decoded payloads, deduplicated by SHA-256. "
                 "Package recognition is limited to IFRExtractor-RS's recognized formats. Multiple string packages "
                 "produce candidate renderings, not evidence that firmware binds a particular pair at runtime.",
        "offset_basis": "All IFR offsets are bytes from the beginning of the decompressed origin payload.",
        "status": "partial" if errors or counts["payload_errors"] else "indexed", "tree_verification": verification,
        "counts": dict(counts), "errors": errors, "modules": modules,
    }
    write_json(output / "index.json", result)
    write_json(ifrs / "index.json", result)
    print(json.dumps({"index": relative(ifrs / "index.json"), "status": result["status"], **counts}))
    return 1 if result["status"] == "partial" else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", required=True)
    parser.add_argument("--cap", required=True, type=Path)
    parser.add_argument("--dump", type=Path, help="Reuse an existing UEFIExtract all tree and its sibling report.")
    parser.add_argument("--expected-sha256", help="Expected SHA-256 of the extracted OEM CAP.")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=3, metavar="1..8")
    args = parser.parse_args()
    try:
        return extract(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
