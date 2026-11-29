"""Local HTTP inference adapters. Never launch runtimes or prepare model files."""

from dataclasses import dataclass
import asyncio
import hashlib
import ipaddress
import json
import threading
import time
from typing import Any, Protocol
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.config import settings
from app.models.ai import LocalModel


class InferenceError(RuntimeError):
    """A safe, user-facing inference failure without runtime response bodies."""


def loopback_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Local AI requires a loopback HTTP(S) endpoint without credentials or query parameters.")
    host = parts.hostname or ""
    if host.lower() == "localhost":
        host = "127.0.0.1"  # Avoid DNS/proxy-dependent localhost resolution.
    try:
        address = ipaddress.ip_address(host)
        if not address.is_loopback:
            raise ValueError
        port = parts.port
    except ValueError as exc:
        raise ValueError("Local AI endpoints must use a literal loopback address or localhost.") from exc
    if parts.path.rstrip("/") not in {"", "/v1"}:
        raise ValueError("Use the runtime origin or its /v1 API root.")
    authority = f"[{host}]" if address.version == 6 else host
    if port is not None:
        authority += f":{port}"
    return urlunsplit((parts.scheme, authority, parts.path.rstrip("/"), "", ""))


def model_key(base_url: str, model_id: str) -> str:
    return hashlib.sha256(f"{base_url}\n{model_id}".encode()).hexdigest()[:32]


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model: LocalModel
    elapsed_seconds: float
    output_tokens: int | None = None


class GenerativeProvider(Protocol):
    def discover(self) -> list[LocalModel]: ...

    def generate(self, model: LocalModel, messages: list[dict[str, str]], schema: dict[str, Any] | None,
                 cancel: threading.Event, timeout: float) -> GenerationResult: ...


def structured_messages(messages: list[dict[str, str]], schema: dict | None, model: LocalModel):
    if schema is None:
        return list(messages)
    instruction = ("Return only JSON matching the supplied response schema." if "structured" in model.capabilities
                   else "Return only JSON matching this schema: " + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    if messages and messages[0]["role"] == "system":
        return [{"role": "system", "content": instruction + "\n" + messages[0]["content"]}, *messages[1:]]
    return [{"role": "system", "content": instruction}, *messages]


def generation_budget(model: LocalModel, messages: list[dict[str, str]], schema: dict | None,
                      prepared: bool = False) -> tuple[int, int, int]:
    context = min(max(settings.LLM_CONTEXT_SIZE, 2048), 32768, model.contextLength or 32768)
    output = min(max(settings.LLM_MAX_OUTPUT_TOKENS, 32), context // 2)
    formatted = messages if prepared else structured_messages(messages, schema, model)
    cost = sum(len(message["content"].encode()) + 32 for message in formatted)
    cost += len(json.dumps(schema, ensure_ascii=False).encode()) if schema else 0
    return context, output, context - output - 128 - cost


class LocalHttpProvider:
    """Shared transport for Ollama and OpenAI-compatible local chat servers."""

    def __init__(self, runtime: str, base_url: str):
        self.runtime = runtime
        self.base_url = loopback_url(base_url).removesuffix("/v1")

    def _request(self, path: str, payload: dict | None = None, *, timeout: float = 2.0,
                 cancel: threading.Event | None = None) -> dict:
        async def perform():
            # Async cancellation interrupts pending socket reads on Windows;
            # closing a synchronous client from another thread can deadlock.
            async with httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                async def receive():
                    async with client.stream("POST" if payload is not None else "GET", self.base_url + path,
                                             json=payload) as response:
                        if 300 <= response.status_code < 400:
                            raise InferenceError("The local runtime attempted a redirect; it was blocked.")
                        if response.status_code >= 400:
                            raise InferenceError(f"The local runtime rejected the request (HTTP {response.status_code}).")
                        data = bytearray()
                        async for block in response.aiter_bytes():
                            data.extend(block)
                            if len(data) > 1_048_576:
                                raise InferenceError("The local runtime response exceeded the size limit.")
                        result = json.loads(data)
                        if not isinstance(result, dict):
                            raise ValueError
                        return result

                task = asyncio.create_task(receive())
                deadline = time.monotonic() + timeout
                try:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise InferenceError("Generation was cancelled.")
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise InferenceError("The local runtime timed out.")
                        done, _pending = await asyncio.wait({task}, timeout=min(0.05, remaining))
                        if done:
                            return task.result()
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

        try:
            return asyncio.run(perform())
        except (httpx.HTTPError, OSError, ValueError) as exc:
            if cancel is not None and cancel.is_set():
                raise InferenceError("Generation was cancelled.") from exc
            raise InferenceError("The local runtime is unavailable, timed out, or returned invalid data.") from exc

    def discover(self) -> list[LocalModel]:
        if self.runtime == "ollama":
            return self._ollama_models()
        # Native metadata distinguishes embedding models without guessing from
        # names. Generic /v1 models without task metadata remain unverified.
        try:
            listing = self._request("/api/v1/models")["models"]
        except (InferenceError, KeyError):
            listing = self._request("/v1/models").get("data", [])
        if not isinstance(listing, list):
            raise InferenceError("The runtime returned an invalid model list.")
        models = []
        for entry in listing[:64]:
            if not isinstance(entry, dict):
                continue
            identity = entry.get("key") or entry.get("id")
            if not isinstance(identity, str) or not 0 < len(identity) <= 256:
                continue
            role = entry.get("type")
            compatible = role == "chat"
            verifiable = role in {None, "model", "llm", "text-generation"}
            caps = entry.get("capabilities") or {}
            quant = entry.get("quantization")
            models.append(LocalModel(
                key=model_key(self.base_url, identity), id=identity, runtime="openai_compatible",
                revision=entry.get("revision"), format=entry.get("format"),
                quantization=quant.get("name") if isinstance(quant, dict) else quant,
                contextLength=entry.get("max_context_length"), sizeBytes=entry.get("size_bytes"),
                capabilities=(["chat", "structured"] if compatible else (["structured"] if role == "llm" else [])) +
                             (["thinking"] if isinstance(caps, dict) and caps.get("reasoning") else []),
                compatible=compatible, verifiable=verifiable, loaded=bool(entry.get("loaded_instances")),
                reason=None if compatible else "No verified chat capability; embedding and unknown-task models are excluded.",
            ))
        return models

    def _ollama_models(self) -> list[LocalModel]:
        listing = self._request("/api/tags").get("models", [])
        if not isinstance(listing, list):
            raise InferenceError("The runtime returned an invalid model list.")
        models = []
        deadline = time.monotonic() + 3
        for entry in listing[:32]:
            if time.monotonic() >= deadline:
                break
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                continue
            identity = entry["name"]
            if not 0 < len(identity) <= 256:
                continue
            try:
                info = self._request("/api/show", {"model": identity}, timeout=min(1, deadline-time.monotonic()))
            except InferenceError:
                continue
            caps = info.get("capabilities", [])
            template = info.get("template", "")
            compatible = "completion" in caps and ".Messages" in template
            details, metadata = info.get("details", {}), info.get("model_info", {})
            contexts = [v for k, v in metadata.items() if k.endswith(".context_length") and isinstance(v, int)]
            models.append(LocalModel(
                key=model_key(self.base_url, identity), id=identity, runtime="ollama",
                revision=entry.get("digest"), format=details.get("format"),
                quantization=details.get("quantization_level"), contextLength=min(contexts) if contexts else None,
                sizeBytes=entry.get("size"), compatible=compatible,
                capabilities=(["chat", "structured"] if compatible else []) + (["thinking"] if "thinking" in caps else []),
                reason=None if compatible else "The runtime did not identify a chat-template completion model.",
            ))
        return models

    def generate(self, model: LocalModel, messages: list[dict[str, str]], schema: dict[str, Any] | None,
                 cancel: threading.Event, timeout: float) -> GenerationResult:
        context, output_limit, available = generation_budget(model, messages, schema, prepared=True)
        # A byte-level upper bound avoids silently truncating system instructions
        # when the runtime's model tokenizer is not exposed by an HTTP endpoint.
        if available < 0:
            raise InferenceError("The evidence exceeds the selected model's safe context budget.")
        started = time.monotonic()
        if self.runtime == "ollama":
            payload = {"model": model.id, "messages": messages, "stream": False,
                       "options": {"temperature": 0.0, "num_ctx": context, "num_predict": output_limit,
                                   "num_thread": min(max(settings.LLM_CPU_THREADS, 1), 32)}}
            if "thinking" in model.capabilities:
                payload["think"] = False
            if schema is not None:
                payload["format"] = schema
            data = self._request("/api/chat", payload, timeout=timeout, cancel=cancel)
            if data.get("model") != model.id or not data.get("done") or data.get("done_reason") == "length":
                raise InferenceError("The runtime changed models or did not complete generation.")
            message = data.get("message")
            if not isinstance(message, dict):
                raise InferenceError("The runtime returned an invalid chat message.")
            text, tokens = message.get("content"), data.get("eval_count")
        else:
            payload = {"model": model.id, "messages": messages, "stream": False,
                       "temperature": 0.0, "max_tokens": output_limit}
            if settings.LLM_REASONING_EFFORT:
                if settings.LLM_REASONING_EFFORT not in {"none", "minimal", "low", "medium", "high"}:
                    raise InferenceError("Invalid configured reasoning effort.")
                payload["reasoning_effort"] = settings.LLM_REASONING_EFFORT
            if schema is not None and "structured" in model.capabilities:
                payload["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "response", "strict": True, "schema": schema}}
            data = self._request("/v1/chat/completions", payload, timeout=timeout, cancel=cancel)
            choices = data.get("choices", [])
            if (data.get("model") != model.id or not isinstance(choices, list) or len(choices) != 1
                    or not isinstance(choices[0], dict) or choices[0].get("finish_reason") != "stop"):
                raise InferenceError("The runtime changed models or did not complete generation.")
            message, usage = choices[0].get("message"), data.get("usage")
            if not isinstance(message, dict):
                raise InferenceError("The runtime returned an invalid chat message.")
            text = message.get("content")
            tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
        if not isinstance(text, str) or not text.strip() or len(text) > 65536:
            raise InferenceError("The model did not return a usable response.")
        return GenerationResult(text, model, time.monotonic() - started, tokens)
