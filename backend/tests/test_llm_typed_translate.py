"""종류 기반 번역과 식 번역 예비 경로를 가짜 클라이언트로 확인한다."""

import logging

import pytest

from backend.domain.constants import LLM_MAX_RETRIES
from backend.domain.models import Rule, TranslateClarify, TranslateOk, TranslateUnsupported
from backend.llm.client import LLMInvalidOutputError
from backend.llm.prompts import TRANSLATE_TOOL, TYPED_SYSTEM, TYPED_TOOL, TypedOutput
from backend.llm.translator import translate
from backend.rule_types import TypeContext, to_rule_drafts
from backend.tests.test_llm_translator import CROSS, FakeClient, ok, request


STAFFING = {
    "type": "staffing", "source_text": "e01와 함께 일할 평일 오픈 2명",
    "days": {"kind": "weekday"}, "shifts": {"in": ["A"]}, "amount": {"min": 2},
}
LEAVE = {
    "type": "cell_request", "source_text": "e01 12월 1일 휴가",
    "employee": "e01", "days": {"dates": ["2026-12-01"]}, "kind": "leave",
}
RETRY_CALLS = 1 + LLM_MAX_RETRIES


def test_staffing_uses_registry_and_restores_source_text(caplog):
    req = request("이영희와 함께 일할 평일 오픈 2명", scope="shop", hardness="soft")
    payload = {"items": [STAFFING]}
    client = FakeClient(ok(payload))
    with caplog.at_level(logging.INFO, logger="backend.llm.translator"):
        result = translate(req, client)

    assert isinstance(result, TranslateOk) and result.input_version == req.input_version
    (rule,) = result.constraints
    assert rule.id and rule.scope == "shop" and rule.enabled
    assert rule.source_text == req.text
    context = TypeContext(req.context.config, req.context.period, req.context.holidays, hardness=req.hardness)
    (item,) = TypedOutput.model_validate(payload).items
    (draft,) = to_rule_drafts(item, context)
    expected = Rule.model_validate(draft | {"type": "rule", "id": rule.id, "scope": "shop"})
    assert rule.body == expected.body and rule.values == expected.values
    assert (rule.hardness, rule.priority) == ("soft", "normal")
    (call,) = client.calls
    assert call["tool"] == TYPED_TOOL and call["system"] == TYPED_SYSTEM
    message = call["messages"][0]["content"]
    assert STAFFING["source_text"] in message and "이영희" not in message
    assert caplog.messages == ["translate path=typed types=staffing"]


def test_multiple_items_can_use_added_shift():
    peak = {"code": "P", "name": "피크", "hours": 3, "start": "11:00", "end": "14:00"}
    limit = {
        "type": "personal_limit", "source_text": "피크는 주 2회까지",
        "unit": "week", "shifts": {"in": ["P"]}, "amount": {"max": 2},
    }
    window = {
        "type": "time_window_staffing", "source_text": "피크 시간에 한 명",
        "start": "11:00", "end": "12:00", "amount": {"min": 1},
    }
    client = FakeClient(ok({"items": [limit, window], "config_changes": [{"action": "add", "shift": peak}]}))
    result = translate(request("피크 추가, 주 2회까지. 11시~12시에 최소 한 명"), client)

    assert isinstance(result, TranslateOk)
    personal, daily = result.constraints
    assert personal.body.then.left.shifts.in_ == ["P"]
    assert set(daily.body.then.left.shifts.in_) == {"A", "P"}
    assert result.config_changes[0].shift.code == "P"
    assert len(client.calls) == 1


def test_calendar_date_resolves_across_month_boundary_and_leave_is_hard():
    client = FakeClient(ok({"items": [LEAVE]}))
    result = translate(request("이영희 12월 1일 휴가", period=CROSS, hardness="soft"), client)

    assert isinstance(result, TranslateOk)
    (rule,) = result.constraints
    assert rule.body.for_each.days.days == [9]
    assert rule.hardness == "hard"


@pytest.mark.parametrize(("item", "question"), [
    (LEAVE | {"days": {"dates": ["2026-12-07"]}}, "12/7은 이번 근무표 기간"),
    (LEAVE | {"days": {"dates": 1}}, "날짜를 이해하지 못했어요"),
    (LEAVE | {"days": {"dates": {"2026-12-01": True}}}, "날짜를 이해하지 못했어요"),
    ({
        "type": "time_window_staffing", "source_text": "06~07시 한 명",
        "start": "06:00", "end": "07:00", "amount": {"min": 1},
    }, "06:00~07:00에는 일하는 근무조가 없어요"),
    (STAFFING | {"who": {"ids": ["e99"]}}, "명단에 없는 직원(e99)"),
    (STAFFING | {"who": {"tags": ["매니저"]}}, "명단에 없는 직급(매니저)"),
    (STAFFING | {"shifts": {"in": ["Z"]}}, "근무 형태에 없는 근무(Z)"),
])
def test_domain_errors_retry_and_then_clarify(item, question):
    client = FakeClient(*([ok({"items": [item]})] * RETRY_CALLS))
    result = translate(request("조건을 넣어 주세요", period=CROSS), client)

    assert isinstance(result, TranslateClarify) and question in result.question
    assert [call["tool"] for call in client.calls] == [TYPED_TOOL] * RETRY_CALLS
    messages = client.calls[-1]["messages"]
    assert messages[-2]["content"].startswith("이전 제출: ")
    assert "이전 제출에 오류가 있습니다" in messages[-1]["content"]
    assert TYPED_TOOL["name"] in messages[-1]["content"]


def test_no_fit_calls_expression_tool(caplog):
    draft = {
        "body": {"kind": "require", "for_each": {"per": "day"},
                 "then": {"left": {"shifts": {"in": ["A"]}}, "op": "ge", "right": 2}},
        "source_text": "평일 오픈 2명",
    }
    client = FakeClient(ok({"no_fit": True}), ok({"rules": [draft]}))
    with caplog.at_level(logging.INFO, logger="backend.llm.translator"):
        result = translate(request("평일 오픈 2명", hardness="soft"), client)

    assert isinstance(result, TranslateOk)
    assert result.constraints[0].source_text == "평일 오픈 2명"
    assert result.constraints[0].hardness == "soft"
    assert [call["tool"] for call in client.calls] == [TYPED_TOOL, TRANSLATE_TOOL]
    assert caplog.messages == ["translate path=fallback"]


def test_no_fit_after_retries_spends_only_one_expression_call():
    bad = ok({"items": [{"type": "unknown"}]})
    client = FakeClient(bad, bad, ok({"no_fit": True}), bad)

    with pytest.raises(LLMInvalidOutputError):
        translate(request("조건"), client)
    assert [call["tool"] for call in client.calls] == [TYPED_TOOL] * RETRY_CALLS + [TRANSLATE_TOOL]


@pytest.mark.parametrize("response", [
    ok({"items": [{"type": "unknown"}]}),
    ok(None),
    ok({"no_fit": True}, stop_reason="max_tokens"),
])
def test_invalid_typed_output_never_falls_back(response):
    client = FakeClient(*([response] * RETRY_CALLS))

    with pytest.raises(LLMInvalidOutputError):
        translate(request("조건"), client)
    assert [call["tool"] for call in client.calls] == [TYPED_TOOL] * RETRY_CALLS


@pytest.mark.parametrize(("payload", "expected"), [
    ({"clarification_question": "e01와 근무하는 날인가요?"}, TranslateClarify(
        status="clarify", input_version=7, question="이영희와 근무하는 날인가요?",
    )),
    ({"unsupported_reason": "e01의 교육 시간은 지원하지 않아요."}, TranslateUnsupported(
        status="unsupported", input_version=7, reason="이영희의 교육 시간은 지원하지 않아요.",
    )),
    ({}, TranslateClarify(status="clarify", input_version=7, question="어떤 규칙인지 조금 더 구체적으로 알려 주세요.")),
])
def test_typed_terminal_responses(payload, expected):
    client = FakeClient(ok(payload))
    assert translate(request("이영희 조건"), client) == expected
    assert len(client.calls) == 1


def test_balance_uses_rule_defaults():
    client = FakeClient(ok({"items": [{"type": "balance", "source_text": "마감은 고르게", "shifts": {"in": ["C"]}}]}))
    result = translate(request("마감은 고르게"), client)
    assert isinstance(result, TranslateOk)
    (rule,) = result.constraints
    assert (rule.hardness, rule.priority) == ("soft", "low")
