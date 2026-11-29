"""Selection is persisted locally; each request owns an immutable model snapshot."""

import threading
import time
from typing import TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from app.config import settings
from app.models.ai import LocalModel, ModelInventory
from app.providers.local_ai import GenerativeProvider, InferenceError, LocalHttpProvider, structured_messages
from app.services.storage import storage_service

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


class CapabilityCheck(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    compatible: bool


class ModelManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._inference = threading.Lock()
        self._pending = 0
        self._selecting = False
        self._refreshed = 0.0
        self._configuration: tuple | None = None
        self._models: dict[str, tuple[LocalModel, GenerativeProvider]] = {}
        self._verified: set[tuple[str, str | None]] = set()

    def _providers(self) -> list[GenerativeProvider]:
        provider = settings.LLM_PROVIDER
        if provider in {"local", "extractive"}:
            return []
        if provider not in {"auto", "ollama", "openai_compatible"}:
            raise InferenceError("Unsupported local inference provider configuration.")
        if settings.LLM_BASE_URL:
            if provider == "auto":
                raise InferenceError("Choose a provider when configuring an explicit local API URL.")
            return [LocalHttpProvider(provider, settings.LLM_BASE_URL)]
        providers: list[GenerativeProvider] = []
        if provider in {"auto", "ollama"}:
            providers.append(LocalHttpProvider("ollama", "http://127.0.0.1:11434"))
        if provider in {"auto", "openai_compatible"}:
            providers.extend(LocalHttpProvider("openai_compatible", url) for url in
                             ("http://127.0.0.1:1234", "http://127.0.0.1:8080"))
        return providers

    @staticmethod
    def _saved_selection() -> str | None:
        with storage_service._get_connection() as conn:
            row = conn.execute("SELECT value FROM app_preferences WHERE key = 'local_model'").fetchone()
            return row["value"] if row else None

    @staticmethod
    def _remember(key: str):
        with storage_service._get_connection() as conn:
            conn.execute("INSERT INTO app_preferences(key, value) VALUES ('local_model', ?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key,))

    def inventory(self, refresh: bool = False) -> ModelInventory:
        with self._lock:
            config = (settings.LLM_PROVIDER, settings.LLM_BASE_URL, settings.LLM_MODEL)
            message = "Models run in external local servers; SYNORA never downloads or unloads them."
            if not (self._pending or self._selecting) and (refresh or config != self._configuration or time.monotonic() - self._refreshed > 15):
                discovered = {}
                try:
                    providers = self._providers()
                    for provider in providers:
                        try:
                            for model in provider.discover():
                                if model.verifiable and (model.key, model.revision) in self._verified:
                                    model.compatible = True
                                    if "chat" not in model.capabilities:
                                        model.capabilities.append("chat")
                                    model.reason = None
                                discovered[model.key] = (model, provider)
                        except (InferenceError, ValueError, TypeError, AttributeError):
                            continue
                except (InferenceError, ValueError) as exc:
                    message = str(exc)
                self._models = discovered
                self._configuration = config
                self._refreshed = time.monotonic()
            saved = self._saved_selection()
            compatible = [model for model, _ in self._models.values() if model.compatible]
            selected = next((model for model in compatible if model.key == saved), None)
            if saved and selected is None:
                # A removed explicit selection cannot silently change the model.
                if saved in self._models and self._models[saved][0].verifiable:
                    message = "The selected model needs a chat capability check. Select it to verify this runtime session."
                else:
                    message = "The selected model is unavailable. Select another model or use Standard mode."
            elif selected is None and settings.LLM_MODEL != "auto":
                selected = next((model for model in compatible if model.id == settings.LLM_MODEL), None)
                if selected is None:
                    message = "The configured model is unavailable or incompatible. Standard mode remains available."
            elif selected is None and compatible:
                selected = compatible[0]  # Stable runtime order, never a model-name preference.
            if selected is not None and saved is None:
                self._remember(selected.key)
            if not compatible and message.startswith("Models run"):
                message = "No compatible local model is available. Standard mode remains available."
            return ModelInventory(models=[model for model, _ in self._models.values()],
                                  selectedKey=selected.key if selected else None, ready=selected is not None,
                                  busy=self._pending > 0 or self._selecting, message=message)

    def select(self, key: str) -> ModelInventory:
        with self._lock:
            if self._pending or self._selecting:
                raise InferenceError("Wait for active or queued inference before switching models.")
            self.inventory(refresh=True)
            pair = self._models.get(key)
            if pair is None or not (pair[0].compatible or pair[0].verifiable):
                raise InferenceError("This model is missing or does not expose a compatible chat capability.")
            self._selecting = True
        try:
            if not pair[0].compatible:
                # Only an explicitly selected unknown-task model is initialized.
                # Discovery itself never probes every model with generation.
                checked, _ = self.generate([{"role": "user", "content":
                    "This is a capability check. Return the JSON object {\"compatible\": true}."}],
                    CapabilityCheck, snapshot=pair, timeout_seconds=60, _selection_probe=True)
                if not checked.compatible:
                    raise InferenceError("This model did not pass the instruction-following capability check.")
                with self._lock:
                    self._verified.add((pair[0].key, pair[0].revision))
                    pair[0].compatible = True
                    pair[0].capabilities.append("chat")
                    pair[0].reason = None
            with self._lock:
                self._remember(key)
        finally:
            with self._lock:
                self._selecting = False
        return self.inventory()

    def snapshot(self) -> tuple[LocalModel, GenerativeProvider]:
        with self._lock:
            if self._selecting:
                raise InferenceError("Wait for model verification to finish before generating.")
            inventory = self.inventory()
            if not inventory.ready or inventory.selectedKey is None:
                raise InferenceError(inventory.message)
            model, provider = self._models[inventory.selectedKey]
            return model.model_copy(deep=True), provider

    def generate(self, messages: list[dict[str, str]], response_type: type[ResponseModel] | None = None,
                 cancel: threading.Event | None = None,
                 snapshot: tuple[LocalModel, GenerativeProvider] | None = None,
                 timeout_seconds: float | None = None, _selection_probe: bool = False):
        cancel = cancel or threading.Event()
        with self._lock:
            if self._selecting and not _selection_probe:
                raise InferenceError("Wait for model verification to finish before generating.")
            if self._pending >= 1 + min(max(settings.LLM_MAX_PENDING_REQUESTS, 0), 8):
                raise InferenceError("The local inference queue is full. Retry when another request finishes.")
            model, provider = snapshot or self.snapshot()
            self._pending += 1
        deadline = time.monotonic() + min(max(settings.LLM_TIMEOUT_SECONDS, 1), timeout_seconds or 600)
        acquired = False
        try:
            while not acquired:
                if cancel.is_set():
                    raise InferenceError("Generation was cancelled.")
                if time.monotonic() >= deadline:
                    raise InferenceError("The inference queue timed out.")
                acquired = self._inference.acquire(timeout=0.05)
            schema = response_type.model_json_schema() if response_type else None
            request_messages = structured_messages(messages, schema, model)
            for attempt in range(2):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or cancel.is_set():
                    raise InferenceError("Generation was cancelled or timed out.")
                result = provider.generate(model, request_messages, schema, cancel, remaining)
                if response_type is None:
                    return result
                try:
                    parsed = response_type.model_validate_json(result.text)
                    return parsed, result
                except ValidationError as exc:
                    if attempt:
                        raise InferenceError("The model returned invalid structured output after correction.") from exc
                    # Do not echo potentially sensitive output into an error log.
                    request_messages = list(request_messages) + [{"role": "user", "content":
                        "The response failed schema validation. Return only valid JSON with all required keys."}]
            raise InferenceError("Structured generation did not complete.")
        finally:
            if acquired:
                self._inference.release()
            with self._lock:
                self._pending -= 1


model_manager = ModelManager()
