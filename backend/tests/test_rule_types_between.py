import pytest
from pydantic import ValidationError

from backend.domain.models import DEFAULT_CONFIG, Period, Rule
from backend.llm.prompts import TRANSLATE_EXAMPLES
from backend.rule_types import REGISTRY, TypeContext, fill_defaults, to_rule_drafts


@pytest.fixture
def context():
    return TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=30), [], hardness="hard")


def slots(name, sentence="", **fields):
    return REGISTRY[name].model.model_validate({"type": name, "source_text": sentence, **fields})


def as_rule(draft, sentence=""):
    return Rule.model_validate({"type": "rule", "id": "x", "scope": "shop", "source_text": sentence, **draft})


@pytest.mark.parametrize(("sentence", "name", "fields"), [
    ("e01과 e02는 같은 날 마감 금지", "pair",
     {"a": "e01", "b": "e02", "mode": "apart", "shifts": {"in": ["C"]}}),
    ("e01과 e02는 오픈을 같이", "pair",
     {"a": "e01", "b": "e02", "mode": "together", "shifts": {"in": ["A"]}}),
    ("마감은 고르게", "balance", {"shifts": {"in": ["C"]}}),
])
def test_conversion_matches_prompt(context, sentence, name, fields):
    [draft] = to_rule_drafts(slots(name, sentence, **fields), context)
    [expected] = dict(TRANSLATE_EXAMPLES)[sentence]["rules"]
    assert as_rule(draft) == as_rule(expected, sentence)


def test_pair_rejects_same_employee():
    with pytest.raises(ValidationError, match="서로 다른"):
        slots("pair", a="e01", b="e01", mode="apart")


def test_pair_defaults_to_work_shifts_and_keeps_days(context):
    item = slots("pair", "e01이랑 e02는 웬만하면 출근일이 안 겹치게",
                 a="e01", b="e02", mode="apart", days={"kind": "weekday"})
    assert "shifts" in REGISTRY["pair"].defaults
    assert fill_defaults(item, context).shifts.not_in == ["O"]
    assert item.shifts is None
    [draft] = to_rule_drafts(item, context)
    rule = as_rule(draft)
    assert rule.hardness == "hard"
    assert rule.body.for_each.per == "day"
    assert rule.body.for_each.days.kind == "weekday"
    assert rule.body.then.left.who.ids == ["e01", "e02"]
    assert rule.body.then.left.shifts.not_in == ["O"]
    assert rule.body.then.op == "le"
    assert rule.body.then.right == 1
    assert rule.values == {}


@pytest.mark.parametrize("requested_gap", [None, 0, 2.5])
def test_balance_keeps_selectors_and_ignores_max_gap(context, requested_gap):
    item = slots("balance", people={"tags": ["리더"]}, days={"kind": "weekend"}, shifts={"in": ["C"]},
                 measure="hours", with_history=False, max_gap=requested_gap)
    [draft] = to_rule_drafts(item, context)
    rule = as_rule(draft)
    assert rule.body.people.tags == ["리더"]
    assert rule.body.days.kind == "weekend"
    assert rule.body.shifts.in_ == ["C"]
    assert rule.body.measure == "hours"
    assert rule.body.with_history is False
    assert "max_gap" not in draft["body"]
    assert rule.values == {}
    assert (rule.hardness, rule.priority) == ("soft", "low")


def test_balance_defaults_to_history(context):
    item = slots("balance", shifts={"in": ["C"]})
    assert "with_history" in REGISTRY["balance"].defaults
    assert fill_defaults(item, context).with_history is True
    assert item.with_history is None
    [draft] = to_rule_drafts(item, context)
    assert "max_gap" not in draft["body"]
    rule = as_rule(draft)
    assert rule.body.with_history is True
    assert (rule.hardness, rule.priority) == ("soft", "low")
    assert rule.values == {}
