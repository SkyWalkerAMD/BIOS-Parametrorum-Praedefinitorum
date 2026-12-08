"""Replay published IFR rows against the pinned CAP's current extraction, even when the run directory changes."""

import argparse
import hashlib
import json
from collections import defaultdict

from board_inventory import BOARDS, ROOT
from hii_packages import package_lists, pair_status
from hii_binding import paired_packages
from inspect_parameters import extract
import re


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def replay(board):
    doc=load(ROOT/'boards'/board/'maps/verified.json')
    index=load(ROOT/'work'/board/'ifr/index.json')
    if (doc['board_slug'] != board or index['board_slug'] != board
            or doc['cap_sha256'] != index['cap_sha256']):
        raise ValueError(f'Board or CAP pin mismatch: {board}')
    all_modules={m['sha256']:m for m in index['modules']}
    groups=defaultdict(list)
    identities=set()
    for row in doc['records']:
        key=(row['module_sha256'],row['module_offset'])
        if key in identities:
            raise ValueError(f'Duplicate module offset {key}')
        identities.add(key)
        groups[(row['module_sha256'],row['source_sha256'])].append(row)
    for (mh,th), expected in groups.items():
        module=all_modules[mh]
        binary=(ROOT/module['origins'][0]['path']).read_bytes()
        if hashlib.sha256(binary).hexdigest()!=mh:
            raise ValueError(f'Changed original module {mh}')
        text=next((t for t in module['texts'] if t['sha256']==th),None)
        if not text:
            raise ValueError(f'Missing original rendering {th}')
        pkgs={(p['kind'],p['format'],p['index']):p for p in module['packages']}
        pairing,_=pair_status(package_lists(binary),pkgs['form',text['format'],text['form_index']],
                              pkgs['string',text['format'],text['string_index']])
        witness=paired_packages(binary,module['packages']).get((text['form_index'],text['string_index'])) if pairing=='unknown' else None
        if pairing!='same_declared_list' and not witness:
            raise ValueError(f'Unproven string/form binding: {mh}/{th}')
        matches=[]
        prompts='^(?:'+'|'.join(re.escape(r['prompt']) for r in expected)+')$'
        extract(module,text,binary,[('replay',re.compile(prompts))],matches)
        current={r['module_offset']:r for r in matches}
        for row in expected:
            if row.get('binding')!=witness:
                raise ValueError(f'Binding witness differs at {mh}/{row["module_offset"]}')
            observed=current.get(row['module_offset'],{})
            for field in ('prompt','kind','module_sha256','ffs_guid','formset_guid','form_id',
                          'form_title','prompt_token','question_id','store_id','store','selector_raw',
                          'byte_offset','width_bytes','bit_scope','within_declared_store','min_encoded',
                          'max_encoded','step_encoded','min_chars','max_chars','question_flags','callback_flag',
                          'line','opcode','conditions','condition_definitions','options','defaults'):
                if row.get(field)!=observed.get(field) or field not in observed:
                    raise ValueError(f'{board}/{mh}/{row["module_offset"]}: {field} differs')
    return len(identities)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board',choices=list(BOARDS),required=True)
    args=parser.parse_args()
    print(f'{args.board}: {replay(args.board)} source-verified records')
