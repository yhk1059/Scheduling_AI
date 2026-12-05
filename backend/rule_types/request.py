"""휴가·고정·희망·기피 요청의 칸과 변환 함수."""

from typing import Literal, Self

from pydantic import model_validator

from backend.domain.constants import OFF_CODE
from backend.domain.models import Cmp, Count, Days, ForEach, People, Require, Shifts, Value, ValueRef

from .base import NeedsClarification, RuleType, SlotBase, TypeContext, rule_draft


class CellRequestSlots(SlotBase):
    type: Literal["cell_request"]
    employee: str
    days: Days
    kind: Literal["leave", "fix", "prefer", "avoid"]
    shift: str | None = None

    @model_validator(mode="after")
    def _check_shift(self) -> Self:
        if self.kind == "leave" and self.shift is not None:
            raise ValueError("휴가는 근무조를 지정하지 않아요.")
        if self.kind != "leave" and self.shift is None:
            raise ValueError("고정·희망·기피 요청에는 근무조를 지정해 주세요.")
        return self


def _selected_day_count(days: Days, ctx: TypeContext) -> int:
    holidays = set(ctx.holidays)
    matches = 0
    for day in range(1, ctx.period.length + 1):
        weekday = ctx.period.weekday(day)
        if days.days is not None and day not in days.days:
            continue
        if days.weekdays is not None and weekday not in days.weekdays:
            continue
        holiday = day in holidays
        weekend = weekday >= 5 or holiday
        if {"all": True, "weekday": not weekend, "weekend": weekend, "holiday": holiday}[days.kind]:
            matches += 1
    return matches


def _cell_request(item: CellRequestSlots, ctx: TypeContext) -> list[dict]:
    day_count = _selected_day_count(item.days, ctx)
    if day_count == 0:
        raise NeedsClarification("이번 근무표에 해당하는 날이 없어요. 날짜나 요일을 다시 골라 주세요.")

    shifts = Shifts(not_in=[OFF_CODE]) if item.shift is None else Shifts(in_=[item.shift])
    count = Count(shifts=shifts)
    unit = "휴무 일수" if item.shift == OFF_CODE else "횟수"
    if item.kind in ("fix", "prefer"):
        then = Cmp(left=count, op="ge", right=ValueRef(value="min"))
        values = {"min": Value(value=day_count, label=f"최소 {unit}")}
    else:
        then = Cmp(left=count, op="le", right=ValueRef(value="max"))
        values = {"max": Value(value=0, label=f"최대 {unit}")}

    body = Require(
        kind="require", for_each=ForEach(per="person", people=People(ids=[item.employee]), days=item.days), then=then,
    )
    hardness = "hard" if item.kind in ("leave", "fix") else "soft"
    return [{**rule_draft(item, body, values), "hardness": hardness}]


REQUEST_TYPES = [
    RuleType(
        name="cell_request",
        bundle="request",
        title="휴가·고정·희망·기피",
        description="직원 한 명이 고른 날에 쉬거나 특정 근무조에 배정되거나 빠지길 요청해요. 휴가만 shift를 비우고 고정·희망·기피는 근무 코드를 적어요. 반드시 쉬는 휴가는 leave, 쉬기를 바라는 휴무 희망은 prefer에 휴무 코드 O를 적어요.",
        pick_when="직원 한 명이 날짜·요일·주말로 고른 날에 쉬거나(반드시 쉬는 휴가, 쉬기를 바라는 휴무 희망), 어떤 근무로 고정되거나, 어떤 근무를 희망·기피한다는 말이에요.",
        not_when=[
            ("personal_limit", "날을 고르지 않고 그 직원의 횟수·시간을 제한하거나 어떤 근무를 아예 빼요"),
            ("clarify", "이번 요청이 아니라 평소 일할 수 있는 요일·시간을 말해요"),
        ],
        examples=[
            ("e01 15~17일 휴가", {
                "type": "cell_request", "source_text": "e01 15~17일 휴가", "employee": "e01", "kind": "leave",
                "days": {"dates": ["2026-11-15", "2026-11-16", "2026-11-17"]},
            }),
            ("e02 20일 오픈 희망", {
                "type": "cell_request", "source_text": "e02 20일 오픈 희망", "employee": "e02", "kind": "prefer",
                "days": {"dates": ["2026-11-20"]}, "shift": "A",
            }),
            ("e02 주말 마감은 빼 주세요", {
                "type": "cell_request", "source_text": "e02 주말 마감은 빼 주세요", "employee": "e02", "kind": "avoid",
                "days": {"kind": "weekend"}, "shift": "C",
            }),
            ("e03 25일 마감으로 고정", {
                "type": "cell_request", "source_text": "e03 25일 마감으로 고정", "employee": "e03", "kind": "fix",
                "days": {"dates": ["2026-11-25"]}, "shift": "C",
            }),
            ("e04 토요일마다 휴무 희망", {
                "type": "cell_request", "source_text": "e04 토요일마다 휴무 희망", "employee": "e04", "kind": "prefer",
                "days": {"weekdays": [5]}, "shift": "O",
            }),
        ],
        model=CellRequestSlots,
        defaults={},
        to_rules=_cell_request,
    ),
]
