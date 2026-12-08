"""Validate the parameter catalog's JSON Pointers and the corresponding public map links."""

import json
import posixpath
import re
from bisect import bisect_right
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DECODER = json.JSONDecoder()
SPACE = re.compile(r'[ \t\r\n]*')
MAP_LINK = re.compile(r'\[([^\]\n]+)\]\(([^)\n]+/maps/[^)\n]+\.json)#L([0-9]+)\)')
POINTER = re.compile(r'/records/(0|[1-9][0-9]*)')

# These narrative links have no catalog cell. Their targets are the specific
# questions used in the plan's worked examples, identified before table reflow.
PLAN_RECORDS = {
    'HERO 条件性选项': ('asus-rog-maximus-z790-hero', 1),
    'ASUS Ring 入口': ('asus-rog-maximus-z790-hero', 51),
    'ACE Mesh': ('asus-pro-ws-w790-ace', 251),
    'ACE tCL 编辑器': ('asus-pro-ws-w790-ace', 457),
    'W890E Die0': ('asus-pro-ws-w890e-sage-se', 52),
    'WRX90E FCLK': ('asus-pro-ws-wrx90e-sage-se', 407),
    'TRX50 A PPT': ('asus-pro-ws-trx50-sage-wifi-a', 766),
}


def field_position(source, start, wanted):
    """Locate a direct member's key and value, skipping string contents and nested values."""
    if source[start] != '{':
        raise ValueError('Expected a JSON object')
    pos = SPACE.match(source, start + 1).end()
    while source[pos] != '}':
        name, end = DECODER.raw_decode(source, pos)
        colon = SPACE.match(source, end).end()
        if source[colon] != ':':
            raise ValueError('Expected a JSON field separator')
        value = SPACE.match(source, colon + 1).end()
        if name == wanted:
            return pos, value
        _, end = DECODER.raw_decode(source, value)
        comma = SPACE.match(source, end).end()
        if source[comma] != ',':
            break
        pos = SPACE.match(source, comma + 1).end()
    raise ValueError(f'Missing JSON field {wanted!r}')


def record_positions(source):
    """Return each records[i] and the 1-based physical line containing its own prompt key."""
    newlines = [match.end() for match in re.finditer('\n', source)]
    _, start = field_position(source, SPACE.match(source).end(), 'records')
    if source[start] != '[':
        raise ValueError('Expected a records array')
    pos = SPACE.match(source, start + 1).end()
    entries = []
    while source[pos] != ']':
        record, end = DECODER.raw_decode(source, pos)
        key, _ = field_position(source, pos, 'prompt')
        line = bisect_right(newlines, key) + 1
        if entries and entries[-1][0] == line:
            raise ValueError(f'Multiple record prompts share physical line {line}')
        entries.append((line, record))
        pos = SPACE.match(source, end).end()
        if source[pos] == ']':
            break
        if source[pos] != ',':
            raise ValueError('Expected a records array separator')
        pos = SPACE.match(source, pos + 1).end()
    return entries


def links(text):
    return [(label, posixpath.normpath(posixpath.join('docs', path)), int(line))
            for label, path, line in MAP_LINK.findall(text)]


def validate(root=ROOT):
    root = Path(root)
    catalog = json.loads((root / 'schemas/parameter_catalog.yaml').read_bytes())
    order = catalog['board_order']
    board_maps = {board: catalog['boards'][board]['map_path'] for board in order}
    extra_maps = {board: entry['source'] for board, entry in catalog['supplements'].items()}
    for board, path in board_maps.items():
        if not re.fullmatch(r'asus-[a-z0-9-]+', board) or path != f'boards/{board}/maps/verified.json':
            raise ValueError(f'Unexpected primary map for {board!r}')
    for board, path in extra_maps.items():
        if board not in board_maps or path != f'boards/{board}/maps/runtime-bindings.json':
            raise ValueError(f'Unexpected supplemental map for {board!r}')
    paths = list(board_maps.values()) + list(extra_maps.values())
    maps = {path: record_positions((root / path).read_text(encoding='utf-8')) for path in paths}
    matrix = (root / 'docs/PARAMETER_MATRIX.md').read_text(encoding='utf-8').splitlines()
    plan = (root / 'docs/PLAN.md').read_text(encoding='utf-8')
    checked_links = catalog_samples = 0

    def matrix_row(marker):
        matches = [line for line in matrix if line.startswith(marker)]
        if len(matches) != 1:
            raise ValueError(f'Expected one parameter matrix row beginning {marker!r}')
        return matches[0]

    def entry(path, pointer):
        match = POINTER.fullmatch(pointer) if isinstance(pointer, str) else None
        if not match or path not in maps or int(match[1]) >= len(maps[path]):
            raise ValueError(f'Invalid map reference {path}{pointer}')
        return maps[path][int(match[1])]

    def sample_target(sample):
        path, pointer = sample['map'], sample['pointer']
        board = sample['board_slug']
        if path not in (board_maps.get(board), extra_maps.get(board)):
            raise ValueError(f'Catalog sample map does not belong to {board!r}')
        line, record = entry(path, pointer)
        keys = ('module_sha256', 'module_offset', 'prompt', 'kind', 'question_id', 'formset_guid')
        if (sample['map_prompt_line'] != line or sample['ifr_line'] != record['line']
                or any(sample[key] != record[key] for key in keys)):
            raise ValueError(f'Catalog sample differs from {path}{pointer}, prompt at line {line}')
        return path, line

    for detail in catalog['details'].values():
        marker = '| ' + detail['label_zh'] + ' |'
        cells = matrix_row(marker).strip('|').split('|')[1:]
        if len(cells) != len(order):
            raise ValueError(f'Wrong board column count in {marker}')
        for board, cell in zip(order, cells):
            item = detail['boards'][board]
            expected = []
            if item['sample'] is not None:
                path = board_maps[board]
                line, _ = entry(path, item['sample'])
                expected.append((str(item['positions']), path, line))
            if links(cell) != expected:
                raise ValueError(f'{marker} {board}: expected {expected}, found {links(cell)}')
            checked_links += len(expected)

    for example in catalog['examples']:
        actual = links(matrix_row('**' + example['label_zh'] + '**'))
        expected = [sample_target(sample) for sample in example['samples']]
        if [(path, line) for _, path, line in actual] != expected:
            raise ValueError(f'Wrong map link in matrix example {example["id"]}')
        catalog_samples += len(expected)
        checked_links += len(actual)

    for supplement in catalog['supplements'].values():
        for sample in supplement['records']:
            path, line = sample_target(sample)
            if links(matrix_row('| ' + sample['label_zh'] + ' |')) != [(sample['prompt'], path, line)]:
                raise ValueError(f'Wrong supplemental matrix link for {sample["prompt"]}')
            catalog_samples += 1
            checked_links += 1
    if sum(len(links(line)) for line in matrix) != checked_links:
        raise ValueError('Unclassified map line link in parameter matrix')

    expected_plan = [(label, board_maps[board], entry(board_maps[board], f'/records/{index}')[0])
                     for label, (board, index) in PLAN_RECORDS.items()]
    plan_links = links(plan)
    if sorted(plan_links) != sorted(expected_plan):
        raise ValueError('Plan map links differ from their documented records')
    return {'matrix_links': checked_links, 'plan_links': len(plan_links), 'catalog_samples': catalog_samples}


if __name__ == '__main__':
    print(json.dumps(validate()))
