"""Lazy Groq chat connectivity; returned tool calls are data, never executed."""

import json
import math
from time import perf_counter

import groq
from flask import current_app

from app.config import validate_groq_config
from app.core.exceptions import ServiceUnavailableError, ValidationError


class LLMError(ServiceUnavailableError):
    """Sanitized provider failure, compatible with application error handling."""

    error_code = "LLM_UNAVAILABLE"


def _reject_constant(value):
    raise ValueError("Non-finite JSON number.")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number.")
    return number


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


class GroqClient:
    """One lazy SDK client with SDK-only retries (no application retry loop)."""

    def __init__(self, config: dict):
        self._config = {k: v for k, v in config.items() if k.startswith("GROQ_")}
        validate_groq_config(self._config)
        self._client = None

    def _get_client(self):
        if self._client is None:
            key = self._config.get("GROQ_API_KEY")
            if not key or not key.strip():
                raise LLMError("Groq credentials are not configured.")
            self._client = groq.Groq(
                api_key=key,
                timeout=self._config["GROQ_TIMEOUT_SECONDS"],
                max_retries=self._config["GROQ_MAX_RETRIES"],
            )
        return self._client

    def close(self) -> None:
        """Release network resources when the owning process is finished."""
        if self._client is not None:
            self._client.close()
            self._client = None

    def complete(
        self,
        messages: list[dict],
        *,
        tools: list[dict] | None = None,
        tool_choice: str | dict | None = None,
    ) -> dict:
        """Return text, parsed tool calls and bounded completion metadata."""
        if not isinstance(messages, list) or not messages:
            raise ValidationError("Chat messages must be a non-empty list.")
        params = {
            "model": self._config["GROQ_MODEL"],
            "messages": messages,
            "max_completion_tokens": self._config["GROQ_MAX_COMPLETION_TOKENS"],
            "temperature": self._config["GROQ_TEMPERATURE"],
        }
        if tools is not None:
            params["tools"] = tools
        if tool_choice is not None:
            params["tool_choice"] = tool_choice
        started = perf_counter()
        try:
            raw = self._get_client().chat.completions.with_raw_response.create(**params)
            response = raw.parse()
        except groq.AuthenticationError:
            raise LLMError("Groq authentication failed.") from None
        except groq.RateLimitError:
            raise LLMError("Groq rate limit reached.") from None
        except groq.APITimeoutError:
            raise LLMError("Groq request timed out.") from None
        except groq.APIConnectionError:
            raise LLMError("Groq connection failed.") from None
        except groq.NotFoundError:
            raise LLMError("Groq model or resource is unavailable.") from None
        except groq.BadRequestError:
            raise LLMError(
                "Groq rejected the model or request configuration."
            ) from None
        except groq.APIError:
            raise LLMError("Groq provider request failed.") from None
        except (ValueError, TypeError):
            raise LLMError("Groq returned an invalid response.") from None
        try:
            choice = response.choices[0]
            text = choice.message.content
            if text is not None and not isinstance(text, str):
                raise ValueError
            calls = []
            names = {tool["function"]["name"] for tool in tools or []}
            for call in choice.message.tool_calls or []:
                arguments = json.loads(
                    call.function.arguments,
                    parse_constant=_reject_constant,
                    parse_float=_finite_float,
                    object_pairs_hook=_unique_object,
                )
                if (
                    not isinstance(arguments, dict)
                    or not call.id
                    or call.function.name not in names
                    or call.type != "function"
                ):
                    raise ValueError
                calls.append(
                    {"id": call.id, "name": call.function.name, "arguments": arguments}
                )
            if not text and not calls:
                raise ValueError
            if (
                not isinstance(response.model, str)
                or not response.model
                or not choice.finish_reason
            ):
                raise ValueError
            usage = None
            if response.usage is not None:
                usage = {
                    key: getattr(response.usage, key)
                    for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                }
            return {
                "text": text,
                "tool_calls": calls,
                "usage": usage,
                "model": response.model,
                "finish_reason": choice.finish_reason,
                "duration_seconds": round(perf_counter() - started, 6),
                "rate_limits": {
                    k: v
                    for k, v in raw.headers.items()
                    if k.startswith("x-ratelimit-") or k == "retry-after"
                },
            }
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            raise LLMError(
                "Groq returned an invalid completion or tool arguments."
            ) from None


def get_groq_client() -> GroqClient:
    """Get the app-scoped wrapper without initializing network connectivity."""
    if "groq_client" not in current_app.extensions:
        current_app.extensions["groq_client"] = GroqClient(current_app.config)
    return current_app.extensions["groq_client"]
