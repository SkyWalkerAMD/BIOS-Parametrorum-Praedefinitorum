"""Read-only relocation and dependency review for CAP-pinned question maps.

The caller supplies independently reviewed maps in the verified.json format. A
path index belongs to one board and CAP and has an `entries` list. Each entry
contains a question's module_sha256 and module_offset, `complete: true`, a
nonblank evidence reference, and a `path` from the reviewed root to that form.
Each step has formset_guid, form_title, and via (null at the root, otherwise
the exact incoming Ref prompt). `conditions` lists the guards on this path.
Each path guard additionally identifies its declaring module_sha256,
source_sha256 and formset_guid. Missing or competing paths need review.

No API accepts firmware bytes or opens a file. All coordinates refer to
decompressed modules or to declared question storage. Output is review data.
"""

import re
from collections import defaultdict, deque
from graphlib import CycleError, TopologicalSorter
from uuid import UUID

from .raw_ifr import parse_predicate


_SHA = re.compile(r"[0-9a-f]{64}")
_OPTION = re.compile(
    r'OneOfOption Option: "(.*)" Value: (0x[0-9a-fA-F]+|[0-9]+)'
    r'(?:, (?:MfgDefault|Default))*',
    re.DOTALL,
)
_KINDS = ("OneOf", "Numeric", "CheckBox")
_GUARDS = ("SuppressIf", "GrayOutIf", "DisableIf")
_STR5_CAPS = {
    "asus-pro-ws-wrx90e-sage-se": "79bc86dfae16f33be8184dd09325d3372c4209e217ae04c30bc1204f0cc9f5db",
    "asus-pro-ws-trx50-sage-wifi": "c290bbf72f26453459159fb78f58c1c848c4cf3e54628ce757a3f05b9c56c932",
    "asus-pro-ws-trx50-sage-wifi-a": "43b27263ad8a07aeed6a8285f7ddf40e33e51ecef45c5676db1f14d60a94019b",
}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _digest(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _guid(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = UUID(value)
        return str(parsed) if parsed.int else None
    except ValueError:
        return None


def _key(record):
    if not isinstance(record, dict):
        raise ValueError("Expected a mapped question coordinate")
    digest, offset = record.get("module_sha256"), record.get("module_offset")
    if not _digest(digest) or type(offset) is not int or offset < 0:
        raise ValueError("Invalid question module hash or offset")
    return digest, offset


def _coord(key):
    return {"module_sha256": key[0], "module_offset": key[1]}


def _pin(doc):
    if not isinstance(doc, dict) or not _text(doc.get("board_slug")) or not _digest(doc.get("cap_sha256")):
        raise ValueError("Expected a board slug and a pinned CAP SHA-256")
    return {"board_slug": doc["board_slug"], "cap_sha256": doc["cap_sha256"]}


def _index(doc):
    _pin(doc)
    if "schema_version" in doc and (type(doc["schema_version"]) is not int or doc["schema_version"] != 1):
        raise ValueError("Unrecognized reviewed map schema")
    if not isinstance(doc.get("records"), list):
        raise ValueError("Expected reviewed map records")
    result = {}
    for record in doc["records"]:
        key = _key(record)
        if key in result:
            raise ValueError(f"Duplicate coordinate in reviewed map: {key}")
        result[key] = record
    return result


def _paths(doc, paths, records):
    found = defaultdict(list)
    if paths is None:
        return found
    if _pin(paths) != _pin(doc) or not isinstance(paths.get("entries"), list):
        raise ValueError("Menu evidence and reviewed map pins must agree")
    for entry in paths["entries"]:
        key = _key(entry)
        if key not in records:
            raise ValueError(f"Menu evidence references an unreviewed coordinate: {key}")
        found[key].append(entry)
    return found


def _path(entry, record):
    if entry.get("complete") is not True or not _text(entry.get("evidence")):
        return None
    steps = entry.get("path")
    if not isinstance(steps, list) or not steps:
        return None
    identity = []
    seen = set()
    for step in steps:
        if not isinstance(step, dict):
            return None
        guid, title, via = _guid(step.get("formset_guid")), step.get("form_title"), step.get("via")
        if not guid or not _text(title) or "via" not in step:
            return None
        if (not identity and via is not None) or (identity and not _text(via)):
            return None
        if (guid, title) in seen:
            return None
        seen.add((guid, title))
        identity.append((guid, title, via))
    if identity[-1][:2] != (_guid(record.get("formset_guid")), record.get("form_title")):
        return None
    return tuple(identity)


def _options(row):
    options = row.get("options")
    if not isinstance(options, list) or not options:
        raise ValueError("Missing OneOf option declaration")
    result = []
    for item in options:
        text = item.get("text") if isinstance(item, dict) else None
        match = _OPTION.fullmatch(text) if isinstance(text, str) else None
        if not match:
            raise ValueError("Unrecognized OneOf option declaration")
        raw = match[2]
        value = int(raw, 16 if raw.startswith("0x") else 10)
        if value >= 1 << (8 * row["width_bytes"]):
            raise ValueError("Option exceeds declared width")
        result.append((match[1], value, item))
    return result


def _storage(row):
    store = row.get("store") if isinstance(row, dict) else None
    if not isinstance(store, dict):
        raise ValueError("Missing declared storage")
    start, width, size = row.get("byte_offset"), row.get("width_bytes"), store.get("size")
    if (row.get("kind") not in _KINDS or row.get("bit_scope") is not False
            or row.get("within_declared_store") is not True
            or store.get("kind") not in ("VarStore", "VarStoreEfi")
            or not _guid(store.get("guid")) or not _text(store.get("name"))
            or type(start) is not int or start < 0 or type(width) is not int
            or width not in (1, 2, 4, 8) or type(size) is not int or start + width > size):
        raise ValueError("Unsupported question type, width or storage bounds")
    if row["kind"] == "CheckBox" and width != 1:
        raise ValueError("Invalid CheckBox width")
    return store


def validate_encoded_value(row, value):
    """Check a reviewed scalar value against its declared storage and legal encodings."""
    _storage(row)
    limit = 1 << (8 * row["width_bytes"])
    if type(value) is not int or not 0 <= value < limit:
        raise ValueError("Value does not fit the declared storage")
    if row["kind"] == "OneOf":
        if not any(encoded == value for _, encoded, _ in _options(row)):
            raise ValueError("Undeclared OneOf value")
    elif row["kind"] == "CheckBox":
        if value not in (0, 1):
            raise ValueError("Invalid CheckBox value")
    else:
        lo, hi, step = (row.get(k) for k in ("min_encoded", "max_encoded", "step_encoded"))
        if (any(type(n) is not int for n in (lo, hi, step)) or not 0 <= lo <= value <= hi < limit
                or not 0 <= step < limit or (step and (value - lo) % step)):
            raise ValueError("Value violates the declared Numeric range or step")


def _selection(records, settings):
    if not isinstance(settings, (list, tuple)):
        raise ValueError("Expected a list of settings")
    selected = {}
    for item in settings:
        key = _key(item)
        if set(item) != {"module_sha256", "module_offset", "value_encoded"}:
            raise ValueError("Unexpected setting fields")
        if key not in records or key in selected:
            raise ValueError(f"Unreviewed or duplicate setting: {key}")
        validate_encoded_value(records[key], item["value_encoded"])
        selected[key] = item["value_encoded"]
    return selected


def _setting(key, value):
    return {**_coord(key), "value_encoded": value}


def _form_identity(row):
    store = row.get("store")
    store = store if isinstance(store, dict) else {}
    return (_guid(row.get("ffs_guid")), _guid(row.get("formset_guid")), row.get("form_title"),
            store.get("kind"), _guid(store.get("guid")), store.get("name"), row.get("prompt"))


def _matches(source, source_path, records, paths):
    source_id = _form_identity(source)
    found = {"matches": [], "incomplete": [], "incompatible": []}
    for key, row in sorted(records.items()):
        identity = _form_identity(row)
        if any(_text(field) and field != expected for field, expected in zip(identity, source_id)):
            continue
        kind, width = row.get("kind"), row.get("width_bytes")
        if _text(kind) and kind != source["kind"]:
            found["incompatible"].append(_coord(key))
            continue
        if len(paths[key]) != 1 or not all(_text(field) for field in identity):
            found["incomplete"].append(_coord(key))
            continue
        other_path = _path(paths[key][0], row)
        if other_path is None:
            found["incomplete"].append(_coord(key))
        elif other_path == source_path:
            if not _text(kind) or type(width) is not int or width not in (1, 2, 4, 8):
                found["incomplete"].append(_coord(key))
            elif width != source["width_bytes"]:
                found["incompatible"].append(_coord(key))
            else:
                found["matches"].append(_coord(key))
    return found


def relocate_setting(source_map, target_map, setting, *, source_paths=None, target_paths=None):
    """Find a bidirectionally unique static question in two maps of one exact board.

    Changes in tokens, local IDs and offsets do not participate in the match.
    The target coordinate is a review candidate. Numeric codes never migrate
    across CAPs without separate unit/scale evidence. No profile is mutated.
    """
    old, new = _index(source_map), _index(target_map)
    key = _key(setting)
    result = {
        "status": "UNRESOLVED", "source": {**_pin(source_map), **_coord(key)},
        "target_pin": _pin(target_map), "target": None, "target_value_encoded": None,
        "decision": "HOLD_FOR_REVIEW", "hardware": "UNVERIFIED_ON_HW",
    }

    def stop(status, reason):
        result.update(status=status, reason=reason)
        return result

    if source_map["board_slug"] != target_map["board_slug"]:
        return stop("INCOMPATIBLE", "Different board slugs")
    if key not in old:
        return stop("UNRESOLVED", "Source coordinate is absent from the reviewed map")
    source = old[key]
    try:
        value = _selection(old, [setting])[key]
    except ValueError as error:
        return stop("INCOMPATIBLE", str(error))
    before = _paths(source_map, source_paths, old)
    after = _paths(target_map, target_paths, new)
    entries = before[key]
    route = _path(entries[0], source) if len(entries) == 1 else None
    if route is None or not all(_text(field) for field in _form_identity(source)):
        return stop("UNRESOLVED", "Missing a single complete source menu and form identity")
    reverse = _matches(source, route, old, before)
    forward = _matches(source, route, new, after)
    result.update(source_candidates=reverse, target_candidates=forward)
    if len(reverse["matches"]) > 1 or len(forward["matches"]) > 1:
        return stop("AMBIGUOUS", "The complete semantic identity occurs more than once")
    if reverse["incomplete"] or forward["incomplete"]:
        return stop("UNRESOLVED", "A potential competitor has incomplete identity evidence")
    if not forward["matches"]:
        if forward["incompatible"]:
            return stop("INCOMPATIBLE", "Only incompatible declarations were found")
        return stop("UNRESOLVED", "The complete semantic identity was absent from the target map")
    target = new[_key(forward["matches"][0])]
    try:
        _storage(target)
    except ValueError as error:
        return stop("INCOMPATIBLE", str(error))
    if (type(source.get("callback_flag")) is not bool or type(target.get("callback_flag")) is not bool
            or source["callback_flag"] != target["callback_flag"] or source["store"]["size"] != target["store"]["size"]):
        return stop("INCOMPATIBLE", "Question callback or declared store layout differs or is unknown")
    result["target"] = _coord(_key(target))
    result["callback_status"] = "UNKNOWN_EFFECT" if target["callback_flag"] else "NO_DECLARED_CALLBACK"
    result["menu_evidence"] = [entries[0]["evidence"], after[_key(target)][0]["evidence"]]
    target_code = value
    if source["kind"] == "OneOf":
        try:
            source_options = _options(source)
            old_labels = [label for label, code, _ in source_options if code == value]
            options = _options(target)
        except ValueError as error:
            return stop("REENCODE_REVIEW", str(error))
        if (len(old_labels) != 1 or not _text(old_labels[0])
                or sum(label == old_labels[0] for label, _, _ in source_options) != 1):
            return stop("REENCODE_REVIEW", "Source code lacks a unique nonempty option label")
        labels = [code for label, code, _ in options if label == old_labels[0]]
        if len(labels) != 1 or sum(code == labels[0] for _, code, _ in options) != 1:
            return stop("REENCODE_REVIEW", "Target option label or encoding is missing or ambiguous")
        target_code = labels[0]
        result["target_value_encoded"] = target_code
    elif source["kind"] == "CheckBox":
        result["target_value_encoded"] = value
    else:
        try:
            validate_encoded_value(target, value)
        except ValueError as error:
            return stop("REENCODE_REVIEW", str(error))
        encoding = ("min_encoded", "max_encoded", "step_encoded")
        if any(source.get(field) != target.get(field) for field in encoding):
            return stop("REENCODE_REVIEW", "The declared Numeric range or step changed")
        if source_map["cap_sha256"] == target_map["cap_sha256"] and key == _key(target):
            result["target_value_encoded"] = value
        else:
            result["encoding_review"] = "Target unit, scale and sentinels need independent review"
    try:
        source_guards = _guard_metadata(source, value, entries[0])
        target_guards = _guard_metadata(target, target_code, after[_key(target)][0])
    except ValueError as error:
        result["target_value_encoded"] = None
        return stop("UNRESOLVED", str(error))
    if source_guards != target_guards:
        result["target_value_encoded"] = None
        return stop("UNRESOLVED", "Question, selected option or menu guards changed")
    result["guard_status"] = "STATIC_GUARDS_CLEAR"
    if any(active is True for _, _, _, active in target_guards):
        result["guard_status"] = "BLOCKED_GUARD"
    elif any(active is None for _, _, _, active in target_guards):
        result["guard_status"] = "REQUIRES_SCOPED_PARENT_REVIEW"
    if target["callback_flag"] or result["guard_status"] != "STATIC_GUARDS_CLEAR":
        result["target_value_encoded"] = None
    if target_code != value:
        return stop("REENCODE_REVIEW", "The same declared option has a different target code")
    return stop("UNIQUE_STATIC", "Unique within both supplied maps; inspect target guards and active route")


class _Unknown(ValueError):
    """A declaration or a predicate lacks enough evidence for this review."""


def _scope(row):
    scope = row.get("module_sha256"), _guid(row.get("formset_guid")), row.get("source_sha256")
    if not (_digest(scope[0]) and scope[1] and _digest(scope[2])):
        raise _Unknown("MISSING_GUARD_SCOPE")
    return scope


def _predicate(guard):
    if not isinstance(guard, dict) or guard.get("kind") not in _GUARDS:
        raise _Unknown("UNKNOWN_GUARD")
    try:
        raw = bytes.fromhex(guard["predicate_hex"])
    except (KeyError, TypeError, ValueError):
        raise _Unknown("UNKNOWN_PREDICATE") from None
    if not 2 <= len(raw) <= 512:
        raise _Unknown("UNKNOWN_PREDICATE")
    try:
        return parse_predicate(raw)
    except ValueError:
        raise _Unknown("MALFORMED_PREDICATE") from None


def _boolean_tree(instructions):
    """Restrict inference to the Boolean subset with explicit equality operands."""
    stack = []
    for i, raw in enumerate(instructions):
        op, size = raw[0], len(raw)
        if i and raw[1] & 0x80:
            raise _Unknown("UNSUPPORTED_PREDICATE")
        if op == 0x12 and size == 6:
            stack.append(("eq", int.from_bytes(raw[2:4], "little"), int.from_bytes(raw[4:6], "little")))
        elif op in (0x46, 0x47) and size == 2:
            stack.append(("constant", op == 0x46))
        elif op == 0x17 and size == 2 and stack:
            stack.append(("not", stack.pop()))
        elif op in (0x15, 0x16) and size == 2 and len(stack) >= 2:
            right, left = stack.pop(), stack.pop()
            stack.append(("and" if op == 0x15 else "or", left, right))
        else:
            raise _Unknown("UNSUPPORTED_PREDICATE")
    if len(stack) != 1:
        raise _Unknown("MALFORMED_PREDICATE")
    return stack[0]


def _constraints(expr, wanted):
    """Return facts necessary for one path, holding alternatives for review."""
    op, *args = expr
    if op == "constant":
        if args[0] != wanted:
            raise _Unknown("BLOCKED_GUARD")
        return []
    if op == "eq":
        return [(args[0], args[1], wanted)]
    if op == "not":
        return _constraints(args[0], not wanted)
    if (op == "and" and wanted) or (op == "or" and not wanted):
        return _constraints(args[0], wanted) + _constraints(args[1], wanted)
    raise _Unknown("ALTERNATIVE_PREREQUISITES")


def _guard_constraints(context, guard, available, chosen, depends_on):
    expression = _predicate(guard)
    parents = {}
    if expression.question_ids:
        scope = _scope(context)
        for qid in expression.question_ids:
            matches = available[(*scope, qid)]
            if len(matches) != 1:
                raise _Unknown("AMBIGUOUS_PARENT" if matches else "UNKNOWN_PARENT")
            parents[qid] = matches[0]
            depends_on.add(matches[0])
    values = {qid: chosen[key] for qid, key in parents.items() if key in chosen}
    active = expression.evaluate(values)
    if type(active) is bool:
        if active:
            raise _Unknown("CONFLICT" if parents else "BLOCKED_GUARD")
        return []
    return [(parents[qid], code, required) for qid, code, required
            in _constraints(_boolean_tree(expression.instructions), False)]


def _guards(row, value, path):
    if not isinstance(row.get("conditions"), list):
        raise _Unknown("MISSING_QUESTION_GUARDS")
    guards = [(row, guard) for guard in row["conditions"]]
    if row["kind"] == "OneOf":
        matches = [(name, item) for name, code, item in _options(row) if code == value]
        if len(matches) != 1 or not _text(matches[0][0]):
            raise _Unknown("AMBIGUOUS_OPTION")
        option = matches[0][1]
        definitions = row.get("condition_definitions")
        if not isinstance(option.get("conditions"), list) or not isinstance(definitions, dict):
            raise _Unknown("MISSING_OPTION_GUARDS")
        for line in option["conditions"]:
            guard = definitions.get(str(line))
            if (type(line) is not int or not isinstance(guard, dict)
                    or guard.get("line") != line):
                raise _Unknown("MISSING_OPTION_GUARD")
            if (row, guard) not in guards:
                guards.append((row, guard))
    if path is not None:
        if not isinstance(path.get("conditions"), list):
            raise _Unknown("MISSING_MENU_GUARDS")
        guards.extend((guard, guard) for guard in path["conditions"])
    return guards


def _guard_metadata(row, value, entry):
    result = []
    for context, guard in _guards(row, value, entry):
        expression = _predicate(guard)
        formset = _scope(context)[1] if expression.question_ids else None
        active = expression.evaluate({})
        result.append((guard["kind"], formset, expression.instructions, active if type(active) is bool else None))
    return result


def _overlaps(records, chosen):
    # Separate FormSets can expose the same named variable. A collision in
    # this conservative comparison needs independent storage/alias review.
    spans = defaultdict(list)
    for key in sorted(chosen):
        row = records[key]
        store = row["store"]
        start, end = row["byte_offset"], row["byte_offset"] + row["width_bytes"]
        group = spans[(_guid(store["guid"]), store["name"])]
        for first, last, other in group:
            if start < last and first < end:
                yield {"code": "OVERLAPPING_STORAGE", "setting": _coord(key), "other": _coord(other)}
        group.append((start, end, key))


def resolve_prerequisites(reviewed_map, settings, *, complete=False, approved=(), paths=None):
    """Review question, selected-option and supplied menu guards without I/O.

    Only a unique discrete value from the same CAP/map can become a
    suggestion. `complete=True` additionally requires an exact allowlist of
    proposed (coordinate,value) settings in `approved`, complete reviewed
    menu paths with guard lists for the closure, and no blockers. Additions to
    the returned review plan are atomic. Only local question/option guards can
    be checked if no menu index is supplied. No live or default value is used.
    """
    if type(complete) is not bool:
        raise ValueError("complete must be a Boolean")
    records = _index(reviewed_map)
    menu = _paths(reviewed_map, paths, records)
    explicit = _selection(records, settings)
    consent = _selection(records, approved)
    available = defaultdict(list)
    for key, row in records.items():
        qid = row.get("question_id")
        if type(qid) is int and 0 < qid <= 65535:
            try:
                available[(*_scope(row), qid)].append(key)
            except _Unknown:
                continue
    chosen = dict(explicit)
    queue = deque(sorted(explicit))
    graph = defaultdict(set)
    domains = {}
    reasons = defaultdict(list)
    issues = []
    deferred = []
    missing_paths = []
    while queue:
        child = queue.popleft()
        row = records[child]
        depends_on = graph[child]
        if row.get("callback_flag") is not False:
            issues.append({"code": "UNKNOWN_CALLBACK", "setting": _coord(child)})
        entry = None
        entries = menu[child]
        if len(entries) == 1 and _path(entries[0], row):
            entry = entries[0]
        else:
            missing_paths.append(_coord(child))
            if complete or paths is not None:
                issues.append({"code": "MISSING_OR_AMBIGUOUS_MENU_PATH", "setting": _coord(child)})
        try:
            guards = _guards(row, chosen[child], entry)
        except (ValueError, TypeError) as error:
            issues.append({"code": str(error), "setting": _coord(child)})
            continue
        for context, guard in guards:
            try:
                facts = _guard_constraints(context, guard, available, chosen, depends_on)
            except _Unknown as error:
                if str(error) in ("ALTERNATIVE_PREREQUISITES", "UNSUPPORTED_PREDICATE"):
                    deferred.append((child, context, guard))
                else:
                    issues.append({"code": str(error), "setting": _coord(child), "guard": guard})
                continue
            for parent, code, required in facts:
                parent_row = records[parent]
                witness = {"required_by": _coord(child), "kind": guard["kind"],
                           "predicate_hex": guard["predicate_hex"], "line": guard.get("line"),
                           "module_sha256": context.get("module_sha256"),
                           "formset_guid": context.get("formset_guid")}
                if witness not in reasons[parent]:
                    reasons[parent].append(witness)
                if parent in chosen:
                    if (chosen[parent] == code) != required:
                        issues.append({"code": "CONFLICT", "setting": _coord(parent), "evidence": witness})
                    continue
                kind = parent_row.get("kind")
                try:
                    _storage(parent_row)
                    if kind == "OneOf":
                        candidates = {v for _, v, _ in _options(parent_row)}
                    elif kind == "CheckBox":
                        candidates = {0, 1}
                    else:
                        raise _Unknown("NONDISCRETE_PARENT")
                except ValueError as error:
                    issues.append({"code": str(error), "setting": _coord(parent), "evidence": witness})
                    continue
                domain = domains.setdefault(parent, candidates)
                if required:
                    domain.intersection_update([code])
                else:
                    domain.discard(code)
                if not domain:
                    issues.append({"code": "CONFLICT", "setting": _coord(parent), "evidence": witness})
                elif len(domain) == 1:
                    chosen[parent] = next(iter(domain))
                    queue.append(parent)

    # Other independent guards may have established the values read by a
    # predicate for which inference is unavailable. Recheck its actual truth.
    for child, context, guard in deferred:
        try:
            _guard_constraints(context, guard, available, chosen, graph[child])
        except _Unknown as error:
            issues.append({"code": str(error), "setting": _coord(child), "guard": guard})
    for parent, domain in sorted(domains.items()):
        if len(domain) > 1:
            issues.append({"code": "AMBIGUOUS_PARENT_VALUE", "setting": _coord(parent),
                           "allowed_encoded": sorted(domain), "evidence": reasons[parent]})
    try:
        order = list(TopologicalSorter({k: sorted(v) for k, v in sorted(graph.items())}).static_order())
    except CycleError as error:
        issues.append({"code": "DEPENDENCY_CYCLE", "cycle": [_coord(k) for k in error.args[1]]})
        order = sorted(chosen)
    issues.extend(_overlaps(records, chosen))
    proposed = [k for k in order if k in chosen and k not in explicit]
    suggestions = [{**_setting(k, chosen[k]), "evidence": reasons[k]} for k in proposed]
    original = [_setting(k, v) for k, v in explicit.items()]
    additions = []
    surfaces = _str5_report(reviewed_map, records, chosen)
    if surfaces["status"] in {"CONFLICT", "UNRESOLVED"}:
        issues.append({"code": "CROSS_SURFACE_" + surfaces["status"], "analysis": surfaces})
    if complete and any(consent.get(k) != chosen[k] for k in proposed):
        issues.append({"code": "MISSING_EXPLICIT_APPROVAL"})
    if issues:
        conflicts = {"CONFLICT", "OVERLAPPING_STORAGE", "CROSS_SURFACE_CONFLICT"}
        status = "CONFLICT" if any(i["code"] in conflicts for i in issues) else "UNRESOLVED"
    elif proposed and complete:
        status = "COMPLETE_FOR_REVIEW"
        additions = [_setting(k, chosen[k]) for k in proposed]
    else:
        status = "SUGGESTIONS" if proposed else "SATISFIED"
    blockers = any(issue["code"] != "MISSING_EXPLICIT_APPROVAL" for issue in issues)
    return {**_pin(reviewed_map), "status": status, "decision": "HOLD_FOR_REVIEW",
            "scope": "Reviewed question, selected-option and supplied menu predicates",
            "settings": original + additions, "added_settings": additions,
            "suggestions": [] if blockers else suggestions,
            "held_candidates": suggestions if blockers else [],
            "issues": issues, "missing_menu_evidence": missing_paths, "hardware": "UNVERIFIED_ON_HW"}


# Store and FormSet pairs come from the three reviewed sTR5 maps. The exact
# FCLK/PPT aliases are documented in docs/PLAN.md and the board guides. Other
# mixed entries can be held, but never assigned a winner from their labels.
_SURFACES = {
    "VARSTORE_OCMR_SETTINGS_NAME": ("ASUS OCMR", "A3A3B874-7636-4182-BA1E-F52C584494E3",
                                    "7B59104A-C00D-4158-87FF-F04D6396A915"),
    "AmdSetupSTP": ("CBS STP", "3A997502-647A-4C82-998E-52EF9486A247", "475DDE81-7E41-477E-89E9-7CDD94E8D0BB"),
    "AmdSetupSHP": ("CBS SHP", "3A997502-647A-4C82-998E-52EF9486A247", "A16AD209-58B0-4C6D-817E-6793B180FD75"),
    "AodSetupStp": ("AOD STP", "5ED15DC0-EDEF-4161-9151-6014C4CC630C", "E39AC631-48ED-445E-9042-55B34F405843"),
    "AodSetupShp": ("AOD SHP", "5ED15DC0-EDEF-4161-9151-6014C4CC630C", "14351D88-B72E-431E-A126-36C2F5F13A08"),
}
_RESOURCES = {
    ("ASUS", "Ai Tweaker", "FCLK Frequency", "OneOf"): "FCLK",
    ("CBS", "SMU Common Options", "Infinity Fabric Frequency and Dividers", "OneOf"): "FCLK",
    ("AOD", "Infinity Fabric Frequency and Dividers", "Infinity Fabric Frequency and Dividers", "OneOf"): "FCLK",
    ("ASUS", "Precision Boost Overdrive", "PPT Limit", "Numeric"): "PPT",
    ("CBS", "SMU Common Options", "PPT", "Numeric"): "PPT",
    ("AOD", "Precision Boost Overdrive", "PPT Limit [mW]", "Numeric"): "PPT",
}


def _str5_report(doc, records, choices):
    result = {"status": "NOT_APPLICABLE", "conflicts": [], "unresolved": [],
              "winner": None, "hardware": "UNVERIFIED_ON_HW"}
    board = doc["board_slug"]
    if board not in _STR5_CAPS:
        return result
    groups = defaultdict(list)
    routes = set()
    unclassified = []
    for key, value in sorted(choices.items()):
        row = records[key]
        store = row["store"]
        descriptor = _SURFACES.get(store["name"])
        if descriptor is None:
            continue
        route, store_guid, formset = descriptor
        info = {**_setting(key, value), "route": route, "form_title": row.get("form_title"),
                "prompt": row.get("prompt"), "store": store["name"]}
        if (_guid(store.get("guid")), _guid(row.get("formset_guid"))) != (_guid(store_guid), _guid(formset)):
            result["unresolved"].append({"reason": "Unconfirmed surface identity", "setting": info})
            continue
        routes.add(route)
        resource = _RESOURCES.get((route.split(" ")[0], row.get("form_title"), row.get("prompt"), row.get("kind")))
        if resource and _STR5_CAPS[board] == doc["cap_sha256"]:
            groups[resource].append(info)
        else:
            unclassified.append(info)
    for resource, items in sorted(groups.items()):
        if len({item["route"] for item in items}) > 1:
            result["conflicts"].append({"resource": resource, "settings": items, "winner": None})
        elif len(items) > 1:
            result["unresolved"].append({"reason": "Multiple instances of the same route and resource",
                                         "resource": resource, "settings": items})
    if len(routes) > 1 and unclassified:
        result["unresolved"].append({"reason": "Resource relationship across selected routes needs review",
                                     "routes": sorted(routes), "unclassified_settings": unclassified})
    if result["conflicts"]:
        result["status"] = "CONFLICT"
    elif result["unresolved"]:
        result["status"] = "UNRESOLVED"
    else:
        result["status"] = "NO_KNOWN_CONFLICT"
    return result


def analyze_str5_conflicts(reviewed_map, settings):
    """Check independent AMD CBS, ASUS and AOD inputs without inferring precedence."""
    records = _index(reviewed_map)
    choices = _selection(records, settings)
    return {**_pin(reviewed_map), **_str5_report(reviewed_map, records, choices)}
