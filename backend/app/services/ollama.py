import json
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.schemas.ollama import LLMChatResponse, LLMToolCall, OllamaHealthStatus

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


class OllamaError(Exception):
    """Base error for local Ollama provider operations."""


class OllamaUnavailableError(OllamaError):
    """Raised when Ollama is unreachable, times out, or returns a 5xx error."""


class OllamaModelNotFoundError(OllamaError):
    """Raised when the configured Ollama chat or embedding model is not pulled."""


class OllamaResponseError(OllamaError):
    """Raised when Ollama returns an unexpected or malformed response."""


def _model_is_installed(configured: str, installed: set[str]) -> bool:
    if configured in installed:
        return True
    if ":" not in configured and f"{configured}:latest" in installed:
        return True
    return False


def _parse_tool_arguments(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _extract_json_candidates(text: str) -> list[Any]:
    candidates: list[Any] = []
    stripped = text.strip()
    if not stripped:
        return candidates

    for match in _CODE_FENCE_RE.finditer(stripped):
        block = match.group(1).strip()
        try:
            candidates.append(json.loads(block))
        except json.JSONDecodeError:
            continue

    if not candidates and (stripped.startswith("{") or stripped.startswith("[")):
        try:
            candidates.append(json.loads(stripped))
        except json.JSONDecodeError:
            pass

    return candidates


def _parse_fallback_tool_calls(content: str) -> list[LLMToolCall]:
    calls: list[LLMToolCall] = []
    for candidate in _extract_json_candidates(content):
        if isinstance(candidate, dict):
            if "tool_calls" in candidate and isinstance(candidate["tool_calls"], list):
                for item in candidate["tool_calls"]:
                    if isinstance(item, dict):
                        name = item.get("name") or item.get("tool")
                        if isinstance(name, str) and name.strip():
                            calls.append(
                                LLMToolCall(
                                    name=name.strip(),
                                    arguments=_parse_tool_arguments(item.get("arguments", {})),
                                    id=item.get("id"),
                                )
                            )
            else:
                name = candidate.get("tool") or candidate.get("name")
                if isinstance(name, str) and name.strip():
                    calls.append(
                        LLMToolCall(
                            name=name.strip(),
                            arguments=_parse_tool_arguments(candidate.get("arguments", {})),
                            id=candidate.get("id"),
                        )
                    )
        elif isinstance(candidate, list):
            for item in candidate:
                if isinstance(item, dict):
                    name = item.get("tool") or item.get("name")
                    if isinstance(name, str) and name.strip():
                        calls.append(
                            LLMToolCall(
                                name=name.strip(),
                                arguments=_parse_tool_arguments(item.get("arguments", {})),
                                id=item.get("id"),
                            )
                        )
    return calls


class OllamaProvider:
    """Configurable local Ollama client for chat, tool calling, embeddings, and health checks."""

    def __init__(
        self,
        *,
        base_url: str,
        chat_model: str,
        embedding_model: str,
        timeout: float = 30.0,
        health_timeout: float = 1.5,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.chat_model = chat_model
        self.embedding_model = embedding_model
        self.timeout = timeout
        self.health_timeout = health_timeout
        self._client = client

    def _request(self, method: str, path: str, *, json_body: dict[str, Any] | None = None, timeout: float) -> httpx.Response:
        try:
            if self._client is not None:
                return self._client.request(method, path, json=json_body, timeout=timeout)
            with httpx.Client(base_url=self.base_url, timeout=timeout) as client:
                return client.request(method, path, json=json_body)
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(f"Ollama unreachable at {self.base_url}: {exc}") from exc

    def _raise_for_status(self, resp: httpx.Response, *, model_name: str) -> None:
        if resp.status_code == 200:
            return
        detail = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict) and isinstance(payload.get("error"), str):
                detail = payload["error"]
        except ValueError:
            detail = resp.text.strip()

        if resp.status_code == 404 or "not found" in detail.lower():
            raise OllamaModelNotFoundError(
                f"Ollama model '{model_name}' not found. Pull it with `ollama pull {model_name}`."
            )
        if resp.status_code >= 500:
            raise OllamaUnavailableError(f"Ollama server error ({resp.status_code}): {detail or 'unknown'}")
        raise OllamaResponseError(f"Ollama request failed ({resp.status_code}): {detail or 'unknown'}")

    def health(self) -> OllamaHealthStatus:
        """Check Ollama reachability and verify configured chat and embedding models are installed."""
        try:
            resp = self._request("GET", "/api/tags", timeout=self.health_timeout)
        except OllamaUnavailableError as exc:
            return OllamaHealthStatus(
                status="unavailable",
                reachable=False,
                base_url=self.base_url,
                chat_model=self.chat_model,
                embedding_model=self.embedding_model,
                detail=str(exc),
            )

        if resp.status_code != 200:
            return OllamaHealthStatus(
                status="degraded",
                reachable=True,
                base_url=self.base_url,
                chat_model=self.chat_model,
                embedding_model=self.embedding_model,
                detail=f"http {resp.status_code}",
            )

        data = resp.json()
        models = [
            m["name"]
            for m in data.get("models", [])
            if isinstance(m, dict) and isinstance(m.get("name"), str)
        ]
        installed_set = set(models)
        chat_ok = _model_is_installed(self.chat_model, installed_set)
        embed_ok = _model_is_installed(self.embedding_model, installed_set)

        missing: list[str] = []
        if not chat_ok:
            missing.append(self.chat_model)
        if not embed_ok:
            missing.append(self.embedding_model)

        if missing:
            return OllamaHealthStatus(
                status="degraded",
                reachable=True,
                base_url=self.base_url,
                chat_model=self.chat_model,
                embedding_model=self.embedding_model,
                chat_model_available=chat_ok,
                embedding_model_available=embed_ok,
                installed_models=models,
                detail=f"missing configured model(s): {', '.join(missing)}",
            )

        return OllamaHealthStatus(
            status="ok",
            reachable=True,
            base_url=self.base_url,
            chat_model=self.chat_model,
            embedding_model=self.embedding_model,
            chat_model_available=True,
            embedding_model_available=True,
            installed_models=models,
            detail="ollama ready with configured models",
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        format: str | dict[str, Any] | None = None,
    ) -> LLMChatResponse:
        """Send a non-streaming /api/chat request with native tools and structured-JSON fallback."""
        payload: dict[str, Any] = {
            "model": self.chat_model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if temperature is not None:
            payload["options"] = {"temperature": temperature}
        if format is not None:
            payload["format"] = format

        resp = self._request("POST", "/api/chat", json_body=payload, timeout=self.timeout)
        self._raise_for_status(resp, model_name=self.chat_model)

        data = resp.json()
        raw_message = data.get("message")
        if not isinstance(raw_message, dict):
            raise OllamaResponseError("Ollama /api/chat response missing 'message' object.")

        content = str(raw_message.get("content") or "")
        tool_calls: list[LLMToolCall] = []
        for raw_tc in raw_message.get("tool_calls") or []:
            if not isinstance(raw_tc, dict):
                continue
            fn = raw_tc.get("function")
            if isinstance(fn, dict) and isinstance(fn.get("name"), str):
                tool_calls.append(
                    LLMToolCall(
                        name=fn["name"],
                        arguments=_parse_tool_arguments(fn.get("arguments")),
                        id=raw_tc.get("id"),
                    )
                )

        used_json_fallback = False
        if tools and not tool_calls and content:
            fallback_calls = _parse_fallback_tool_calls(content)
            if fallback_calls:
                tool_calls = fallback_calls
                used_json_fallback = True

        return LLMChatResponse(
            content=content,
            tool_calls=tool_calls,
            model=str(data.get("model") or self.chat_model),
            raw_message=raw_message,
            used_json_fallback=used_json_fallback,
        )

    def embed(self, texts: str | list[str]) -> list[list[float]]:
        """Generate embedding vectors via Ollama /api/embed using the configured embedding model."""
        payload = {
            "model": self.embedding_model,
            "input": texts,
        }
        resp = self._request("POST", "/api/embed", json_body=payload, timeout=self.timeout)
        self._raise_for_status(resp, model_name=self.embedding_model)

        data = resp.json()
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list):
            raise OllamaResponseError("Ollama /api/embed response missing 'embeddings' list.")
        return [[float(v) for v in vec] for vec in embeddings]


def get_ollama_provider() -> OllamaProvider:
    """Build an OllamaProvider from active application settings."""
    settings = get_settings()
    return OllamaProvider(
        base_url=settings.ollama_base_url,
        chat_model=settings.ollama_chat_model,
        embedding_model=settings.ollama_embedding_model,
    )
