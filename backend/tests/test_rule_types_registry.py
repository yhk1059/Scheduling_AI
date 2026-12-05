import json
import re
from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from backend.domain.constants import OFF_CODE
from backend.domain.models import DEFAULT_CONFIG, Period, Rule
from backend.llm.translator import resolve_dates
from backend.rule_types import REGISTRY, TypeContext, fill_defaults, to_rule_drafts
from backend.rule_types.base import Amount


@pytest.fixture
def context():
    return TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=30), [], hardness="hard")


def test_registry_names_and_bundles():
    assert {name: entry.bundle for name, entry in REGISTRY.items()} == {
        "staffing": "daily",
        "time_window_staffing": "daily",
        "conditional_staffing": "daily",
        "personal_limit": "person",
        "consecutive": "person",
        "next_day": "person",
        "cell_request": "request",
        "pair": "between",
        "balance": "between",
    }


@pytest.mark.parametrize("name", list(REGISTRY))
def test_registry_examples(name, context):
    entry = REGISTRY[name]
    fields = entry.model.model_fields
    assert entry.name == name
    assert get_args(fields["type"].annotation) == (name,)
    assert entry.defaults.keys() <= fields.keys()
    assert entry.examples

    for sentence, slots in entry.examples:
        item = entry.model.model_validate(resolve_dates(slots, context.period))
        assert item.source_text == sentence
        drafts = to_rule_drafts(item, context)
        assert drafts
        for field, value in (("hardness", "hard"), ("priority", "high")):
            with pytest.raises(ValidationError, match="extra_forbidden"):
                entry.model.model_validate(resolve_dates({**slots, field: value}, context.period))


@pytest.mark.parametrize("name", list(REGISTRY))
@pytest.mark.parametrize("hardness", ["hard", "soft"])
def test_registry_drafts_use_request_hardness_or_type_override(name, hardness, context):
    context = replace(context, hardness=hardness)
    entry = REGISTRY[name]
    for _, slots in entry.examples:
        item = entry.model.model_validate(resolve_dates(slots, context.period))
        expected = hardness
        if name == "balance":
            expected = "soft"
        elif name == "cell_request":
            expected = "hard" if item.kind in ("leave", "fix") else "soft"
        for draft in to_rule_drafts(item, context):
            assert draft["hardness"] == expected
            assert "priority" not in draft
            Rule.model_validate({**draft, "type": "rule", "id": "x", "scope": "shop"})


@pytest.mark.parametrize("data", [
    {}, {"min": None}, {"min": 1, "exact": 2}, {"max": 2, "exact": 2},
    {"min": 3, "max": 2}, {"min": -1}, {"max": -1}, {"exact": -1},
    {"max": float("inf")}, {"exact": 1, "other": 2},
])
def test_invalid_amount(data):
    with pytest.raises(ValidationError):
        Amount.model_validate(data)


def test_fill_defaults_uses_context_without_mutating_slots(monkeypatch, context):
    entry = REGISTRY["conditional_staffing"]
    item = entry.model.model_validate(entry.examples[0][1])
    monkeypatch.setitem(REGISTRY, entry.name, replace(
        entry, defaults={"if_min": lambda slots, ctx: ctx.period.length if slots is item else 1},
    ))

    assert fill_defaults(item, context).if_min == 30
    assert item.if_min is None
    assert fill_defaults(item.model_copy(update={"if_min": 2}), context).if_min == 2


CRITERIA_ESCAPES = {"no_fit", "clarify"}
ROOT = Path(__file__).resolve().parents[2]


def _criteria_texts(entry):
    return [entry.pick_when, *(signal for _, signal in entry.not_when)]


@pytest.mark.parametrize("name", list(REGISTRY))
def test_criteria_present_and_targets_valid(name):
    entry = REGISTRY[name]
    assert entry.pick_when.strip()
    assert entry.not_when
    for target, signal in entry.not_when:
        assert signal.strip()
        assert target != name
        assert target in REGISTRY or target in CRITERIA_ESCAPES


def test_criteria_neighbors_are_symmetric():
    edges = {
        (name, target)
        for name, entry in REGISTRY.items()
        for target, _ in entry.not_when
        if target in REGISTRY
    }
    assert {(b, a) for a, b in edges} == edges


def _shop_words() -> set[str]:
    words: set[str] = set()
    configs = [DEFAULT_CONFIG.model_dump()]
    for path in ("lib/samples/shop-12.json", "eval/test-shop.json"):
        shop = json.loads((ROOT / path).read_text(encoding="utf-8"))
        configs.append(shop["config"])
        words |= {tag for employee in shop["employees"] for tag in employee["tags"]}
    for config in configs:
        for shift in config["shifts"]:
            if shift["code"] != OFF_CODE:
                words |= {shift["code"], shift["name"]}
    return words



@pytest.mark.parametrize("name", list(REGISTRY))
def test_criteria_avoid_shop_words_and_sentences(name):
    words = _shop_words()
    for text in _criteria_texts(REGISTRY[name]):
        for word in words:
            assert not re.search(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", text), (word, text)
        assert "“" not in text and "”" not in text
        for quoted in re.findall(r'"([^"]*)"', text):
            assert len(quoted) <= 12, quoted


def test_cell_request_shows_off_day_preference_example():
    assert any(
        slots["kind"] == "prefer" and slots["shift"] == OFF_CODE
        for _, slots in REGISTRY["cell_request"].examples
    )
