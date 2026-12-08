"""In-memory raw IFR vectors and optional replay against the nine pinned local extractions."""

import hashlib
import json
import os
import struct
import sys
import unittest
from collections import Counter
from dataclasses import FrozenInstanceError
from pathlib import Path
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from bios_patcher.raw_ifr import evaluate_conditions, parse_forms_package, parse_predicate


PREFIX = b"NOT FIRMWARE - isolated IFR unit test\n"
SUFFIX = b"END OF TEST VECTOR"
FORMSET = UUID("ffbbccdd-1133-44aa-aabb-ccee11223344")
TIANO = UUID("0f0b1735-87a0-4193-b266-538c38af48ce").bytes_le
BIT_STORAGE = UUID("82ddd68b-9163-4187-9b27-20a8fd60a71d").bytes_le


def op(code, payload=b"", *, scope=False):
    return bytes([code, len(payload) + 2 + (0x80 if scope else 0)]) + payload


END = op(0x29)


def group(code, payload, *children):
    return op(code, payload, scope=True) + b"".join(children) + END


def rpn(*instructions):
    if len(instructions) == 1:
        return instructions[0]
    first, *rest = instructions
    return op(first[0], first[2:], scope=True) + b"".join(rest) + END


def packet(*children):
    body = b"".join(children)
    return (len(body) + 4).to_bytes(3, "little") + b"\x02" + body


def parse(*children):
    return parse_forms_package(PREFIX + packet(*children) + SUFFIX, offset=len(PREFIX))


def question(code, qid, width=1, *, children=None, flags=None, values=(0, 1, 1), padded=False):
    numeric_flags = 0x10 + (width.bit_length() - 1) if code != 0x06 else 0
    header = struct.pack("<5HBB", 0x311, 0x312, qid, 0x41, 0x738, 0x04,
                         numeric_flags if flags is None else flags)
    if code != 0x06:
        limits = b"".join(v.to_bytes(width, "little") for v in values)
        header += limits.ljust(24, b"\0") if padded else limits
    return op(code, header) if children is None else group(code, header, *children)


def default(kind, payload, default_id=0):
    return op(0x5B, struct.pack("<HB", default_id, kind) + payload)


def option(value, *, token=0x111, flags=0x10, kind=0, width=1):
    return op(0x09, struct.pack("<HBB", token, flags, kind) + value.to_bytes(width, "little"))


class RawFormsTests(unittest.TestCase):
    def test_question_headers_ownership_and_raw_u16_label(self):
        choices = (option(0x1234, kind=1, width=2, token=0x235, flags=0x20),
                   default(1, struct.pack("<H", 0x1234), default_id=1))
        one = question(0x05, 1, 2, values=(0x1000, 0x2000, 0), children=choices)
        check = question(0x06, 2, flags=3, children=(option(1),))
        numeric = question(0x07, 3, 4, values=(9, 0xABCD1234, 8))
        label = op(0x5F, TIANO + b"\0\x71\x28")
        other_guid = op(0x5F, FORMSET.bytes_le + b"\0\x71\x28")
        other_extension = op(0x5F, TIANO + b"\x02\x71\x28")
        form = group(0x01, struct.pack("<2H", 0x21, 0x333), one, check, numeric,
                     label, other_guid, other_extension)
        body = group(0x0E, FORMSET.bytes_le + struct.pack("<2HB", 1, 2, 0), form)
        module = bytearray(PREFIX + packet(body) + SUFFIX)
        before = bytes(module)
        result = parse_forms_package(module, offset=len(PREFIX))
        self.assertEqual(before, module)
        self.assertEqual(result.length, len(packet(body)))
        q, cb, num = result.questions
        self.assertEqual((q.kind, q.offset, q.formset_guid, q.form_id),
                         ("OneOf", before.index(one), str(FORMSET), 0x21))
        self.assertEqual((q.prompt_id, q.help_id, q.question_id, q.varstore_id,
                          q.varstore_info, q.question_flags), (0x311, 0x312, 1, 0x41, 0x738, 4))
        self.assertEqual((q.width_bytes, q.minimum, q.maximum, q.step), (2, 0x1000, 0x2000, 0))
        choice = q.options[0]
        self.assertEqual((choice.offset, choice.question_offset, choice.text_id, choice.flags,
                          choice.value.literal), (before.index(choices[0]), q.offset, 0x235, 0x20, 0x1234))
        setting = q.defaults[0]
        self.assertEqual((setting.question_offset, setting.default_id, setting.value.type_code, setting.value.literal),
                         (q.offset, 1, 1, 0x1234))
        self.assertEqual((cb.kind, cb.width_bytes, cb.flags, cb.options[0].question_offset),
                         ("CheckBox", 1, 3, cb.offset))
        self.assertEqual((num.kind, num.maximum, num.options, num.defaults), ("Numeric", 0xABCD1234, (), ()))
        self.assertEqual([(v.offset, v.number) for v in result.labels], [(before.index(label), 0x2871)])
        self.assertEqual((result.labels[0].formset_guid, result.labels[0].form_id), (str(FORMSET), 0x21))
        with self.assertRaises(FrozenInstanceError):
            setting.default_id = 5

    def test_nested_question_option_and_default_guards(self):
        in_list = op(0x14, struct.pack("<4H", 1, 2, 2, 3))
        expr = rpn(op(0x40, struct.pack("<H", 2)), op(0x43, struct.pack("<H", 0x8123)), op(0x2F))
        specific = group(0x1E, b"", op(0x46), option(0), default(0, b"\0"))
        guarded = question(0x05, 3, children=(specific, option(1)))
        outer = group(0x0A, b"", in_list, group(0x19, b"", expr, guarded))
        q, sibling = parse(outer, question(0x06, 4)).questions
        self.assertEqual([g.kind for g in q.conditions], ["SuppressIf", "GrayOutIf"])
        self.assertEqual([g.expression.question_ids for g in q.conditions], [(1,), (2,)])
        self.assertEqual(q.conditions[1].expression.end_offset - q.conditions[1].expression.offset, len(expr))
        self.assertEqual(q.conditions[0].end_offset, sibling.offset)
        self.assertEqual(sibling.conditions, ())
        self.assertTrue(evaluate_conditions(q.conditions, {1: 0, 2: 0}))
        self.assertFalse(evaluate_conditions(q.conditions, {2: 0x8123}))
        self.assertFalse(evaluate_conditions(q.conditions, {1: 2}))
        self.assertIsNone(evaluate_conditions(q.conditions, {1: 0}))
        self.assertFalse(evaluate_conditions(q.options[0].conditions, {}))
        self.assertEqual(q.defaults[0].conditions, q.options[0].conditions)
        self.assertEqual(q.options[1].conditions, q.conditions)

    def test_standard_typed_literals(self):
        cases = [
            (0, b"\xAB", 0xAB), (1, b"\xCD\xAB", 0xABCD),
            (2, b"\x67\x45\x23\x81", 0x81234567), (3, b"\xFE" * 8, 0xFEFEFEFEFEFEFEFE),
            (4, b"\x00", False), (4, b"\x01", True), (5, bytes([23, 59, 58]), (23, 59, 58)),
            (6, struct.pack("<HBB", 2024, 2, 29), (2024, 2, 29)),
            (7, b"\xA3\x91", 0x91A3), (10, b"\x34\x12", 0x1234),
            (11, b"\0\xFF\x03", b"\0\xFF\x03"), (11, b"", b""),
            (12, b"\x01\x00\x02\x00" + FORMSET.bytes_le + b"\xEF\xBE",
             (1, 2, str(FORMSET), 0xBEEF)),
            (9, b"", None), (0xFE, b"unknown", None),
        ]
        parsed = parse(*(default(k, data) for k, data, _ in cases))
        for d, (kind, _, expected) in zip(parsed.defaults, cases):
            with self.subTest(kind=kind):
                self.assertEqual(d.value.type_code, kind)
                self.assertIs(type(d.value.literal), type(expected))
                self.assertEqual(d.value.literal, expected)

    def test_scoped_value_literals_and_runtime_inputs(self):
        def scoped_default(expression):
            return group(0x5B, b"\0\0\x08", group(0x5A, b"", expression))

        cases = [(op(code, bytes([0xFF]) * width), (1 << (8 * width)) - 1)
                 for code, width in ((0x42, 1), (0x43, 2), (0x44, 4), (0x45, 8))]
        cases += [(op(k), v) for k, v in ((0x46, True), (0x47, False), (0x52, 0), (0x53, 1), (0x54, 2**64 - 1))]
        cases += [(rpn(op(0x42, b"\2"), op(0x42, b"\3"), op(0x3A)), 5),
                  (op(0x40, b"\x01\x00"), None), (op(0x3F, b"\x02"), None)]
        result = parse(*(scoped_default(expr) for expr, _ in cases))
        for d, (expr, expected) in zip(result.defaults, cases):
            with self.subTest(expr=expr.hex()):
                self.assertEqual(d.value.type_code, 8)
                self.assertIsNone(d.value.literal)
                self.assertEqual(d.value.evaluate({}), expected)
        self.assertEqual(result.defaults[-2].value.evaluate({1: 9}), 9)
        ambiguous = group(0x5B, b"\0\0\x08", group(0x5A, b"", op(0x53)), group(0x5A, b"", op(0x52)))
        self.assertIsNone(parse(ambiguous).defaults[0].value.evaluate({}))

    def test_option_nested_value_and_display_objects(self):
        inline = struct.pack("<HBB", 4, 0, 0) + b"\x05"
        dynamic = struct.pack("<HBB", 4, 0, 8)
        image, animation = op(4, b"\x76\0"), op(0x1F, b"\x32\0")
        expr = group(0x5A, b"", op(0x43, b"\x34\x12"))
        options = parse(group(9, inline, image), group(9, dynamic, animation, expr, image),
                        group(9, inline, group(0xFE, b"")), group(9, dynamic, expr, expr)).options
        self.assertEqual([v.value.evaluate({}) for v in options], [5, 0x1234, None, None])

    def test_rpn_order_types_and_missing_data(self):
        def evaluate(expr, values=None):
            body = group(0x0A, b"", expr, question(0x06, 12))
            return parse(body).questions[0].conditions[0].evaluate(values or {})

        mask_test = rpn(op(0x40, b"\x09\x00"), op(0x53), op(0x42, b"\3"),
                        op(0x38), op(0x35), op(0x52), op(0x30))
        self.assertTrue(evaluate(mask_test, {9: 8}))
        self.assertFalse(evaluate(mask_test, {9: 7}))
        self.assertIsNone(evaluate(mask_test))
        eq_ids = op(0x13, struct.pack("<2H", 1, 2))
        self.assertFalse(evaluate(rpn(eq_ids, op(0x17)), {1: 9, 2: 9}))
        self.assertTrue(evaluate(rpn(op(0x12, struct.pack("<2H", 1, 7)), eq_ids, op(0x16)), {1: 7, 2: 0}))
        self.assertFalse(evaluate(rpn(op(0x46), op(0x47), op(0x15))))
        self.assertTrue(evaluate(rpn(op(0x42, b"\x02"), op(0x4A))))
        self.assertIsNone(evaluate(rpn(op(0x46), op(0x53), op(0x15))))  # integer and boolean
        self.assertIsNone(evaluate(rpn(op(0x46), op(0x46))))  # two stack results
        self.assertIsNone(evaluate(op(0x15)))  # stack underflow
        self.assertIsNone(evaluate(op(0x14, struct.pack("<3H", 1, 2, 3)), {1: 3}))  # short list
        for value in (-1, 2**64, "9", None):
            self.assertIsNone(evaluate(eq_ids, {1: 9, 2: value}))

    def test_standalone_predicate_consumes_exactly_one_expression(self):
        raw = rpn(op(0x12, struct.pack("<HH", 77, 9)), op(0x17))
        e = parse_predicate(raw)
        self.assertEqual((e.offset, e.end_offset, e.question_ids), (0, len(raw), (77,)))
        self.assertTrue(e.evaluate({77: 0}))
        self.assertFalse(e.evaluate({77: 9}))
        self.assertIsNone(e.evaluate({}))
        self.assertIsNone(parse_predicate(op(0xFE)).evaluate({}))
        for malformed in (b"", raw[:-1], raw + op(0x46), END, op(0x47) + op(0x17), question(0x06, 1)):
            with self.subTest(raw=malformed.hex()), self.assertRaises(ValueError):
                parse_predicate(malformed)

    def test_unknown_scopes_and_unsupported_expressions_stay_unresolved(self):
        q = question(0x05, 6, children=(option(1),))
        unknown = op(0xFE)
        for body in (group(0xFA, b"", q), group(0x0A, b"", unknown, q),
                     group(0x19, b"", op(0x2B, b"\0" * 5), q)):
            with self.subTest(body=body.hex()):
                guarded, clear = parse(body, question(0x06, 7)).questions
                self.assertIsNone(evaluate_conditions(guarded.conditions, {}))
                self.assertIsNone(evaluate_conditions(guarded.options[0].conditions, {}))
                self.assertTrue(evaluate_conditions(clear.conditions, {}))

    def test_padded_unions_and_bit_selectors(self):
        for width in (1, 2, 4, 8):
            limit = (1 << (8 * width)) - 1
            q = question(0x07, width, width, padded=True, values=(0, limit, 1))
            with self.subTest(width=width):
                record = parse(q).questions[0]
                self.assertEqual((record.width_bytes, record.maximum), (width, limit))
        choice = option(0x4567, kind=1, width=8)
        self.assertEqual(parse(choice).options[0].value.literal, 0x4567)
        bit = group(0x5F, BIT_STORAGE, question(0x05, 1, 4, flags=0x41))
        guarded = parse(bit).questions[0]
        self.assertTrue(guarded.bit_varstore)
        self.assertIsNone(guarded.width_bytes)
        self.assertIsNone(guarded.maximum)
        self.assertIsNone(evaluate_conditions(guarded.conditions, {}))

    def test_malformed_packages_scopes_and_literals(self):
        q = question(0x06, 12)
        invalid_bodies = [
            b"", b"\x01", b"\x46\x01", b"\x46\x03", END, op(0x29, scope=True), op(0x29, b"\0"),
            op(0x0A, scope=True) + op(0x47), op(0x19) + q, group(0x0A, b""),
            group(0x0A, b"", q), group(0x0A, b"", op(0x47), op(0x17), q),
            op(0x05, bytes(12)), op(0x06, bytes(11)), default(3, bytes(7)),
            default(4, b"\x02"), option(0xFF0100, kind=1, width=8), op(0x09, bytes(2)),
            op(0x5F, TIANO + b"\0\xFF"), op(0x5F, bytes(15)),
        ]
        for body in invalid_bodies:
            with self.subTest(body=body.hex()), self.assertRaises(ValueError):
                parse(body)
        for data, offset in [(bytes(3), 0), (packet(q), -1), (packet(q), True),
                             (packet(q)[:-1], 0), (b"\x06\x00\x00\x04\x00\x00", 0)]:
            with self.subTest(data=data, offset=offset), self.assertRaises(ValueError):
                parse_forms_package(data, offset=offset)

    def test_deep_unknown_scope_chain_is_iterative(self):
        depth = 2048
        body = op(0xFE, scope=True) * depth + question(0x06, 1) + END * depth
        q = parse(body).questions[0]
        self.assertEqual(len(q.conditions), depth)
        self.assertIsNone(evaluate_conditions(q.conditions, {}))


def replay_corpus(root):
    """Verify pinned module bytes, all published raw-label differences and reviewed question coordinates."""
    check = unittest.TestCase()
    audit = json.loads((root / "docs/IFR_LABEL_AUDIT.json").read_bytes())
    boards = {}
    for baseline in audit["boards"]:
        slug = baseline["board_slug"]
        work = root / "work" / slug
        index = json.loads((work / "ifr/index.json").read_bytes())
        maps = json.loads((root / "boards" / slug / "maps/verified.json").read_bytes())
        check.assertEqual((maps["board_slug"], index["board_slug"]), (slug, slug))
        expected_digest = baseline["cap_sha256"]
        check.assertEqual((maps["cap_sha256"], index["cap_sha256"]), (expected_digest, expected_digest))
        cap = (root / index["cap"]).resolve()
        check.assertTrue(cap.is_relative_to((root / "bios_raw" / slug).resolve()))
        cap_digest = hashlib.sha256()
        with cap.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                cap_digest.update(chunk)
        check.assertEqual(cap_digest.hexdigest(), expected_digest)
        counts = Counter()
        labels, questions = {}, {}
        for module in index["modules"]:
            forms = [p for p in module["packages"] if (p["kind"], p["format"]) == ("form", "uefi")]
            if not forms:
                continue
            path = (root / module["origins"][0]["path"]).resolve()
            check.assertTrue(path.is_relative_to((work / "unpacked").resolve()))
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            check.assertEqual(digest, module["sha256"])
            counts["modules"] += 1
            for form in forms:
                parsed = parse_forms_package(data, offset=form["offset"])
                check.assertEqual(parsed.length, form["length"])
                counts.update(packages=1, questions=len(parsed.questions), options=len(parsed.options),
                              defaults=len(parsed.defaults), labels=len(parsed.labels))
                counts["bitfield_questions"] += sum(q.bit_varstore for q in parsed.questions)
                expr_defaults = [d.value for d in parsed.defaults if d.value.type_code == 8]
                counts["scoped_defaults"] += len(expr_defaults)
                counts["scoped_defaults_known_without_inputs"] += sum(v.evaluate({}) is not None for v in expr_defaults)
                for label in parsed.labels:
                    check.assertEqual(struct.unpack_from("<H", data, label.offset + 19)[0], label.number)
                    labels[digest, form["index"], label.offset] = label.number
                for q in parsed.questions:
                    questions[digest, q.offset] = q
        check.assertEqual(len(labels), baseline["counts"]["total"])
        for mismatch in baseline["differences"]:
            key = (mismatch["module_sha256"], mismatch["form_package_index"], mismatch["module_offset"])
            check.assertEqual(labels[key], mismatch["raw_label"])
            check.assertNotEqual(labels[key], mismatch["rendered_label"])
            counts["renderer_differences_replayed"] += 1
        for row in maps["records"]:
            if row["kind"] not in ("OneOf", "CheckBox", "Numeric"):
                continue
            q = questions[row["module_sha256"], row["module_offset"]]
            identity = f"{slug}/{row['module_sha256']}@0x{q.offset:X}"
            check.assertEqual((q.kind, q.question_id, q.prompt_id, q.varstore_id, q.varstore_info, q.question_flags),
                              (row["kind"], row["question_id"], row["prompt_token"], row["store_id"],
                               row["selector_raw"], row["question_flags"]), identity)
            check.assertEqual((q.formset_guid, q.form_id), (row["formset_guid"].lower(), row["form_id"]), identity)
            if row["width_bytes"] is not None:
                check.assertEqual(q.width_bytes, row["width_bytes"], identity)
            if q.kind != "CheckBox" and not q.bit_varstore:
                for observed, field in [(q.minimum, "min_encoded"), (q.maximum, "max_encoded"), (q.step, "step_encoded")]:
                    if row[field] is not None:
                        check.assertEqual(observed, row[field], identity)
            check.assertEqual([v.offset for v in q.options], [v["module_offset"] for v in row["options"]], identity)
            check.assertEqual([v.offset for v in q.defaults], [v["module_offset"] for v in row["defaults"]], identity)
            guards = [g for g in q.conditions if g.kind != "UnresolvedScope"]
            check.assertEqual(len(guards), len(row["conditions"]), identity)
            for g, old in zip(guards, row["conditions"]):
                check.assertEqual((g.kind, g.offset, g.expression.offset, g.expression.end_offset),
                                  (old["kind"], old["module_offset"], old["predicate_offset"],
                                   old["predicate_end_offset"]), identity)
            counts.update(mapped_questions=1, mapped_predicate_spans=len(guards))
        boards[slug] = dict(counts)
    return boards


@unittest.skipUnless(os.environ.get("BIOS_PATCHER_LOCAL_EVIDENCE") == "1", "requires indexed local OEM extractions")
class RawFormsLocalTests(unittest.TestCase):
    def test_all_indexed_uefi_forms(self):
        results = replay_corpus(ROOT)
        self.assertEqual(set(results), {p.parent.name for p in (ROOT / "boards").glob("*/board.yaml")})
        self.assertTrue(all(r["packages"] and r["mapped_questions"] for r in results.values()))


if __name__ == "__main__":
    unittest.main()
