"""Regression tests for profile pins, static defaults, opt-in and OEM Setup review."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.board_inventory import BOARDS
from scripts.plan_profile import plan as legacy_plan
from src.bios_patcher.profiles import TOPICS_BY_CATEGORY, load_profile, validate_profile


ROOT = Path(__file__).resolve().parents[1]
ACE = 'asus-pro-ws-w790-ace'
RISK = {'allow_unsafe_oc_defaults': True, 'risk_statement': 'OC may cause instability and data loss.'}


def read(path):
    return json.loads(path.read_bytes())


def setting(row, value):
    return {'module_sha256': row['module_sha256'], 'module_offset': row['module_offset'], 'value_encoded': value}


def category(name, enabled=False):
    return {'id': name, 'enabled': enabled, 'unit': 'Board-local encoded integer',
            'baseline': None, 'prerequisites': ['Confirm target board, menu and OEM recovery.']}


def template(board):
    base = read(ROOT / 'boards' / board / 'profiles/template.json')
    return {**base, 'schema_version': 2, 'profile': 'oc-template',
            'categories': [category(name) for name in TOPICS_BY_CATEGORY], 'notes': []}


def poc(board, rows):
    choices = [setting(row, 0) for row in rows
               if row['prompt'] in ("Wait For 'F1' If Error", 'Restore AC Power Loss')]
    return {**template(board), 'profile': 'poc-safe-func', 'settings': choices,
            'categories': [category('workstation_functions', True)]}


def enable(profile, name):
    item = next(item for item in profile['categories'] if item['id'] == name)
    item['enabled'] = True
    return item


class ProfileReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read(ROOT / 'boards' / ACE / 'maps/verified.json')['records']
        cls.ratio = next(row for row in cls.rows if row['prompt'] == 'AVX2 Ratio Offset'
                         and row['module_offset'] == 274660)
        cls.temp_root = ROOT / '.tmp-codex/tmp'
        cls.temp_root.mkdir(parents=True, exist_ok=True)

    def test_two_reviewed_menu_choices_and_effects_on_every_board(self):
        for board in BOARDS:
            with self.subTest(board=board):
                rows = read(ROOT / 'boards' / board / 'maps/verified.json')['records']
                profile = poc(board, rows)
                result = validate_profile(profile, root=ROOT)
                manual = result['manual_setup']
                self.assertEqual(manual['status'], 'REVIEW_IN_OEM_SETUP')
                choices = {item['prompt']: item for item in manual['settings']}
                self.assertEqual(len(choices), 2)
                self.assertEqual(choices["Wait For 'F1' If Error"]['declared_options'], ['Disabled'])
                self.assertIn('error', choices["Wait For 'F1' If Error"]['operational_effect'])
                self.assertEqual(choices['Restore AC Power Loss']['declared_options'], ['Power On'])
                self.assertIn('without an operator', choices['Restore AC Power Loss']['operational_effect'])
                self.assertEqual(result['cap_bytes_written'], 0)
                self.assertFalse(result['hardware_writes_authorized'])
                self.assertEqual(result['nvram_profile']['status'], 'UNSUPPORTED_PROFILE_FORMAT')
                self.assertIsNone(result['nvram_profile']['import_payload'])

    def test_published_json_schema_matches_catalog_and_rejects_ambiguous_categories(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest('Draft 2020-12 validation requires the optional jsonschema test dependency')
        schema = read(ROOT / 'schemas/wave2-profile.schema.json')
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        self.assertEqual(set(schema['$defs']['topic']['enum']), set(read(ROOT / 'schemas/parameter_catalog.yaml')['topics']))
        profile = poc(ACE, self.rows)
        profile['categories'][0]['topics'] = ['function.ac_loss_f1']
        self.assertTrue(validator.is_valid(profile))
        self.assertTrue(validator.is_valid(template(ACE)))
        profile['categories'].append({**profile['categories'][0], 'unit': 'Other label'})
        self.assertFalse(validator.is_valid(profile))
        profile['categories'].pop()
        profile['settings'].pop()
        self.assertFalse(validator.is_valid(profile))

    def test_disabled_template_and_supported_oem_default_reference(self):
        profile = template(ACE)
        item = next(item for item in profile['categories'] if item['id'] == 'cpu_ratio_power')
        item.update(baseline=setting(self.ratio, 0), topics=['cpu.ratio'])
        result = validate_profile(profile, root=ROOT)
        self.assertEqual(result['settings'], [])
        self.assertEqual(result['manual_setup']['status'], 'NO_SELECTED_SETTINGS')
        self.assertEqual(result['risk_review']['held_settings'], [])
        for bad in (1.4, 'Auto', setting(self.ratio, 1)):
            with self.subTest(baseline=bad), self.assertRaises(ValueError):
                item['baseline'] = bad
                validate_profile(profile, root=ROOT, **RISK)
        guarded = next(row for row in self.rows if row['prompt'] == 'Core Voltage Override'
                       and row['module_offset'] == 259582)
        item['baseline'] = None
        next(c for c in profile['categories'] if c['id'] == 'vcore')['baseline'] = setting(guarded, 0)
        with self.assertRaisesRegex(ValueError, 'standard default'):
            validate_profile(profile, root=ROOT, **RISK)

    def test_active_oc_requires_two_explicit_inputs_even_for_oem_encoded_zero(self):
        profile = template(ACE)
        enable(profile, 'cpu_ratio_power')
        for value in (0, 1):
            profile['settings'] = [setting(self.ratio, value)]
            for opts in ({}, {'risk_statement': RISK['risk_statement']}, {'allow_unsafe_oc_defaults': True},
                         {'allow_unsafe_oc_defaults': True, 'risk_statement': ' \n '}):
                with self.subTest(value=value, options=opts), self.assertRaisesRegex(ValueError, 'risk statement'):
                    validate_profile(profile, root=ROOT, **opts)
            result = validate_profile(profile, root=ROOT, **RISK)
            self.assertEqual(result['settings'][0]['decision'], 'HOLD_FOR_REVIEW')
            self.assertEqual(result['risk_review']['held_settings'][0]['standard_default_encoded'], 0)
            self.assertFalse(result['custom_build_allowed'])
            self.assertFalse(result['hardware_writes_authorized'])
            self.assertIsNone(result['nvram_profile']['verified_format'])
        profile['settings'] = [setting(self.ratio, 32)]
        with self.assertRaisesRegex(ValueError, 'range or step'):
            validate_profile(profile, root=ROOT, **RISK)

    def test_acknowledgement_does_not_expand_the_poc_or_bypass_boundaries(self):
        profile = poc(ACE, self.rows)
        for key, value in (('bios_version', '02003'), ('board_slug', 'asus-pro-ws-w790e-sage-se'),
                           ('cap_sha256', 'a' * 64), ('mode', 'write'), ('slot_layout_verified', True)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                validate_profile({**profile, key: value}, root=ROOT, **RISK)
        for field, value in (('value_encoded', 1), ('value_encoded', 255), ('value_encoded', True),
                             ('module_sha256', 'a' * 64), ('module_offset', -1)):
            altered = copy.deepcopy(profile)
            altered['settings'][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_profile(altered, root=ROOT, **RISK)
        with self.assertRaisesRegex(ValueError, 'exactly two'):
            validate_profile({**profile, 'settings': profile['settings'][:1]}, root=ROOT)
        profile['settings'][1] = profile['settings'][0]
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_profile(profile, root=ROOT, **RISK)

    def test_enabled_categories_and_topics_cannot_relabel_unrelated_settings(self):
        profile = template(ACE)
        profile['settings'] = [setting(self.ratio, 1)]
        enable(profile, 'workstation_functions')
        with self.assertRaisesRegex(ValueError, 'disabled category'):
            validate_profile(profile, root=ROOT, **RISK)
        for topics in (['made.up'], ['function.fan', 'function.fan'], ['cpu.ratio'], 'function.fan'):
            item = category('workstation_functions')
            item['topics'] = topics
            with self.subTest(topics=topics), self.assertRaises(ValueError):
                validate_profile({**poc(ACE, self.rows), 'categories': [item]}, root=ROOT)
        profile = template(ACE)
        profile['categories'][-1] = copy.deepcopy(profile['categories'][0])
        with self.assertRaisesRegex(ValueError, 'duplicate category'):
            validate_profile(profile, root=ROOT)

    def test_parallel_amd_fclk_routes_and_same_store_overlaps_refused(self):
        cases = [
            ('asus-pro-ws-wrx90e-sage-se', 'ring_mesh_fclk', {67319: 255, 146968: 65535}),
            ('asus-pro-ws-w890-sage', 'dram_frequency', {276366: 0, 280878: 0}),
        ]
        for board, name, values in cases:
            with self.subTest(board=board):
                rows = read(ROOT / 'boards' / board / 'maps/verified.json')['records']
                profile = template(board)
                enable(profile, name)
                profile['settings'] = [setting(row, values[row['module_offset']]) for row in rows
                                       if row['module_offset'] in values and name in {
                                           key for key, topics in TOPICS_BY_CATEGORY.items() if topics.intersection(row['topics'])
                                       }]
                self.assertEqual(len(profile['settings']), 2)
                with self.assertRaisesRegex(ValueError, '[Cc]onflict|[Oo]verlap'):
                    validate_profile(profile, root=ROOT, **RISK)

    def test_altered_map_is_rejected_even_if_board_and_cap_fields_match(self):
        profile = poc(ACE, self.rows)
        with tempfile.TemporaryDirectory(dir=self.temp_root) as scratch:
            root = Path(scratch)
            folder = root / 'boards' / ACE / 'maps'
            folder.mkdir(parents=True)
            (root / 'schemas').mkdir()
            (root / 'schemas/parameter_catalog.yaml').write_bytes((ROOT / 'schemas/parameter_catalog.yaml').read_bytes())
            (folder / 'verified.json').write_text(json.dumps({'board_slug': ACE, 'cap_sha256': profile['cap_sha256'],
                                                             'records': []}), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'map SHA-256'):
                validate_profile(profile, root=root, **RISK)

    def test_loader_rejects_ambiguous_input_even_in_nested_objects(self):
        with tempfile.TemporaryDirectory(dir=self.temp_root) as scratch:
            path = Path(scratch) / 'review.yaml'
            for text in ('{"x": {"risk": false, "risk": true}}', '{"value": NaN}', '{"value": Infinity}', '[]'):
                path.write_text(text, encoding='utf-8')
                with self.subTest(text=text), self.assertRaises(ValueError):
                    load_profile(path)

    def test_v1_planner_preserves_legacy_review_results(self):
        profile = load_profile(ROOT / 'boards' / ACE / 'profiles/template.json')
        profile['settings'] = [setting(self.ratio, 1)]
        result = validate_profile(profile, root=ROOT)
        self.assertEqual(result, legacy_plan(profile, root=ROOT))
        self.assertEqual(result['cap_bytes_written'], 0)


if __name__ == '__main__':
    unittest.main()
