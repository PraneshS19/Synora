"""Public local-inference metadata; no private paths or prompt contents."""

from typing import Literal
from pydantic import BaseModel, Field


class ProcessingInfo(BaseModel):
    requestedMode: Literal["standard", "enhanced"] = "standard"
    actualMode: Literal["standard", "enhanced"] = "standard"
    provider: str = "extractive"
    model: str | None = None
    revision: str | None = None
    fallback: bool = False
    fallbackReason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class LocalModel(BaseModel):
    key: str
    id: str
    runtime: Literal["ollama", "openai_compatible"]
    revision: str | None = None
    format: str | None = None
    quantization: str | None = None
    contextLength: int | None = None
    sizeBytes: int | None = None
    capabilities: list[str] = Field(default_factory=list)
    compatible: bool = False
    verifiable: bool = False
    reason: str | None = None
    loaded: bool = False


class ModelInventory(BaseModel):
    models: list[LocalModel]
    selectedKey: str | None
    ready: bool
    busy: bool
    message: str


class SelectModelRequest(BaseModel):
    key: str = Field(min_length=1, max_length=128)
