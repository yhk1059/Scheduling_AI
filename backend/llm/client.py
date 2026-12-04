"""LLM 클라이언트. tool 호출을 요청하고(강제 tool_choice는 모델이 거절해 auto + 프롬프트 지시) SDK 예외를 도메인 예외로 바꾼다. 키 값은 로그·예외에 넣지 않는다."""

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
import openai

from backend.domain.constants import (
    DEFAULT_MODEL,
    DEFAULT_OPENAI_MODEL,
    DEFAULT_UPSTAGE_MODEL,
    LLM_EFFORT,
    LLM_MAX_TOKENS,
    LLM_TIMEOUT_S,
    UPSTAGE_BASE_URL,
)


class LLMConfigError(Exception):
    """키 누락, 인증 실패 → 500 CONFIG_ERROR."""


class LLMUnavailableError(Exception):
    """장애, 한도 초과, 타임아웃 → 503 LLM_UNAVAILABLE."""


class LLMInvalidOutputError(Exception):
    """재시도 후에도 스키마 위반 → 502 LLM_INVALID_OUTPUT."""


@dataclass(frozen=True)
class ToolCallResult:
    tool_input: dict[str, Any] | None
    stop_reason: str | None
    input_tokens: int
    output_tokens: int


class LLMClient(Protocol):
    def call_tool(self, *, system: str, messages: list[dict], tool: dict) -> ToolCallResult: ...


class AnthropicClient:
    def __init__(self, model: str | None = None):
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise LLMConfigError("ANTHROPIC_API_KEY가 설정되지 않았습니다")
        self.model = model or os.environ.get("ANTHROPIC_MODEL") or DEFAULT_MODEL
        self._client = anthropic.Anthropic(api_key=api_key, timeout=LLM_TIMEOUT_S)

    def call_tool(self, *, system: str, messages: list[dict], tool: dict) -> ToolCallResult:
        try:
            message = self._client.messages.create(
                model=self.model,
                max_tokens=LLM_MAX_TOKENS,
                output_config={"effort": LLM_EFFORT},
                system=system,
                messages=messages,
                tools=[tool],
                tool_choice={"type": "auto", "disable_parallel_tool_use": True},
                timeout=LLM_TIMEOUT_S,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise LLMConfigError(f"Anthropic 인증 실패(HTTP {e.status_code})") from e
        except anthropic.APIConnectionError as e:  # APITimeoutError 포함
            raise LLMUnavailableError(f"Anthropic 연결 실패: {type(e).__name__}") from e
        except anthropic.APIStatusError as e:
            if e.status_code == 429 or e.status_code >= 500:
                raise LLMUnavailableError(f"Anthropic 사용 불가(HTTP {e.status_code})") from e
            raise

        tool_input = next(
            (b.input for b in message.content if b.type == "tool_use" and b.name == tool["name"]),
            None,
        )
        return ToolCallResult(
            tool_input=tool_input if isinstance(tool_input, dict) else None,
            stop_reason=message.stop_reason,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
        )


class UpstageClient:
    """Upstage Solar. OpenAI 호환 Chat Completions로 같은 tool을 부르고 결과를 Anthropic 쪽과 같은 모양으로 돌려준다."""

    def __init__(self, model: str | None = None):
        api_key = os.environ.get("UPSTAGE_API_KEY")
        if not api_key:
            raise LLMConfigError("UPSTAGE_API_KEY가 설정되지 않았습니다")
        self.model = model or os.environ.get("UPSTAGE_MODEL") or DEFAULT_UPSTAGE_MODEL
        self._client = openai.OpenAI(api_key=api_key, base_url=UPSTAGE_BASE_URL, timeout=LLM_TIMEOUT_S)

    def call_tool(self, *, system: str, messages: list[dict], tool: dict) -> ToolCallResult:
        name = tool["name"]
        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                max_tokens=LLM_MAX_TOKENS,
                reasoning_effort=LLM_EFFORT,
                messages=[{"role": "system", "content": system}, *messages],
                tools=[
                    {
                        "type": "function",
                        "function": {"name": name, "description": tool["description"], "parameters": tool["input_schema"]},
                    }
                ],
                tool_choice={"type": "function", "function": {"name": name}},
                parallel_tool_calls=False,
                timeout=LLM_TIMEOUT_S,
            )
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise LLMConfigError(f"Upstage 인증 실패(HTTP {e.status_code})") from e
        except openai.APIConnectionError as e:  # APITimeoutError 포함
            raise LLMUnavailableError(f"Upstage 연결 실패: {type(e).__name__}") from e
        except openai.APIStatusError as e:
            if e.status_code == 429 or e.status_code >= 500:
                raise LLMUnavailableError(f"Upstage 사용 불가(HTTP {e.status_code})") from e
            raise

        choice = completion.choices[0]
        arguments = next(
            (c.function.arguments for c in choice.message.tool_calls or [] if c.type == "function" and c.function.name == name),
            None,
        )
        try:
            tool_input = json.loads(arguments) if arguments is not None else None
        except json.JSONDecodeError:
            tool_input = None
        usage = completion.usage
        return ToolCallResult(
            tool_input=tool_input if isinstance(tool_input, dict) else None,
            stop_reason="max_tokens" if choice.finish_reason == "length" else choice.finish_reason,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )


class OpenAIClient:
    """OpenAI GPT. 추론과 function tool을 함께 쓰려면 Responses API를 써야 한다."""

    def __init__(self, model: str | None = None):
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise LLMConfigError("OPENAI_API_KEY가 설정되지 않았습니다")
        self.model = model or os.environ.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL
        self._client = openai.OpenAI(api_key=api_key, timeout=LLM_TIMEOUT_S)

    def call_tool(self, *, system: str, messages: list[dict], tool: dict) -> ToolCallResult:
        name = tool["name"]
        try:
            response = self._client.responses.create(
                model=self.model,
                instructions=system,
                input=messages,
                max_output_tokens=LLM_MAX_TOKENS,
                reasoning={"effort": LLM_EFFORT},
                tools=[
                    {
                        "type": "function",
                        "name": name,
                        "description": tool["description"],
                        "parameters": tool["input_schema"],
                        "strict": False,  # strict 모드는 모든 칸을 required로 요구해 지금 스키마와 맞지 않는다
                    }
                ],
                tool_choice={"type": "function", "name": name},
                parallel_tool_calls=False,
                timeout=LLM_TIMEOUT_S,
            )
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise LLMConfigError(f"OpenAI 인증 실패(HTTP {e.status_code})") from e
        except openai.APIConnectionError as e:  # APITimeoutError 포함
            raise LLMUnavailableError(f"OpenAI 연결 실패: {type(e).__name__}") from e
        except openai.APIStatusError as e:
            if e.status_code == 429 or e.status_code >= 500:
                raise LLMUnavailableError(f"OpenAI 사용 불가(HTTP {e.status_code})") from e
            raise

        arguments = next(
            (item.arguments for item in response.output if item.type == "function_call" and item.name == name),
            None,
        )
        try:
            tool_input = json.loads(arguments) if arguments is not None else None
        except json.JSONDecodeError:
            tool_input = None
        incomplete = response.incomplete_details
        usage = response.usage
        return ToolCallResult(
            tool_input=tool_input if isinstance(tool_input, dict) else None,
            stop_reason="max_tokens" if incomplete and incomplete.reason == "max_output_tokens" else response.status,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
        )


def create_llm_client() -> AnthropicClient | UpstageClient | OpenAIClient:
    """env LLM_PROVIDER(anthropic 기본, upstage, openai)로 클라이언트를 고른다."""
    provider = os.environ.get("LLM_PROVIDER") or "anthropic"
    if provider == "anthropic":
        return AnthropicClient()
    if provider == "upstage":
        return UpstageClient()
    if provider == "openai":
        return OpenAIClient()
    raise LLMConfigError(f"알 수 없는 LLM_PROVIDER: {provider}")
