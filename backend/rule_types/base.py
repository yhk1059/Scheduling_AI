"""규칙 종류의 공통 칸, 변환 문맥과 식 조립 도우미."""

from dataclasses import dataclass
from typing import Any, Callable, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.domain.models import (
    All,
    Balance,
    Cmp,
    Count,
    Hardness,
    Period,
    Require,
    ShopConfig,
    Value,
    ValueRef,
)

Bundle = Literal["daily", "person", "between", "request"]


class SlotBase(BaseModel):
    """모든 규칙 종류에 필요한 공통 칸."""

    model_config = ConfigDict(extra="forbid")

    type: str
    source_text: str


class Amount(BaseModel):
    """인원·횟수·시간의 최소, 최대 또는 정확한 값."""

    model_config = ConfigDict(extra="forbid")

    min: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    exact: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if (self.exact is not None) == (self.min is not None or self.max is not None):
            raise ValueError("최소·최대 중 하나 이상 또는 정확한 값만 적어 주세요.")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("최소가 최대보다 커요.")
        return self


@dataclass(frozen=True)
class TypeContext:
    config: ShopConfig
    period: Period
    holidays: list[int]
    hardness: Hardness


class NeedsClarification(Exception):
    """칸을 식으로 바꿀 수 없을 때 매니저에게 보여 줄 질문."""

    def __init__(self, question: str):
        self.question = question
        super().__init__(question)


@dataclass(frozen=True)
class RuleType:
    name: str
    bundle: Bundle
    title: str
    description: str
    pick_when: str
    not_when: list[tuple[str, str]]  # (이웃 종류 이름 | "no_fit" | "clarify", 그쪽으로 보내는 신호)
    examples: list[tuple[str, dict]]
    model: type[SlotBase]
    defaults: dict[str, Any]
    to_rules: Callable[[SlotBase, TypeContext], list[dict]]


def fill_defaults(item: SlotBase, ctx: TypeContext) -> SlotBase:
    """비어 있는 해석 칸을 등록부의 기본값으로 채운 사본을 돌려준다."""
    from .registry import REGISTRY

    updates = {
        name: default(item, ctx) if callable(default) else default
        for name, default in REGISTRY[item.type].defaults.items()
        if getattr(item, name) is None
    }
    return item.model_copy(update=updates)


def to_rule_drafts(item: SlotBase, ctx: TypeContext) -> list[dict]:
    """해석 칸을 채워 식을 만들고 종류와 요청에 따라 강도를 붙인다."""
    from .registry import REGISTRY
    from .request import CellRequestSlots

    if isinstance(item, CellRequestSlots):
        hardness = "hard" if item.kind in ("leave", "fix") else "soft"
    elif item.type == "balance":
        hardness = "soft"
    else:
        hardness = ctx.hardness
    return [
        {**draft, "hardness": hardness}
        for draft in REGISTRY[item.type].to_rules(fill_defaults(item, ctx), ctx)
    ]


def compare_amount(
    count: Count, amount: Amount, *, min_label: str, max_label: str, exact_label: str
) -> tuple[Cmp | All, dict[str, Value]]:
    """값을 따로 저장하고 세기와 값 참조를 비교한다."""
    if amount.exact is not None:
        return (
            Cmp(left=count, op="eq", right=ValueRef(value="min")),
            {"min": Value(value=amount.exact, label=exact_label)},
        )

    comparisons = []
    values = {}
    if amount.min is not None:
        comparisons.append(Cmp(left=count, op="ge", right=ValueRef(value="min")))
        values["min"] = Value(value=amount.min, label=min_label)
    if amount.max is not None:
        comparisons.append(Cmp(left=count, op="le", right=ValueRef(value="max")))
        values["max"] = Value(value=amount.max, label=max_label)
    return (All(all=comparisons) if len(comparisons) > 1 else comparisons[0]), values


def rule_draft(item: SlotBase, body: Require | Balance, values: dict[str, Value]) -> dict:
    """서버가 규칙의 id와 범위를 붙이기 전의 변환 결과를 만든다."""
    return {
        "source_text": item.source_text,
        "values": {name: value.model_dump() for name, value in values.items()},
        "body": body.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=True),
    }
