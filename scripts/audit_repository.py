"""Audit the Git-visible file set, baseline identities, profile templates and static evidence pins."""

import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

from board_inventory import BOARDS, ROOT
from inspect_parameters import TOPICS
from plan_profile import plan
from verify_baselines import verify


MAX_PUBLIC_FILE_BYTES = 5_000_000


def git(*args):
    return subprocess.run(['git', *args], check=True, cwd=ROOT, capture_output=True).stdout


def staged_file_objects():
    # The cached diff compares to HEAD, or to an empty tree on an unborn branch.
    raw = git('diff', '--cached', '--raw', '--no-abbrev', '--no-renames', '--diff-filter=AMT', '-z')
    fields = raw.split(b'\0')
    entries = {}
    for i in range(0, len(fields) - 1, 2):
        _, mode, _, blob, _ = fields[i].split()
        entries[fields[i + 1].decode('utf-8')] = (mode, blob.decode('ascii'))
    return entries


def broken_public_links(name, source, public_names):
    fenced = False
    for number,line in enumerate(source.splitlines(),1):
        if line.lstrip().startswith(('```','~~~')):
            fenced = not fenced
            continue
        if fenced:
            continue
        for target in re.findall(r'\[[^\]]+\]\((<[^>]+>|[^)\s]+)\)',line):
            url = urlsplit(target.strip('<>'))
            if url.scheme or url.netloc or not url.path:
                continue
            relative = posixpath.normpath(posixpath.join(posixpath.dirname(name),unquote(url.path)))
            if relative != '.' and relative not in public_names and not any(n.startswith(relative+'/') for n in public_names):
                yield f'Unresolvable public Markdown link at {name}:{number}: {target}'


def check_cross_board_sources():
    catalog=json.loads((ROOT/'schemas/parameter_catalog.yaml').read_bytes())
    flash=json.loads((ROOT/'docs/FLASH_CHANNELS.json').read_bytes())
    signatures=json.loads((ROOT/'docs/CAPSULE_SIGNATURES.json').read_bytes())['boards']
    signed_boards={row['board_slug']:row for row in signatures}
    channels={row['board_slug']:row for row in flash['boards']}
    expected_topics={topic for group in TOPICS.values() for topic in group}
    if (set(catalog['boards'])!=set(BOARDS) or len(flash['boards'])!=len(BOARDS)
            or len(signatures)!=len(BOARDS) or set(signed_boards)!=set(BOARDS)
            or set(channels)!=set(BOARDS) or set(catalog['topics'])!=expected_topics or len(catalog['categories'])!=9):
        raise ValueError('Board, topic or category coverage differs from the public catalog')
    rows=memberships=supplemental=0
    for board in BOARDS:
        folder=ROOT/'boards'/board
        identity=json.loads((folder/'board.yaml').read_bytes())
        data=(folder/'maps/verified.json').read_bytes()
        mapping=json.loads(data)['records']
        entry=catalog['boards'][board]
        channel=channels[board]
        baseline=identity['baseline']
        receipt=identity['capsule_verification']
        proof=signed_boards[board]
        if (receipt['cap_sha256']!=baseline['cap_sha256'] or proof['cap_sha256']!=baseline['cap_sha256']
                or receipt['hardware']!=proof['hardware_acceptance'] or receipt['evidence']!='docs/CAPSULE_SIGNATURES.json'):
            raise ValueError(f'Capsule verification summary differs from the published proof: {board}')
        for local,public in (('payload_signature','payload_signature'),('secondary_signature','key_signature')):
            if receipt[local]['message_sha256']!=proof[public]['message_sha256'] or receipt[local]['verified']!=proof[public]['verified']:
                raise ValueError(f'Capsule message digest or result differs from the published proof: {board}/{local}')
        sidecar=folder/'maps/runtime-bindings.json'
        extra=len(json.loads(sidecar.read_bytes())['records']) if sidecar.is_file() else 0
        if (entry['map_sha256']!=hashlib.sha256(data).hexdigest() or entry['main_question_positions']!=len(mapping)
                or entry['supplemental_positions']!=extra or entry['cap_sha256']!=baseline['cap_sha256']
                or entry['bios_version']!=baseline['version']):
            raise ValueError(f'Parameter catalog does not match board maps: {board}')
        if (channel['model']!=identity['model'] or channel['prefix']!=identity['prefix']
                or any(channel['baseline'][k]!=baseline[k] for k in ('version','zip_sha256','cap_sha256'))
                or channel['flashback']['short_name']!=identity['flashback_name']
                or channel['flashback']['automatic_rename_allowed']!=identity['automatic_flashback_rename_allowed']):
            raise ValueError(f'Flash channel matrix does not match the board: {board}')
        rows+=len(mapping)
        memberships+=sum(len(r['topics']) for r in mapping)
        supplemental+=extra
    summary=catalog['summary']
    if (rows,memberships,supplemental,rows+supplemental)!=(summary['main_question_positions'],
            summary['main_topic_memberships'],summary['supplemental_code_bound_positions'],
            summary['total_distinct_positions_including_supplement']):
        raise ValueError('Published cross-board totals disagree with the maps')


def audit(local_evidence=False):
    problems = []
    observed_baselines = []
    replays = {}
    label_boards = 0
    capsule_signatures = 0
    def check(condition, why):
        if not condition:
            problems.append(why)
    expected = 'https://github.com/SkyWalkerAMD/BIOS-Parametrorum-Praedefinitorum.git'
    check(git('branch','--show-current').decode().strip()=='main','Expected branch main')
    check(git('remote','get-url','origin').decode().strip()==expected,'Unexpected origin fetch URL')
    check(git('remote','get-url','--push','origin').decode().strip()==expected,'Unexpected origin push URL')
    names = set(s.decode('utf-8') for s in git('ls-files','--cached','--others','--exclude-standard','-z').split(b'\0') if s)
    staged = staged_file_objects()
    unsafe = {'work','bios_raw','tools','out','.tmp-codex','.venv','__pycache__','node_modules','.pytest_cache'}
    extensions = {'.exe','.dll','.efi','.cap','.rom','.img','.fd','.zip','.bin','.7z','.gz','.qcow2','.vhdx'}
    secrets = re.compile(rb'-----BEGIN (?:[A-Z0-9 ]*?)PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}'
                         rb'|github_pat_[A-Za-z0-9_]{35,}|(?:AKIA|ASIA)[0-9A-Z]{16}|sk-(?:proj-)?[A-Za-z0-9_-]{35,}'
                         rb'|xox[baprs]-[0-9A-Za-z-]{15,}|https?://[^ /:@\r\n]+:[^ /\r\n@]+@')
    local_drive = re.compile(rb'(?i)(?<![A-Za-z0-9+._-])[a-z]:[\\/]|\\\\[?]\\')
    # A hosted share uses two separators before the host and one before the share, including in JSON.
    # Require a recognizable name or another path segment to distinguish a pair of single regex escapes.
    hosted_unc = re.compile(
        rb'(?<![\w\\])(?P<sep>\\{1,2})(?P=sep)'
        rb'(?:[A-Za-z0-9][\w.-]+(?P=sep)[\w$.\x80-\xff-]|'
        rb'[A-Za-z0-9](?P=sep)[\w$.\x80-\xff-](?:[\w$.\x80-\xff-]|(?P=sep)))')
    local_username = os.getenv('USERNAME') if os.name == 'nt' else None
    for name in sorted(names):
        path = ROOT / name
        parts = [x.lower() for x in Path(name).parts]
        if (path.is_symlink() or not path.is_file() or ('passwd' in parts and name != 'passwd/README.md')
                or any(x in unsafe or x.endswith('.dump') or x.startswith('_tmp-release-') for x in parts)):
            problems.append(f'Excluded/missing file in review set: {name}')
            continue
        if (path.suffix.lower() in extensions or name.lower().endswith(('.ifr.txt','.report.txt'))
                or path.stat().st_size > MAX_PUBLIC_FILE_BYTES):
            problems.append(f'Binary or oversized file: {name}')
            continue
        data = path.read_bytes()
        if name in staged:
            mode, blob = staged[name]
            if mode not in (b'100644', b'100755'):
                problems.append(f'Non-regular staged file: {name}')
            elif int(git('cat-file', '-s', blob)) > MAX_PUBLIC_FILE_BYTES:
                problems.append(f'Binary or oversized staged file: {name}')
            else:
                check(git('cat-file', 'blob', blob) == data, f'Staged content differs from reviewed file: {name}')
        check(b'\r' not in data and b'\0' not in data, f'Non-LF or binary content: {name}')
        check(not re.search(rb'[ \t]+$',data,re.M),f'Trailing whitespace: {name}')
        check(not data.endswith(b'\n\n'),f'Extra blank line at EOF: {name}')
        try:
            source = data.decode('utf-8')
            if name.endswith('.md'):
                problems.extend(broken_public_links(name, source, names))
        except UnicodeDecodeError:
            problems.append(f'Invalid UTF-8: {name}')
        check(not secrets.search(data), f'Potential credential in {name}')
        check(not local_drive.search(data), f'Local drive path in {name}')
        check(not hosted_unc.search(data), f'Local UNC path in {name}')
        if local_username:
            check(local_username.casefold().encode() not in data.lower(), f'Local account name in {name}')
    for name in ('README.md','.gitignore','.gitattributes','docs/PLAN.md','docs/PARAMETER_MATRIX.md',
                 'docs/REDTEAM_REPORT.md','docs/REPO_RELEASE_POLICY.md','docs/IFR_LABEL_AUDIT.json',
                 'docs/FLASH_CHANNELS.json','docs/CAPSULE_SIGNATURES.json','schemas/parameter_catalog.yaml',
                 'schemas/profile.schema.json'):
        check(name in names,f'Missing public file: {name}')
    for b in BOARDS:
        prefix = 'boards/'+b+'/'
        for suffix in ('README.md','board.yaml','builds/README.md','profiles/template.json','maps/verified.json'):
            check(prefix+suffix in names,f'Missing board file: {prefix+suffix}')
        try:
            doc=json.loads((ROOT/prefix/'board.yaml').read_text(encoding='utf-8'))
            mapping=json.loads((ROOT/prefix/'maps/verified.json').read_text(encoding='utf-8'))
            base=doc['baseline']
            check(doc['model']==BOARDS[b][0] and doc['prefix']==BOARDS[b][1],f'Model or prefix mismatch: {b}')
            check(doc['board_slug']==b==mapping['board_slug'] and base['cap_sha256']==mapping['cap_sha256'],
                  f'Identity mismatch: {b}')
            for key in ('zip_sha256','cap_sha256','vendor_sha256'):
                check(bool(re.fullmatch('[0-9a-fA-F]{64}',base[key])),f'Invalid digest {key}: {b}')
            check(base['vendor_sha256'].lower()==base['zip_sha256'].lower(),f'Published ZIP digest mismatch: {b}')
            if b.endswith('trx50-sage-wifi-a') and base['version']=='0705':
                check(doc.get('flashback_name') is None and not doc.get('automatic_flashback_rename_allowed'),
                      'TRX50 WIFI A naming conflict must stay closed on the 0705 baseline')
            template=json.loads((ROOT/prefix/'profiles/template.json').read_text(encoding='utf-8'))
            plan(template)
            if local_evidence:
                observed_baselines.append(verify(b,False))
                from replay_maps import replay
                from replay_runtime_bindings import replay_runtime_bindings
                replays[b] = {'primary':replay(b),'supplemental':replay_runtime_bindings(b)}
        except (ValueError, OSError, TypeError, KeyError) as exc:
            problems.append(f'{b}: {exc}')
    try:
        check_cross_board_sources()
    except (ValueError,OSError,TypeError,KeyError) as exc:
        problems.append(f'Cross-board catalog or flash matrix: {exc}')
    if local_evidence:
        try:
            manifest=json.loads((ROOT/'bios_raw/manifest.json').read_text(encoding='utf-8'))
            rows=manifest['boards']
            by_board={row['board_slug']:row for row in rows}
            check(manifest['schema_version']==1 and len(by_board)==len(rows)==len(BOARDS)
                  and set(by_board)==set(BOARDS),'Incomplete or duplicated OEM manifest entries')
            for observed in observed_baselines:
                b=observed['board_slug']
                check(by_board.get(b)==observed,f'OEM manifest disagrees with independently hashed baseline: {b}')
        except (ValueError,OSError,TypeError,KeyError) as exc:
            problems.append(f'Invalid local OEM manifest: {exc}')
        try:
            from inspect_labels import verify_published
            label_boards = verify_published()
        except (ValueError,OSError,TypeError,KeyError) as exc:
            problems.append(f'IFR Label audit: {exc}')
        try:
            from verify_capsule_signatures import verify_published as verify_signatures
            capsules=verify_signatures(BOARDS)
            capsule_signatures=sum(int(row[k]['verified']) for row in capsules for k in ('payload_signature','key_signature'))
        except (ValueError,OSError,TypeError,KeyError) as exc:
            problems.append(f'OEM capsule signature evidence: {exc}')
    probes = ['bios_raw/example/oem.zip','work/example/unpacked/a','work/example/ifr/b',
              'work/orchestration_ledger.json','tools/example.exe','out/example/diff_report.json','.tmp-codex/tmp/probe']
    for probe in probes:
        proc=subprocess.run(['git','check-ignore','-q','--no-index',probe],cwd=ROOT)
        check(proc.returncode==0,f'Not ignored: {probe}')
    result = {'boards':len(BOARDS),'git_visible_files':len(names),'local_evidence_checked':local_evidence,
              'problems':problems}
    if local_evidence:
        result.update(verified_oem_pairs=len(observed_baselines),label_audit_boards=label_boards,
                      verified_embedded_signatures=capsule_signatures,
                      questions_replayed=replays)
    return result


if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--local-evidence',action='store_true')
    result=audit(cli.parse_args().local_evidence)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    raise SystemExit(bool(result['problems']))
