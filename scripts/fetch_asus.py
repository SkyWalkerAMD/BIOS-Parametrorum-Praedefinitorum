"""Fetch the newest exact-model ASUS BIOS. Verify the published ZIP digest before extraction."""

import argparse
import hashlib
import html
import json
import os
import re
import tempfile
import zipfile
from datetime import date
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from board_inventory import BOARDS, ROOT, write_json
from verify_baselines import digest_stream


API_HOST = 'www.asus.com'
CDN_HOST = 'dlcdnets.asus.com'
REGIONS = ('global', 'us', 'uk')
APIS = ('webapi/ProductV2/GetPDBIOS', 'api/product.asmx/GetPDBIOS')
MAX_ZIP = 256 * 1024 * 1024


def check_url(url, allowed):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname not in allowed or parsed.username
            or parsed.password or parsed.port not in (None, 443)):
        raise ValueError(f'Unexpected official endpoint: {url}')
    return url


class OfficialRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, {urlsplit(req.full_url).hostname})
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_official(url, host):
    req = Request(check_url(url, {host}), headers={'User-Agent': 'Mozilla/5.0 ASUS-BIOS-inventory/1'})
    return build_opener(OfficialRedirect()).open(req, timeout=90)


def select_release(payload, model):
    result = payload['Result']
    returned = result.get('Model')
    if payload.get('Status') != 'SUCCESS' or (returned and returned.casefold() != model.casefold()):
        raise ValueError('Support endpoint did not confirm the exact model')
    files = [f for group in result['Obj'] if group['Name'].strip().upper() == 'BIOS'
             for f in group['Files'] if re.fullmatch(r'\d+', str(f.get('Version', '')))]
    if not files:
        raise ValueError('No versioned BIOS entries')
    def beta(f):
        return bool(re.search(r'\bbeta\b|测试版|測試版', ' '.join(str(f.get(k, ''))
                            for k in ('Version', 'Title', 'Description')), re.I))
    # A missing affirmative release flag alone does not establish a beta release.
    stable = [f for f in files if str(f.get('IsRelease', '')) == '1' and not beta(f)]
    candidates = stable or [f for f in files if beta(f)]
    if not candidates:
        raise ValueError('Official release status ambiguous')
    newest = max(candidates, key=lambda f: (date.fromisoformat(f['ReleaseDate'].replace('/', '-')),
                                            int(f['Version'])))
    if not returned:
        # Legacy GetPDBIOS omits Result.Model; establish identity from the asset itself.
        asset = urlsplit(newest['DownloadUrl']['Global'])
        filename = PurePosixPath(asset.path).name
        stem = re.sub(r'-ASUS-\d+\.zip$', '', filename, flags=re.I)
        canonical = lambda text: re.sub('[^a-z0-9]', '', text.casefold())
        query_model = parse_qs(asset.query).get('model')
        if (canonical(stem) != canonical(model)
                or (query_model and [s.casefold() for s in query_model] != [model.casefold()])):
            raise ValueError('Legacy entry lacks exact model identity')
    return newest, not bool(stable)


def get_listing(model):
    failures = []
    for site in REGIONS:
        for endpoint in APIS:
            query = urlencode(dict(website=site, model=model, cpu='', LevelTagId='0'))
            url = f'https://{API_HOST}/support/{endpoint}?{query}'
            try:
                with open_official(url, API_HOST) as response:
                    data = response.read(4 * 1024 * 1024 + 1)
                if len(data) > 4 * 1024 * 1024:
                    raise ValueError('Oversized metadata')
                payload = json.loads(data.decode('utf-8-sig'))
                record, is_beta = select_release(payload, model)
                return url, payload, record, is_beta
            except (ValueError, TypeError, KeyError, URLError, TimeoutError, OSError) as exc:
                failures.append(f'{site}/{endpoint}: {exc}')
    raise RuntimeError('\n'.join(failures))


def sha256(path):
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        while block := stream.read(1024 * 1024):
            digest.update(block)
        return digest.hexdigest()


def write_verified(source, dest, limit, expected=None):
    digest = hashlib.sha256()
    total = 0
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, suffix='.part') as fp:
            tmp = Path(fp.name)
            while block := source.read(1024 * 1024):
                total += len(block)
                if total > limit:
                    raise ValueError('Object too large')
                digest.update(block)
                fp.write(block)
        computed = digest.hexdigest()
        if not total or (expected and computed != expected):
            raise ValueError(f'Empty object or SHA-256 mismatch for {dest.name}')
        try:
            # Publish a complete file without replacing a baseline created by another fetch.
            if os.name == 'nt':
                os.rename(tmp, dest)
            else:
                os.link(tmp, dest)
        except FileExistsError:
            if sha256(dest) != computed:
                raise FileExistsError(f'Existing baseline differs: {dest}')
        return computed
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def retrieve(board, url, expected, cap_expected=None):
    folder = ROOT / 'bios_raw' / board
    folder.mkdir(parents=True, exist_ok=True)
    zip_url = check_url(quote(urljoin('https://' + CDN_HOST, url),
                              safe=':/?=&%._-'), {CDN_HOST})
    name = PurePosixPath(urlsplit(zip_url).path).name
    if not re.fullmatch(r'[A-Za-z0-9_.()-]+\.zip', name, re.I):
        raise ValueError('Unsupported archive name')
    if not re.fullmatch('[0-9a-f]{64}', expected):
        raise ValueError('ASUS did not publish a valid package digest')
    archive = folder / name
    if not archive.is_file() or sha256(archive) != expected:
        with open_official(zip_url, CDN_HOST) as response:
            write_verified(response, archive, MAX_ZIP, expected)
    with zipfile.ZipFile(archive) as zf:
        caps = [m for m in zf.infolist() if m.filename.lower().endswith('.cap')]
        if len(caps) != 1 or caps[0].file_size > MAX_ZIP:
            raise ValueError('Ambiguous or oversized capsule member')
        cap_name = PurePosixPath(caps[0].filename).name
        if not re.fullmatch(r'[A-Za-z0-9_.()-]+\.cap', cap_name, re.I):
            raise ValueError('Unsupported capsule filename')
        cap = folder / cap_name
        with zf.open(caps[0]) as stream:
            if cap_expected and cap.is_file() and sha256(cap) == cap_expected:
                cap_digest = digest_stream(stream)
                if cap_digest != cap_expected:
                    raise ValueError('Published CAP digest differs from its ZIP member')
            else:
                cap_digest = write_verified(stream, cap, MAX_ZIP, cap_expected)
    return zip_url, archive, cap, cap_digest


def fetch_pinned(board):
    doc = json.loads((ROOT / 'boards' / board / 'board.yaml').read_text(encoding='utf-8'))
    if doc['board_slug'] != board or doc['model'] != BOARDS[board][0]:
        raise ValueError('Published board identity differs from selector')
    baseline = doc['baseline']
    if (baseline['zip_sha256'] != baseline['vendor_sha256'] or
            not re.fullmatch('[0-9a-f]{64}', baseline['cap_sha256'])):
        raise ValueError('Invalid published baseline digests')
    _, archive, cap, digest = retrieve(board, baseline['download_url'], baseline['zip_sha256'], baseline['cap_sha256'])
    if ((ROOT / baseline['zip_path']).resolve(), (ROOT / baseline['cap_path']).resolve()) != (archive, cap):
        raise ValueError('Published filenames differ from the official archive')
    print(f"{board} {baseline['version']} ZIP {baseline['zip_sha256']} CAP {digest}")


def fetch(board):
    model = BOARDS[board][0]
    api, payload, entry, beta = get_listing(model)
    expected = str(entry.get('sha256', '')).lower()
    zip_url, archive, cap, cap_digest = retrieve(board, entry['DownloadUrl']['Global'], expected)
    folder = archive.parent
    version = str(entry['Version'])
    write_json(folder / f'GetPDBIOS-{version}.json', payload)
    evidence = dict(board_slug=board, model=model, api_url=api, version=version,
                    date=entry['ReleaseDate'], is_beta=beta, download_url=zip_url,
                    zip_path=archive.relative_to(ROOT).as_posix(), zip_sha256=expected,
                    cap_path=cap.relative_to(ROOT).as_posix(), cap_sha256=cap_digest,
                    vendor_sha256=expected, vendor_sha256_object='ZIP',
                    vendor_description=html.unescape(entry.get('Description') or ''))
    write_json(folder / f'baseline-{version}.json', evidence)
    print(f'{board} {version} ZIP {expected} CAP {cap_digest}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board', choices=list(BOARDS), required=True)
    parser.add_argument('--pinned', action='store_true', help='Recover the exact version and both hashes in board.yaml.')
    args = parser.parse_args()
    if args.pinned:
        fetch_pinned(args.board)
    else:
        fetch(args.board)
