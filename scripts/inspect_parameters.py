"""Index read-only IFR evidence for one board and one specialty. Python 3.9+."""

import argparse
import hashlib
import json
import re
import struct
from collections import defaultdict
from pathlib import Path

from board_inventory import BOARDS, ROOT, write_json
from hii_packages import package_lists, pair_status
from hii_binding import paired_packages


# A matching prompt is a candidate. Specialists check its meaning and menu separately.
TOPICS = {
    'S04': {
        'cpu.ratio': r'core.{0,22}(ratio|multiplier)|ratio.{0,22}core|per.cc[dx]|CCD.{0,16}frequency|CPU clock ratio|Turbo Ratio|Core Usage|Active-Core',
        'cpu.bclk': r'BCLK.{0,18}(Frequency|Mode)|base clock|eCLK',
        'cpu.turbo_pbo': r'Turbo Boost|Precision Boost Overdrive|Core Performance Boost|turbo mode',
        'cpu.power_limits': r'Package Power Limit|Package Power Time|Turbo Time|Long Duration|Short Duration|Power Limit [12]|Time Window|\b(PPT|TDC|EDC|PL1|PL2|Tau)\b',
        'cpu.control_mode': r'CPU.{0,20}(Frequency|Clock|Ratio).{0,10}(mode|control)|OC Mode|Ai Overclock Tuner',
    },
    'S05': {
        'cpu.voltage_mode_value': r'(core|Vcore|CPU).{0,26}(Voltage|VID)|CPU.{0,10}(Offset|Override)|VRM Core',
        'cpu.vf_curve_co': r'V[/\\ ]F |V/F|curve optimizer|VF point|curve shaper',
        'cpu.svid_loadline': r'SVID|(?:AC|DC).{0,10}load.?line',
        'vrm.llc': r'load.line calibration|loadline calibration',
        'vrm.switch_current_phase': r'(VRM|CPU|SoC|VDD).{0,20}(switching frequency|current capability|phase control|thermal control|over.current|over.temperature)',
        'cpu.vccin_fivr': r'VCCIN|FIVR|CPU Input Voltage|input voltage regulator',
    },
    'S06': {
        'memory.frequency': r'(DRAM|memory).{0,15}(frequency|clock|speed|ratio)|MemClk',
        'memory.profile': r'XMP|X\.M\.P|EXPO|Ai Overclock Tuner|Overclock Tuner|D\.O\.C\.P|Memory profile',
        'memory.gear_uclk_fclk': r'Gear (?:Mode|Ratio)|Memory Controller.{0,15}Ratio|UCLK|MCLK|FCLK|Infinity Fabric Frequency',
        'memory.dimm_voltage': r'(DRAM|DIMM|PMIC|Memory).{0,16}(VDD|VPP|Voltage)|\b(VDDQ|VPP) Voltage',
        'memory.imc_soc_voltage': r'(IMC|Memory Controller|VDD2|System Agent|VCCSA|TX VDDQ|Transmitter VDDQ|SOC|VDDIO).{0,18}Voltage|VDDIO_MEM',
    },
    'S07': {
        'timing.tcl': r'\btCL\b|CAS(?:#)? (?:Write )?Latency|CasLatency',
        'timing.trcd_trp': r'tRCD|tRP\b|RAS(?:#)? to CAS|RAS(?:#)? Pre(?:charge)?\b|Row Precharge',
        'timing.tras': r'tRAS\b|RAS(?:#)? ACT|Row Active Time|Active to Precharge',
        'timing.trc': r'\btRC\b|Row Cycle Time',
        'timing.trfc': r'tRFC|Refresh Cycle Time|Refresh Recovery',
        'timing.trefi': r'tREFI|Refresh Interval',
        'timing.command_rate': r'Command Rate|Command Timing|Cmd2T|Cmd Rate|Gear Down Mode',
        'timing.secondary_tertiary': r'tRDRD|tWRWR|tRDWR|tWRRD|tFAW|tRRD|tWTR|tWR\b|tCWL|Four Activate Window',
    },
    'S08': {
        'uncore.ring_cache': r'(Ring|Cache).{0,22}(Ratio|Clock|Frequency|Volt)|Uncore.{0,15}(Ratio|Voltage)',
        'uncore.mesh': r'Mesh.{0,25}(Ratio|Clock|Frequency|Volt)|Mesh Performance',
        'uncore.fabric': r'FCLK|Fabric.{0,18}(clock|frequency|voltage)|VDDG|SOC Voltage',
    },
    'S09': {
        'function.virtualization': r'Virtualization Technology|VMX|VT.d\b|SVM Mode|\bIOMMU\b',
        'function.pcie_resources': r'Above 4G|Re.?Size BAR|SR.IOV',
        'function.pcie_link': r'Bifurcation|Bifurcat|PCI.{0,24}(Link Speed|Link Rate|Link Mode|Bandwidth)|PCIEX.{0,18}(Mode|Speed)',
        'function.core_idle': r'C.State|SpeedStep|Speed Shift|SpeedShift|SMT (?:Mode|Control)|Hyper.?Thread',
        'function.fan': r'Q.?Fan|Fan (?:Profile|Speed|Control|Curve)',
        'function.ac_loss_f1': r'Restore.{0,12}(AC Power|Power Loss)|AC (?:Power )?Loss|Wait for .{0,8}F1|Power On After',
        'function.serial_bmc': r'Serial Port|Console Redirection|BMC|IPMI',
        'function.boot': r'Launch CSM|CSM Support|Secure Boot (?:Control|Mode|Enable)|^Secure Boot$|OS Type',
    },
}

ROW = re.compile(r'^(0x[0-9A-F]+):\s*(.*?)\s*\{ ([0-9A-F ]+) \}\s*$', re.I)
QUESTION = re.compile(r'^(OneOf|Numeric|CheckBox|String) Prompt: "(.*?)", Help:', re.S)
STORE = re.compile(r'^(VarStore(?:Efi|NameValue|EFI)?) Guid: ([0-9a-f-]+), VarStoreId: (0x[0-9a-f]+)', re.I)
CONDITIONS = {'SuppressIf', 'GrayOutIf', 'DisableIf'}
BIT_GUID = '82DDD68B-9163-4187-9B27-20A8FD60A71D'


def ifr_rows(path, binary):
    lines = path.read_text(encoding='utf-8-sig').split('\n')
    pending, start = '', 0
    for line_no, line in enumerate(lines, 1):
        if not pending and re.match(r'^0x[0-9A-F]+:', line, re.I):
            pending, start = line, line_no
        elif pending:
            pending += ' ' + line.strip()
        match = ROW.fullmatch(pending)
        if not match:
            continue
        offset, desc, data = match.groups()
        raw = bytes.fromhex(data)
        off = int(offset, 16)
        if len(raw) < 2 or (raw[1] & 127) != len(raw) or binary[off:off+len(raw)] != raw:
            raise ValueError(f'Opcode does not match the original module at {path}:{start}')
        yield dict(line=start, offset=off, text=desc.strip(), raw=raw)
        pending = ''


def hexfield(text, key):
    m = re.search(r'\b' + key + r': (0x[0-9A-Fa-f]+|\d+)', text)
    return int(m[1], 0) if m else None


def span(rows, start):
    depth, end = 0, start
    for end in range(start, len(rows)):
        raw = rows[end]['raw']
        if raw[0] == 0x29:
            depth -= 1
        elif raw[1] & 128:
            depth += 1
        if depth <= 0:
            return end
    raise ValueError(f'Unclosed IFR scope at {rows[start]["line"]}')


def extract(module, rendering, binary, regexes, outlet):
    path = ROOT / rendering['path']
    if hashlib.sha256(path.read_bytes()).hexdigest() != rendering['sha256']:
        raise ValueError(f'Changed IFR text: {path}')
    rows = list(ifr_rows(path, binary))
    frames, stores = [], {}
    for i, row in enumerate(rows):
        raw, desc = row['raw'], row['text']
        word = desc.split(' ', 1)[0]
        if raw[0] == 0x29:
            if frames:
                frames.pop()
            continue
        frame = dict(kind=word, line=row['line'])
        if word == 'FormSet':
            stores = {}
            frame['identity'] = desc.partition(', Title:')[0].split()[-1]
        if word == 'Form':
            frame.update(id=hexfield(desc, 'FormId'), title=desc.partition('Title: "')[2].rpartition('"')[0])
        declared = STORE.match(desc)
        if declared:
            name = re.search(r'\bName: "(.*?)"', desc)
            stores[int(declared[3], 16)] = dict(kind=declared[1], guid=declared[2], size=hexfield(desc, 'Size'),
                                                name=name[1] if name else None, line=row['line'])
        if word in CONDITIONS and i+1 < len(rows):
            stop = span(rows, i+1)
            frame.update(module_offset=row['offset'], predicate_first_line=rows[i+1]['line'],
                         predicate_last_line=rows[stop]['line'], predicate_offset=rows[i+1]['offset'],
                         predicate_end_offset=rows[stop]['offset']+len(rows[stop]['raw']),
                         predicate_hex=' '.join(x['raw'].hex() for x in rows[i+1:stop+1]))
        if word == 'Guid' and BIT_GUID in desc.upper():
            frame['bit_varstore'] = True
        if raw[0] in (9, 0x5b):
            parent = next((f for f in reversed(frames) if 'record' in f), None)
            if parent:
                guards = [f for f in frames if f['kind'] in CONDITIONS]
                owner = parent['record']
                owner['condition_definitions'].update({str(f['line']): f.copy() for f in guards})
                group = 'options' if raw[0] == 9 else 'defaults'
                owner[group].append(dict(line=row['line'], module_offset=row['offset'],
                                         text=desc, conditions=[f['line'] for f in guards]))
        question = QUESTION.match(desc)
        if question and len(raw) >= 14:
            topics = [key for key, pat in regexes if pat.search(question[2])]
            if topics:
                qid, store_id, selector = struct.unpack_from('<HHH', raw, 6)
                store = stores.get(store_id)
                bit_scope = any(f.get('bit_varstore') for f in frames)
                form = next((f for f in reversed(frames) if f['kind'] == 'Form'), {})
                formset = next((f.get('identity') for f in reversed(frames) if f['kind']=='FormSet'), None)
                normal = bool(store and store['kind'].lower() in ('varstore', 'varstoreefi')
                              and 'VarOffset:' in desc and not bit_scope)
                width = (1 if raw[0]==6 else 1 << (raw[13] & 3)) if normal and word!='String' else None
                record = dict(topics=topics, prompt=question[2], kind=word, module_sha256=module['sha256'],
                    ffs_guid=module['origins'][0].get('ffs_guid'), formset_guid=formset, form_id=form.get('id'),
                    form_title=form.get('title'), prompt_token=int.from_bytes(raw[2:4], 'little'),
                    question_id=qid, store_id=store_id, store=store, selector_raw=selector,
                    byte_offset=selector if normal else None, width_bytes=width, bit_scope=bit_scope,
                    within_declared_store=bool(width and store['size'] is not None and selector+width<=store['size']),
                    min_encoded=hexfield(desc,'Min'), max_encoded=hexfield(desc,'Max'), step_encoded=hexfield(desc,'Step'),
                    min_chars=hexfield(desc,'MinSize'), max_chars=hexfield(desc,'MaxSize'),
                    question_flags=raw[12], callback_flag=bool(raw[12]&4),
                    line=row['line'], module_offset=row['offset'], opcode=raw.hex(), source=rendering['path'],
                    conditions=[f.copy() for f in frames if f['kind'] in CONDITIONS],
                    condition_definitions={str(f['line']):f.copy() for f in frames if f['kind'] in CONDITIONS},
                    options=[], defaults=[], hardware='UNVERIFIED_ON_HW')
                outlet.append(record)
                frame['record'] = record
        if raw[1] & 128:
            frames.append(frame)


def inspect_board(board, role, code_bound=False):
    workspace = ROOT/'work'/board
    index = json.loads((workspace/'ifr/index.json').read_text(encoding='utf-8'))
    if index['board_slug'] != board:
        raise ValueError('IFR index belongs to another board')
    compiled = [(k, re.compile(v,re.I)) for k,v in TOPICS[role].items()]
    rows, skipped = [], []
    for module in index['modules']:
        english = [x for x in module['texts'] if x['language'].lower() in ('en-us','en','eng') and x['format']=='uefi']
        if not english:
            if any(p.get('kind')=='form' for p in module['packages']):
                skipped.append(module['sha256'])
            continue
        body = (ROOT / module['origins'][0]['path']).resolve()
        if not body.is_relative_to((workspace/'unpacked').resolve()):
            raise ValueError('Module origin outside this board extraction')
        binary = body.read_bytes()
        if hashlib.sha256(binary).hexdigest() != module['sha256']:
            raise ValueError('Changed HII module: '+module['sha256'])
        lists = package_lists(binary)
        packages = {(p['format'],p['kind'],p['index']):p for p in module['packages']}
        code_pairs = paired_packages(binary,module['packages']) if code_bound else {}
        usable = []
        for rendering in english:
            form = packages['uefi','form',rendering['form_index']]
            strings = packages['uefi','string',rendering['string_index']]
            relation, _ = pair_status(lists, form, strings)
            paired = (rendering['form_index'],rendering['string_index'])
            if ((not code_bound and relation == 'same_declared_list') or
                    (code_bound and relation == 'unknown' and paired in code_pairs)):
                usable.append(rendering)
            else:
                skipped.append(module['sha256'] + ':' + relation + ':' + str(rendering['form_index']))
        for rendering in usable:
            if not (ROOT/rendering['path']).resolve().is_relative_to((workspace/'ifr').resolve()):
                raise ValueError('Rendering outside this board IFR directory')
            competing = [t for t in usable if t['form_index'] == rendering['form_index']]
            if len(competing) != 1:
                # IFRExtractor may try a Cartesian product of string/form packages.
                skipped.append(module['sha256'] + ':ambiguous form ' + str(rendering['form_index']))
                continue
            start = len(rows)
            extract(module,rendering,binary,compiled,rows)
            if code_bound:
                for record in rows[start:]:
                    record['binding'] = code_pairs[rendering['form_index'],rendering['string_index']]
    counts = {key:sum(key in r['topics'] for r in rows) for key in TOPICS[role]}
    return dict(board_slug=board, role=role, cap_sha256=index['cap_sha256'], topic_counts=counts,
                modules_with_no_english_uefi_rendering=skipped, records=rows)


def save_extraction(board, role, result, code_bound=False):
    directory = ROOT/'work'/board/'parameter-evidence'
    destination = directory/('code-bound' if code_bound else 'current')/(role+'.json')
    serialized = (json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
    digest = hashlib.sha256(serialized).hexdigest()
    snapshot = directory/'snapshots'/(digest+'.json')
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    if snapshot.exists():
        if hashlib.sha256(snapshot.read_bytes()).hexdigest() != digest:
            raise ValueError('Existing snapshot digest mismatch')
    else:
        write_json(snapshot,result)
        if hashlib.sha256(snapshot.read_bytes()).hexdigest() != digest:
            raise ValueError('Snapshot serialization mismatch')
    write_json(destination, result)
    return destination


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--board', required=True, choices=list(BOARDS))
    cli.add_argument('--role', required=True, choices=list(TOPICS))
    cli.add_argument('--code-bound',action='store_true',help='Index additional forms linked by checked PE instructions.')
    args = cli.parse_args()
    result = inspect_board(args.board,args.role,args.code_bound)
    destination = save_extraction(args.board,args.role,result,args.code_bound)
    print(json.dumps({'output':str(destination.relative_to(ROOT)),'topic_counts':result['topic_counts']}))
