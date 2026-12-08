"""Read one size-delimited UEFI HII forms package from decompressed module bytes.

Offsets are relative to the input. String IDs and VarStoreInfo remain tokens/selectors.
Question observations supplied to expressions must belong to the enclosing form set.
None denotes an unresolved value. This module performs no file or firmware writes.
"""

from __future__ import annotations

import operator
import struct
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Mapping
from uuid import UUID


_TIANO = UUID("0f0b1735-87a0-4193-b266-538c38af48ce").bytes_le
_BIT_VARSTORE = UUID("82ddd68b-9163-4187-9b27-20a8fd60a71d").bytes_le
_QUESTIONS = {0x05: "OneOf", 0x06: "CheckBox", 0x07: "Numeric"}
_OTHER_QUESTIONS = {0x08, 0x0C, 0x0F, 0x1A, 0x1B, 0x1C, 0x23}
_CONDITIONS = {0x0A: "SuppressIf", 0x19: "GrayOutIf", 0x1E: "DisableIf"}
_MASK64 = (1 << 64) - 1
_CONSTANTS = {0x46: True, 0x47: False, 0x52: 0, 0x53: 1, 0x54: _MASK64}
_COMPARE = {
    0x2F: operator.eq, 0x30: operator.ne, 0x31: operator.gt,
    0x32: operator.ge, 0x33: operator.lt, 0x34: operator.le,
}
_ARITHMETIC = {
    0x35: operator.and_, 0x36: operator.or_, 0x38: operator.lshift,
    0x39: operator.rshift, 0x3A: operator.add, 0x3B: operator.sub,
    0x3C: operator.mul, 0x3D: operator.floordiv, 0x3E: operator.mod,
}
# Opcodes that cannot start the statement/option body after a single predicate.
_EXPRESSION_OPS = (set(range(0x12, 0x18)) | {0x20, 0x21, 0x22, 0x28, 0x60, 0x64}
                   | set(range(0x2A, 0x2D)) | set(range(0x2F, 0x5A)) | {0x5E})
_LITERAL_WIDTHS = {0: 1, 1: 2, 2: 4, 3: 8, 4: 1, 5: 3, 6: 4, 7: 2, 10: 2, 12: 22}


def _u16(data: bytes, pos: int) -> int:
    return struct.unpack_from("<H", data, pos)[0]


@dataclass
class _Op:
    offset: int
    raw: bytes
    end: int  # index of the matching END, or this operation's own index

    @property
    def opcode(self):
        return self.raw[0]

    @property
    def scoped(self):
        return bool(self.raw[1] & 0x80)

    def require(self, valid, message):
        if not valid:
            raise ValueError(f"{message} at module offset 0x{self.offset:X}")


def _operations(data, start, stop):
    ops, open_scopes = [], []
    pos = start
    while pos < stop:
        if pos + 2 > stop:
            raise ValueError(f"Truncated IFR opcode header at 0x{pos:X}")
        length = data[pos + 1] & 0x7F
        if length < 2 or pos + length > stop:
            raise ValueError(f"Invalid IFR opcode length at 0x{pos:X}")
        index = len(ops)
        op = _Op(pos, data[pos:pos + length], index)
        if op.opcode == 0x29:
            op.require(op.raw == b"\x29\x02" and open_scopes, "Malformed or unexpected END")
            ops[open_scopes.pop()].end = index
        elif op.scoped:
            open_scopes.append(index)
        ops.append(op)
        pos += length
    if open_scopes:
        raise ValueError(f"Unterminated IFR scope at 0x{ops[open_scopes[-1]].offset:X}")
    return ops


def _observation(values, qid):
    value = values.get(qid)
    if type(value) in (bool, int) and 0 <= value <= _MASK64:
        return value
    return None


def _binary(code, left, right):
    if code in (0x15, 0x16):
        if type(left) is not bool or type(right) is not bool:
            return None
        return (left and right) if code == 0x15 else (left or right)
    if code in _COMPARE:
        if type(left) is not type(right):
            return None
        return _COMPARE[code](left, right)
    if type(left) is not int or type(right) is not int:
        return None
    if (code in (0x38, 0x39) and right >= 64) or (code in (0x3D, 0x3E) and right == 0):
        return None
    return _ARITHMETIC[code](left, right) & _MASK64


@dataclass(frozen=True)
class Expression:
    """One RPN expression; its end offset is exclusive and includes a scope END."""

    offset: int
    end_offset: int
    instructions: tuple[bytes, ...]

    @property
    def question_ids(self) -> tuple[int, ...]:
        """Statically named dependencies. Dynamic references remain unresolved."""
        ids = set()
        for raw in self.instructions:
            if raw[0] in (0x12, 0x13, 0x14, 0x40) and len(raw) >= 4:
                ids.add(_u16(raw, 2))
            if raw[0] == 0x13 and len(raw) == 6:
                ids.add(_u16(raw, 4))
        return tuple(sorted(ids))

    def evaluate(self, values: Mapping[int, int | bool]) -> int | bool | None:
        """Evaluate the audited integer/boolean subset using explicit observations."""
        stack = []
        for index, raw in enumerate(self.instructions):
            code, size = raw[0], len(raw)
            # Nested operators such as MAP have their own expression grammar.
            if index and raw[1] & 0x80:
                return None
            if code in _CONSTANTS and size == 2:
                value = _CONSTANTS[code]
            elif 0x42 <= code <= 0x45 and size == 2 + (1 << (code - 0x42)):
                value = int.from_bytes(raw[2:], "little")
            elif code == 0x40 and size == 4:
                value = _observation(values, _u16(raw, 2))
            elif code in (0x12, 0x13, 0x14) and size >= 6:
                left, arg = _observation(values, _u16(raw, 2)), _u16(raw, 4)
                if left is None:
                    return None
                if code == 0x12 and size == 6:
                    value = int(left) == arg
                elif code == 0x13 and size == 6:
                    right = _observation(values, arg)
                    value = None if right is None else int(left) == int(right)
                elif code == 0x14 and size == 6 + 2 * arg:
                    value = int(left) in struct.unpack_from(f"<{arg}H", raw, 6)
                else:
                    return None
            elif code in (0x17, 0x37, 0x48, 0x4A, 0x57) and size == 2 and stack:
                top = stack[-1] if code == 0x57 else stack.pop()
                if code == 0x17:
                    value = not top if type(top) is bool else None
                elif code == 0x37:
                    value = (~top & _MASK64) if type(top) is int else None
                elif code == 0x48:
                    value = int(top)
                elif code == 0x4A:
                    value = bool(top)
                else:
                    value = top
            elif (code in _COMPARE or code in _ARITHMETIC or code in (0x15, 0x16)) and size == 2 and len(stack) >= 2:
                right, left = stack.pop(), stack.pop()
                value = _binary(code, left, right)
            else:
                return None
            if value is None:
                return None
            stack.append(value)
        return stack[0] if len(stack) == 1 else None


def _expression(ops, start):
    first = ops[start]
    last = ops[first.end]
    stop = first.end if first.scoped else start + 1
    return Expression(first.offset, last.offset + len(last.raw), tuple(op.raw for op in ops[start:stop]))


def _require_predicate_start(first):
    first.require(first.opcode in _EXPRESSION_OPS or first.opcode == 0x5F or first.opcode > 0x64,
                  "Statement where a guard expression is required")


def parse_predicate(raw: bytes) -> Expression:
    """Read exactly one independently framed IFR predicate. Offsets are relative to raw."""
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise TypeError("A bytes-like IFR expression is required")
    raw = bytes(raw)
    ops = _operations(raw, 0, len(raw))
    if not ops:
        raise ValueError("Empty IFR predicate")
    _require_predicate_start(ops[0])
    ops[0].require(ops[0].end == len(ops) - 1, "Trailing data after IFR predicate")
    return _expression(ops, 0)


@dataclass(frozen=True)
class Condition:
    kind: str
    offset: int
    end_offset: int
    expression: Expression | None

    def evaluate(self, values: Mapping[int, int | bool]) -> bool | None:
        value = self.expression.evaluate(values) if self.expression is not None else None
        return None if value is None else bool(value)


def evaluate_conditions(conditions: tuple[Condition, ...], values: Mapping[int, int | bool]) -> bool | None:
    """True if all enclosing guards are clear, False if any guard is active."""
    result = True
    for condition in conditions:
        active = condition.evaluate(values)
        if active is True:
            return False
        if active is None:
            result = None
    return result


@dataclass(frozen=True)
class IfrValue:
    """String/action literals are token IDs; a REF is (question, form, GUID, device path token)."""

    type_code: int
    literal: int | bool | bytes | tuple | None
    expression: Expression | None = None

    def evaluate(self, values: Mapping[int, int | bool]):
        return self.expression.evaluate(values) if self.expression is not None else self.literal


def _value_children(ops, index, kind):
    """Options can carry IMAGE / ANIMATION alongside their single nested VALUE."""
    parent = ops[index]
    expression = None
    i = index + 1
    while i < parent.end:
        child = ops[i]
        if (parent.opcode == 0x09 and child.opcode in (0x04, 0x1F)
                and not child.scoped and len(child.raw) == 4):
            i += 1
            continue
        if (kind != 8 or expression is not None or child.raw != b"\x5A\x82"
                or i + 1 >= child.end or ops[i + 1].end != child.end - 1):
            return False, None
        expression = _expression(ops, i + 1)
        i = child.end + 1
    return True, expression


def _typed_value(ops, index, at):
    op = ops[index]
    kind, payload = op.raw[at], op.raw[at + 1:]
    valid, expression = _value_children(ops, index, kind) if op.scoped else (True, None)
    if kind == 0x08:  # EFI_IFR_TYPE_OTHER is supplied by a nested EFI_IFR_VALUE.
        return IfrValue(kind, None, expression if valid and not payload else None)
    if not valid:
        return IfrValue(kind, None)
    if kind == 0x0B:
        return IfrValue(kind, payload)
    if kind not in _LITERAL_WIDTHS:
        return IfrValue(kind, None)
    width = _LITERAL_WIDTHS[kind]
    # OEM compilers also emit fixed-size zero-padded union representations.
    op.require(len(payload) == width or
               (len(payload) in (8, 22) and width < len(payload) and not any(payload[width:])),
               "Invalid typed IFR value width")
    payload = payload[:width]
    if kind == 4:
        op.require(payload[0] in (0, 1), "Invalid BOOLEAN encoding")
        literal = bool(payload[0])
    elif kind == 5:
        literal = tuple(payload)
    elif kind == 6:
        literal = struct.unpack("<HBB", payload)
    elif kind == 12:
        literal = (_u16(payload, 0), _u16(payload, 2),
                   str(UUID(bytes_le=payload[4:20])), _u16(payload, 20))
    else:
        literal = int.from_bytes(payload, "little")
    return IfrValue(kind, literal)


@dataclass(frozen=True)
class Option:
    offset: int
    question_offset: int | None
    text_id: int
    flags: int  # DEFAULT = 0x10, DEFAULT_MFG = 0x20
    value: IfrValue
    conditions: tuple[Condition, ...]


@dataclass(frozen=True)
class Default:
    offset: int
    question_offset: int | None
    default_id: int
    value: IfrValue
    conditions: tuple[Condition, ...]


@dataclass(frozen=True)
class Question:
    """minimum, maximum and step retain unsigned bit encodings, including signed display modes."""

    offset: int
    kind: str
    formset_guid: str | None
    form_id: int | None
    prompt_id: int
    help_id: int
    question_id: int
    varstore_id: int
    varstore_info: int
    question_flags: int
    flags: int  # CheckBox DEFAULT = 0x01, DEFAULT_MFG = 0x02
    bit_varstore: bool
    width_bytes: int | None
    minimum: int | None
    maximum: int | None
    step: int | None
    conditions: tuple[Condition, ...]
    options: tuple[Option, ...] = ()
    defaults: tuple[Default, ...] = ()


@dataclass(frozen=True)
class Label:
    offset: int
    number: int
    formset_guid: str | None
    form_id: int | None


@dataclass(frozen=True)
class FormsPackage:
    offset: int
    length: int
    questions: tuple[Question, ...]
    options: tuple[Option, ...]
    defaults: tuple[Default, ...]
    labels: tuple[Label, ...]


@dataclass(frozen=True)
class _Context:
    formset_guid: str | None = None
    form_id: int | None = None
    owner: int | None = None
    bit_varstore: bool = False


def _question(op, context, conditions):
    raw = op.raw
    op.require(len(raw) >= 14, "Truncated question header")
    if context.bit_varstore:
        # EDK II's extension changes the selector unit and the flags/range layout.
        width = minimum = maximum = step = None
    elif op.opcode == 0x06:
        op.require(len(raw) == 14, "Invalid CheckBox length")
        width, minimum, maximum, step = 1, 0, 1, 1
    else:
        width = 1 << (raw[13] & 3)
        stop = 14 + 3 * width
        op.require(len(raw) == stop or (len(raw) == 38 and not any(raw[stop:])),
                   "Invalid numeric range length")
        minimum, maximum, step = (int.from_bytes(raw[p:p + width], "little") for p in range(14, stop, width))
    return Question(op.offset, _QUESTIONS[op.opcode], context.formset_guid, context.form_id,
                    *struct.unpack_from("<5HBB", raw, 2), context.bit_varstore,
                    width, minimum, maximum, step, tuple(conditions))


def parse_forms_package(data: bytes, *, offset: int = 0) -> FormsPackage:
    """Read the forms package starting at offset. Bytes outside its declared interval are ignored.

    An unknown containing scope contributes an unresolved condition to every descendant.
    Offsets/end offsets use the beginning of data as origin and exclusive upper bounds.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("A bytes-like forms package or containing module is required")
    data = bytes(data)
    if type(offset) is not int or offset < 0 or offset + 4 > len(data):
        raise ValueError("Invalid forms package offset")
    length = int.from_bytes(data[offset:offset + 3], "little")
    if data[offset + 3] != 0x02 or length <= 4 or offset + length > len(data):
        raise ValueError("Invalid UEFI forms package header or declared length")
    ops = _operations(data, offset + 4, offset + length)
    questions, options, defaults, labels = [], [], [], []
    option_groups, default_groups = defaultdict(list), defaultdict(list)
    conditions = []
    frames = [(_Context(), 0)]
    i = 0
    while i < len(ops):
        op = ops[i]
        if op.opcode == 0x29:
            _, previous_count = frames.pop()
            del conditions[previous_count:]
            i += 1
            continue
        context = child = frames[-1][0]
        code, raw = op.opcode, op.raw
        guard = None
        next_i = i + 1
        if code in _CONDITIONS:
            op.require(op.scoped and len(raw) == 2 and i + 1 < op.end, "Missing guard expression or scope")
            first = ops[i + 1]
            _require_predicate_start(first)
            expression = _expression(ops, i + 1)
            next_i = first.end + 1
            op.require(next_i == op.end or ops[next_i].opcode not in _EXPRESSION_OPS,
                       "Additional operand outside the guard's expression scope")
            guard = Condition(_CONDITIONS[code], op.offset, ops[op.end].offset + 2, expression)
        elif code == 0x0E:
            op.require(op.scoped and (len(raw) == 22 or
                       (len(raw) >= 23 and len(raw) == 23 + 16 * (raw[22] & 3))), "Invalid FormSet")
            child = replace(context, formset_guid=str(UUID(bytes_le=raw[2:18])), form_id=None, owner=None)
        elif code in (0x01, 0x5D):
            valid_form = len(raw) == 6 if code == 0x01 else len(raw) >= 22 and (len(raw) - 4) % 18 == 0
            op.require(op.scoped and valid_form, "Invalid Form or FormMap")
            child = replace(context, form_id=_u16(raw, 2), owner=None)
        elif code in _QUESTIONS or code in _OTHER_QUESTIONS:
            if code in _QUESTIONS:
                questions.append(_question(op, context, conditions))
            child = replace(context, owner=op.offset)
        elif code == 0x09:
            op.require(len(raw) >= 6, "Truncated OneOfOption")
            option = Option(op.offset, context.owner, _u16(raw, 2), raw[4],
                            _typed_value(ops, i, 5), tuple(conditions))
            options.append(option)
            option_groups[context.owner].append(option)
            next_i = op.end + 1
        elif code == 0x5B:
            op.require(len(raw) >= 5, "Truncated Default")
            default = Default(op.offset, context.owner, _u16(raw, 2), _typed_value(ops, i, 4), tuple(conditions))
            defaults.append(default)
            default_groups[context.owner].append(default)
            next_i = op.end + 1
        elif code == 0x5F:
            op.require(len(raw) >= 18, "Truncated GUID opcode")
            guid = raw[2:18]
            if guid == _TIANO:
                op.require(len(raw) >= 19, "Missing Tiano extension opcode")
                if raw[18] == 0:
                    op.require(len(raw) == 21 and not op.scoped, "Invalid Tiano Label")
                    labels.append(Label(op.offset, _u16(raw, 19), context.formset_guid, context.form_id))
            if guid == _BIT_VARSTORE:
                child = replace(context, bit_varstore=True)
        if op.scoped and next_i <= op.end:
            # Unknown scoped statements (including vendor GUIDs) may impose restrictions.
            if guard is None and (child is context or code == 0x5F):
                guard = Condition("UnresolvedScope", op.offset, ops[op.end].offset + 2, None)
            frames.append((child, len(conditions)))
            if guard is not None:
                conditions.append(guard)
        i = next_i
    complete = tuple(replace(q, options=tuple(option_groups[q.offset]), defaults=tuple(default_groups[q.offset]))
                     for q in questions)
    return FormsPackage(offset, length, complete, tuple(options), tuple(defaults), tuple(labels))
