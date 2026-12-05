"""등록부에서 만든 도구 스키마와 시스템 프롬프트를 확인한다."""

import json
from datetime import date

import pytest
from pydantic import ValidationError

from backend.domain.models import Period
from backend.llm.prompts import TYPED_EXAMPLE_TEXTS, TYPED_SYSTEM, TYPED_TOOL, TypedOutput
from backend.llm.translator import resolve_dates
from backend.rule_types import REGISTRY

NOVEMBER = Period(start_date=date(2026, 11, 1), length=30)


@pytest.mark.parametrize("name", REGISTRY)
def test_typed_examples_validate_after_resolving_dates(name):
    entry = REGISTRY[name]
    assert name in TYPED_SYSTEM
    assert entry.title in TYPED_SYSTEM
    for sentence, slots in entry.examples:
        data = resolve_dates({"items": [slots]}, NOVEMBER)
        (item,) = TypedOutput.model_validate(data).items
        assert isinstance(item, entry.model)
        assert item.source_text == sentence
        assert f"“{sentence}” → {json.dumps(slots, ensure_ascii=False)}" in TYPED_SYSTEM


def test_typed_tool_schema():
    assert TYPED_TOOL["name"] == "submit_rule_slots"
    schema = TYPED_TOOL["input_schema"]
    assert set(schema["properties"]) == {
        "items", "config_changes", "no_fit", "clarification_question", "unsupported_reason",
    }
    choices = schema["properties"]["items"]["items"]["oneOf"]
    assert {choice["$ref"] for choice in choices} == {
        f"#/$defs/{entry.model.__name__}" for entry in REGISTRY.values()
    }
    dates = schema["$defs"]["Days"]["properties"]
    assert set(dates) == {"kind", "weekdays", "dates"}
    assert dates["dates"]["anyOf"][0]["items"] == {"type": "string", "format": "date"}
    serialized = json.dumps(TYPED_TOOL)
    assert '"discriminator"' not in serialized
    assert '"title"' not in serialized
    assert '"hardness"' not in serialized
    assert '"priority"' not in serialized


def test_typed_system_leaves_hardness_and_priority_to_the_system():
    assert "hardness" not in TYPED_SYSTEM
    assert "priority" not in TYPED_SYSTEM
    assert (
        '강도(반드시/가능하면)와 중요도는 시스템이 정하므로 쓰지 않는다. '
        '문장에 "꼭", "가능하면" 같은 말이 있어도 종류와 칸은 그 말과 상관없이 고른다.'
    ) in TYPED_SYSTEM.splitlines()


def test_typed_output_defaults_and_rejects_extra_fields():
    output = TypedOutput()
    assert output.items == output.config_changes == []
    assert not output.no_fit
    assert output.clarification_question is output.unsupported_reason is None
    with pytest.raises(ValidationError, match="extra_forbidden"):
        TypedOutput.model_validate({"rules": []})


def test_typed_example_texts_match_registry():
    assert TYPED_EXAMPLE_TEXTS == [
        sentence for entry in REGISTRY.values() for sentence, _ in entry.examples
    ]


@pytest.mark.parametrize("name", REGISTRY)
def test_typed_system_puts_criteria_before_examples(name):
    entry = REGISTRY[name]
    start = TYPED_SYSTEM.index(f"(`{name}`)")
    pick = TYPED_SYSTEM.index(f"고르는 때: {entry.pick_when}", start)
    first_example = TYPED_SYSTEM.index(f"“{entry.examples[0][0]}”", start)
    assert start < pick < TYPED_SYSTEM.index(f"하는 일: {entry.description}", start) < first_example
    for target, signal in entry.not_when:
        label = {"no_fit": "(no_fit)", "clarify": "(clarification_question)"}.get(target, f"`{target}`")
        line = next(row for row in TYPED_SYSTEM[pick:first_example].splitlines() if row.startswith(f"- {signal} → "))
        assert label in line
