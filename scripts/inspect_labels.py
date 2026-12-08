"""Compare Tiano IFR Label numbers in decompressed OEM form bytes with the pinned text renderer."""

import argparse
import hashlib
import json
import re
from collections import Counter
from uuid import UUID

from board_inventory import BOARDS, ROOT
from ifr_index import uefi_operations
from verify_baselines import digest_stream


TIANO = UUID('0f0b1735-87a0-4193-b266-538c38af48ce').bytes_le
LABEL = re.compile(rb'^0x([0-9a-f]+):\s+Guid Guid: 0F0B1735-87A0-4193-B266-538C38AF48CE,'
                   rb' ExtendedOpCode: Label, LabelNumber: (0x[0-9a-f]+)\b', re.I)


def inspect(board, details=False, include_matches=False):
    index = json.loads((ROOT/'work'/board/'ifr/index.json').read_bytes())
    cap = ROOT/index['cap']
    with cap.open('rb') as stream:
        observed_cap = digest_stream(stream)
    if index['board_slug'] != board or observed_cap != index['cap_sha256']:
        raise ValueError('Board or CAP identity mismatch')
    counts = Counter()
    differences = []
    matches = []
    for module in index['modules']:
        forms = {p['index']:p for p in module['packages'] if p['kind']=='form' and p['format']=='uefi'}
        if not forms:
            continue
        binary = (ROOT/module['origins'][0]['path']).read_bytes()
        if hashlib.sha256(binary).hexdigest() != module['sha256']:
            raise ValueError('Extracted module changed')
        for form_id,form in sorted(forms.items()):
            # A number is encoded in the form itself. No prompt or string-package association is inferred.
            rendering = next((t for t in module['texts'] if t['format']=='uefi' and t['form_index']==form_id),None)
            rendered = {}
            if rendering:
                data = (ROOT/rendering['path']).read_bytes()
                if hashlib.sha256(data).hexdigest() != rendering['sha256']:
                    raise ValueError('Rendered IFR source changed')
                for line_number,line in enumerate(data.splitlines(),1):
                    match = LABEL.match(line)
                    if match:
                        rendered[int(match[1],16)] = (int(match[2],16),line_number)
            for pos,op in uefi_operations(binary,form).items():
                if (op['opcode'] != 0x5f or op['size'] != 21
                        or binary[pos+2:pos+18] != TIANO or binary[pos+18] != 0):
                    continue
                raw = binary[pos:pos+21]
                number = int.from_bytes(raw[19:21],'little')
                parsed,line = rendered.get(pos,(None,None))
                status = 'unrendered' if parsed is None else 'match' if parsed==number else 'mismatch'
                counts[status] += 1
                if details and (status != 'match' or include_matches):
                    rows = matches if status == 'match' else differences
                    rows.append(dict(module_sha256=module['sha256'],form_package_index=form_id,
                        module_offset=pos,raw_hex=raw.hex(),raw_label=number,rendered_label=parsed,
                        text=rendering['path'] if rendering else None,
                        text_sha256=rendering['sha256'] if rendering else None,line=line,status=status))
    result = dict(board_slug=board,cap_sha256=observed_cap,scope='one rendering per deduplicated module/form package',
                  counts=dict(counts),differences=differences)
    if include_matches:
        result['matches'] = matches
    return result


def verify_published():
    catalog = json.loads((ROOT/'docs/IFR_LABEL_AUDIT.json').read_bytes())
    by_board = {row['board_slug']:row for row in catalog['boards']}
    if len(catalog['boards']) != len(BOARDS) or set(by_board) != set(BOARDS):
        raise ValueError('Published Label audit board list differs')
    fields = ('module_sha256','form_package_index','module_offset','raw_label','rendered_label',
              'raw_hex','text_sha256','line')
    totals = Counter()
    for board,entry in by_board.items():
        observed = inspect(board,True,include_matches=True)
        counts = {key:observed['counts'].get(key,0) for key in ('match','mismatch','unrendered')}
        counts['total'] = sum(counts.values())
        totals.update(counts)
        if entry['cap_sha256'] != observed['cap_sha256'] or entry['counts'] != counts:
            raise ValueError(f'The published Label identity or count differs: {board}')
        for group in ('matches','differences'):
            expected = sorted(tuple(row[key] for key in fields) for row in entry.get(group,[]))
            actual = sorted(tuple(row[key] for key in fields) for row in observed[group])
            if expected != actual:
                raise ValueError(f'The published Label {group} differ from the source material: {board}')
    if catalog['totals'] != dict(totals):
        raise ValueError('The published Label totals differ from the source material')
    return len(by_board)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board',choices=BOARDS,required=True)
    parser.add_argument('--details',action='store_true',help='Include each mismatched or unrendered IFR label.')
    args = parser.parse_args()
    print(json.dumps(inspect(args.board,args.details),indent=2))
