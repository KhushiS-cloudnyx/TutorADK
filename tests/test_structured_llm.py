import asyncio
from types import SimpleNamespace

import pytest

from services.structured_llm import (
    ModelResponseError,
    request_json,
)


def test_json_request_uses_configured_ollama_and_bounded_output(monkeypatch):
    captured = {}

    async def fake_acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))
            ]
        )

    monkeypatch.setattr(
        "services.structured_llm.acompletion",
        fake_acompletion,
    )
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    monkeypatch.setenv("OLLAMA_API_BASE", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_REQUEST_TIMEOUT_SECONDS", "42")

    result = asyncio.run(request_json("system", "user"))

    assert result == {"ok": True}
    assert captured["model"] == "ollama_chat/test-model"
    assert captured["api_base"] == "http://127.0.0.1:11434"
    assert captured["timeout"] == 42
    assert captured["max_tokens"] == 768
    assert captured["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize(
    "content, error",
    [
        ("not json", "not valid JSON"),
        ("[]", "must be a JSON object"),
        ("", "empty JSON response"),
    ],
)
def test_json_request_rejects_malformed_model_output(
    monkeypatch,
    content,
    error,
):
    async def fake_acompletion(**_kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    monkeypatch.setattr(
        "services.structured_llm.acompletion",
        fake_acompletion,
    )

    with pytest.raises(ModelResponseError, match=error):
        asyncio.run(request_json("system", "user"))
