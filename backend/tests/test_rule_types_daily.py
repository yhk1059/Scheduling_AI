import pytest
from pydantic import ValidationError

from backend.domain.models import DEFAULT_CONFIG, Period, Rule, ShiftDef, ShopConfig
from backend.llm.prompts import TIME_WINDOW_EXAMPLES, TRANSLATE_EXAMPLES
from backend.rule_types import REGISTRY, NeedsClarification, TypeContext, to_rule_drafts


@pytest.fixture
def context():
    return TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=30), [])


def drafts(context, kind, sentence, **slots):
    item = REGISTRY[kind].model.model_validate({"type": kind, "source_text": sentence, **slots})
    return to_rule_drafts(item, context)


def as_rule(draft, sentence):
    return Rule.model_validate({"type": "rule", "id": "x", "scope": "shop", "source_text": sentence, **draft})


def test_staffing_range_matches_prompt(context):
    sentence = "평일 오픈 1~2명"
    [draft] = drafts(context, "staffing", sentence, days={"kind": "weekday"}, shifts={"in": ["A"]},
                     amount={"min": 1, "max": 2})
    [expected] = dict(TRANSLATE_EXAMPLES)[sentence]["rules"]
    assert draft["source_text"] == sentence
    assert "hardness" not in draft and "priority" not in draft
    assert as_rule(draft, sentence) == as_rule(expected, sentence)


@pytest.mark.parametrize(("amount", "op", "name", "label"), [
    ({"exact": 2}, "eq", "min", "인원"),
    ({"max": 2}, "le", "max", "최대 인원"),
    ({"min": 2}, "ge", "min", "최소 인원"),
])
def test_staffing_single_comparison(context, amount, op, name, label):
    sentence = "금요일 미들 리더 인원"
    [draft] = drafts(context, "staffing", sentence, days={"weekdays": [4], "days": [6]},
                     shifts={"in": ["M"]}, who={"tags": ["리더"]}, amount=amount,
                     hardness="soft", priority="high")
    expected = {
        "hardness": "soft", "priority": "high", "values": {name: {"value": 2, "label": label}},
        "body": {
            "kind": "require", "for_each": {"per": "day", "days": {"weekdays": [4], "days": [6]}},
            "then": {"left": {"shifts": {"in": ["M"]}, "who": {"tags": ["리더"]}},
                     "op": op, "right": {"value": name}},
        },
    }
    assert as_rule(draft, sentence) == as_rule(expected, sentence)


@pytest.mark.parametrize(("example", "start", "end", "minimum"), [
    (0, "12:00", "15:00", 3), (1, "13:00", "14:00", 4), (2, "14:00", "18:00", 2),
])
def test_time_window_matches_prompt(context, example, start, end, minimum):
    sentence, expected = TIME_WINDOW_EXAMPLES[example]
    actual = drafts(context, "time_window_staffing", sentence, start=start, end=end, amount={"min": minimum})
    assert [as_rule(draft, sentence) for draft in actual] == [
        as_rule(draft, sentence) for draft in expected["rules"]
    ]


def test_time_window_reuses_repeated_sets_and_excludes_inactive_and_composite(context):
    a, m, c, off = context.config.shifts
    shifts = [
        c, m, a, off,
        ShiftDef(code="P", name="피크", hours=1, start="10:00", end="11:00"),
        ShiftDef(code="X", name="이전 근무조", hours=2, start="09:30", end="11:30", active=False),
        ShiftDef(code="AC", name="더블", hours=12, parts=["A", "C"]),
    ]
    context = TypeContext(ShopConfig(shifts=shifts), context.period, [])
    actual = drafts(context, "time_window_staffing", "평일 9~13시 리더 1명", start="09:00", end="13:00",
                    amount={"exact": 1}, who={"tags": ["리더"]}, days={"kind": "weekday"})
    rules = [as_rule(draft, draft["source_text"]) for draft in actual]
    assert [rule.body.then.left.shifts.in_ for rule in rules] == [["A"], ["A", "P"], ["A", "M"]]
    assert all(rule.body.then.left.who.tags == ["리더"] and rule.body.for_each.days.kind == "weekday"
               and rule.body.then.op == "eq" for rule in rules)


def test_time_window_reports_uncovered_segments(context):
    a, _, c, off = context.config.shifts
    context = TypeContext(ShopConfig(shifts=[a, c, off]), context.period, [])
    with pytest.raises(NeedsClarification) as exc:
        drafts(context, "time_window_staffing", "8~18시 1명", start="08:00", end="18:00", amount={"min": 1})
    assert "08:00~09:00" in exc.value.question
    assert "15:00~17:00" in exc.value.question


@pytest.mark.parametrize(("start", "end"), [("15:00", "15:00"), ("16:00", "09:00"), ("9:00", "11:00")])
def test_time_window_rejects_invalid_times(context, start, end):
    with pytest.raises(ValidationError):
        drafts(context, "time_window_staffing", "시간대 인원", start=start, end=end, amount={"min": 1})


def test_conditional_staffing_matches_prompt_and_uses_literal_threshold(context):
    sentence = "신입이 마감이면 리더도 마감에 1명"
    slots = {"if_who": {"tags": ["신입"]}, "if_shifts": {"in": ["C"]},
             "need_who": {"tags": ["리더"]}, "need_shifts": {"in": ["C"]}, "need": {"min": 1}}
    [draft] = drafts(context, "conditional_staffing", sentence, **slots)
    [expected] = dict(TRANSLATE_EXAMPLES)[sentence]["rules"]
    expected = {**expected, "values": {"min": {"value": 1, "label": "최소 인원"}}}
    assert as_rule(draft, sentence) == as_rule(expected, sentence)
    [explicit] = drafts(context, "conditional_staffing", sentence, if_min=2, **slots)
    assert explicit["body"]["when"]["right"] == 2
    assert explicit["values"] == draft["values"]


def test_slots_reject_unknown_fields(context):
    with pytest.raises(ValidationError):
        drafts(context, "staffing", "오픈 1명", shifts={"in": ["A"]}, amount={"min": 1}, unknown=True)
