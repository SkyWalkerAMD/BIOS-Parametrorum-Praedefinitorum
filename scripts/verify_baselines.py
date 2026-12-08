"""Verify local OEM ZIP/CAP pairs and rebuild their private manifest, without network access."""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

if __package__:
    from .board_inventory import BOARDS, ROOT, write_json
else:
    from board_inventory import BOARDS, ROOT, write_json


def digest_stream(stream):
    h = hashlib.sha256()
    while piece := stream.read(1024 * 1024):
        h.update(piece)
    return h.hexdigest()


def verify(board, from_reports):
    if from_reports:
        item = json.loads((ROOT/'work'/board/'reports/S01_fetch.json').read_text(encoding='utf-8-sig'))
        if item['board_slug'] != board or item['model'].casefold() != BOARDS[board][0].casefold():
            raise ValueError(f'Model mismatch: {board}')
        base = item
    else:
        doc = json.loads((ROOT/'boards'/board/'board.yaml').read_text(encoding='utf-8'))
        if doc['board_slug'] != board or doc['model'] != BOARDS[board][0]:
            raise ValueError(f'Model mismatch: {board}')
        base = doc['baseline']
    folder = (ROOT/'bios_raw'/board).resolve()
    cap, archive = ((ROOT/base[key]).resolve() for key in ('cap_path','zip_path'))
    if (cap.parent != folder or archive.parent != folder
            or cap.suffix.lower() != '.cap' or archive.suffix.lower() != '.zip'):
        raise ValueError(f'Objects must belong to the exact board: {board}')
    with archive.open('rb') as source:
        zh = digest_stream(source)
    with cap.open('rb') as source:
        ch = digest_stream(source)
    if zh != base['zip_sha256'].lower() or zh != base['vendor_sha256'].lower() or ch != base['cap_sha256'].lower():
        raise ValueError(f'Official ZIP or baseline CAP digest mismatch: {board}')
    with zipfile.ZipFile(archive) as source:
        files = [s for s in source.namelist() if s.lower().endswith('.cap')]
        if len(files) != 1 or Path(files[0]).name.casefold() != cap.name.casefold():
            raise ValueError(f'Unexpected CAP member in {archive.name}')
        with source.open(files[0]) as member:
            if digest_stream(member) != ch:
                raise ValueError(f'CAP bytes differ from official ZIP: {board}')
        renamers = [s for s in source.namelist() if Path(s).name.lower()=='biosrenamer.exe']
        if len(renamers) != 1:
            raise ValueError(f'Ambiguous BIOSRenamer: {archive.name}')
        renamer = source.read(renamers[0])
    renamer_hash = hashlib.sha256(renamer).hexdigest()
    entries = []
    if renamer_hash == '412449d304c606dc57aa902fdf9bd040b756732b34307d2c274ebe9e06bf8732':
        # Confirmed for this one executable in the individual S01 reverse-engineering reports.
        data = cap.read_bytes()
        for m in re.finditer(rb'\$BOOTEFI\$',data):
            field = data[m.start()+0x91:m.start()+0x91+12].split(b'\0',1)[0]
            if re.fullmatch(rb'[A-Za-z0-9_-]{1,8}\.CAP',field,re.I):
                entries.append({'cap_offset':m.start()+0x91,'name':field.decode('ascii')})
    return dict(board_slug=board, model=BOARDS[board][0], version=base['version'],
                zip_path=archive.relative_to(ROOT).as_posix(), zip_bytes=archive.stat().st_size, zip_sha256=zh,
                cap_path=cap.relative_to(ROOT).as_posix(), cap_bytes=cap.stat().st_size, cap_sha256=ch,
                vendor_sha256=zh, vendor_sha256_object='zip', download_url=base['download_url'],
                renamer_sha256=renamer_hash, renamer_fields=entries)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--from-reports', action='store_true', help='Use the private original S01 report as the pin.')
    cli.add_argument('--board', choices=BOARDS)
    opts = cli.parse_args()
    items = [verify(board,opts.from_reports) for board in ([opts.board] if opts.board else BOARDS)]
    if not opts.board:
        write_json(ROOT/'bios_raw/manifest.json',{'schema_version':1,'boards':items})
    print(json.dumps([dict(board=x['board_slug'],zip=x['zip_sha256'],cap=x['cap_sha256'],
                           flashback_fields=x['renamer_fields']) for x in items],indent=2))
