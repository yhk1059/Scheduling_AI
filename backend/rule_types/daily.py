"""하루 인원 규칙의 칸과 변환 함수."""

from itertools import pairwise
from typing import Literal, Self

from pydantic import model_validator

from backend.domain.models import Cmp, Count, Days, ForEach, People, Require, Shifts, ShiftTime

from .base import Amount, NeedsClarification, RuleType, SlotBase, TypeContext, compare_amount, rule_draft


class StaffAmountSlots(SlotBase):
    days: Days = Days()
    who: People | None = None
    amount: Amount


class StaffingSlots(StaffAmountSlots):
    type: Literal["staffing"]
    shifts: Shifts


class TimeWindowStaffingSlots(StaffAmountSlots):
    type: Literal["time_window_staffing"]
    start: ShiftTime
    end: ShiftTime

    @model_validator(mode="after")
    def _check_times(self) -> Self:
        if self.start >= self.end:
            raise ValueError("끝 시각은 시작 시각보다 늦어야 해요.")
        return self


class ConditionalStaffingSlots(SlotBase):
    type: Literal["conditional_staffing"]
    days: Days = Days()
    if_shifts: Shifts
    if_who: People
    if_min: int | None = None
    need_shifts: Shifts
    need_who: People | None = None
    need: Amount


def _staffing_draft(
    item: SlotBase, days: Days, count: Count, amount: Amount, when: Cmp | None = None
) -> dict:
    then, values = compare_amount(count, amount, min_label="최소 인원", max_label="최대 인원", exact_label="인원")
    body = Require(kind="require", for_each=ForEach(per="day", days=days), when=when, then=then)
    return rule_draft(item, body, values)


def _staffing(item: StaffingSlots, _ctx: TypeContext) -> list[dict]:
    count = Count(who=item.who, shifts=item.shifts)
    return [_staffing_draft(item, item.days, count, item.amount)]


def _time_window_staffing(item: TimeWindowStaffingSlots, ctx: TypeContext) -> list[dict]:
    shifts = sorted(
        (s.start, s.end, s.code)
        for s in ctx.config.shifts
        if s.active and s.start is not None and s.end is not None and not s.parts
    )
    boundaries = {item.start, item.end}
    boundaries.update(
        time for start, end, _ in shifts for time in (start, end) if item.start < time < item.end
    )

    uncovered = []
    code_sets = {}
    for start, end in pairwise(sorted(boundaries)):
        codes = tuple(code for shift_start, shift_end, code in shifts if shift_start <= start and end <= shift_end)
        if codes:
            code_sets[codes] = None
        else:
            uncovered.append(f"{start}~{end}")
    if uncovered:
        times = ", ".join(uncovered)
        raise NeedsClarification(f"{times}에는 일하는 근무조가 없어요. 근무조 시각을 확인하거나 시간을 다시 적어 주세요.")

    return [
        _staffing_draft(item, item.days, Count(who=item.who, shifts=Shifts(in_=list(codes))), item.amount)
        for codes in code_sets
    ]


def _conditional_staffing(item: ConditionalStaffingSlots, _ctx: TypeContext) -> list[dict]:
    assert item.if_min is not None
    when = Cmp(left=Count(who=item.if_who, shifts=item.if_shifts), op="ge", right=item.if_min)
    count = Count(who=item.need_who, shifts=item.need_shifts)
    return [_staffing_draft(item, item.days, count, item.need, when)]


DAILY_TYPES = [
    RuleType(
        name="staffing",
        bundle="daily",
        title="근무조 인원",
        description="날마다 지정한 근무조에 필요한 인원을 정해요. 숫자만 말하면 min, 딱 그 인원이라고 하면 exact를 쓰고, 직급을 지정하면 who에 넣어요.",
        examples=[
            ("평일 오픈 1~2명", {
                "type": "staffing", "source_text": "평일 오픈 1~2명",
                "days": {"kind": "weekday"}, "shifts": {"in": ["A"]}, "amount": {"min": 1, "max": 2},
            }),
            ("금요일엔 미들 딱 2명", {
                "type": "staffing", "source_text": "금요일엔 미들 딱 2명",
                "days": {"weekdays": [4]}, "shifts": {"in": ["M"]}, "amount": {"exact": 2},
            }),
            ("리더는 매일 오픈에 1명 이상", {
                "type": "staffing", "source_text": "리더는 매일 오픈에 1명 이상",
                "who": {"tags": ["리더"]}, "shifts": {"in": ["A"]}, "amount": {"min": 1},
            }),
        ],
        model=StaffingSlots,
        defaults={},
        to_rules=_staffing,
    ),
    RuleType(
        name="time_window_staffing",
        bundle="daily",
        title="시간대 인원",
        description="시작과 끝이 명시된 시간대에 필요한 인원을 정해요. start와 end는 HH:MM으로 적고, 직급을 지정하면 who에 넣어요.",
        examples=[
            (sentence, {
                "type": "time_window_staffing", "source_text": sentence,
                "start": start, "end": end, "amount": {"min": minimum},
            })
            for sentence, start, end, minimum in [
                ("12시부터 15시까지 최소 3명", "12:00", "15:00", 3),
                ("13시~14시 최소 4명", "13:00", "14:00", 4),
                ("14시~18시 최소 2명", "14:00", "18:00", 2),
            ]
        ],
        model=TimeWindowStaffingSlots,
        defaults={},
        to_rules=_time_window_staffing,
    ),
    RuleType(
        name="conditional_staffing",
        bundle="daily",
        title="조건부 함께 배치",
        description="어떤 직원이 특정 근무조에 배정된 날 함께 필요한 인원을 정해요. 조건의 인원이 명시됐을 때만 if_min을 채워요.",
        examples=[
            ("신입이 마감이면 리더도 마감에 1명", {
                "type": "conditional_staffing", "source_text": "신입이 마감이면 리더도 마감에 1명",
                "if_who": {"tags": ["신입"]}, "if_shifts": {"in": ["C"]},
                "need_who": {"tags": ["리더"]}, "need_shifts": {"in": ["C"]}, "need": {"min": 1},
            }),
        ],
        model=ConditionalStaffingSlots,
        defaults={"if_min": 1},
        to_rules=_conditional_staffing,
    ),
]
