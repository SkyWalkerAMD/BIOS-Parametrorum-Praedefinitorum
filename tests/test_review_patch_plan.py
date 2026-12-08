"""Regression checks for typed defaults, board isolation and atomic JSON publication."""

import json
import os
from types import SimpleNamespace

import pytest

from bios_patcher.raw_ifr import Condition, Default, IfrValue, Option, parse_predicate
from scripts import review_patch_plan as review


BOARD = next(iter(review.BOARDS))


def option(value, flags=0):
    return Option(0, 0, value + 1, flags, IfrValue(0, value), ())


def default(value, conditions=()):
    return Default(0, 0, 0, IfrValue(0, value), conditions)


def test_distinct_default_classes_and_explicit_default_precedence():
    question = SimpleNamespace(options=(option(0, 0x30), option(1)), defaults=(default(1),))
    tokens = {1: "Off", 2: "On"}
    standard = review._default(question, tokens, 0)
    assert (standard["value_encoded"], standard["label"]) == (1, "On")
    assert standard["evidence"][0]["kind"] == "EFI_IFR_DEFAULT"
    manufacturing = review._default(question, tokens, 1)
    assert (manufacturing["value_encoded"], manufacturing["label"]) == (0, "Off")


def test_unresolved_or_conflicting_defaults_do_not_supply_a_baseline():
    guard = Condition("SuppressIf", 0, 6, parse_predicate(bytes.fromhex("120603000100")))
    question = SimpleNamespace(options=(option(0, 0x10),), defaults=(default(0, (guard,)),))
    result = review._default(question, {1: "Off"}, 0)
    assert result["value_encoded"] is None
    assert result["evidence"][0]["conditions"]["predicates"][0] == {
        "kind": "SuppressIf", "active_without_device_observations": None,
        "instruction_opcodes": [0x12], "referenced_question_ids": [3],
    }
    question.defaults = (default(0), default(1))
    assert review._default(question, {1: "Off"}, 0)["value_encoded"] is None
    assert review._default(question, {1: "Off"}, 1)["value_encoded"] is None


def test_atomic_check_retry_and_failed_refresh(tmp_path, monkeypatch):
    folder = tmp_path / "work" / BOARD / "reports"
    folder.mkdir(parents=True)
    doc = {"board_slug": BOARD, "flashable_patch_plan": False, "notes": "只读"}
    with pytest.raises(ValueError, match="Missing or stale"):
        review.review_report(tmp_path, BOARD, doc, write=False)
    review.review_report(tmp_path, BOARD, doc, write=True)
    target = folder / review.REPORT
    saved, modified = target.read_bytes(), target.stat().st_mtime_ns
    assert "只读".encode() in saved and saved.endswith(b"\n") and b"\r" not in saved
    review.review_report(tmp_path, BOARD, doc, write=False)
    review.review_report(tmp_path, BOARD, doc, write=True)
    assert target.stat().st_mtime_ns == modified
    doc["notes"] = "修订"
    with pytest.raises(ValueError, match="Missing or stale"):
        review.review_report(tmp_path, BOARD, doc, write=False)

    def fail(*args, **kwargs):
        raise OSError("failed publication")

    with monkeypatch.context() as changed:
        changed.setattr(os, "replace", fail)
        with pytest.raises(OSError, match="failed publication"):
            review.review_report(tmp_path, BOARD, doc, write=True)
    assert target.read_bytes() == saved and list(folder.iterdir()) == [target]
    review.review_report(tmp_path, BOARD, doc, write=True)
    review.review_report(tmp_path, BOARD, doc, write=False)


def test_board_scope_and_cli_modes(tmp_path):
    with pytest.raises(ValueError, match="Unknown board"):
        review.board_plan("../unrelated", root=tmp_path)
    with pytest.raises(ValueError, match="Invalid board evidence path"):
        review._input(tmp_path, f"work/{BOARD}/../unrelated", f"work/{BOARD}")
    with pytest.raises(ValueError, match="identity"):
        review.review_report(tmp_path, BOARD, {"board_slug": "wrong", "flashable_patch_plan": False}, write=True)
    with pytest.raises(SystemExit) as error:
        review.main(["--board", BOARD, "--check", "--write"])
    assert error.value.code == 2


def test_missing_reports_directory_and_default_check(tmp_path, monkeypatch):
    folder = tmp_path / "work" / BOARD
    folder.mkdir(parents=True)
    doc = {"board_slug": BOARD, "flashable_patch_plan": False, "bios_version": "test"}
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "board_plan", lambda slug: doc)
    assert review.main(["--board", BOARD]) == 1
    assert list(folder.iterdir()) == []
    assert review.main(["--board", BOARD, "--write"]) == 0
    assert review.main(["--board", BOARD]) == 0
    assert list((folder / "reports").iterdir()) == [folder / "reports" / review.REPORT]


@pytest.mark.parametrize("slug", review.BOARDS)
def test_release_and_private_plan_match(slug, tmp_path, monkeypatch):
    """Redirect only the optional input to a disposable copy, keeping real OEM evidence immutable."""
    root = review.ROOT
    relative = f"work/{slug}/reports/W2_write_boundary.json"
    if not (root / relative).is_file() or not (root / f"work/{slug}/ifr/index.json").is_file():
        pytest.skip("Private original and extraction evidence is required for the dual-source comparison")
    real_input = review._input
    copy = tmp_path / relative
    copy.parent.mkdir(parents=True)
    copy.write_bytes((root / relative).read_bytes())

    def redirect_optional(base, name, parent):
        return real_input(tmp_path if name == relative else base, name, parent)

    monkeypatch.setattr(review, "_input", redirect_optional)
    private = review.board_plan(slug)
    copy.unlink()
    assert review.board_plan(slug) == private
    copy.write_bytes(b"{}\n")
    meta = review.load_profile(root / "boards" / slug / "board.yaml")
    published = next(r for r in json.loads((root / review.PUBLISHED).read_bytes())["boards"]
                     if r["board_slug"] == slug)
    with pytest.raises(ValueError, match="differs from the published digest"):
        review._protected(root, slug, meta, private["original_capsule"], published)
