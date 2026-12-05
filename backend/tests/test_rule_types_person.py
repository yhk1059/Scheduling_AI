from random import Random

import pytest
from pydantic import ValidationError

from backend.domain.constants import MAX_OFFSET, MAX_OFFSET_SPAN, MAX_WINDOW_DAYS, MIN_WINDOW_DAYS
from backend.domain.models import DEFAULT_CONFIG, Employee, Period, Rule, ScheduleRequest
from backend.llm.prompts import TRANSLATE_EXAMPLES
from backend.llm.translator import resolve_dates
from backend.rule_types import REGISTRY, NeedsClarification, TypeContext, fill_defaults, to_rule_drafts
from backend.solver.evaluate import evaluate_rule


@pytest.fixture
def context():
    return TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=30), [])


def slots(rule_type, sentence="", **fields):
    return REGISTRY[rule_type].model.model_validate({"type": rule_type, "source_text": sentence, **fields})


def as_rule(draft, sentence=""):
    return Rule.model_validate({"type": "rule", "id": "x", "scope": "period", "source_text": sentence, **draft})


def convert(context, rule_type, sentence="", **fields):
    [draft] = to_rule_drafts(slots(rule_type, sentence, **fields), context)
    return as_rule(draft)


def from_prompt(context, sentence):
    [draft] = dict(TRANSLATE_EXAMPLES)[sentence]["rules"]
    return as_rule(resolve_dates(draft, context.period), sentence)


@pytest.mark.parametrize(("sentence", "kind", "fields"), [
    ("주 40시간 넘지 않게", "personal_limit",
     {"unit": "week", "shifts": {"not_in": ["O"]}, "measure": "hours", "amount": {"max": 40}}),
    ("근무표마다 최소 휴무 2일", "personal_limit",
     {"unit": "period", "shifts": {"in": ["O"]}, "amount": {"min": 2}}),
    ("오픈+마감 더블 허용, 한 사람당 2번까지", "personal_limit",
     {"unit": "period", "shifts": {"in": ["AC"]}, "amount": {"max": 2}}),
    ("5일 넘게 연속 근무 안 하게", "consecutive", {"mode": "max_run", "n": 5}),
    ("마감은 3일 넘게 연속으로 하지 않게", "consecutive",
     {"mode": "max_run", "n": 3, "shifts": {"in": ["C"]}}),
    ("7일 중 하루는 꼭 쉬게", "consecutive", {"mode": "min_off", "n": 7, "k": 1, "hardness": "hard"}),
    ("마감 끝나면 다음 날은 무조건 쉬게", "next_day", {"first": {"in": ["C"]}, "hardness": "hard"}),
    ("마감이 끝나면 2일 쉬게", "next_day", {"first": {"in": ["C"]}, "span": 2}),
    ("e01 15~17일 휴가", "cell_request",
     {"kind": "leave", "employee": "e01", "days": {"days": [15, 16, 17]}, "hardness": "soft"}),
    ("e02 20일 오픈 희망", "cell_request",
     {"kind": "prefer", "employee": "e02", "days": {"days": [20]}, "shift": "A", "hardness": "hard"}),
    ("e02 주말 마감은 빼 주세요", "cell_request",
     {"kind": "avoid", "employee": "e02", "days": {"kind": "weekend"}, "shift": "C"}),
    ("e03 25일 마감으로 고정", "cell_request",
     {"kind": "fix", "employee": "e03", "days": {"days": [25]}, "shift": "C", "hardness": "soft"}),
])
def test_conversion_matches_prompt(context, sentence, kind, fields):
    assert convert(context, kind, sentence, **fields) == from_prompt(context, sentence)


@pytest.mark.parametrize(("shifts", "measure", "label"), [
    ({"not_in": ["O"]}, "hours", "근무 시간"),
    ({"in": ["O"]}, "count", "휴무 일수"),
    ({"in": ["C"]}, "count", "횟수"),
])
def test_personal_limit_keeps_selectors_and_labels(context, shifts, measure, label):
    fields = dict(unit="week", people={"tags": ["리더"]}, days={"kind": "weekend"}, shifts=shifts, measure=measure)
    ranged = convert(context, "personal_limit", amount={"min": 1, "max": 2}, **fields)
    exact = convert(context, "personal_limit", amount={"exact": 2}, **fields)
    assert ranged.body.for_each.people.tags == ["리더"]
    assert ranged.body.for_each.days.kind == "weekend"
    assert [(cmp.op, cmp.right.value) for cmp in ranged.body.then.all] == [("ge", "min"), ("le", "max")]
    assert {key: value.label for key, value in ranged.values.items()} == {"min": f"최소 {label}", "max": f"최대 {label}"}
    assert exact.body.then.op == "eq"
    assert exact.values["min"].label == label


@pytest.mark.parametrize(("mode", "n", "k"), [
    ("max_run", MIN_WINDOW_DAYS - 2, None),
    ("max_run", MAX_WINDOW_DAYS, None),
    ("min_off", MIN_WINDOW_DAYS - 1, 1),
    ("min_off", MAX_WINDOW_DAYS + 1, 1),
    ("min_off", 7, None),
])
def test_consecutive_invalid_window_or_missing_off_days(context, mode, n, k):
    with pytest.raises(NeedsClarification):
        convert(context, "consecutive", mode=mode, n=n, k=k)


def test_registers_default_work_shifts(context):
    item = slots("consecutive", mode="max_run", n=MIN_WINDOW_DAYS - 1)
    assert "shifts" in REGISTRY[item.type].defaults
    assert fill_defaults(item, context).shifts.not_in == ["O"]
    assert item.shifts is None
    rule = convert(context, "consecutive", people={"ids": ["e01"]}, mode="max_run", n=MAX_WINDOW_DAYS - 1)
    assert rule.body.for_each.people.ids == ["e01"]
    assert rule.body.for_each.window == MAX_WINDOW_DAYS


@pytest.mark.parametrize(("fields", "default"), [
    ({}, True),
    ({"weekdays": [6]}, False),
    ({"block": {"in": ["A"]}}, False),
    ({"only_after_run": False}, False),
    ({"block": {"in": ["A"]}, "only_after_run": True}, True),
])
def test_next_day_uses_when_then_with_explicit_offsets(context, fields, default):
    span = min(MAX_OFFSET, MAX_OFFSET_SPAN)
    item = slots("next_day", first={"in": ["C"]}, people={"tags": ["리더"]}, span=span, **fields)
    assert "only_after_run" in REGISTRY[item.type].defaults
    assert fill_defaults(item, context).only_after_run is default
    [draft] = to_rule_drafts(item, context)
    body = draft["body"]
    assert body["for_each"]["people"] == {"tags": ["리더"]}
    if "weekdays" in fields:
        assert body["for_each"]["days"] == {"weekdays": fields["weekdays"]}
    else:
        assert "days" not in body["for_each"]
    first = {"left": {"shifts": {"in": ["C"]}, "offset": [0, 0]}, "op": "ge", "right": 1}
    after = {"left": {"shifts": {"not_in": ["C"]}, "offset": [1, 1]}, "op": "ge", "right": 1}
    assert body["when"] == ({"all": [first, after]} if default else first)
    assert body["then"] == {
        "left": {"shifts": fields.get("block", {"not_in": ["O"]}), "offset": [1, span]},
        "op": "eq", "right": 0,
    }
    assert draft["values"] == {}


@pytest.mark.parametrize(("first", "span"), [
    ({"not_in": ["C"]}, 1),
    ({"in": ["C"]}, 0),
    ({"in": ["C"]}, min(MAX_OFFSET, MAX_OFFSET_SPAN) + 1),
])
def test_next_day_rejects_invalid_first_or_span(context, first, span):
    with pytest.raises(NeedsClarification):
        convert(context, "next_day", first=first, span=span)


@pytest.mark.parametrize(("sentence", "fields"), [
    ("마감 다음 날 오픈 금지", {"block": {"in": ["A"]}}),
    ("일요일 마감 다음 월요일은 휴무", {"weekdays": [6]}),
])
def test_next_day_matches_prompt_violations(sentence, fields):
    context = TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-01", length=7), [])
    request = ScheduleRequest(
        config=context.config, period=context.period, input_version=1,
        employees=[Employee(id="e01", name="직원 1"), Employee(id="e02", name="직원 2")],
    )
    actual = convert(context, "next_day", sentence, first={"in": ["C"]}, **fields)
    expected = from_prompt(context, sentence)
    random = Random(31)
    for _ in range(200):
        assignments = {employee.id: random.choices("ACO", k=7) for employee in request.employees}
        assert evaluate_rule(request, assignments, actual) == [
            violation for violation in evaluate_rule(request, assignments, expected)
            if violation.instance.days != (request.period.length,)
        ]

    # 일요일이 마지막 날이고 그날 마감이어도 다음 날은 이 근무표에서 세지 않는다.
    sunday = Period(start_date="2026-11-02", length=7)
    boundary = request.model_copy(update={"period": sunday})
    assignments = {"e01": ["O"] * 6 + ["C"], "e02": ["O"] * 7}
    assert not evaluate_rule(boundary, assignments, actual)
    assert bool(evaluate_rule(boundary, assignments, expected)) == ("weekdays" in fields)


@pytest.mark.parametrize(("days", "total"), [
    ({}, 7),
    ({"kind": "weekend"}, 3),
    ({"kind": "weekday"}, 4),
    ({"kind": "holiday"}, 1),
    ({"kind": "weekend", "weekdays": [2, 6], "days": [3, 3, 6]}, 1),
])
def test_cell_request_counts_selected_days_and_keeps_priority(days, total):
    context = TypeContext(DEFAULT_CONFIG, Period(start_date="2026-11-02", length=7), [3])
    rule = convert(context, "cell_request", employee="e01", kind="prefer", days=days, shift="A", priority="high")
    assert rule.values["min"].value == total
    assert rule.priority == "high"


@pytest.mark.parametrize("request_kind", ["leave", "fix", "prefer", "avoid"])
def test_cell_request_rejects_empty_date_selection(context, request_kind):
    fields = {"shift": "A"} if request_kind != "leave" else {}
    with pytest.raises(NeedsClarification):
        convert(context, "cell_request", employee="e01", kind=request_kind, days={"kind": "holiday"}, **fields)


@pytest.mark.parametrize(("kind", "shift"), [("leave", "A"), ("fix", None), ("prefer", None), ("avoid", None)])
def test_cell_request_validates_shift_presence(kind, shift):
    with pytest.raises(ValidationError):
        slots("cell_request", employee="e01", kind=kind, days={}, shift=shift)


@pytest.mark.parametrize(("kind", "op", "key", "label", "value"), [
    ("prefer", "ge", "min", "최소 휴무 일수", 4),
    ("avoid", "le", "max", "최대 휴무 일수", 0),
])
def test_cell_request_off_day_preference(context, kind, op, key, label, value):
    rule = convert(context, "cell_request", employee="e01", kind=kind, shift="O", days={"weekdays": [4]})
    assert rule.hardness == "soft"
    assert rule.body.then.left.shifts.in_ == ["O"]
    assert (rule.body.then.op, rule.values[key].value, rule.values[key].label) == (op, value, label)
