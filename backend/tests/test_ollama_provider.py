import json

import httpx
import pytest

from app.core.config import get_settings
from app.services.ollama import (
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaUnavailableError,
    get_ollama_provider,
)


def _mock_provider(handler, *, chat_model: str = "gemma4:12b-mlx", embedding_model: str = "embeddinggemma") -> OllamaProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="http://ollama.local:11434")
    return OllamaProvider(
        base_url="http://ollama.local:11434",
        chat_model=chat_model,
        embedding_model=embedding_model,
        client=client,
    )


def test_get_ollama_provider_uses_settings_defaults() -> None:
    settings = get_settings()
    provider = get_ollama_provider()
    assert provider.chat_model == settings.ollama_chat_model
    assert provider.embedding_model == settings.ollama_embedding_model
    assert provider.base_url == settings.ollama_base_url.rstrip("/")


def test_health_ok_when_configured_models_installed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "gemma4:12b-mlx"},
                    {"name": "embeddinggemma:latest"},
                ]
            },
        )

    provider = _mock_provider(handler)
    status = provider.health()
    assert status.status == "ok"
    assert status.reachable is True
    assert status.chat_model_available is True
    assert status.embedding_model_available is True
    assert "gemma4:12b-mlx" in status.installed_models


def test_health_degraded_when_model_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": "embeddinggemma:latest"}]})

    provider = _mock_provider(handler)
    status = provider.health()
    assert status.status == "degraded"
    assert status.reachable is True
    assert status.chat_model_available is False
    assert status.embedding_model_available is True
    assert "gemma4:12b-mlx" in (status.detail or "")


def test_health_unavailable_when_offline() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    provider = _mock_provider(handler)
    status = provider.health()
    assert status.status == "unavailable"
    assert status.reachable is False


def test_chat_native_tools_request_and_response() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "kb_search",
                                "arguments": {"query": "remote work"},
                            }
                        }
                    ],
                },
            },
        )

    tools = [
        {
            "type": "function",
            "function": {
                "name": "kb_search",
                "description": "Search knowledge base",
                "parameters": {"type": "object", "properties": {"query": {"type": "string"}}},
            },
        }
    ]
    provider = _mock_provider(handler, chat_model="custom-chat:latest")
    res = provider.chat([{"role": "user", "content": "What is the remote work policy?"}], tools=tools)

    assert captured["payload"]["model"] == "custom-chat:latest"
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["tools"] == tools
    assert res.used_json_fallback is False
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "kb_search"
    assert res.tool_calls[0].arguments == {"query": "remote work"}


def test_chat_structured_json_fallback_parses_fenced_tool_call() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": '```json\n{"tool": "kb_search", "arguments": {"query": "holiday calendar"}}\n```',
                },
            },
        )

    tools = [{"type": "function", "function": {"name": "kb_search", "parameters": {}}}]
    provider = _mock_provider(handler)
    res = provider.chat([{"role": "user", "content": "holidays?"}], tools=tools)

    assert res.used_json_fallback is True
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "kb_search"
    assert res.tool_calls[0].arguments == {"query": "holiday calendar"}


def test_chat_structured_json_fallback_parses_prose_prefixed_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "gemma4:12b-mlx",
                "message": {
                    "role": "assistant",
                    "content": 'Let me look that up: {"tool": "kb_search", "arguments": {"query": "pto"}}',
                },
            },
        )

    tools = [{"type": "function", "function": {"name": "kb_search", "parameters": {}}}]
    provider = _mock_provider(handler)
    res = provider.chat([{"role": "user", "content": "pto?"}], tools=tools)

    assert res.used_json_fallback is True
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "kb_search"
    assert res.tool_calls[0].arguments == {"query": "pto"}


def test_chat_raises_model_not_found_and_unavailable() -> None:
    def handler_404(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'gemma4:12b-mlx' not found"})

    provider_404 = _mock_provider(handler_404)
    with pytest.raises(OllamaModelNotFoundError):
        provider_404.chat([{"role": "user", "content": "hi"}])

    def handler_offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    provider_offline = _mock_provider(handler_offline)
    with pytest.raises(OllamaUnavailableError):
        provider_offline.chat([{"role": "user", "content": "hi"}])


def test_embed_returns_vectors_and_handles_offline() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        captured["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "model": "embeddinggemma",
                "embeddings": [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]],
            },
        )

    provider = _mock_provider(handler, embedding_model="embeddinggemma")
    vectors = provider.embed(["first chunk", "second chunk"])
    assert captured["payload"]["model"] == "embeddinggemma"
    assert captured["payload"]["input"] == ["first chunk", "second chunk"]
    assert vectors == [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]

    def handler_offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    provider_offline = _mock_provider(handler_offline)
    with pytest.raises(OllamaUnavailableError):
        provider_offline.embed("hello")
