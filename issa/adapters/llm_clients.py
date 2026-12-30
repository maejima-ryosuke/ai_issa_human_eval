from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

OPENAI_PRICING_PER_MTOK = {
    "gpt-6.3-astra": {"input": 8.00, "output": 40.00},
    "gpt-5.5": {"input": 5.00, "output": 30.00},
    "gpt-5.4": {"input": 2.50, "output": 15.00},
    "gpt-5.4-mini": {"input": 0.75, "output": 4.50},
}

ANTHROPIC_PRICING_PER_MTOK = {
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5-20251001": {"input": 1.00, "output": 5.00},
    "claude-opus-4-8": {"input": 5.00, "output": 25.00},
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_text_from_anthropic_response(resp: Any) -> str:
    chunks: list[str] = []
    for block in getattr(resp, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            chunks.append(text)
    return "\n".join(chunks).strip()


def _coerce_usage_value(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    if hasattr(value, "__int__"):
        return int(value)
    return 0


class BaseLLMClient(ABC):
    def __init__(self, provider: str, model: str):
        self._provider = provider
        self._model = model
        self._last_call_info: dict[str, Any] = {}
        self._last_prompt_info: dict[str, Any] = {}

    def get_last_call_info(self) -> dict[str, Any]:
        return dict(self._last_call_info)

    def get_last_prompt_info(self) -> dict[str, Any]:
        return dict(self._last_prompt_info)

    def _store_prompt_info(
        self,
        *,
        operation: str,
        started_at: str,
        user_input: str,
        instructions: str | None,
        max_output_tokens: int,
        temperature: float | None,
        requested_temperature: float | None = None,
    ) -> None:
        self._last_prompt_info = {
            "provider": self._provider,
            "model": self._model,
            "operation": operation,
            "started_at": started_at,
            "instructions": instructions or "",
            "user_input": user_input,
            "max_output_tokens": max_output_tokens,
            "temperature": temperature,
            "requested_temperature": temperature
            if requested_temperature is None
            else requested_temperature,
        }

    def _estimate_cost_usd(self, input_tokens: int, output_tokens: int) -> float | None:
        price_table = (
            OPENAI_PRICING_PER_MTOK if self._provider == "OpenAI" else ANTHROPIC_PRICING_PER_MTOK
        )
        pricing = price_table.get(self._model)
        if not pricing:
            return None
        return round(
            (input_tokens / 1_000_000) * pricing["input"]
            + (output_tokens / 1_000_000) * pricing["output"],
            8,
        )

    def _store_call_info(
        self,
        *,
        operation: str,
        started_at: str,
        temperature: float | None = None,
        output_text: str = "",
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: int | None = None,
        error: str | None = None,
    ) -> None:
        if total_tokens is None:
            total_tokens = input_tokens + output_tokens
        self._last_call_info = {
            "provider": self._provider,
            "model": self._model,
            "operation": operation,
            "temperature": temperature,
            "started_at": started_at,
            "finished_at": _utc_now(),
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
            },
            "estimated_cost_usd": self._estimate_cost_usd(input_tokens, output_tokens),
            "output_preview": output_text[:500],
            "error": error,
        }

    @abstractmethod
    def generate_text(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        operation: str = "generate_text",
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> str:
        pass


class AnthropicLLMClient(BaseLLMClient):
    def __init__(self, model: str = "claude-sonnet-4-6"):
        super().__init__("Anthropic", model)
        import anthropic

        self._client = anthropic.Anthropic()

    def _record_usage(
        self,
        operation: str,
        started_at: str,
        resp: Any,
        output_text: str,
        temperature: float | None,
    ) -> None:
        usage = getattr(resp, "usage", None)
        input_tokens = _coerce_usage_value(getattr(usage, "input_tokens", 0))
        output_tokens = _coerce_usage_value(getattr(usage, "output_tokens", 0))
        cache_creation_tokens = _coerce_usage_value(
            getattr(usage, "cache_creation_input_tokens", 0)
        )
        cache_read_tokens = _coerce_usage_value(getattr(usage, "cache_read_input_tokens", 0))
        total_tokens = input_tokens + output_tokens + cache_creation_tokens + cache_read_tokens
        self._store_call_info(
            operation=operation,
            started_at=started_at,
            temperature=temperature,
            output_text=output_text,
            input_tokens=input_tokens + cache_creation_tokens + cache_read_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    def generate_text(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        operation: str = "generate_text",
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> str:
        started_at = _utc_now()
        self._store_prompt_info(
            operation=operation,
            started_at=started_at,
            user_input=user_input,
            instructions=instructions,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        try:
            request: dict[str, Any] = {
                "model": self._model,
                "max_tokens": max_output_tokens,
                "messages": [{"role": "user", "content": user_input}],
            }
            if instructions:
                request["system"] = instructions
            if temperature is not None:
                request["temperature"] = temperature
            resp = self._client.messages.create(**request)
            output_text = _extract_text_from_anthropic_response(resp)
            self._record_usage(operation, started_at, resp, output_text, temperature)
            return output_text
        except Exception as exc:
            self._store_call_info(
                operation=operation, started_at=started_at, temperature=temperature, error=str(exc)
            )
            raise


class OpenAILLMClient(BaseLLMClient):
    def __init__(self, model: str = "gpt-5.4-mini"):
        super().__init__("OpenAI", model)
        import openai

        self._client = openai.OpenAI()

    def _temperature_for_request(self, temperature: float | None) -> float | None:
        if self._model.startswith(("gpt-5", "gpt-6")):
            return None
        return temperature

    def _build_request(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": self._model,
            "input": user_input,
            "max_output_tokens": max_output_tokens,
        }
        if instructions:
            request["instructions"] = instructions
        request_temperature = self._temperature_for_request(temperature)
        if request_temperature is not None:
            request["temperature"] = request_temperature
        if self._model.startswith(("gpt-5", "gpt-6")):
            request["reasoning"] = {"effort": "low"}
        if self._model == "gpt-6.3-astra":
            request["store"] = False
        return request

    def _record_usage(
        self, operation: str, started_at: str, resp: Any, temperature: float | None
    ) -> str:
        output_text = getattr(resp, "output_text", "") or ""
        usage = getattr(resp, "usage", None)
        input_tokens = _coerce_usage_value(getattr(usage, "input_tokens", 0))
        output_tokens = _coerce_usage_value(getattr(usage, "output_tokens", 0))
        total_tokens = _coerce_usage_value(
            getattr(usage, "total_tokens", input_tokens + output_tokens)
        )
        self._store_call_info(
            operation=operation,
            started_at=started_at,
            temperature=temperature,
            output_text=output_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )
        return output_text

    def generate_text(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        operation: str = "generate_text",
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> str:
        started_at = _utc_now()
        request_temperature = self._temperature_for_request(temperature)
        self._store_prompt_info(
            operation=operation,
            started_at=started_at,
            user_input=user_input,
            instructions=instructions,
            max_output_tokens=max_output_tokens,
            temperature=request_temperature,
            requested_temperature=temperature,
        )
        try:
            resp = self._client.responses.create(
                **self._build_request(
                    user_input,
                    instructions=instructions,
                    max_output_tokens=max_output_tokens,
                    temperature=temperature,
                )
            )
            return self._record_usage(operation, started_at, resp, request_temperature).strip()
        except Exception as exc:
            self._store_call_info(
                operation=operation,
                started_at=started_at,
                temperature=request_temperature,
                error=str(exc),
            )
            raise
