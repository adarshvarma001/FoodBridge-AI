"""Offline coverage for optional Groq connectivity and safe failures."""

import json
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import groq
import httpx
import pytest

from app import create_app
from app.config import validate_groq_config
from app.modules.agents.llm import GroqClient, LLMError, get_groq_client

pytestmark = pytest.mark.unit
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "echo_label",
            "parameters": {
                "type": "object",
                "properties": {"label": {"type": "string"}},
                "required": ["label"],
                "additionalProperties": False,
            },
        },
    }
]


def response(text="OK", calls=None, usage=True):
    return NS(
        choices=[NS(message=NS(content=text, tool_calls=calls), finish_reason="stop")],
        model="openai/gpt-oss-20b",
        usage=NS(prompt_tokens=5, completion_tokens=2, total_tokens=7)
        if usage
        else None,
    )


def wrapper(payload=None):
    client = GroqClient({"GROQ_API_KEY": "synthetic-test-value"})
    client._client = Mock()
    raw = client._client.chat.completions.with_raw_response.create.return_value
    raw.parse.return_value = payload or response()
    raw.headers = {"x-ratelimit-remaining-tokens": "100", "authorization": "private"}
    return client


def test_lazy_initialization_and_close():
    with patch("app.modules.agents.llm.groq.Groq") as sdk:
        client = GroqClient({"GROQ_API_KEY": "synthetic-test-value"})
        sdk.assert_not_called()
        assert client._get_client() is client._get_client()
        sdk.assert_called_once_with(
            api_key="synthetic-test-value", timeout=20.0, max_retries=1
        )
        client.close()
        sdk.return_value.close.assert_called_once()


def test_missing_key():
    with pytest.raises(LLMError, match="not configured"):
        GroqClient({}).complete([{"role": "user", "content": "Hi"}])


def test_text_usage_headers_and_request_settings():
    client = wrapper()
    result = client.complete([{"role": "user", "content": "Hi"}])
    assert result["text"] == "OK" and result["tool_calls"] == []
    assert result["usage"] == {
        "prompt_tokens": 5,
        "completion_tokens": 2,
        "total_tokens": 7,
    }
    assert result["model"] == "openai/gpt-oss-20b" and result["finish_reason"] == "stop"
    assert result["duration_seconds"] >= 0
    assert result["rate_limits"] == {"x-ratelimit-remaining-tokens": "100"}
    kwargs = client._client.chat.completions.with_raw_response.create.call_args.kwargs
    assert kwargs["max_completion_tokens"] == 1024 and kwargs["temperature"] == 0.1
    json.dumps(result)


def test_tool_extraction_and_optional_usage():
    call = NS(
        id="call_1",
        type="function",
        function=NS(name="echo_label", arguments='{"label":"demo"}'),
    )
    result = wrapper(response(None, [call], False)).complete(
        [{"role": "user", "content": "Echo demo"}], tools=TOOLS, tool_choice="required"
    )
    assert result["tool_calls"] == [
        {"id": "call_1", "name": "echo_label", "arguments": {"label": "demo"}}
    ]
    assert result["usage"] is None


@pytest.mark.parametrize(
    "arguments",
    [
        "{bad",
        "[]",
        "null",
        '{"value":NaN}',
        '{"value":Infinity}',
        '{"value":1e999}',
        '{"label":"a","label":"b"}',
    ],
)
def test_invalid_arguments(arguments):
    call = NS(
        id="call_1",
        type="function",
        function=NS(name="echo_label", arguments=arguments),
    )
    with pytest.raises(LLMError, match="invalid completion"):
        wrapper(response(None, [call])).complete(
            [{"role": "user", "content": "Hi"}], tools=TOOLS
        )


@pytest.mark.parametrize("payload", [NS(choices=[]), response(None), NS(choices=None)])
def test_malformed_response(payload):
    with pytest.raises(LLMError):
        wrapper(payload).complete([{"role": "user", "content": "Hi"}])


@pytest.mark.parametrize(
    "kind,status",
    [
        (groq.AuthenticationError, 401),
        (groq.RateLimitError, 429),
        (groq.InternalServerError, 500),
        (groq.NotFoundError, 404),
        (groq.BadRequestError, 400),
        (groq.PermissionDeniedError, 403),
    ],
)
def test_provider_error_redaction(kind, status, caplog):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    error = kind(
        "sensitive-provider-content",
        response=httpx.Response(status, request=request),
        body={"private": "sensitive-provider-content"},
    )
    client = wrapper()
    client._client.chat.completions.with_raw_response.create.side_effect = error
    with pytest.raises(LLMError) as caught:
        client.complete([{"role": "user", "content": "Hi"}])
    assert "sensitive-provider-content" not in str(caught.value)
    assert "synthetic-test-value" not in repr(client)
    assert not caught.value.details and caught.value.__suppress_context__
    assert "sensitive-provider-content" not in caplog.text
    assert client._client.chat.completions.with_raw_response.create.call_count == 1


@pytest.mark.parametrize("kind", [groq.APITimeoutError, groq.APIConnectionError])
def test_transport_errors(kind):
    client = wrapper()
    client._client.chat.completions.with_raw_response.create.side_effect = kind(
        request=httpx.Request("POST", "https://api.groq.com")
    )
    with pytest.raises(LLMError):
        client.complete([{"role": "user", "content": "Hi"}])


@pytest.mark.parametrize(
    "field,value",
    [
        ("GROQ_TIMEOUT_SECONDS", 0),
        ("GROQ_TIMEOUT_SECONDS", "nan"),
        ("GROQ_TIMEOUT_SECONDS", "bad"),
        ("GROQ_MAX_RETRIES", 2),
        ("GROQ_MAX_RETRIES", True),
        ("GROQ_MAX_RETRIES", 0.5),
        ("GROQ_MAX_COMPLETION_TOKENS", 0),
        ("GROQ_MAX_COMPLETION_TOKENS", 65537),
        ("GROQ_TEMPERATURE", -1),
        ("GROQ_TEMPERATURE", float("inf")),
        ("GROQ_MODEL", ""),
        ("GROQ_MODEL", "bad model"),
        ("GROQ_API_KEY", 123),
    ],
)
def test_invalid_configuration(field, value):
    with pytest.raises(ValueError, match=field) as caught:
        validate_groq_config({field: value})
    assert str(caught.value) == f"Invalid {field} configuration."


def test_startup_without_credentials_or_network(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("TEST_DATABASE_URL", "sqlite:///:memory:")
    with patch("app.modules.agents.llm.groq.Groq") as sdk:
        app = create_app(environment="testing")
        with app.app_context():
            assert get_groq_client() is get_groq_client()
            sdk.assert_not_called()
            with pytest.raises(LLMError):
                get_groq_client().complete([{"role": "user", "content": "Hi"}])
        sdk.assert_not_called()
