from abc import ABC, abstractmethod
import threading
from typing import Any
from app.config import settings

_INDICTRANS2_CACHE: dict[str, tuple[Any, Any, str, Any]] = {}
_INDICTRANS2_LOCK = threading.Lock()


class TranslationProvider(ABC):
    @abstractmethod
    def translate_segments(self, segments: list[str], source_lang: str, target_lang: str) -> list[str]:
        pass


class LocalTranslationProvider(TranslationProvider):
    """
    Local translation provider when no neural MT model (IndicTrans2) is active.
    Returns blank drafts for segments so the user can manually enter translations.
    Never produces glossary substitutions, unchanged English, or mixed-language text.
    """
    def translate_segments(self, segments: list[str], source_lang: str, target_lang: str) -> list[str]:
        return ["" for _ in segments]


class IndicTrans2Provider(TranslationProvider):
    """
    AI4Bharat IndicTrans2 Neural Machine Translation integration.
    Supports English <-> Indic directions using local HuggingFace cache checkpoints.
    License: MIT / CC-BY 4.0.
    """

    _LANG_MAP: dict[str, str] = {
        "english": "eng_Latn",
        "hindi": "hin_Deva",
        "tamil": "tam_Taml",
        "telugu": "tel_Telu",
        "kannada": "kan_Knda",
        "malayalam": "mal_Mlym",
        "bengali": "ben_Beng",
        "marathi": "mar_Deva",
        "gujarati": "guj_Gujr",
        "punjabi": "pan_Guru",
        "odia": "ori_Orya",
        "assamese": "asm_Beng",
        "urdu": "urd_Arab",
        "nepali": "nep_Deva",
        "sinhala": "sin_Sinh",
    }

    def __init__(self) -> None:
        self.model_name: str = settings.INDICTRANS2_EN_INDIC_MODEL
        self._check_dependencies()
        # Eagerly verify/load default En->Indic bundle so missing weights fail explicitly at init
        self._tokenizer, self._model, self._device, self._ip = self._load_bundle(
            self.model_name,
            fallback_candidates=(
                "prajdabre/rotary-indictrans2-en-indic-dist-200M",
                "naklitechie/indictrans2-en-indic-dist-200M",
                "ai4bharat/indictrans2-en-indic-dist-200M",
            ),
        )

    @staticmethod
    def _check_dependencies() -> None:
        missing: list[str] = []
        for pkg in ("transformers", "torch", "sentencepiece"):
            try:
                __import__(pkg)
            except ImportError:
                missing.append(pkg)
        try:
            __import__("IndicTransToolkit")
        except ImportError:
            try:
                __import__("indictranstoolkit")
            except ImportError:
                missing.append(
                    "IndicTransToolkit "
                    "(pip install git+https://github.com/VarunGumma/IndicTransToolkit.git)"
                )

        if missing:
            raise RuntimeError(
                f"IndicTrans2 Python dependencies are missing: {', '.join(missing)}. "
                f"Install them before selecting TRANSLATION_PROVIDER=indictrans2."
            )

    @staticmethod
    def _load_bundle(model_repo: str, fallback_candidates: tuple[str, ...] = ()) -> tuple[Any, Any, str, Any]:
        with _INDICTRANS2_LOCK:
            if model_repo in _INDICTRANS2_CACHE:
                return _INDICTRANS2_CACHE[model_repo]

            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            candidates = [model_repo]
            if "dist-200M" in model_repo:
                for fb in fallback_candidates:
                    if fb not in candidates:
                        candidates.append(fb)

            last_err = None
            tokenizer = None
            model = None
            resolved_name = model_repo
            for candidate in candidates:
                if candidate in _INDICTRANS2_CACHE:
                    return _INDICTRANS2_CACHE[candidate]
                try:
                    tokenizer = AutoTokenizer.from_pretrained(
                        candidate,
                        trust_remote_code=True,
                        local_files_only=True,
                    )
                    model = AutoModelForSeq2SeqLM.from_pretrained(
                        candidate,
                        trust_remote_code=True,
                        torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                        low_cpu_mem_usage=True,
                        local_files_only=True,
                    )
                    resolved_name = candidate
                    break
                except (OSError, ValueError, EnvironmentError) as exc:
                    last_err = exc

            if tokenizer is None or model is None:
                raise RuntimeError(
                    f"IndicTrans2 model weights for '{model_repo}' are not present in "
                    f"the local HuggingFace cache. Download them first:\n"
                    f"  huggingface-cli download {model_repo}\n"
                    f"Or choose a different provider: TRANSLATION_PROVIDER=local\n"
                    f"(Underlying error: {last_err})"
                )

            device = "cuda" if torch.cuda.is_available() else "cpu"
            model = model.to(device)
            model.eval()

            try:
                from IndicTransToolkit.processor import IndicProcessor
            except ImportError:
                from indictranstoolkit.processor import IndicProcessor
            ip = IndicProcessor(inference=True)

            bundle = (tokenizer, model, device, ip)
            _INDICTRANS2_CACHE[model_repo] = bundle
            _INDICTRANS2_CACHE[resolved_name] = bundle
            return bundle

    @classmethod
    def _resolve_lang_code(cls, lang_name: str) -> str:
        key = lang_name.strip().lower()
        code = cls._LANG_MAP.get(key)
        if code is None:
            supported = ", ".join(sorted(cls._LANG_MAP.keys()))
            raise ValueError(
                f"Language '{lang_name}' is not supported by IndicTrans2. "
                f"Supported: {supported}"
            )
        return code

    def _run_batch(
        self,
        segments: list[str],
        src_code: str,
        tgt_code: str,
        bundle: tuple[Any, Any, str, Any],
        batch_size: int = 16,
    ) -> list[str]:
        import torch

        tokenizer, model, device, ip = bundle
        results: list[str] = []

        for start in range(0, len(segments), batch_size):
            chunk = segments[start : start + batch_size]
            batch = ip.preprocess_batch(list(chunk), src_lang=src_code, tgt_lang=tgt_code)
            inputs = tokenizer(
                batch,
                padding="longest",
                truncation=True,
                max_length=256,
                return_tensors="pt",
            ).to(device)

            with torch.no_grad():
                generated = model.generate(
                    **inputs,
                    use_cache=False,
                    min_length=0,
                    max_length=256,
                    num_beams=5,
                    num_return_sequences=1,
                )

            with tokenizer.as_target_tokenizer():
                decoded = tokenizer.batch_decode(
                    generated,
                    skip_special_tokens=True,
                    clean_up_tokenization_spaces=True,
                )

            translations = ip.postprocess_batch(decoded, lang=tgt_code)
            if len(translations) != len(chunk):
                raise RuntimeError("IndicTrans2 returned an unexpected number of segments.")
            results.extend(translations)

        return results

    def translate_segments(
        self,
        segments: list[str],
        source_lang: str,
        target_lang: str,
    ) -> list[str]:
        if not segments:
            return []

        src_code = self._resolve_lang_code(source_lang)
        tgt_code = self._resolve_lang_code(target_lang)

        if src_code == "eng_Latn" and tgt_code != "eng_Latn":
            bundle = (self._tokenizer, self._model, self._device, self._ip)
            return self._run_batch(segments, src_code, tgt_code, bundle)

        if src_code != "eng_Latn" and tgt_code == "eng_Latn":
            indic_en_bundle = self._load_bundle(
                settings.INDICTRANS2_INDIC_EN_MODEL,
                fallback_candidates=(
                    "prajdabre/rotary-indictrans2-indic-en-dist-200M",
                    "ai4bharat/indictrans2-indic-en-dist-200M",
                ),
            )
            return self._run_batch(segments, src_code, tgt_code, indic_en_bundle)

        if src_code != "eng_Latn" and tgt_code != "eng_Latn":
            # Pivot via English when translating between two Indic languages
            indic_en_bundle = self._load_bundle(
                settings.INDICTRANS2_INDIC_EN_MODEL,
                fallback_candidates=(
                    "prajdabre/rotary-indictrans2-indic-en-dist-200M",
                    "ai4bharat/indictrans2-indic-en-dist-200M",
                ),
            )
            en_segments = self._run_batch(segments, src_code, "eng_Latn", indic_en_bundle)
            en_indic_bundle = (self._tokenizer, self._model, self._device, self._ip)
            return self._run_batch(en_segments, "eng_Latn", tgt_code, en_indic_bundle)

        raise ValueError(f"Unsupported translation direction: {source_lang} -> {target_lang}")


class NullTranslationProvider(TranslationProvider):
    """
    Provider when no translation model is configured (TRANSLATION_PROVIDER=none).
    Returns blank translations for segments, explicitly signaling that no model is active.
    """
    def translate_segments(self, segments: list[str], source_lang: str, target_lang: str) -> list[str]:
        return ["" for _ in segments]


def get_translation_provider() -> TranslationProvider:
    provider_name = settings.TRANSLATION_PROVIDER.lower()
    if provider_name in ("none", "null", "unconfigured", ""):
        return NullTranslationProvider()
    elif provider_name == "local":
        return LocalTranslationProvider()
    elif provider_name == "indictrans2":
        return IndicTrans2Provider()
    else:
        raise ValueError(
            f"Unknown TRANSLATION_PROVIDER: '{provider_name}'. Supported: 'local', 'indictrans2', 'none'."
        )
