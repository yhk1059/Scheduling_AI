from dataclasses import replace
from typing import get_args

import pytest
from pydantic import ValidationError

from backend.domain.models import DEFAULT_CONFIG, Period, Rule
from backend.llm.translator import resolve_dates
from backend.rule_types import REGISTRY, TypeContext, fill_defaults, to_rule_drafts
from backend.rule_types.base import Amount


@pytest.fixture
def context():
    return TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=30), [])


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
        for draft in drafts:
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
