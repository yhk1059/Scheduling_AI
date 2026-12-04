"""개인 근무 패턴의 칸과 변환 함수."""

from typing import Annotated, Literal

from pydantic import Field

from backend.domain.constants import MAX_OFFSET, MAX_OFFSET_SPAN, MAX_WINDOW_DAYS, MIN_WINDOW_DAYS, OFF_CODE
from backend.domain.models import All, Cmp, Count, Days, ForEach, People, Require, Shifts, Value, ValueRef

from .base import Amount, NeedsClarification, RuleType, SlotBase, TypeContext, compare_amount, rule_draft


class PersonalLimitSlots(SlotBase):
    type: Literal["personal_limit"]
    people: People = People()
    unit: Literal["period", "week"]
    shifts: Shifts
    measure: Literal["count", "hours"] = "count"
    days: Days = Days()
    amount: Amount


class ConsecutiveSlots(SlotBase):
    type: Literal["consecutive"]
    people: People = People()
    mode: Literal["max_run", "min_off"]
    shifts: Shifts | None = None
    n: int
    k: int | None = Field(default=None, ge=0)


class NextDaySlots(SlotBase):
    type: Literal["next_day"]
    people: People = People()
    first: Shifts
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] | None = None
    block: Shifts | None = None
    span: int = 1
    only_after_run: bool | None = None


def _personal_limit(item: PersonalLimitSlots, _ctx: TypeContext) -> list[dict]:
    if item.measure == "hours":
        label = "근무 시간"
    elif item.shifts.in_ == [OFF_CODE]:
        label = "휴무 일수"
    else:
        label = "횟수"

    count = Count(shifts=item.shifts, measure=item.measure)
    then, values = compare_amount(count, item.amount, min_label=f"최소 {label}", max_label=f"최대 {label}", exact_label=label)
    per = "person_week" if item.unit == "week" else "person"
    body = Require(kind="require", for_each=ForEach(per=per, people=item.people, days=item.days), then=then)
    return [rule_draft(item, body, values)]


def _consecutive(item: ConsecutiveSlots, ctx: TypeContext) -> list[dict]:
    max_run = item.mode == "max_run"
    window = item.n + 1 if max_run else item.n
    if not MIN_WINDOW_DAYS <= window <= MAX_WINDOW_DAYS:
        if max_run:
            raise NeedsClarification(f"연속 근무 일수는 {MIN_WINDOW_DAYS - 1}~{MAX_WINDOW_DAYS - 1}일 사이로 적어 주세요.")
        raise NeedsClarification(f"휴무를 셀 연속 일수는 {MIN_WINDOW_DAYS}~{MAX_WINDOW_DAYS}일 사이로 적어 주세요.")

    if max_run:
        assert item.shifts is not None
        label = "최대 연속 근무"
        codes = item.shifts.in_
        if codes is not None and len(codes) == 1:
            label = next((f"최대 연속 {shift.name}" for shift in ctx.config.shifts if shift.code == codes[0]), label)
        then = Cmp(left=Count(shifts=item.shifts), op="le", right=ValueRef(value="max_len"))
        values = {"max_len": Value(value=item.n, label=label)}
    else:
        if item.k is None:
            raise NeedsClarification("연속해서 고른 날 중 최소 며칠을 쉬어야 하나요?")
        then = Cmp(left=Count(shifts=Shifts(in_=[OFF_CODE])), op="ge", right=ValueRef(value="min"))
        values = {"min": Value(value=item.k, label="최소 휴무 일수")}

    body = Require(kind="require", for_each=ForEach(per="person_window", people=item.people, window=window), then=then)
    return [rule_draft(item, body, values)]


def _next_day(item: NextDaySlots, _ctx: TypeContext) -> list[dict]:
    if item.first.in_ is None:
        raise NeedsClarification("어떤 근무 다음 날에 제한을 둘지 근무조를 골라 주세요.")
    max_span = min(MAX_OFFSET_SPAN, MAX_OFFSET)
    if not 1 <= item.span <= max_span:
        raise NeedsClarification(f"다음 날부터 제한할 일수를 1~{max_span}일 사이로 적어 주세요.")

    for_each = ForEach(per="person_day", people=item.people)
    if item.weekdays is not None:
        for_each.days = Days(weekdays=item.weekdays)
    first = Cmp(left=Count(shifts=item.first, offset=(0, 0)), op="ge", right=1)
    when: Cmp | All = first
    if item.only_after_run:
        after = Cmp(left=Count(shifts=Shifts(not_in=item.first.in_), offset=(1, 1)), op="ge", right=1)
        when = All(all=[first, after])
    block = item.block or Shifts(not_in=[OFF_CODE])
    then = Cmp(left=Count(shifts=block, offset=(1, item.span)), op="eq", right=0)
    body = Require(kind="require", for_each=for_each, when=when, then=then)
    return [rule_draft(item, body, {})]


def _only_after_run(item: NextDaySlots, _ctx: TypeContext) -> bool:
    return item.block is None and item.weekdays is None


PERSON_TYPES = [
    RuleType(
        name="personal_limit",
        bundle="person",
        title="개인별 횟수·시간 한도",
        description="사람마다 근무표 전체나 한 주의 근무 횟수·시간을 제한해요. 출근 전체는 휴무 제외, 휴무 일수는 휴무만 세요.",
        pick_when='한 사람이 근무표 전체나 한 주 동안 쌓는 횟수·근무 시간·휴무 일수의 한도를 말해요. 날의 순서와 상관없는 합계예요. "아예 하지 않게"는 0번까지이고, 직원 한 명을 말해도 날을 고르지 않았으면 여기예요.',
        not_when=[
            ("consecutive", "이어진 날의 개수예요(연속 며칠, 며칠 중 며칠은 쉬기)"),
            ("next_day", "어떤 근무를 한 날의 그 뒤의 날에 무엇을 막아요"),
            ("balance", "직원 사이의 차이를 줄이라는 말이에요"),
            ("cell_request", "직원 한 명이 날짜·요일·주말로 고른 날에 쉬거나, 어떤 근무를 하거나 빼고 싶다는 말이에요"),
            ("staffing", "같은 날 근무조에 들어가는 사람 수예요"),
        ],
        examples=[
            ("주 40시간 넘지 않게", {
                "type": "personal_limit", "source_text": "주 40시간 넘지 않게",
                "unit": "week", "shifts": {"not_in": [OFF_CODE]}, "measure": "hours", "amount": {"max": 40},
            }),
            ("근무표마다 최소 휴무 2일", {
                "type": "personal_limit", "source_text": "근무표마다 최소 휴무 2일",
                "unit": "period", "shifts": {"in": [OFF_CODE]}, "amount": {"min": 2},
            }),
        ],
        model=PersonalLimitSlots,
        defaults={},
        to_rules=_personal_limit,
    ),
    RuleType(
        name="consecutive",
        bundle="person",
        title="연속 근무·휴무",
        description="max_run의 n은 최대 연속 근무 일수예요. 근무조를 말했을 때만 shifts를 채워요. min_off의 n은 연속해서 보는 전체 일수, k는 그중 최소 휴무 일수예요.",
        pick_when="이어진 날을 세요. 연속으로 며칠까지 일할 수 있는지(최대), 또는 이어진 며칠 안에 며칠은 쉬어야 하는지를 말해요.",
        not_when=[
            ("personal_limit", "이어지지 않아도 되는 근무표·주 합계예요"),
            ("next_day", "어떤 근무를 한 날을 기준으로 그 뒤의 날에 막거나 쉬게 해요"),
            ("balance", "한 사람에게 몰리지 않게 직원 사이에 나누라는 말이에요"),
            ("no_fit", "최소 며칠은 이어서 하라는 말이에요"),
        ],
        examples=[
            ("5일 넘게 연속 근무 안 하게", {
                "type": "consecutive", "source_text": "5일 넘게 연속 근무 안 하게", "mode": "max_run", "n": 5,
            }),
            ("마감은 3일 넘게 연속으로 하지 않게", {
                "type": "consecutive", "source_text": "마감은 3일 넘게 연속으로 하지 않게",
                "mode": "max_run", "shifts": {"in": ["C"]}, "n": 3,
            }),
            ("7일 중 하루는 꼭 쉬게", {
                "type": "consecutive", "source_text": "7일 중 하루는 꼭 쉬게",
                "mode": "min_off", "n": 7, "k": 1, "hardness": "hard",
            }),
        ],
        model=ConsecutiveSlots,
        defaults={"shifts": Shifts(not_in=[OFF_CODE])},
        to_rules=_consecutive,
    ),
    RuleType(
        name="next_day",
        bundle="person",
        title="다음 날 제한",
        description="first 근무 다음 날부터 span일 동안 block 근무를 막아요. 쉬어야 하면 block을 비워요. weekdays는 first가 배정된 날의 요일이에요. 연속 근무가 끝난 날만 또는 배정된 날마다라고 명시하면 only_after_run을 채워요.",
        pick_when='문장에 시점이 두 개 있어요. 어떤 근무를 한 날(앞 근무)과 그 뒤의 날(다음 날, 이튿날, 그 뒤 며칠)이에요. "그 근무를 한 사람", "그 근무자"처럼 사람을 앞 근무로 가리키는 말은 앞 근무 조건이지 사람을 고르는 칸이 아니에요.',
        not_when=[
            ("staffing", "같은 날 근무조의 사람 수예요"),
            ("consecutive", "이어진 날의 개수 한도예요"),
            ("personal_limit", "근무표·주 동안의 합계예요"),
            ("conditional_staffing", "앞 근무가 조건이지만 요구가 같은 날 함께 있어야 할 사람이에요"),
        ],
        examples=[
            ("마감 다음 날 오픈 금지", {
                "type": "next_day", "source_text": "마감 다음 날 오픈 금지",
                "first": {"in": ["C"]}, "block": {"in": ["A"]},
            }),
            ("마감 끝나면 다음 날은 무조건 쉬게", {
                "type": "next_day", "source_text": "마감 끝나면 다음 날은 무조건 쉬게",
                "first": {"in": ["C"]}, "only_after_run": True, "hardness": "hard",
            }),
            ("마감이 끝나면 2일 쉬게", {
                "type": "next_day", "source_text": "마감이 끝나면 2일 쉬게",
                "first": {"in": ["C"]}, "span": 2, "only_after_run": True,
            }),
            ("일요일 마감 다음 월요일은 휴무", {
                "type": "next_day", "source_text": "일요일 마감 다음 월요일은 휴무",
                "first": {"in": ["C"]}, "weekdays": [6],
            }),
        ],
        model=NextDaySlots,
        defaults={"only_after_run": _only_after_run},
        to_rules=_next_day,
    ),
]
