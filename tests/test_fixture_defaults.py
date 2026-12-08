"""Cross-check raw IFR, standard records and manufacturing records on the ASCII fixture."""

import hashlib
import struct
import unittest
from unittest.mock import patch

from src.bios_patcher import fixture_defaults as fixture
from src.bios_patcher.defaults import encode_fixture, read_fixture
from src.bios_patcher.raw_ifr import parse_forms_package


CHANGE = fixture.FixtureChange
BASELINE = {
    "demo_mode": (2, 7), "demo_enabled": (0, 1), "demo_count": (0x120, 0x470),
    "demo_risk_code": (0, 1), "alias_word": (0x1234, 0x5678), "alias_high": (0x12, 0x56),
}
BATCH = (CHANGE("demo_mode", 7, 0), CHANGE("demo_enabled", 1, 0), CHANGE("demo_count", 0x750, 0x220))


def parts(data):
    marker = b"NONFLASHABLE-SYNTHETIC-IFR-DEFAULTS-V1\nIFR-HEX "
    if not data.startswith(marker):
        raise ValueError("Incorrect ASCII marker")
    hex_line, records = data[len(marker):].split(b"\nSTANDARD\n")
    standard, manufacturing = records.split(b"MANUFACTURING\n")
    return bytes.fromhex(hex_line.decode("ascii")), standard, manufacturing


class FixtureDefaultsTests(unittest.TestCase):
    def setUp(self):
        self.source = fixture.make_fixture()

    def test_baseline_readback_and_class_identity(self):
        decoded = fixture.read_fixture_defaults(self.source)
        forms, standard, manufacturing = parts(self.source)
        self.assertEqual(len(forms), parse_forms_package(forms).length)
        self.assertEqual(set(decoded), set(BASELINE))
        self.assertEqual(BASELINE, {name: (read_fixture(standard)[name], read_fixture(manufacturing)[name])
                                    for name in decoded})
        for name, item in decoded.items():
            self.assertEqual((item.ifr_standard, item.ifr_manufacturing), BASELINE[name])
            self.assertEqual((item.standard_record, item.manufacturing_record), BASELINE[name])
        self.assertEqual(fixture.make_fixture(), self.source)
        self.assertTrue(all(32 <= char <= 126 or char == 10 for char in self.source))

    def test_named_batch_changes_only_proven_fields_then_replays(self):
        source_digest = hashlib.sha256(self.source).digest()
        output = fixture.apply_fixture_changes(self.source, BATCH)
        decoded = fixture.read_fixture_defaults(output)
        expected = BASELINE | {entry.target: (entry.standard, entry.manufacturing) for entry in BATCH}
        for name, (std, mfg) in expected.items():
            row = decoded[name]
            self.assertEqual((row.ifr_standard, row.ifr_manufacturing, row.standard_record,
                              row.manufacturing_record), (std, mfg, std, mfg))

        before, old_std, old_mfg = parts(self.source)
        after, new_std, new_mfg = parts(output)
        mode, check, number = parse_forms_package(before).questions[:3]
        allowed = {opt.offset + 4 for opt in mode.options} | {check.offset + 13}
        for default in number.defaults:
            allowed.update(range(default.offset + 5, default.offset + 7))
        self.assertEqual(len(before), len(after))
        self.assertEqual({i for i, (a, b) in enumerate(zip(before, after)) if a != b}, allowed)
        self.assertEqual([after[opt.offset + 4] for opt in mode.options], [0x20, 0, 0x10])
        self.assertEqual(after[check.offset + 13], 1)
        for default, raw in zip(number.defaults, (0x750, 0x220)):
            self.assertEqual(after[default.offset:default.offset + 7],
                             struct.pack("<BBHBH", 0x5b, 7, default.default_id, 1, raw))
        targets = {entry.target for entry in BATCH}
        for old, new, class_id in ((old_std, new_std, 0), (old_mfg, new_mfg, 1)):
            self.assertEqual(len(old), len(new))
            self.assertEqual(old[:64], new[:64])
            for offset in range(64, len(old), 64):
                row, changed = old[offset:offset + 64], new[offset:offset + 64]
                name = row[:32].rstrip().decode("ascii")
                if name in targets:
                    self.assertEqual(changed, row[:32] + f"{expected[name][class_id]:08x}".encode() + row[40:])
                else:
                    self.assertEqual(changed, row)
        self.assertEqual(fixture.apply_fixture_changes(output, BATCH), output)
        self.assertEqual(fixture.apply_fixture_changes(self.source, BATCH[::-1]), output)
        self.assertEqual(fixture.apply_fixture_changes(self.source, iter(BATCH)), output)
        self.assertEqual(fixture.apply_fixture_changes(self.source, []), self.source)
        undo = [CHANGE(entry.target, *BASELINE[entry.target]) for entry in BATCH]
        self.assertEqual(fixture.apply_fixture_changes(output, undo), self.source)
        self.assertEqual(hashlib.sha256(self.source).digest(), source_digest)
        self.assertTrue(all(32 <= char <= 126 or char == 10 for char in output))

    def test_equal_class_values_set_both_flags_without_changing_manufacturing_records(self):
        output = fixture.apply_fixture_changes(self.source, [
            CHANGE("demo_mode", 7, 7), CHANGE("demo_enabled", 1, 1), CHANGE("demo_count", 0x470, 0x470),
        ])
        forms, _, manufacturing = parts(output)
        self.assertEqual(manufacturing, parts(self.source)[2])
        mode, check, numeric = parse_forms_package(forms).questions[:3]
        self.assertEqual([o.flags for o in mode.options], [0, 0, 0x30])
        self.assertEqual(check.flags, 3)
        self.assertEqual([(d.default_id, d.value.literal) for d in numeric.defaults], [(0, 0x470), (1, 0x470)])

    def test_numeric_limits_and_boolean_and_option_domains(self):
        changed = fixture.apply_fixture_changes(self.source, [CHANGE("demo_count", 0x100, 0x800)])
        row = fixture.read_fixture_defaults(changed)["demo_count"]
        self.assertEqual((row.ifr_standard, row.ifr_manufacturing), (0x100, 0x800))
        invalid = [
            CHANGE("demo_count", 0x0f0, 0x100), CHANGE("demo_count", 0x100, 0x810),
            CHANGE("demo_count", 0x101, 0x100), CHANGE("demo_count", 0x100, 0x10f),
            CHANGE("demo_mode", 1, 7), CHANGE("demo_mode", 2, 3), CHANGE("demo_enabled", -1, 1),
            CHANGE("demo_enabled", 0, 2), CHANGE("demo_enabled", True, 1), CHANGE("demo_count", 0x100, 256.0),
            CHANGE("demo_count", 0x100, 1 << 32),
        ]
        for entry in invalid:
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                fixture.apply_fixture_changes(self.source, [entry])

    def test_every_legal_raw_value_roundtrips_in_both_classes(self):
        domains = {"demo_mode": (0, 2, 7), "demo_enabled": (0, 1),
                   "demo_count": range(0x100, 0x801, 0x10), "demo_risk_code": range(8)}
        for target, values in domains.items():
            gate = ({"allow_unsafe_oc_defaults": True, "risk_statement": "Fixture range test."}
                    if target == "demo_risk_code" else {})
            for std, mfg in zip(values, reversed(values)):
                output = fixture.apply_fixture_changes(self.source, [CHANGE(target, std, mfg)], **gate)
                rows = fixture.read_fixture_defaults(output)
                for name, row in rows.items():
                    wanted = (std, mfg) if name == target else BASELINE[name]
                    self.assertEqual((row.standard_record, row.manufacturing_record), wanted, name)
                    self.assertEqual((row.ifr_standard, row.ifr_manufacturing), wanted, name)

    def test_rejects_a_duplicate_and_partially_overlapping_controls_atomically(self):
        rows = fixture.read_fixture_defaults(self.source)
        wide, narrow = rows["alias_word"].question, rows["alias_high"].question
        self.assertEqual((wide.varstore_info, wide.width_bytes), (6, 2))
        self.assertEqual((narrow.varstore_info, narrow.width_bytes), (7, 1))
        source_digest = hashlib.sha256(self.source).digest()
        word, high = CHANGE("alias_word", 0, 0), CHANGE("alias_high", 0, 0)
        for tail in ((BATCH[0],), (word,), (high,), (word, high), (high, word)):
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, "overlap"):
                fixture.apply_fixture_changes(self.source, [BATCH[0], *tail])
        self.assertEqual(source_digest, hashlib.sha256(self.source).digest())
        self.assertEqual(self.source, fixture.make_fixture())

    def test_high_risk_target_needs_two_explicit_inputs(self):
        change = CHANGE("demo_risk_code", 2, 6)
        invalid = ({}, {"risk_statement": "fixture test"}, {"allow_unsafe_oc_defaults": True},
                   {"allow_unsafe_oc_defaults": True, "risk_statement": " \t"},
                   {"allow_unsafe_oc_defaults": 1, "risk_statement": "fixture test"},
                   {"allow_unsafe_oc_defaults": True, "risk_statement": 1})
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                fixture.apply_fixture_changes(self.source, [BATCH[0], change], **kwargs)
        output = fixture.apply_fixture_changes(self.source, [change], allow_unsafe_oc_defaults=True,
                                               risk_statement="I acknowledge the synthetic risk-code change.")
        row = fixture.read_fixture_defaults(output)["demo_risk_code"]
        self.assertEqual((row.ifr_standard, row.ifr_manufacturing, row.standard_record, row.manufacturing_record),
                         (2, 6, 2, 6))
        self.assertEqual(self.source, fixture.make_fixture())

    def test_foreign_or_corrupt_inputs_do_not_reach_ifr_parser(self):
        forms, standard, manufacturing = parts(self.source)
        # One changed GUID byte yields another syntactically valid formset.
        foreign = bytearray(forms)
        foreign[6] ^= 1
        self.assertNotEqual(parse_forms_package(bytes(foreign)).questions[0].formset_guid,
                            parse_forms_package(forms).questions[0].formset_guid)
        fixture_with_foreign_form = self.source.replace(forms.hex().encode(), foreign.hex().encode(), 1)
        altered_standard = encode_fixture(read_fixture(standard) | {"demo_count": 0x200})
        altered_mfg = encode_fixture(read_fixture(manufacturing) | {"demo_enabled": 0})
        inputs = (
            b"MZ" + bytes(128), bytes(40) + b"_FVH" + bytes(64), forms, bytes(4096), bytearray(self.source),
            self.source[:-1], self.source + b"tail", self.source.replace(b"STANDARD\n", b"OTHER\n", 1),
            self.source.replace(forms.hex().encode(), forms.hex().upper().encode(), 1), fixture_with_foreign_form,
            self.source.replace(standard, altered_standard, 1), self.source.replace(manufacturing, altered_mfg, 1),
            self.source.replace(standard, encode_fixture({"unknown": 0}), 1),
        )
        with patch.object(fixture, "parse_forms_package", side_effect=AssertionError("Foreign IFR reached parser")):
            for index, data in enumerate(inputs):
                with self.subTest(index=index), self.assertRaises(ValueError):
                    fixture.apply_fixture_changes(data, [])

    def test_only_explicit_names_are_accepted(self):
        for changes in ([CHANGE("not_a_fixture_name", 0, 0)], [CHANGE(3, 0, 0)], [{"offset": 0}],
                        None, "demo_count", {"demo_enabled": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                fixture.apply_fixture_changes(self.source, changes)
