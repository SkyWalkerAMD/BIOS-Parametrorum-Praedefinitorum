"""Round-trip raw IFR defaults and two record stores on a fixed ASCII test fixture.

The only encoder builds the small formset declared here. The public API accepts
named fixture questions and returns printable ASCII with the IFR encoded as hex.
It has no file, firmware-volume, capsule, or device interface.
"""

import struct
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from .defaults import apply_fixture_defaults, encode_fixture, read_fixture
from .raw_ifr import Question, parse_forms_package


_MAGIC = b"NONFLASHABLE-SYNTHETIC-IFR-DEFAULTS-V1\nIFR-HEX "
_STANDARD = b"\nSTANDARD\n"
_MANUFACTURING = b"MANUFACTURING\n"
_FORMSET = uuid5(NAMESPACE_URL, "urn:bios-patcher:synthetic:defaults-formset:v1")
_STORE = uuid5(NAMESPACE_URL, "urn:bios-patcher:synthetic:defaults-varstore:v1")
_STORE_ID = 1
_STORE_SIZE = 8


@dataclass(frozen=True)
class _Field:
    name: str
    qid: int
    kind: str
    offset: int
    width: int
    limits: tuple[int, int, int]  # raw minimum, maximum and step
    initial: tuple[int, int]  # standard and manufacturing
    choices: tuple[int, ...] = ()
    high_risk: bool = False


_FIELDS = (
    _Field("demo_mode", 1, "OneOf", 0, 1, (0, 7, 0), (2, 7), choices=(0, 2, 7)),
    _Field("demo_enabled", 2, "CheckBox", 1, 1, (0, 1, 1), (0, 1)),
    _Field("demo_count", 3, "Numeric", 2, 2, (0x100, 0x800, 0x10), (0x120, 0x470)),
    _Field("demo_risk_code", 4, "Numeric", 4, 1, (0, 7, 1), (0, 1), high_risk=True),
    # Overlapping views of the same synthetic bytes exercise rejection even
    # when a caller asks to change only one of the two visible questions.
    _Field("alias_word", 5, "Numeric", 6, 2, (0, 0xffff, 1), (0x1234, 0x5678)),
    _Field("alias_high", 6, "Numeric", 7, 1, (0, 0xff, 1), (0x12, 0x56)),
)
_BY_NAME = {field.name: field for field in _FIELDS}


@dataclass(frozen=True)
class FixtureChange:
    """Raw unsigned values for the two default classes of one named question."""

    target: str
    standard: int
    manufacturing: int


@dataclass(frozen=True)
class FixtureReadback:
    """Parsed question, independent IFR defaults and independent record values.

    The question's opcode offset is relative to the synthetic forms package.
    Its VarStoreInfo selector is a byte offset in the eight-byte test varstore.
    """

    question: Question
    ifr_standard: int
    ifr_manufacturing: int
    standard_record: int
    manufacturing_record: int


def _check_value(field, value):
    low, high, step = field.limits
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field.name}: raw integer outside fixture range [{low}, {high}]")
    if step and (value - low) % step:
        raise ValueError(f"{field.name}: raw integer does not match fixture step {step}")
    if field.choices and value not in field.choices:
        raise ValueError(f"{field.name}: unknown fixture option")


def _op(code, payload=b"", *, scoped=False):
    return bytes((code, (len(payload) + 2) | (0x80 if scoped else 0))) + payload


def _forms(standard, manufacturing):
    """Generate only the declared formset, including both kinds of default flags."""
    end = _op(0x29)
    body = [
        _op(0x0e, _FORMSET.bytes_le + struct.pack("<HHB", 1, 2, 0), scoped=True),
        _op(0x24, _STORE.bytes_le + struct.pack("<HH", _STORE_ID, _STORE_SIZE) + b"Demo\0"),
        _op(0x5c, struct.pack("<HH", 3, 0)), _op(0x5c, struct.pack("<HH", 4, 1)),
        _op(0x01, struct.pack("<HH", 1, 5), scoped=True),
    ]
    for field in _FIELDS:
        std, mfg = standard[field.name], manufacturing[field.name]
        _check_value(field, std)
        _check_value(field, mfg)
        header = struct.pack("<5HB", 10 + field.qid, 20 + field.qid, field.qid,
                             _STORE_ID, field.offset, 0)
        if field.kind == "CheckBox":
            body.append(_op(0x06, header + bytes((std | (mfg << 1),))))
            continue
        value_type = field.width.bit_length() - 1
        limits = b"".join(value.to_bytes(field.width, "little") for value in field.limits)
        opcode = 0x05 if field.kind == "OneOf" else 0x07
        body.append(_op(opcode, header + bytes((0x10 | value_type,)) + limits, scoped=True))
        if field.kind == "OneOf":
            for value in field.choices:
                flags = (0x10 if value == std else 0) | (0x20 if value == mfg else 0)
                body.append(_op(0x09, struct.pack("<HBB", 30 + value, flags, value_type)
                                + value.to_bytes(field.width, "little")))
        else:
            for class_id, value in enumerate((std, mfg)):
                body.append(_op(0x5b, struct.pack("<HB", class_id, value_type)
                                + value.to_bytes(field.width, "little")))
        body.append(end)
    payload = b"".join(body) + end + end
    return (len(payload) + 4).to_bytes(3, "little") + b"\x02" + payload


def _pack(standard_store, manufacturing_store):
    forms = _forms(read_fixture(standard_store), read_fixture(manufacturing_store))
    return (_MAGIC + forms.hex().encode("ascii") + _STANDARD + standard_store
            + _MANUFACTURING + manufacturing_store)


def make_fixture() -> bytes:
    """Return the deterministic, printable baseline for the regression fixture."""
    standard = encode_fixture({field.name: field.initial[0] for field in _FIELDS})
    manufacturing = encode_fixture({field.name: field.initial[1] for field in _FIELDS})
    return _pack(standard, manufacturing)


def _parts(data):
    if type(data) is not bytes or len(data) > 4096 or not data.startswith(_MAGIC):
        raise ValueError("Expected the marked synthetic ASCII fixture")
    forms_hex, std_marker, records = data[len(_MAGIC):].partition(_STANDARD)
    standard, mfg_marker, manufacturing = records.partition(_MANUFACTURING)
    if not std_marker or not mfg_marker:
        raise ValueError("Missing a fixture default class")
    return forms_hex, standard, manufacturing


def _ifr_values(question):
    if question.kind == "CheckBox":
        return question.flags & 1, (question.flags >> 1) & 1
    if question.kind == "OneOf":
        classes = [[option.value.literal for option in question.options if option.flags & flag]
                   for flag in (0x10, 0x20)]
        if any(len(values) != 1 for values in classes):
            raise ValueError("Expected one fixture option flag per default class")
        return classes[0][0], classes[1][0]
    values = {item.default_id: item.value.literal for item in question.defaults}
    if question.kind != "Numeric" or len(question.defaults) != 2 or values.keys() != {0, 1}:
        raise ValueError("Expected two distinct fixture numeric default classes")
    return values[0], values[1]


def read_fixture_defaults(data: bytes) -> dict[str, FixtureReadback]:
    """Verify the exact fixed formset and read the three representations separately."""
    forms_hex, standard_store, manufacturing_store = _parts(data)
    standard, manufacturing = read_fixture(standard_store), read_fixture(manufacturing_store)
    if standard.keys() != _BY_NAME.keys() or manufacturing.keys() != _BY_NAME.keys():
        raise ValueError("Default records must name exactly the fixed fixture questions")
    # Compare with the entire generated formset before handing any input to the
    # IFR parser. Prefixes, altered structure and appended opcodes are rejected.
    expected = _forms(standard, manufacturing)
    if forms_hex != expected.hex().encode("ascii"):
        raise ValueError("IFR differs from the fixed formset or its default records")
    package = parse_forms_package(bytes.fromhex(forms_hex.decode("ascii")))
    if len(package.questions) != len(_FIELDS):
        raise ValueError("Missing or additional fixture questions")
    result = {}
    for field, question in zip(_FIELDS, package.questions):
        if (question.question_id, question.kind, question.formset_guid, question.form_id,
            question.varstore_id, question.varstore_info, question.width_bytes) != (
                field.qid, field.kind, str(_FORMSET), 1, _STORE_ID, field.offset, field.width):
            raise ValueError("Unexpected fixture question identity or storage span")
        if ((question.minimum, question.maximum, question.step) != field.limits
                or tuple(option.value.literal for option in question.options) != field.choices):
            raise ValueError(f"{field.name}: parsed range or option set differs from the fixture")
        std, mfg = _ifr_values(question)
        records = standard[field.name], manufacturing[field.name]
        if (std, mfg) != records:
            raise ValueError(f"{field.name}: IFR and default records disagree")
        result[field.name] = FixtureReadback(question, std, mfg, *records)
    for store in (standard, manufacturing):
        if store["alias_high"] != store["alias_word"] >> 8:
            raise ValueError("Overlapping fixture controls describe different raw bytes")
    return result


def _reject_overlap(name, snapshot):
    question = snapshot[name].question
    start, end = question.varstore_info, question.varstore_info + question.width_bytes
    for other_name, item in snapshot.items():
        other = item.question
        if (other_name != name and question.varstore_id == other.varstore_id
                and start < other.varstore_info + other.width_bytes and other.varstore_info < end):
            raise ValueError(f"{name}: fixture storage overlaps {other_name}")


def apply_fixture_changes(data: bytes, changes: Iterable[FixtureChange], *,
                          allow_unsafe_oc_defaults: bool = False, risk_statement: str | None = None) -> bytes:
    """Return a verified ASCII fixture after one atomic batch of FixtureChange entries.

    The risk-code control requires an explicit opt-in and a written declaration.
    Duplicate targets and byte spans shared with any other question are refused.
    """
    snapshot = read_fixture_defaults(data)
    if type(allow_unsafe_oc_defaults) is not bool:
        raise ValueError("allow_unsafe_oc_defaults must be a boolean")
    if risk_statement is not None and (type(risk_statement) is not str or not risk_statement.strip()):
        raise ValueError("Expected a nonblank written risk statement")
    if allow_unsafe_oc_defaults and not risk_statement:
        raise ValueError("Explicit risk opt-in requires a written risk statement")
    if not isinstance(changes, Iterable) or isinstance(changes, (str, bytes, bytearray, Mapping)):
        raise ValueError("Expected an iterable of FixtureChange entries")
    standard_updates, manufacturing_updates = {}, {}
    for change in changes:
        if not isinstance(change, FixtureChange) or type(change.target) is not str or change.target not in snapshot:
            raise ValueError("Expected an explicit, known fixture target")
        name = change.target
        if name in standard_updates:
            raise ValueError(f"{name}: duplicate fixture targets overlap")
        _reject_overlap(name, snapshot)
        field = _BY_NAME[name]
        if field.high_risk and not allow_unsafe_oc_defaults:
            raise ValueError(f"{name}: high-risk fixture target requires explicit risk opt-in and declaration")
        _check_value(field, change.standard)
        _check_value(field, change.manufacturing)
        standard_updates[name], manufacturing_updates[name] = change.standard, change.manufacturing
    _, standard_store, manufacturing_store = _parts(data)
    output = _pack(apply_fixture_defaults(standard_store, standard_updates),
                   apply_fixture_defaults(manufacturing_store, manufacturing_updates))
    verified = read_fixture_defaults(output)
    for name, original in snapshot.items():
        wanted = (standard_updates.get(name, original.standard_record),
                  manufacturing_updates.get(name, original.manufacturing_record))
        if (verified[name].ifr_standard, verified[name].ifr_manufacturing) != wanted:
            raise ValueError(f"{name}: fixture update failed readback")
    return output
