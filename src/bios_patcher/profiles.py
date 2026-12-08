"""Board-pinned, read-only plans for the OEM Setup interface."""

import hashlib
import json
import re
from pathlib import Path

from scripts.plan_profile import BOARDS, plan as plan_v1

from .relocate import analyze_str5_conflicts, resolve_prerequisites, validate_encoded_value


TOPICS_BY_CATEGORY = {
    'cpu_ratio_power': {'cpu.ratio', 'cpu.bclk', 'cpu.turbo_pbo', 'cpu.power_limits', 'cpu.control_mode'},
    'vcore': {'cpu.voltage_mode_value', 'cpu.vf_curve_co', 'cpu.svid_loadline'},
    'vrm_llc_vccin': {'vrm.llc', 'vrm.switch_current_phase', 'cpu.vccin_fivr', 'cpu.svid_loadline'},
    'dram_frequency': {'memory.frequency', 'memory.profile', 'memory.gear_uclk_fclk'},
    'dram_voltage': {'memory.dimm_voltage', 'memory.imc_soc_voltage'},
    'dram_primary_timings': {'timing.tcl', 'timing.trcd_trp', 'timing.tras', 'timing.trc', 'timing.command_rate'},
    'dram_secondary_timings': {'timing.trc', 'timing.trfc', 'timing.trefi', 'timing.command_rate',
                              'timing.secondary_tertiary'},
    'ring_mesh_fclk': {'uncore.ring_cache', 'uncore.mesh', 'uncore.fabric', 'memory.gear_uclk_fclk'},
    'workstation_functions': {'function.virtualization', 'function.pcie_resources', 'function.pcie_link',
                              'function.core_idle', 'function.fan', 'function.ac_loss_f1',
                              'function.serial_bmc', 'function.boot'},
}

V1_KEYS = {'schema_version', 'board_slug', 'bios_version', 'cap_sha256', 'profile', 'mode', 'settings'}
SETTING_KEYS = {'module_sha256', 'module_offset', 'value_encoded'}
CATEGORY_KEYS = {'id', 'unit', 'baseline', 'prerequisites', 'enabled'}
HASH = re.compile(r'[0-9a-f]{64}')
OPTION = re.compile(r'^OneOfOption Option: "(.*)" Value: (0x[0-9a-fA-F]+|\d+)\b(.*)$')
DEFAULT_ID = re.compile(r'\bDefaultId: (0x[0-9a-fA-F]+|\d+)\b')
DEFAULT_VALUE = re.compile(r'\bValue: (0x[0-9a-fA-F]+|\d+)$')

# Use the matching label in each pinned question. The integer alone has no
# portable meaning. The fan policy is a conservative fallback for a board
# with a reviewed standard fan option.
POC_CHOICES = {
    ('function.ac_loss_f1', 'Boot Configuration', "Wait For 'F1' If Error", 'Disabled'):
        'POST may continue past an error without waiting for an operator to press F1.',
    ('function.ac_loss_f1', 'APM Configuration', 'Restore AC Power Loss', 'Power On'):
        'Restoring AC power can start the machine without an operator present.',
    ('function.fan', 'Q-Fan Configuration', 'CPU Fan Profile', 'Standard'):
        'The OEM standard CPU fan curve changes cooling and noise if a different curve was active.',
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f'Invalid JSON number: {value}')


def load_profile(path):
    """Load JSON or JSON-compatible YAML 1.2 using UTF-8; reject ambiguous input."""
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8-sig'),
                           object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (OSError, TypeError, UnicodeError, RecursionError, json.JSONDecodeError) as error:
        raise ValueError(f'Cannot read profile: {error}') from error
    if not isinstance(value, dict):
        raise ValueError('A profile must be a JSON object')
    return value


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _text_array(values, field):
    if not isinstance(values, list) or not all(_nonblank(value) for value in values):
        raise ValueError(f'{field} must be an array of nonblank strings')


def _check_setting(setting):
    if not isinstance(setting, dict) or set(setting) != SETTING_KEYS:
        raise ValueError('A setting requires only module_sha256, module_offset and value_encoded')
    module, offset, value = (setting[k] for k in ('module_sha256', 'module_offset', 'value_encoded'))
    if (not isinstance(module, str) or not HASH.fullmatch(module) or type(offset) is not int
            or offset < 0 or type(value) is not int or not 0 <= value < 2**64):
        raise ValueError('Invalid module digest, byte coordinate or unsigned encoded value')
    return module, offset


def _reviewed_map(root, profile):
    board = profile['board_slug']
    if not isinstance(board, str) or board not in BOARDS:
        raise ValueError('Unknown board')
    catalog = json.loads((root / 'schemas/parameter_catalog.yaml').read_bytes())
    pin = catalog['boards'][board]
    path = Path('boards', board, 'maps', 'verified.json')
    if (pin['bios_version'] != profile['bios_version'] or pin['cap_sha256'] != profile['cap_sha256']
            or pin['map_path'] != path.as_posix()):
        raise ValueError('Board, BIOS version or CAP pin differs from the reviewed catalog')
    data = (root / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != pin['map_sha256']:
        raise ValueError('Reviewed map SHA-256 mismatch')
    document = json.loads(data)
    if document['board_slug'] != board or document['cap_sha256'] != profile['cap_sha256']:
        raise ValueError('Reviewed map board or CAP mismatch')
    return document, catalog['topics'], pin['map_sha256']


def _standard_default(record):
    """Resolve only unambiguous, unguarded standard-class constant declarations."""
    values = set()
    for item in record['defaults']:
        identifier = DEFAULT_ID.search(item['text'])
        if identifier is None or int(identifier[1], 0) != 0:
            continue
        match = DEFAULT_VALUE.search(item['text'])
        if not match or item['conditions']:
            return None
        values.add(int(match[1], 0))
    for item in record['options']:
        match = OPTION.fullmatch(item['text'])
        if not match or 'Default' not in (flag.strip() for flag in match[3].split(',')):
            continue
        if item['conditions']:
            return None
        values.add(int(match[2], 0))
    return values.pop() if len(values) == 1 else None


def _category_ids(record):
    return {category for category, topics in TOPICS_BY_CATEGORY.items() if topics.intersection(record['topics'])}


def _categories(profile, records, catalog_topics):
    items = profile['categories']
    if not isinstance(items, list) or not 1 <= len(items) <= len(TOPICS_BY_CATEGORY):
        raise ValueError('Expected one to nine unique profile categories')
    result = {}
    for item in items:
        if not isinstance(item, dict) or set(item) - {'topics'} != CATEGORY_KEYS:
            raise ValueError('Invalid category shape')
        name = item['id']
        if not isinstance(name, str) or name not in TOPICS_BY_CATEGORY or name in result:
            raise ValueError('Unknown or duplicate category ID')
        if type(item['enabled']) is not bool or not _nonblank(item['unit']):
            raise ValueError(f'{name} requires a boolean enabled flag and a unit description')
        _text_array(item['prerequisites'], f'{name} prerequisites')
        if item['enabled'] and not item['prerequisites']:
            raise ValueError(f'{name} needs stated prerequisites when enabled')
        topics = item.get('topics', [])
        _text_array(topics, f'{name} topics')
        if len(set(topics)) != len(topics) or not set(topics) <= TOPICS_BY_CATEGORY[name].intersection(catalog_topics):
            raise ValueError(f'Duplicate, unknown or unrelated catalog topic in {name}')
        if item['baseline'] is not None:
            baseline = item['baseline']
            record = records.get(_check_setting(baseline))
            if (record is None or name not in _category_ids(record)
                    or _standard_default(record) != baseline['value_encoded']):
                raise ValueError(f'{name} baseline must cite an unambiguous pinned OEM standard default')
            validate_encoded_value(record, baseline['value_encoded'])
        result[name] = item
    if profile['profile'] == 'oc-template' and set(result) != set(TOPICS_BY_CATEGORY):
        raise ValueError('oc-template requires all nine categories')
    if profile['profile'] == 'poc-safe-func':
        if not result.get('workstation_functions', {}).get('enabled') or any(
                item['enabled'] and name != 'workstation_functions' for name, item in result.items()):
            raise ValueError('The functional PoC requires only workstation_functions to be enabled')
    return result


def _poc_effect(record, options):
    if record['kind'] != 'OneOf' or len(options) != 1:
        return None
    option = OPTION.fullmatch(options[0]['text'])
    if option:
        for topic in record['topics']:
            choice = (topic, record['form_title'].strip(), record['prompt'].strip(), option[1])
            if choice in POC_CHOICES:
                if topic == 'function.fan' and _standard_default(record) != int(option[2], 0):
                    continue
                return POC_CHOICES[choice]
    return None


def _review_settings(profile, plan, records, categories, allow_unsafe):
    enabled = {name for name, item in categories.items() if item['enabled']}
    template = profile['profile'] == 'oc-template'
    used, risks, manual = set(), [], []
    for setting in plan['settings']:
        record = records[setting['module_sha256'], setting['module_offset']]
        names = _category_ids(record)
        if not names.intersection(enabled):
            raise ValueError(f"Unclassified setting or disabled category: {record['prompt']}")
        used.update(names.intersection(enabled))
        effect = _poc_effect(record, setting['matching_options'])
        oc_categories = names - {'workstation_functions'}
        if not template and (not effect or oc_categories):
            raise ValueError(f"Workstation PoC option has no reviewed effect: {record['prompt']}")
        baseline = _standard_default(record)
        active_oc = template and bool(oc_categories)
        if active_oc and not oc_categories.intersection(enabled):
            raise ValueError(f"OC setting cannot be relabeled as a workstation function: {record['prompt']}")
        if template and not active_oc and not effect and baseline != setting['value_encoded']:
            raise ValueError(f"Workstation choice outside the reviewed options: {record['prompt']}")
        if active_oc:
            if not allow_unsafe:
                raise ValueError(f"Active OC setting {record['prompt']!r} requires "
                                 '--allow-unsafe-oc-defaults and an explicit risk statement for review')
            risks.append({'module_sha256': record['module_sha256'], 'module_offset': record['module_offset'],
                          'prompt': record['prompt'], 'standard_default_encoded': baseline})
        setting['categories'] = sorted(names)
        setting['standard_default_encoded'] = baseline
        setting['operational_effect'] = effect
        options = [OPTION.fullmatch(option['text']) for option in setting['matching_options']]
        manual.append({'form': record['form_title'], 'prompt': record['prompt'],
                       'declared_options': [option[1] for option in options if option],
                       'value_encoded': setting['value_encoded'], 'operational_effect': effect,
                       'decision': 'HOLD_FOR_REVIEW'})
    if enabled - used and profile['profile'] == 'oc-template':
        raise ValueError('An enabled template category needs a matching, explicitly selected setting')
    if not template and len({item['operational_effect'] for item in manual}) != 2:
        raise ValueError('The functional PoC requires two distinct reviewed menu choices')
    return risks, manual


def plan_nvram_profile(board_slug, *, root):
    """Report import capability. No pinned board currently has a validated OEM file-format backend."""
    if not isinstance(board_slug, str) or board_slug not in BOARDS:
        raise ValueError('Unknown board')
    try:
        root = Path(root)
        metadata = json.loads((root / 'boards' / board_slug / 'board.yaml').read_bytes())
        base = metadata['baseline']
        pin = json.loads((root / 'schemas/parameter_catalog.yaml').read_bytes())['boards'][board_slug]
        if (metadata['board_slug'] != board_slug or pin['bios_version'] != base['version']
                or pin['cap_sha256'] != base['cap_sha256']):
            raise ValueError('Board capability identity does not match the pinned board and CAP')
        return {
            'board_slug': board_slug, 'bios_version': base['version'], 'cap_sha256': base['cap_sha256'],
            'status': 'UNSUPPORTED_PROFILE_FORMAT', 'verified_format': None,
            'slot_layout_verified': False, 'checksum_verified': False, 'recovery_verified_on_hw': False,
            'nvram_seed_supported': False, 'asus_profile_generation_supported': False,
            'f5_recovery_observed': None, 'clear_cmos_recovery_observed': None,
            'import_payload': None, 'hardware_writes_authorized': False, 'fallback': 'OEM_SETUP_MANUAL',
            'reason': 'The reviewed board evidence does not establish a complete OEM-supported '
                      'slot format, checksum, import scope and tested recovery.',
            'evidence': [f'boards/{board_slug}/board.yaml', 'docs/PLAN.md'],
        }
    except (OSError, KeyError, TypeError) as error:
        raise ValueError(f'Cannot resolve board capability: {error}') from error


def validate_profile(profile, *, root, allow_unsafe_oc_defaults=False, risk_statement=None):
    """Return a v1-compatible static plan. Acknowledgement expands review only."""
    if not isinstance(profile, dict) or type(profile.get('schema_version')) is not int:
        raise ValueError('Invalid profile or schema version')
    version = profile['schema_version']
    keys = V1_KEYS | {'categories', 'notes'} if version == 2 else V1_KEYS
    if version not in (1, 2) or set(profile) != keys or profile['mode'] != 'review-only':
        raise ValueError('Invalid profile shape, version or mode')
    if version == 1:
        # The original API reviews arbitrary pinned knobs and emits no bytes.
        # The build entry point requires v2 and therefore cannot select this path.
        try:
            return plan_v1(profile, root=root)
        except (OSError, KeyError, TypeError) as error:
            raise ValueError(f'Cannot validate v1 profile: {error}') from error
    if type(allow_unsafe_oc_defaults) is not bool:
        raise ValueError('allow_unsafe_oc_defaults must be a boolean')
    if allow_unsafe_oc_defaults and not _nonblank(risk_statement):
        raise ValueError('--allow-unsafe-oc-defaults requires an explicit nonblank risk statement')
    if risk_statement is not None and not _nonblank(risk_statement):
        raise ValueError('Risk statement must be nonblank text')
    if not isinstance(profile['settings'], list):
        raise ValueError('Settings must be an array')
    for setting in profile['settings']:
        _check_setting(setting)
    if profile['profile'] not in ('poc-safe-func', 'oc-template'):
        raise ValueError('Unknown v2 profile')
    if profile['profile'] == 'poc-safe-func' and len(profile['settings']) != 2:
        raise ValueError('poc-safe-func requires exactly two settings')
    _text_array(profile['notes'], 'notes')
    try:
        mapping, topics, digest = _reviewed_map(Path(root), profile)
        records = {(row['module_sha256'], row['module_offset']): row for row in mapping['records']}
        if len(records) != len(mapping['records']):
            raise ValueError('Ambiguous module coordinates in reviewed map')
        categories = _categories(profile, records, topics)
        legacy = {name: profile[name] for name in V1_KEYS}
        legacy['schema_version'] = 1
        plan = plan_v1(legacy, root=root, _reviewed_map=mapping)
        risks, manual = _review_settings(profile, plan, records, categories, allow_unsafe_oc_defaults)
        dependency = resolve_prerequisites(mapping, profile['settings'], complete=False)
        surfaces = analyze_str5_conflicts(mapping, profile['settings'])
        if dependency['status'] == 'CONFLICT' or surfaces['status'] == 'CONFLICT':
            raise ValueError('Conflicting prerequisites or parallel settings for the same resource')
        capability = plan_nvram_profile(profile['board_slug'], root=root)
    except (OSError, KeyError, TypeError, UnicodeError) as error:
        raise ValueError(f'Cannot validate against reviewed board evidence: {error}') from error
    plan.update(
        schema_version=version, profile=profile['profile'], map_sha256=digest,
        categories=list(categories.values()), notes=profile.get('notes', []),
        prerequisites=dependency, surface_conflicts=surfaces, nvram_profile=capability,
        risk_review={'allow_unsafe_oc_defaults': allow_unsafe_oc_defaults,
                     'risk_statement': risk_statement, 'held_settings': risks, 'scope': 'review-only'},
        manual_setup={'status': 'REVIEW_IN_OEM_SETUP' if manual else 'NO_SELECTED_SETTINGS',
                      'settings': manual, 'hardware': 'UNVERIFIED_ON_HW',
                      'prerequisites': 'Verify menu visibility, guards, current values, hardware '
                                       'compatibility and recovery on the exact board and OEM BIOS.'},
        hardware_writes_authorized=False, custom_build_allowed=False,
    )
    return plan
