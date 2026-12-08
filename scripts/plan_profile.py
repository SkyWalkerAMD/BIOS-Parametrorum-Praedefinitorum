"""Read-only build planning. Resolve pins and encoded values, emit a review list to stdout."""

import argparse
import json
import re
from datetime import date
from pathlib import Path
from string import ascii_lowercase

if __package__:
    from .board_inventory import BOARDS, ROOT
else:
    from board_inventory import BOARDS, ROOT


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def plan(profile, cap=None, *, root=ROOT, _reviewed_map=None):
    keys = {'schema_version','board_slug','bios_version','cap_sha256','profile','mode','settings'}
    if (not isinstance(profile, dict) or set(profile) != keys or type(profile['schema_version']) is not int
            or profile['schema_version'] != 1 or profile['mode'] != 'review-only'):
        raise ValueError('Invalid profile shape, schema version or mode')
    board = profile['board_slug']
    if not isinstance(board, str) or board not in BOARDS:
        raise ValueError('Unknown board')
    if not isinstance(profile['profile'], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,47}',profile['profile']):
        raise ValueError('Invalid profile name')
    folder = Path(root)/'boards'/board
    identity = load(folder/'board.yaml')
    base = identity['baseline']
    if (profile['bios_version'], profile['cap_sha256']) != (base['version'], base['cap_sha256']):
        raise ValueError('Profile pin does not match the reviewed OEM baseline')
    if cap:
        import hashlib
        with Path(cap).open('rb') as stream:
            h = hashlib.sha256()
            while data := stream.read(1024 * 1024):
                h.update(data)
        if h.hexdigest() != profile['cap_sha256']:
            raise ValueError('Input CAP hash mismatch')
    if not isinstance(profile['settings'],list):
        raise ValueError('Settings must be an array')
    resolved, seen = [], set()
    spans = {}
    if profile['settings']:
        doc = load(folder/'maps'/'verified.json') if _reviewed_map is None else _reviewed_map
        if doc['cap_sha256'] != profile['cap_sha256'] or doc['board_slug'] != board:
            raise ValueError('Map pin mismatch')
        mapping = {(r['module_sha256'],r['module_offset']):r for r in doc['records']}
        for desired in profile['settings']:
            if not isinstance(desired,dict) or set(desired) != {'module_sha256','module_offset','value_encoded'}:
                raise ValueError('Invalid setting shape')
            module, offset, value = (desired[k] for k in ('module_sha256','module_offset','value_encoded'))
            if not isinstance(module,str) or not re.fullmatch(r'[a-f0-9]{64}',module) or type(offset) is not int or offset < 0:
                raise ValueError('Invalid module pin or coordinate')
            key = module,offset
            if key in seen or key not in mapping:
                raise ValueError(f'Duplicate or unreviewed setting {key}')
            seen.add(key)
            item = mapping[key]
            width = item.get('width_bytes')
            if (item.get('kind') not in ('OneOf','CheckBox','Numeric') or item.get('bit_scope')
                    or type(value) is not int or value < 0 or not item.get('within_declared_store')
                    or width not in (1,2,4,8) or value >= 1 << (width*8)):
                raise ValueError(f'Unsupported storage or encoded value: {key}')
            store=item.get('store') or {}
            start=item.get('byte_offset')
            if start is not None:
                scope=(item.get('formset_guid'),store.get('kind'),store.get('guid'),
                       store.get('name'),store.get('size'))
                occupied=spans.setdefault(scope,[])
                if any(start < end and start+width > first for first,end in occupied):
                    raise ValueError(f'Overlapping settings in the same declared store: {key}')
                occupied.append((start,start+width))
            # Even a statically valid value is held for unit/guard/callback and hardware review.
            selected_options = []
            if item['kind'] == 'OneOf':
                for opt in item['options']:
                    match = re.search(r'\bValue: (0x[0-9a-fA-F]+|\d+)\b',opt['text'])
                    if match and int(match[1],0) == value:
                        selected_options.append(opt)
                if not selected_options:
                    raise ValueError(f'Undeclared OneOf value: {key}')
            elif item['kind'] == 'CheckBox' and value not in (0,1):
                raise ValueError(f'Invalid checkbox value: {key}')
            elif item['kind'] == 'Numeric':
                lo, hi, step = (item.get(field) for field in ('min_encoded','max_encoded','step_encoded'))
                if lo is None or hi is None or not lo <= value <= hi or (step and (value-lo)%step):
                    raise ValueError(f'Value violates encoded range or step: {key}')
            resolved.append(dict(prompt=item['prompt'],value_encoded=value,decision='HOLD_FOR_REVIEW',
                                 module_sha256=module,module_offset=offset,source=item.get('source'),line=item.get('line'),
                                 formset_guid=item.get('formset_guid'),form=item.get('form_title'),store=store,
                                 byte_offset=start,width_bytes=width,matching_options=selected_options,
                                 callback=item.get('callback_flag'),conditions=item.get('conditions',[]),
                                 condition_definitions=item.get('condition_definitions',{}),
                                 review_note=item.get('review_note'),hardware='UNVERIFIED_ON_HW'))
    stem = f"{identity['prefix']}_v{base['version']}_{profile['profile']}_{date.today():%Y%m%d}"
    used = {p.stem.casefold() for p in (folder/'builds').rglob('*')
            if p.is_dir() or p.suffix.lower() in ('.cap','.sha256')}
    proposed = next((stem+s for s in ('',*ascii_lowercase[1:]) if (stem+s).casefold() not in used),None)
    if proposed is None:
        raise ValueError('All daily revision letters for this board/profile have been allocated')
    return dict(board_slug=board,baseline=base['version'],mode='review-only',proposed_stem=proposed,
                cap_bytes_written=0,hardware='UNVERIFIED_ON_HW',settings=resolved)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',type=Path)
    parser.add_argument('--cap',type=Path,help='Optional read-only verification of the local OEM capsule.')
    args = parser.parse_args()
    try:
        print(json.dumps(plan(load(args.profile),args.cap),indent=2,ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(2,str(error)+'\n')
