"""LLM 번역 정확도 eval.

uv run python eval/run.py [--split dev|test] [--repeat N] [--dry-run] [--gate] [--limit N] [--ids r01,r02]

세트는 둘이다. dev(dataset.jsonl, 샘플 매장)는 프롬프트를 고칠 때 보는 조정용이고,
test(test.jsonl, 평가 매장)는 프롬프트를 고칠 때 보지 않는 평가용이다. test 문장은 프롬프트 예시·dev 문장과 닮으면 검증에서 거절한다.
--dry-run은 API를 호출하지 않고 데이터셋만 검증한다. 실행 모드는 결과를 세트의 결과 파일에 쓴다.
결과에 묶음별 완전 일치율과 합격 여부(전체 90%, time-window 90%)를 낸다. --repeat N이면 N번 돌려 평균으로 판정하고
최소~최대를 함께 적는다. --gate는 불합격이면 exit 1.

채점은 의미 기준이다(ADR-019). 고정 시드 무작위 근무표와, 기대 규칙이 세는 칸을 뒤집은 근무표에서
evaluate.evaluate_rule의 위반 집합이 모두 같고 hardness(soft면 priority도)가 같으면 같은 규칙으로 본다.
위반 하나는 그 위반을 만든 칸(넘친 쪽의 세는 칸, 모자란 쪽의 세지 않은 칸, when 조건의 세는 칸)의
(사람 묶음, 날)로 펼친다. 그래서 같은 뜻의 다른 식 모양(window ↔ offset, 사람마다 ↔ 사람·날마다, 짝 ≤ 1 ↔ when)이 같다.
판정에 LLM을 쓰지 않는다.
"""

import argparse
import difflib
import json
import math
import os
import random
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import BaseModel, TypeAdapter, ValidationError  # noqa: E402

from backend.domain.constants import CARRY_OVER_DAYS, OFF_CODE  # noqa: E402
from backend.domain.models import (  # noqa: E402
    Balance,
    Cmp,
    ConstraintSpec,
    Count,
    Days,
    Employee,
    Hardness,
    People,
    Period,
    ScheduleRequest,
    ShiftChange,
    Shifts,
    TranslateContext,
    TranslateRequest,
    ShopConfig,
    ValueRef,
    cond_cmps,
    rule_counts,
)
from backend.env import load_local_env  # noqa: E402
from backend.llm.client import (  # noqa: E402
    LLMClient,
    LLMConfigError,
    ToolCallResult,
    create_llm_client,
)
from backend.llm.prompts import TIME_WINDOW_EXAMPLES, TRANSLATE_EXAMPLES  # noqa: E402
from backend.llm.translator import translate  # noqa: E402
from backend.solver import evaluate, select  # noqa: E402

DATASET = ROOT / "eval" / "dataset.jsonl"
RESULTS = ROOT / "eval" / "results.md"
# dev 매장 = 샘플 매장(기본 근무조, 리더 3명, 신입 2명, 11/2부터 28일)
SAMPLE = ROOT / "lib" / "samples" / "shop-12.json"


# 합격 기준: 케이스 완전 일치율. 낮추지 않는다
GATE_TOTAL_EXACT = 0.90
GATE_EXACT = {"time-window": 0.90}


class Split(NamedTuple):
    dataset: Path
    shop: Path
    results: Path
    set_targets: dict[str, float]  # 묶음별 합격 기준


# test는 핵심 27문장이라 묶음마다 2~3문장뿐이어서 묶음 기준을 두지 않는다.
# test 매장은 근무조·태그·이름이 샘플 매장과 겹치지 않는다
SPLITS = {
    "dev": Split(DATASET, SAMPLE, RESULTS, GATE_EXACT),
    "test": Split(ROOT / "eval" / "test.jsonl", ROOT / "eval" / "test-shop.json", ROOT / "eval" / "results-test.md", {}),
}
# test 문장의 유형: 왜 이 문장을 시험하는가
GROUPS = {
    "common": "자주 쓰는 요청",
    "silent": "틀리면 조용히 잘못됨",
    "stop": "멈춰야 함(되묻기·거절)",
}
# test 문장이 프롬프트 예시·dev 문장과 이만큼 닮으면 거절한다(difflib 비율)
LEAK_SIMILARITY = 0.6
STATUSES = ("ok", "clarify", "unsupported")
SCOPES = ("shop", "period")
SETS = ("basic", "config", "time-window", "hours", "tag", "conditional", "pair")
EXPECTED_TYPES = ("rule", "fixed_assignment")

# 의미 판정: 무작위 근무표 수, 기대 규칙의 세기마다 세는 칸을 뒤집은 근무표 수, 시드
K_RANDOM = 50
FLIPS_PER_COUNT = 4
SEED = 20261030

_spec_adapter = TypeAdapter(ConstraintSpec)
_FILLER = {"id": "eval", "scope": "shop", "source_text": "eval", "weight": 1}
_DUMP_EXCLUDE = {"id", "scope", "source_text", "enabled", "weight"}


def _shop(path: Path = SAMPLE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _known_tags(shop: dict) -> set[str]:
    return {t for n in shop["employees"] for t in n["tags"]}


def load_dataset(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


# --- 근무 형태 ---


def _base_config(shop: dict | None = None) -> ShopConfig:
    return ShopConfig.model_validate((shop or _shop())["config"])


def _apply_changes(config: ShopConfig, changes: list, only_new: bool = False) -> tuple[ShopConfig, list[str]]:
    """설정 변경을 적용한다. only_new면 아직 없는 코드의 add만(실제 출력의 코드를 판정 근무표에 넣을 때)."""
    shifts = {s.code: s for s in config.shifts}
    errors = []
    for i, ch in enumerate(changes):
        ch = ch if isinstance(ch, ShiftChange) else ShiftChange.model_validate(ch)
        code = ch.shift.code
        if only_new:
            if ch.action == "add" and code not in shifts:
                shifts[code] = ch.shift
            continue
        if code == OFF_CODE:
            errors.append(f"config_changes.{i}: {OFF_CODE}는 바꿀 수 없음")
        elif (ch.action == "add") == (code in shifts):
            errors.append(f"config_changes.{i}: {ch.action} {code}")
        else:
            shifts[code] = ch.shift
    return ShopConfig(shifts=list(shifts.values())), errors


def judge_config(expected_changes: list, actual_changes: list = (), shop: dict | None = None) -> ShopConfig:
    """판정 근무표의 근무 형태: 기본 + 기대 설정 변경 + 실제 출력이 새로 더한 코드."""
    config, _ = _apply_changes(_base_config(shop), expected_changes)
    try:
        config, _ = _apply_changes(config, list(actual_changes), only_new=True)
    except ValidationError:  # 실제 출력이 근무 형태를 깨면 기대 근무 형태로만 판정한다(블록은 불일치가 된다)
        pass
    return config


# --- 채점 ---


def _period(case: dict | None, shop: dict) -> tuple[Period, list[int]]:
    case = case or {}
    return Period(**case.get("period", shop["period"])), case.get("holidays", shop["holidays"])


def _spec(c: dict | BaseModel) -> Any:
    """기대·실제 제약을 스펙으로."""
    return c if isinstance(c, BaseModel) else _spec_adapter.validate_python({**_FILLER, **c})


def _dump(spec: Any) -> dict:
    return _spec_adapter.dump_python(spec, mode="json", exclude=_DUMP_EXCLUDE, exclude_defaults=True)


def _with_cells(assignments: dict[str, list[str]], cells: list[tuple[str, int]], codes: list[str], rng: random.Random, mode: str) -> dict:
    out = {nid: list(row) for nid, row in assignments.items()}
    for nid, d in cells:
        if mode == "half" and rng.random() < 0.5:
            continue
        out[nid][d - 1] = rng.choice(codes)
    return out


def _targets(request: ScheduleRequest, spec: Any) -> list[tuple[list[tuple[str, int]], Shifts]]:
    """규칙이 세는 칸(기간 안)과 그 칸의 근무 셀렉터. 세기마다 하나."""
    if spec.type == "fixed_assignment":
        p = spec.params
        return [([(p.employee_id, p.day)], Shifts(in_=[p.shift]))]
    body = spec.body
    if isinstance(body, Balance):
        return [([(n, d) for n, ds in select.balance_cells(request, body).items() for d in ds], body.shifts)]
    insts = evaluate.instances(request, spec)
    return [
        (sorted({cell for inst in insts for cell in evaluate.count_scope(request, spec, inst, c) if cell[1] >= 1}), c.shifts)
        for c in rule_counts(body)
    ]


def judge_schedules(case: dict | None, config: ShopConfig, expected: list, shop: dict | None = None) -> list[tuple[ScheduleRequest, dict]]:
    """판정 근무표: 무작위 K_RANDOM개(이월 포함) + 기대 규칙의 세기마다 세는 칸을 뒤집은 FLIPS_PER_COUNT개. 고정 시드."""
    shop = shop or _shop()
    period, holidays = _period(case, shop)
    rng = random.Random(SEED)
    codes = [s.code for s in config.shifts if s.active]
    ids = [n["id"] for n in shop["employees"]]
    base = {"config": config, "employees": shop["employees"], "period": period, "holidays": holidays, "input_version": 0}

    out = []
    for _ in range(K_RANDOM):
        carry = [{"employee_id": nid, "shifts": rng.choices(codes, k=CARRY_OVER_DAYS)} for nid in ids]
        assignments = {nid: rng.choices(codes, k=period.days) for nid in ids}
        out.append((ScheduleRequest.model_validate({**base, "carry_over": carry}), assignments))

    for i, spec in enumerate(expected):
        request, assignments = out[i % K_RANDOM]
        for cells, sel in _targets(request, spec):
            match = [c for c in codes if select.matches(config, c, sel)]
            other = [c for c in codes if c not in match]
            for mode, pool in (("all", match), ("all", other), ("half", match), ("half", other))[:FLIPS_PER_COUNT]:
                if cells and pool:
                    out.append((request, _with_cells(assignments, cells, pool, rng, mode)))
    return out


def _scope_people(request: ScheduleRequest, rule: Any) -> frozenset:
    """사람이 묶이지 않은 위반의 사람 묶음: 고르게는 고른 사람, 날·기간 범위는 세는 사람(who)."""
    body = rule.body
    if isinstance(body, Balance):
        return frozenset(select.people(request, body.people))
    return frozenset(n for c in rule_counts(body) for n in select.people(request, c.who or People()))


def _blamed(request: ScheduleRequest, assignments: dict, rule: Any, inst: Any) -> set[tuple[str, int]]:
    """위반을 만든 기간 안 칸: 어긴 then 비교의 넘친 쪽 세는 칸·모자란 쪽 세지 않은 칸 + when 비교의 세는 칸."""
    body = rule.body
    sides: list[tuple[Count, bool]] = []
    for c in cond_cmps(body.then):
        if evaluate.cmp_holds(request, assignments, rule, inst, c):
            continue
        left, right = evaluate.cmp_sides(request, assignments, rule, inst, c)
        sides.append((c.left, left > right))
        if isinstance(c.right, Count):
            sides.append((c.right, left < right))
    for c in cond_cmps(body.when):
        sides += [(c.left, True)] + ([(c.right, True)] if isinstance(c.right, Count) else [])
    return {
        (nid, d)
        for count, counted in sides
        for nid, d, code in evaluate.count_cells(request, assignments, rule, inst, count)
        if d >= 1 and select.matches(request.config, code, count.shifts) == counted
    }


def _violation_keys(request: ScheduleRequest, assignments: dict, spec: Any) -> frozenset:
    """근무표 하나의 위반 집합 {(사람 묶음, 날)}. 사람이 묶인 범위는 그 사람, 아니면 규칙이 세는 사람 전체로 본다."""
    if spec.type == "fixed_assignment":
        p = spec.params
        return frozenset() if assignments[p.employee_id][p.day - 1] == p.shift else frozenset({(frozenset({p.employee_id}), p.day)})
    if spec.type != "rule":
        raise ValueError(f"식이 아닌 제약 {spec.type}")
    everyone = _scope_people(request, spec)
    keys = set()
    for v in evaluate.evaluate_rule(request, assignments, spec):
        group = frozenset({v.instance.employee_id}) if v.instance.employee_id else everyone
        if isinstance(spec.body, Balance):
            keys.add((group, None))
            continue
        cells = _blamed(request, assignments, spec, v.instance)
        keys |= {(group, d) for _, d in cells} if cells else {(group, v.instance.days)}
    return frozenset(keys)


def _signature(spec: Any, schedules: list[tuple[ScheduleRequest, dict]]) -> Any:
    """근무표마다 위반 집합."""
    try:
        return tuple(_violation_keys(request, assignments, spec) for request, assignments in schedules)
    except (KeyError, StopIteration, ValueError):  # 판정 근무 형태에 없는 코드 등: 어떤 것과도 같지 않다
        return object()


def _judge_key(spec: Any, schedules: list) -> tuple:
    priority = getattr(spec, "priority", None) if spec.hardness == "soft" else None
    return (_signature(spec, schedules), spec.hardness, priority)


def score_constraints(
    expected: list, actual: list, case: dict | None = None, config: ShopConfig | None = None, shop: dict | None = None
) -> tuple[int, int, int]:
    """의미 기준 일대일 매칭(식 규칙 단위). (일치 수, 기대 수, 실제 수)."""
    config = config or judge_config([], shop=shop)
    exp_rules, act_rules = [_spec(c) for c in expected], [_spec(c) for c in actual]
    schedules = judge_schedules(case, config, exp_rules, shop)
    e = Counter(_judge_key(s, schedules) for s in exp_rules)
    a = Counter(_judge_key(s, schedules) for s in act_rules)
    return sum((e & a).values()), len(exp_rules), len(act_rules)


def _change_key(ch: dict | ShiftChange) -> tuple:
    shift = (ch if isinstance(ch, ShiftChange) else ShiftChange.model_validate(ch)).shift
    return (shift.code, shift.hours, tuple(sorted(shift.parts)), shift.start, shift.end)


def score_config_changes(expected: list, actual: list) -> tuple[int, int, int]:
    """근무 형태 변경: 코드·hours·parts·시각이 같으면 일치."""
    e, a = Counter(map(_change_key, expected)), Counter(map(_change_key, actual))
    return sum((e & a).values()), len(expected), len(actual)


# --- 데이터셋 검증 ---


def _expected_input_hardness(constraints: list[ConstraintSpec]) -> Hardness | None:
    """종류가 강도를 정하는 규칙을 빼고 기대 규칙에서 입력 토글 값을 찾는다."""
    hardnesses: set[Hardness] = set()
    for spec in constraints:
        if spec.type == "fixed_assignment" or isinstance(spec.body, Balance):
            continue
        body = spec.body
        each, then = body.for_each, body.then
        if (
            each.per == "person"
            and len(each.people.ids or []) == 1
            and each.days != Days()
            and body.when is None
            and isinstance(then, Cmp)
            and then.left.measure == "count"
            and then.left.who is None
            and then.left.days == Days()
            and then.left.offset is None
        ):
            amount = spec.values[then.right.value].value if isinstance(then.right, ValueRef) else then.right
            shifts = then.left.shifts
            if shifts.not_in == [OFF_CODE] and then.op == "le" and amount == 0:
                continue  # 휴가
            if len(shifts.in_ or []) == 1:
                if then.op == "ge" and isinstance(amount, float) and amount > 0:
                    continue  # 고정 또는 희망
                if then.op == "le" and amount == 0 and spec.hardness == "soft":
                    continue  # 기피
        hardnesses.add(spec.hardness)
    if len(hardnesses) > 1:
        raise ValueError("입력 강도가 섞여 있어요")
    return next(iter(hardnesses), None)


def _people_selectors(spec: Any) -> list[People]:
    if spec.type != "rule":
        return []
    body = spec.body
    if isinstance(body, Balance):
        return [body.people]
    return [body.for_each.people] + [c.who for c in rule_counts(body) if c.who is not None]


def validate_dataset(cases: list[dict], shop: dict | None = None) -> list[str]:
    shop = shop or _shop()
    known_tags = _known_tags(shop)
    errors: list[str] = []
    ids = [c.get("id") for c in cases]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups:
        errors.append(f"id 중복: {dups}")

    for c in cases:
        cid = c.get("id")
        expected = c.get("expected", {})
        status = expected.get("status")
        constraints = expected.get("constraints", [])
        changes = expected.get("config_changes", [])
        hardness = c.get("hardness", "hard")
        valid_hardness = hardness in ("hard", "soft")
        if not valid_hardness:
            errors.append(f"{cid}: hardness 값 {hardness!r}")
        if c.get("set") not in SETS:
            errors.append(f"{cid}: set 값 {c.get('set')!r}")
        if status not in STATUSES:
            errors.append(f"{cid}: status 값 {status!r}")
        if c.get("scope") not in SCOPES:
            errors.append(f"{cid}: scope 값 {c.get('scope')!r}")
        try:
            date.fromisoformat(c.get("today", ""))
        except (TypeError, ValueError):
            errors.append(f"{cid}: today 형식 {c.get('today')!r}")
        if not c.get("text"):
            errors.append(f"{cid}: text 없음")
        if status == "ok" and not constraints and not changes:
            errors.append(f"{cid}: ok인데 constraints와 config_changes가 비었음")
        if status in ("clarify", "unsupported") and (constraints or changes):
            errors.append(f"{cid}: {status}인데 constraints나 config_changes가 있음")
        bad_types = [x.get("type") for x in constraints if x.get("type") not in EXPECTED_TYPES]
        if bad_types:
            errors.append(f"{cid}: 식 규칙이 아닌 type {bad_types}")
            continue

        try:
            config, change_errors = _apply_changes(_base_config(shop), changes)
            errors += [f"{cid}: {e}" for e in change_errors]
            specs = [{**_FILLER, **x, "id": f"{cid}-{i}", "scope": c.get("scope")} for i, x in enumerate(constraints)]
            req = ScheduleRequest.model_validate(
                {
                    "config": config,
                    "employees": shop["employees"],
                    "period": c.get("period", shop["period"]),
                    "holidays": c.get("holidays", shop["holidays"]),
                    "constraints": specs,
                    "input_version": 0,
                }
            )
        except ValidationError as e:
            msgs = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors(include_input=False))
            errors.append(f"{cid}: {msgs}")
            continue
        try:
            expected_hardness = _expected_input_hardness(req.constraints)
        except ValueError as e:
            errors.append(f"{cid}: {e}")
        else:
            if valid_hardness and expected_hardness is not None and hardness != expected_hardness:
                errors.append(f"{cid}: hardness 값 {hardness!r}이 기대 입력 강도 {expected_hardness!r}와 달라요")
        for spec in req.constraints:
            tags = {t for sel in _people_selectors(spec) for t in (*(sel.tags or []), *sel.exclude_tags)}
            if tags - known_tags:
                errors.append(f"{cid}: eval 매장에 없는 태그 {sorted(tags - known_tags)}")
    return errors


def reference_texts() -> list[str]:
    """프롬프트를 고칠 때 본 문장: 프롬프트 예시와 dev 케이스."""
    from backend.llm.prompts import TYPED_EXAMPLE_TEXTS

    examples = [text for text, _ in (*TRANSLATE_EXAMPLES, *TIME_WINDOW_EXAMPLES)]
    return examples + TYPED_EXAMPLE_TEXTS + [c["text"] for c in load_dataset(DATASET)]


def core_errors(cases: list[dict]) -> list[str]:
    """test 케이스는 유형(group)과 왜 시험하는지(why)가 있어야 한다."""
    errors = []
    for c in cases:
        if c.get("group") not in GROUPS:
            errors.append(f"{c.get('id')}: group 값 {c.get('group')!r}")
        if not c.get("why"):
            errors.append(f"{c.get('id')}: why 없음")
    return errors


def leak_errors(cases: list[dict], references: list[str]) -> list[str]:
    """references와 LEAK_SIMILARITY 이상 닮은 케이스."""
    errors = []
    for c in cases:
        ratio, ref = max(((difflib.SequenceMatcher(None, c["text"], r).ratio(), r) for r in references), default=(0.0, ""))
        if ratio >= LEAK_SIMILARITY:
            errors.append(f"{c['id']}: 본 문장과 닮음 {ratio:.2f} {ref!r}")
    return errors


# --- 실행 ---


class _MeteredClient:
    def __init__(self, inner: LLMClient):
        self.inner = inner
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def call_tool(self, *, system: str, messages: list[dict], tool: dict) -> ToolCallResult:
        self.calls += 1
        result = self.inner.call_tool(system=system, messages=messages, tool=tool)
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        return result


@dataclass
class CaseResult:
    id: str
    text: str
    expected: dict
    status: str | None  # 예외면 None
    actual: list[dict]  # 식 규칙(id·scope·source_text·enabled·weight 제외)
    detail: str | None  # clarify 질문, unsupported 이유
    error: str | None
    retries: int
    latency_s: float
    input_tokens: int
    output_tokens: int
    tp: int  # 제약 + 근무 형태 변경
    n_expected: int
    n_actual: int
    exact: bool
    set: str = "basic"
    actual_changes: list[dict] = field(default_factory=list)  # 실제 근무 형태 변경(ShiftDef)
    group: str | None = None  # test 케이스의 유형(GROUPS)


def _request(case: dict, shop: dict) -> TranslateRequest:
    return TranslateRequest(
        text=case["text"],
        scope=case["scope"],
        hardness=case.get("hardness", "hard"),
        context=TranslateContext(
            config=shop["config"],
            employees=[Employee(**n) for n in shop["employees"]],
            period=Period(**case.get("period", shop["period"])),
            holidays=case.get("holidays", shop["holidays"]),
            today=date.fromisoformat(case["today"]),
        ),
        input_version=0,
    )


def run_case(case: dict, client: LLMClient, shop: dict) -> CaseResult:
    metered = _MeteredClient(client)
    expected = case["expected"]
    exp_constraints = expected.get("constraints", [])
    exp_changes = expected.get("config_changes", [])
    status, actual, changes, detail, error = None, [], [], None, None
    start = time.perf_counter()
    try:
        res = translate(_request(case, shop), metered)
        status = res.status
        if status == "ok":
            actual, changes = res.constraints, res.config_changes
        else:
            detail = res.question if status == "clarify" else res.reason
    except LLMConfigError:
        raise
    except Exception as e:  # noqa: BLE001 — 케이스 하나의 실패로 전체를 멈추지 않는다
        error = f"{type(e).__name__}: {e}"
    latency = time.perf_counter() - start

    config = judge_config(exp_changes, changes, shop)
    tp, n_exp, n_act = score_constraints(exp_constraints, actual, case, config, shop)
    ctp, cn_exp, cn_act = score_config_changes(exp_changes, changes)
    tp, n_exp, n_act = tp + ctp, n_exp + cn_exp, n_act + cn_act
    exact = status == expected["status"] and tp == n_exp == n_act
    return CaseResult(
        id=case["id"],
        text=case["text"],
        expected=expected,
        status=status,
        actual=[_dump(c) for c in actual],
        detail=detail,
        error=error,
        retries=max(metered.calls - 1, 0),
        latency_s=latency,
        input_tokens=metered.input_tokens,
        output_tokens=metered.output_tokens,
        tp=tp,
        n_expected=n_exp,
        n_actual=n_act,
        exact=exact,
        set=case.get("set", "basic"),
        actual_changes=[ch.shift.model_dump(mode="json") for ch in changes],
        group=case.get("group"),
    )


def run_cases(cases: list[dict], client: LLMClient, progress: bool = False, shop: dict | None = None) -> list[CaseResult]:
    shop = shop or _shop()
    results = []
    for i, case in enumerate(cases, 1):
        r = run_case(case, client, shop)
        results.append(r)
        if progress:
            mark = "OK" if r.exact else "FAIL"
            print(f"[{i}/{len(cases)}] {r.id} {mark} ({r.latency_s:.1f}s)", file=sys.stderr)
    return results


# --- 집계 ---


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(math.ceil(0.95 * len(ordered)) - 1, 0)]


def _status_accuracy(results: list[CaseResult], status: str) -> float | None:
    subset = [r for r in results if r.expected["status"] == status]
    return _ratio(sum(r.status == status for r in subset), len(subset))


def aggregate(results: list[CaseResult]) -> dict[str, Any]:
    n = len(results)
    tp = sum(r.tp for r in results)
    precision = _ratio(tp, sum(r.n_actual for r in results))
    recall = _ratio(tp, sum(r.n_expected for r in results))
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else 0.0
    latencies = [r.latency_s for r in results]
    return {
        "cases": n,
        "schema_valid_rate": _ratio(sum(r.error is None for r in results), n),
        "status_accuracy": _ratio(sum(r.status == r.expected["status"] for r in results), n),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "exact_match_rate": _ratio(sum(r.exact for r in results), n),
        "clarify_accuracy": _status_accuracy(results, "clarify"),
        "unsupported_accuracy": _status_accuracy(results, "unsupported"),
        "avg_retries": _ratio(sum(r.retries for r in results), n),
        "latency_avg_s": sum(latencies) / n if n else None,
        "latency_p95_s": _p95(latencies) if n else None,
        "input_tokens": sum(r.input_tokens for r in results),
        "output_tokens": sum(r.output_tokens for r in results),
    }


def aggregate_by_set(results: list[CaseResult]) -> dict[str, dict[str, Any]]:
    return {s: aggregate([r for r in results if r.set == s]) for s in SETS if any(r.set == s for r in results)}


def aggregate_by_group(results: list[CaseResult]) -> dict[str, dict[str, Any]]:
    return {g: aggregate([r for r in results if r.group == g]) for g in GROUPS if any(r.group == g for r in results)}


def exact_spread(runs: list[list[CaseResult]]) -> dict[str, tuple[float, float]]:
    """반복 실행마다 완전 일치율의 (최소, 최대). 전체와 묶음별."""
    rates: dict[str, list[float]] = {"전체": []}
    for results in runs:
        rates["전체"].append(aggregate(results)["exact_match_rate"])
        for s, m in aggregate_by_set(results).items():
            rates.setdefault(s, []).append(m["exact_match_rate"])
    return {k: (min(v), max(v)) for k, v in rates.items()}


def gate_failures(metrics: dict, by_set: dict[str, dict], targets: dict[str, float] = GATE_EXACT) -> list[str]:
    """합격 기준 미달 항목. 비어 있으면 합격. targets는 묶음별 기준."""
    out = []
    total = metrics["exact_match_rate"]
    if (total or 0) < GATE_TOTAL_EXACT:
        out.append(f"전체 완전 일치율 {_pct(total)} < {GATE_TOTAL_EXACT:.0%}")
    for s, target in targets.items():
        rate = by_set.get(s, {}).get("exact_match_rate")
        if rate is None or rate < target:
            out.append(f"{s} 완전 일치율 {_pct(rate)} < {target:.0%}")
    return out


def _gate_criteria(targets: dict[str, float] = GATE_EXACT) -> str:
    return " · ".join([f"전체 ≥ {GATE_TOTAL_EXACT:.0%}"] + [f"{s} ≥ {t:.0%}" for s, t in targets.items()])


def _verdict(metrics: dict, by_set: dict[str, dict], targets: dict[str, float] = GATE_EXACT) -> str:
    return "불합격" if gate_failures(metrics, by_set, targets) else "합격"


def gate_report(metrics: dict, by_set: dict[str, dict], targets: dict[str, float] = GATE_EXACT) -> list[str]:
    """묶음별 정확도와 합격 여부(터미널 출력)."""
    rates = ", ".join(f"{s} {_pct(m['exact_match_rate'])} ({m['cases']}개)" for s, m in by_set.items())
    return [
        f"묶음별 완전 일치: {rates}",
        f"전체 완전 일치: {_pct(metrics['exact_match_rate'])}, 스키마 유효율: {_pct(metrics['schema_valid_rate'])}",
        f"합격 기준: {_gate_criteria(targets)} → {_verdict(metrics, by_set, targets)}",
        *[f"미달: {f}" for f in gate_failures(metrics, by_set, targets)],
    ]


# --- 결과 파일 ---

_LABELS = [
    ("cases", "케이스 수", "{}"),
    ("schema_valid_rate", "스키마 유효율", "{:.1%}"),
    ("status_accuracy", "status 정확도", "{:.1%}"),
    ("precision", "제약 precision", "{:.1%}"),
    ("recall", "제약 recall", "{:.1%}"),
    ("f1", "제약 F1", "{:.1%}"),
    ("exact_match_rate", "케이스 완전 일치율", "{:.1%}"),
    ("clarify_accuracy", "clarify 정확도", "{:.1%}"),
    ("unsupported_accuracy", "unsupported 정확도", "{:.1%}"),
    ("avg_retries", "평균 재시도 횟수", "{:.2f}"),
    ("latency_avg_s", "평균 지연(초)", "{:.2f}"),
    ("latency_p95_s", "p95 지연(초)", "{:.2f}"),
    ("input_tokens", "입력 토큰 합계", "{:,}"),
    ("output_tokens", "출력 토큰 합계", "{:,}"),
]


def _cell(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text.replace("|", "\\|").replace("\n", " ")


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v:.1%}"


HISTORY = "## 실행 이력"
_HISTORY_HEAD = [
    "| 실행 시각 | 모델 | 케이스 | " + " | ".join(SETS) + " | 전체 | 스키마 유효율 | 합격 |",
    "|" + "---|" * (len(SETS) + 6),
]


def _history_rows(path: Path) -> list[str]:
    """지난 결과 파일의 실행 이력 행. 묶음이 달라 열이 맞지 않는 옛 행은 옮기지 않는다."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    if HISTORY not in text:
        return []
    section = text.split(HISTORY, 1)[1].split("\n## ", 1)[0]
    columns = _HISTORY_HEAD[0].count("|")
    return [line for line in section.splitlines() if line.startswith("| ") and not line.startswith("| 실행 시각") and line.count("|") == columns]


def write_results(
    path: Path,
    metrics: dict,
    results: list[CaseResult],
    model: str,
    by_set: dict | None = None,
    dataset: str = "eval/dataset.jsonl",
    repeat: int = 1,
    spread: dict[str, tuple[float, float]] | None = None,
    targets: dict[str, float] = GATE_EXACT,
) -> None:
    """results는 반복 실행을 모두 이은 목록이다. 지표는 그 평균, spread는 실행마다의 (최소, 최대)."""
    by_set = by_set if by_set is not None else aggregate_by_set(results)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    verdict = _verdict(metrics, by_set, targets)
    n_cases = metrics["cases"] // repeat
    cases_cell = f"{n_cases}×{repeat}" if repeat > 1 else str(n_cases)

    def rate(key: str, m: dict) -> str:
        text = _pct(m["exact_match_rate"])
        if spread and key in spread:
            lo, hi = spread[key]
            text += f" ({lo * 100:.1f}~{hi:.1%})"
        return text

    row = (
        f"| {now} | `{model}` | {cases_cell} | "
        + " | ".join(_pct(by_set[s]["exact_match_rate"]) if s in by_set else "-" for s in SETS)
        + f" | {_pct(metrics['exact_match_rate'])} | {_pct(metrics['schema_valid_rate'])} | {verdict} |"
    )
    history = _history_rows(path) + [row]
    lines = [
        "# 번역 eval 결과",
        "",
        f"- 실행 시각: {now}",
        f"- 모델: `{model}`",
        "- 규칙 강도는 입력 토글 값으로 주어집니다. 강도를 LLM이 추측하던 이전 결과와 점수를 직접 비교하지 않습니다.",
        f"- 데이터셋: `{dataset}` ({n_cases}개)",
        *([f"- 반복: {repeat}회 (완전 일치율은 평균, 괄호는 최소~최대)"] if repeat > 1 else []),
        f"- 판정: 의미 기준(무작위 근무표 {K_RANDOM}개 + 기대 규칙의 세기마다 세는 칸을 뒤집은 근무표 {FLIPS_PER_COUNT}개, 시드 {SEED}, "
        "위반은 evaluate.evaluate_rule)",
        "",
        f"- 합격 기준: {_gate_criteria(targets)} → **{verdict}**",
        *[f"- 미달: {f}" for f in gate_failures(metrics, by_set, targets)],
        "",
    ]
    by_group = aggregate_by_group(results)
    if by_group:
        lines += ["## 유형별 정확도", "", "| 유형 | 케이스 | 완전 일치율 | status 정확도 | 제약 F1 |", "|---|---|---|---|---|"]
        for g, m in by_group.items():
            lines.append(f"| {GROUPS[g]} | {m['cases'] // repeat} | {_pct(m['exact_match_rate'])} | {_pct(m['status_accuracy'])} | {_pct(m['f1'])} |")
        lines.append("")
    lines += [
        "## 묶음별 정확도",
        "",
        "| 묶음 | 케이스 | 완전 일치율 | 목표 | status 정확도 | 제약 F1 | 스키마 유효율 |",
        "|---|---|---|---|---|---|---|",
    ]
    for s, m in by_set.items():
        target = f"≥ {targets[s]:.0%}" if s in targets else "-"
        lines.append(
            f"| {s} | {m['cases'] // repeat} | {rate(s, m)} | {target} | {_pct(m['status_accuracy'])} "
            f"| {_pct(m['f1'])} | {_pct(m['schema_valid_rate'])} |"
        )
    lines.append(f"| 전체 | {n_cases} | {rate('전체', metrics)} | ≥ {GATE_TOTAL_EXACT:.0%} | {_pct(metrics['status_accuracy'])} "
                 f"| {_pct(metrics['f1'])} | {_pct(metrics['schema_valid_rate'])} |")
    lines += ["", "## 전체 지표", "", "| 지표 | 값 |", "|---|---|"]
    for key, label, fmt in _LABELS:
        value = metrics[key]
        lines.append(f"| {label} | {'-' if value is None else fmt.format(value)} |")

    fail_counts = Counter(r.id for r in results if not r.exact)
    failures = list({r.id: r for r in reversed(results) if not r.exact}.values())[::-1]  # 케이스마다 처음 실패한 결과
    lines += ["", f"## 실패 케이스 ({len(failures)}개)", ""]
    if failures:
        if repeat > 1:
            lines += ["| id | set | 실패 | 입력 | 기대값 | 실제값 |", "|---|---|---|---|---|---|"]
        else:
            lines += ["| id | set | 입력 | 기대값 | 실제값 |", "|---|---|---|---|---|"]
        for r in failures:
            expected = r.expected["status"]
            if expected == "ok":
                expected = f"ok {_cell(r.expected.get('constraints', []))}"
                if r.expected.get("config_changes"):
                    expected += f" 설정 {_cell(r.expected['config_changes'])}"
            if r.error:
                actual = f"오류 {r.error}"
            elif r.status == "ok":
                actual = f"ok {_cell(r.actual)}"
                if r.actual_changes:
                    actual += f" 설정 {_cell(r.actual_changes)}"
            else:
                actual = f"{r.status}: {r.detail}"
            count = f" {fail_counts[r.id]}/{repeat} |" if repeat > 1 else ""
            lines.append(f"| {r.id} | {r.set} |{count} {_cell(r.text)} | {_cell(expected)} | {_cell(actual)} |")
    else:
        lines.append("없음")
    lines += ["", HISTORY, "", *_HISTORY_HEAD, *history]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- CLI ---


def _select(cases: list[dict], ids: str | None, limit: int | None) -> list[dict]:
    if ids:
        wanted = {i.strip() for i in ids.split(",") if i.strip()}
        cases = [c for c in cases if c["id"] in wanted]
    return cases[:limit] if limit is not None else cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LLM 번역 정확도 eval")
    parser.add_argument("--split", choices=sorted(SPLITS), default="dev", help="dev(조정용) 또는 test(평가용)")
    parser.add_argument("--repeat", type=int, default=1, help="N번 돌려 평균으로 판정")
    parser.add_argument("--dry-run", action="store_true", help="API를 호출하지 않고 데이터셋만 검증")
    parser.add_argument("--gate", action="store_true", help="불합격이면 exit 1")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--ids", help="쉼표로 구분한 케이스 id")
    args = parser.parse_args(argv)

    split = SPLITS[args.split]
    shop = _shop(split.shop)
    cases = load_dataset(split.dataset)
    errors = validate_dataset(cases, shop)
    if args.split == "test":
        errors += core_errors(cases) + leak_errors(cases, reference_texts())
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        return 1
    cases = _select(cases, args.ids, args.limit)

    if args.dry_run:
        statuses = Counter(c["expected"]["status"] for c in cases)
        sets = Counter(c["set"] for c in cases)
        print(f"dry-run 통과: {len(cases)}개 케이스 {dict(sets)} {dict(statuses)}")
        return 0

    load_local_env(str(ROOT / ".env.local"))
    try:
        client = create_llm_client()
        runs = [run_cases(cases, client, progress=True, shop=shop) for _ in range(args.repeat)]
    except LLMConfigError as e:
        print(f"설정 오류: {e}", file=sys.stderr)
        return 2

    results = [r for rs in runs for r in rs]
    metrics = aggregate(results)
    by_set = aggregate_by_set(results)
    dataset = os.path.relpath(split.dataset, ROOT)
    write_results(split.results, metrics, results, model=client.model, by_set=by_set, dataset=dataset, repeat=args.repeat,
                  spread=exact_spread(runs) if args.repeat > 1 else None, targets=split.set_targets)
    print(f"결과: {os.path.relpath(split.results, ROOT)}")
    print("\n".join(gate_report(metrics, by_set, split.set_targets)))
    return 1 if args.gate and gate_failures(metrics, by_set, split.set_targets) else 0


if __name__ == "__main__":
    sys.exit(main())
