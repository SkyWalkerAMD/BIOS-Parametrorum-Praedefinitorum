"""Replay the child expression of each scoped IFR Default in a board's reviewed questions."""

import argparse
import hashlib
import json

from board_inventory import BOARDS, ROOT
from ifr_index import uefi_operations


def expressions(board):
    doc = json.loads((ROOT/'boards'/board/'maps/verified.json').read_bytes())
    index = json.loads((ROOT/'work'/board/'ifr/index.json').read_bytes())
    if doc['cap_sha256'] != index['cap_sha256'] or doc['board_slug'] != board or index['board_slug'] != board:
        raise ValueError('Board or CAP mismatch')
    modules = {m['sha256']: m for m in index['modules']}
    sources = {}
    for question in doc['records']:
        digest = question['module_sha256']
        if not question['defaults']:
            continue
        if digest not in sources:
            module = modules[digest]
            binary = (ROOT/module['origins'][0]['path']).read_bytes()
            if hashlib.sha256(binary).hexdigest() != digest:
                raise ValueError('HII module digest mismatch')
            operations = {}
            for package in module['packages']:
                if package['kind']=='form' and package['format']=='uefi':
                    operations.update(uefi_operations(binary,package))
            sources[digest] = binary,operations
        binary,ops = sources[digest]
        for entry in question['defaults']:
            start = entry['module_offset']
            op = ops[start]
            if op['opcode'] != 0x5b:
                raise ValueError('Expected EFI_IFR_DEFAULT at the recorded offset')
            if not (binary[start+1] & 0x80):
                continue
            parent = op['parent']
            while parent is not None and parent != question['module_offset']:
                parent = ops[parent]['parent']
            if parent is None:
                raise ValueError('Default lies outside the selected question')
            stop = op['end'] + ops[op['end']]['size']
            body = binary[start+op['size']:stop]
            literal = None
            # EFI_IFR_VALUE scope, one unscoped typed integer, then END for VALUE and DEFAULT.
            widths = {0x42:1,0x43:2,0x44:4,0x45:8}
            if len(body)>=9 and body[:2]==b'\x5a\x82' and body[2] in widths:
                width = widths[body[2]]
                if (body[3] == width+2 and len(body)==width+8
                        and body[-4:]==b'\x29\x02\x29\x02'):
                    literal = int.from_bytes(body[4:4+width],'little')
            yield dict(module_sha256=digest,question_offset=question['module_offset'],prompt=question['prompt'],
                       default_line=entry['line'],default_offset=start,default_id=int.from_bytes(binary[start+2:start+4],'little'),
                       expression_hex=body.hex(),constant_encoded=literal,
                       applicable_conditions=entry.get('conditions'),hardware='UNVERIFIED_ON_HW')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--board',required=True,choices=list(BOARDS))
    args=cli.parse_args()
    print(json.dumps(list(expressions(args.board)),ensure_ascii=True,indent=2))
