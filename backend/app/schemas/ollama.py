from typing import Any, Literal

from pydantic import BaseModel, Field


class OllamaHealthStatus(BaseModel):
    """Health and model-availability status for the local Ollama runtime."""

    status: Literal["ok", "degraded", "unavailable"]
    reachable: bool
    base_url: str
    chat_model: str
    embedding_model: str
    chat_model_available: bool = False
    embedding_model_available: bool = False
    installed_models: list[str] = Field(default_factory=list)
    detail: str | None = None


class LLMToolCall(BaseModel):
    """Normalized tool invocation emitted by an LLM chat response."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    id: str | None = None


class LLMChatResponse(BaseModel):
    """Normalized chat completion response from the local LLM provider."""

    content: str = ""
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    model: str
    raw_message: dict[str, Any] = Field(default_factory=dict)
    used_json_fallback: bool = False
