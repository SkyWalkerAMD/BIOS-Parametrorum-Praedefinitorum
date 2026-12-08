"""Verify the locked tools, or install the exact upstream Windows release assets."""

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("toolchain.lock.json")


def sha256_files(*paths):
    digest = hashlib.sha256()
    for path in paths:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def locked_tools():
    return json.loads(LOCK.read_text(encoding="utf-8"))["tools"]


def checked_tools():
    paths = {}
    for key, spec in locked_tools().items():
        path = ROOT / "tools" / spec["member"]
        if not path.is_file() or sha256_files(path) != spec["member_sha256"]:
            raise ValueError(f"Missing or mismatched {path.name}. Run scripts/prepare_tools.py --install.")
        paths[key] = path
    return paths


def install(spec):
    tools_dir = ROOT / "tools"
    tools_dir.mkdir(exist_ok=True)
    executable = tools_dir / spec["member"]
    if executable.is_file() and sha256_files(executable) == spec["member_sha256"]:
        return
    asset = tools_dir / spec["asset_url"].rsplit("/", 1)[1]
    with tempfile.TemporaryDirectory(dir=tools_dir) as staging:
        if not asset.exists() or sha256_files(asset) != spec["archive_sha256"]:
            download = Path(staging) / "asset.zip"
            request = urllib.request.Request(spec["asset_url"], headers={"User-Agent": "BIOS-evidence"})
            with urllib.request.urlopen(request, timeout=60) as response, download.open("wb") as output:
                data = response.read(spec["archive_bytes"] + 1)
                if len(data) != spec["archive_bytes"]:
                    raise ValueError(f"Archive length mismatch for {asset.name}")
                output.write(data)
            if sha256_files(download) != spec["archive_sha256"]:
                raise ValueError(f"Archive SHA-256 mismatch for {asset.name}")
            os.replace(download, asset)
        prepared = Path(staging) / "member"
        with zipfile.ZipFile(asset) as archive:
            matches = [item for item in archive.infolist() if item.filename == spec["member"]]
            if len(matches) != 1 or matches[0].file_size != spec["member_bytes"]:
                raise ValueError(f"Unexpected release member in {asset.name}")
            with archive.open(matches[0]) as source, prepared.open("wb") as output:
                shutil.copyfileobj(source, output)
        if sha256_files(prepared) != spec["member_sha256"]:
            raise ValueError(f"Executable SHA-256 mismatch for {executable.name}")
        os.replace(prepared, executable)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Install missing or mismatched locked tools.")
    args = parser.parse_args()
    if args.install:
        for spec in locked_tools().values():
            install(spec)
    for path in checked_tools().values():
        print(f"{sha256_files(path)}  {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
