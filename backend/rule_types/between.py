"""사람 사이 규칙의 칸과 변환 함수."""

from typing import Literal, Self

from pydantic import model_validator

from backend.domain.constants import OFF_CODE
from backend.domain.models import Balance, Cmp, Count, Days, ForEach, People, Require, Shifts, Value, ValueRef

from .base import RuleType, SlotBase, TypeContext, rule_draft


class PairSlots(SlotBase):
    type: Literal["pair"]
    a: str
    b: str
    shifts: Shifts | None = None
    mode: Literal["together", "apart"]
    days: Days = Days()

    @model_validator(mode="after")
    def _check_people(self) -> Self:
        if self.a == self.b:
            raise ValueError("서로 다른 직원 두 명을 골라 주세요.")
        return self


class BalanceSlots(SlotBase):
    type: Literal["balance"]
    people: People = People()
    shifts: Shifts
    measure: Literal["count", "hours"] = "count"
    days: Days = Days()
    with_history: bool | None = None
    max_gap: float | None = None


def _pair(item: PairSlots, _ctx: TypeContext) -> list[dict]:
    assert item.shifts is not None
    if item.mode == "together":
        then = Cmp(
            left=Count(who=People(ids=[item.a]), shifts=item.shifts),
            op="eq",
            right=Count(who=People(ids=[item.b]), shifts=item.shifts),
        )
    else:
        then = Cmp(left=Count(who=People(ids=[item.a, item.b]), shifts=item.shifts), op="le", right=1)
    body = Require(kind="require", for_each=ForEach(per="day", days=item.days), then=then)
    return [rule_draft(item, body, {})]


def _balance(item: BalanceSlots, _ctx: TypeContext) -> list[dict]:
    assert item.with_history is not None
    body = Balance(
        kind="balance", people=item.people, days=item.days, shifts=item.shifts,
        measure=item.measure, with_history=item.with_history,
    )
    values = {}
    if item.hardness == "hard":
        max_gap = 1 if item.max_gap is None else item.max_gap
        values["max_gap"] = Value(value=max_gap, label="최대 차이")
        body.max_gap = ValueRef(value="max_gap")
    return [rule_draft(item, body, values)]


BETWEEN_TYPES = [
    RuleType(
        name="pair",
        bundle="between",
        title="두 사람 같이·따로",
        description="서로 다른 직원 두 명의 가명 id를 a와 b에 적어요. 같은 날 함께 배정하려면 together, 배정이 겹치지 않게 하려면 apart를 써요. 근무조를 말했을 때만 shifts를 채워요.",
        pick_when="서로 다른 직원 두 명을 짚어, 같은 날 같이 하거나 같이 하지 않게(둘 다 쉬지 않게도 포함) 하라는 말이에요.",
        not_when=[
            ("conditional_staffing", "특정 직원이 아니라 무리를 조건으로 함께 있어야 할 인원이에요"),
            ("balance", "여러 사람 사이의 횟수·시간 차이를 줄이라는 말이에요"),
        ],
        examples=[
            ("e01과 e02는 같은 날 마감 금지", {
                "type": "pair", "source_text": "e01과 e02는 같은 날 마감 금지",
                "a": "e01", "b": "e02", "mode": "apart", "shifts": {"in": ["C"]},
            }),
            ("e01과 e02는 오픈을 같이", {
                "type": "pair", "source_text": "e01과 e02는 오픈을 같이",
                "a": "e01", "b": "e02", "mode": "together", "shifts": {"in": ["A"]},
            }),
            ("가능하면 하루에 e01과 e02 중 최대 한 명만 출근하도록 배정해 주세요", {
                "type": "pair", "source_text": "가능하면 하루에 e01과 e02 중 최대 한 명만 출근하도록 배정해 주세요",
                "a": "e01", "b": "e02", "mode": "apart", "hardness": "soft",
            }),
        ],
        model=PairSlots,
        defaults={"shifts": Shifts(not_in=[OFF_CODE])},
        to_rules=_pair,
    ),
    RuleType(
        name="balance",
        bundle="between",
        title="고르게 돌리기",
        description="고른 직원 사이의 근무 횟수나 시간 차이를 줄여요. 최근 4주를 포함하거나 이번 근무표만 보라고 명시할 때 with_history를 채워요. 반드시 지킬 허용 차이를 말하면 max_gap에 적어요.",
        pick_when='직원들 사이의 차이를 줄이라는 말이에요. "고르게", "공평하게", "돌아가며", "골고루" 같은 말이 신호예요.',
        not_when=[
            ("personal_limit", "한 사람의 절대 한도(몇 번까지, 몇 시간 이하)예요"),
            ("consecutive", "한 사람이 이어서 하는 것을 막는 말이에요"),
            ("pair", "특정 직원 두 명을 같이·따로 배정하라는 말이에요"),
            ("clarify", '무엇을 맞출지 없이 "적당히", "알아서"만 말해요'),
        ],
        examples=[
            ("마감은 고르게", {
                "type": "balance", "source_text": "마감은 고르게", "shifts": {"in": ["C"]},
            }),
            ("주말·공휴일 근무는 차이가 1번을 넘지 않게 무조건 고르게", {
                "type": "balance", "source_text": "주말·공휴일 근무는 차이가 1번을 넘지 않게 무조건 고르게",
                "days": {"kind": "weekend"}, "shifts": {"not_in": [OFF_CODE]}, "hardness": "hard", "max_gap": 1,
            }),
        ],
        model=BalanceSlots,
        defaults={"with_history": True},
        to_rules=_balance,
    ),
]
