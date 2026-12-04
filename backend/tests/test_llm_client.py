"""UpstageClient 요청 모양·응답 변환·예외 매핑과 LLM_PROVIDER로 클라이언트 고르기. 네트워크를 쓰지 않는다."""

import json
from types import SimpleNamespace

import httpx2
import openai
import pytest

from backend.domain import constants
from backend.llm.client import (
    AnthropicClient,
    LLMConfigError,
    LLMUnavailableError,
    UpstageClient,
    create_llm_client,
)
from backend.llm.prompts import TRANSLATE_TOOL

REQ = httpx2.Request("POST", "https://api.upstage.ai/v1/chat/completions")


def status_error(cls, code: int):
    return cls("error", response=httpx2.Response(code, request=REQ), body=None)


@pytest.fixture
def upstage(monkeypatch):
    monkeypatch.setenv("UPSTAGE_API_KEY", "up-test-secret")
    monkeypatch.delenv("UPSTAGE_MODEL", raising=False)
    return UpstageClient()


def completion(tool_calls, finish_reason="tool_calls", usage=(11, 22)):
    message = SimpleNamespace(content=None, tool_calls=tool_calls)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        usage=SimpleNamespace(prompt_tokens=usage[0], completion_tokens=usage[1]) if usage else None,
    )


def tool_call(name: str, arguments: str):
    return SimpleNamespace(type="function", function=SimpleNamespace(name=name, arguments=arguments))


def respond(client: UpstageClient, monkeypatch, response, seen: dict | None = None) -> None:
    def create(**kwargs):
        if seen is not None:
            seen.update(kwargs)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(client._client.chat.completions, "create", create)


def call(client: UpstageClient):
    return client.call_tool(system="sys", messages=[{"role": "user", "content": "x"}], tool=TRANSLATE_TOOL)


# --- 설정 ---


def test_missing_key_config_error(monkeypatch):
    monkeypatch.delenv("UPSTAGE_API_KEY", raising=False)
    with pytest.raises(LLMConfigError):
        UpstageClient()


def test_model_from_env(monkeypatch):
    monkeypatch.setenv("UPSTAGE_API_KEY", "up-test-secret")
    monkeypatch.setenv("UPSTAGE_MODEL", "solar-x")
    assert UpstageClient().model == "solar-x"
    monkeypatch.delenv("UPSTAGE_MODEL")
    assert UpstageClient().model == constants.DEFAULT_UPSTAGE_MODEL


def test_base_url(upstage):
    assert str(upstage._client.base_url).rstrip("/") == constants.UPSTAGE_BASE_URL


# --- 요청 모양 ---


def test_request_shape(upstage, monkeypatch):
    seen: dict = {}
    respond(upstage, monkeypatch, completion([tool_call(TRANSLATE_TOOL["name"], "{}")]), seen)
    call(upstage)
    assert seen["model"] == constants.DEFAULT_UPSTAGE_MODEL
    assert seen["max_tokens"] == constants.LLM_MAX_TOKENS
    assert seen["reasoning_effort"] == constants.LLM_EFFORT
    assert seen["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "x"}]
    assert seen["tools"] == [
        {
            "type": "function",
            "function": {
                "name": TRANSLATE_TOOL["name"],
                "description": TRANSLATE_TOOL["description"],
                "parameters": TRANSLATE_TOOL["input_schema"],
            },
        }
    ]
    assert seen["tool_choice"] == {"type": "function", "function": {"name": TRANSLATE_TOOL["name"]}}
    assert seen["parallel_tool_calls"] is False


# --- 응답 변환 ---


def test_parses_tool_arguments(upstage, monkeypatch):
    args = {"rules": [], "config_changes": []}
    respond(upstage, monkeypatch, completion([tool_call(TRANSLATE_TOOL["name"], json.dumps(args))]))
    result = call(upstage)
    assert result.tool_input == args
    assert result.stop_reason == "tool_calls"
    assert (result.input_tokens, result.output_tokens) == (11, 22)


@pytest.mark.parametrize(
    "tool_calls",
    [
        None,
        [tool_call("other_tool", "{}")],
        [tool_call(TRANSLATE_TOOL["name"], "{not json")],
        [tool_call(TRANSLATE_TOOL["name"], "[1, 2]")],
    ],
)
def test_missing_or_bad_tool_call_is_none(upstage, monkeypatch, tool_calls):
    respond(upstage, monkeypatch, completion(tool_calls, finish_reason="stop"))
    assert call(upstage).tool_input is None


def test_length_maps_to_max_tokens(upstage, monkeypatch):
    respond(upstage, monkeypatch, completion(None, finish_reason="length"))
    assert call(upstage).stop_reason == "max_tokens"


def test_missing_usage_counts_zero(upstage, monkeypatch):
    respond(upstage, monkeypatch, completion(None, usage=None))
    result = call(upstage)
    assert (result.input_tokens, result.output_tokens) == (0, 0)


# --- 예외 매핑 ---


@pytest.mark.parametrize("cls,code", [(openai.AuthenticationError, 401), (openai.PermissionDeniedError, 403)])
def test_auth_error_maps_to_config(upstage, monkeypatch, cls, code):
    respond(upstage, monkeypatch, status_error(cls, code))
    with pytest.raises(LLMConfigError) as exc:
        call(upstage)
    assert "up-test-secret" not in str(exc.value)


@pytest.mark.parametrize(
    "exc",
    [
        status_error(openai.RateLimitError, 429),
        status_error(openai.InternalServerError, 500),
        openai.APITimeoutError(request=REQ),
        openai.APIConnectionError(request=REQ),
    ],
)
def test_unavailable_errors(upstage, monkeypatch, exc):
    respond(upstage, monkeypatch, exc)
    with pytest.raises(LLMUnavailableError) as err:
        call(upstage)
    assert "up-test-secret" not in str(err.value)


def test_other_status_error_propagates(upstage, monkeypatch):
    respond(upstage, monkeypatch, status_error(openai.BadRequestError, 400))
    with pytest.raises(openai.BadRequestError):
        call(upstage)


# --- 공급자 고르기 ---


def test_provider_default_is_anthropic(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret")
    assert isinstance(create_llm_client(), AnthropicClient)


def test_provider_upstage(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "upstage")
    monkeypatch.setenv("UPSTAGE_API_KEY", "up-test-secret")
    assert isinstance(create_llm_client(), UpstageClient)


def test_provider_upstage_without_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "upstage")
    monkeypatch.delenv("UPSTAGE_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret")
    with pytest.raises(LLMConfigError):
        create_llm_client()


def test_unknown_provider_config_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(LLMConfigError):
        create_llm_client()
