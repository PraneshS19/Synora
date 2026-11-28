from abc import ABC, abstractmethod
import threading
from typing import Any
from app.config import settings

_INDICTRANS2_CACHE: dict[str, tuple[Any, Any, str, Any]] = {}
_INDICTRANS2_LOCK = threading.Lock()
_INDICTRANS2_INFERENCE_LOCK = threading.Lock()
CHECKPOINT_REVISIONS = {
    "prajdabre/rotary-indictrans2-en-indic-dist-200M": "23249dd48107a6207a4ac1fba62789c884458f0f",
    "prajdabre/rotary-indictrans2-indic-en-dist-200M": "00213ee82929050694b162123bb26a8dc177cdae",
}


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
    The supported Rotary checkpoint model cards declare MIT.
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
                    "(install backend/requirements-ai.txt)"
                )

        if missing:
            raise RuntimeError(
                f"IndicTrans2 Python dependencies are missing: {', '.join(missing)}. "
                f"Install them before selecting TRANSLATION_PROVIDER=indictrans2."
            )

    @staticmethod
    def _load_bundle(model_repo: str) -> tuple[Any, Any, str, Any]:
        revision = CHECKPOINT_REVISIONS.get(model_repo)
        if revision is None:
            raise ValueError("IndicTrans2 requires a supported, pinned checkpoint. See backend/.env.example.")
        with _INDICTRANS2_LOCK:
            if model_repo in _INDICTRANS2_CACHE:
                return _INDICTRANS2_CACHE[model_repo]

            import torch
            from app.providers.indictrans_compat import load_rotary_model
            from app.providers.indictrans_tokenizer import IndicTransTokenizer

            device = "cuda" if torch.cuda.is_available() else "cpu"
            try:
                tokenizer = IndicTransTokenizer.from_pretrained(
                    model_repo, revision=revision, local_files_only=True,
                )
                model = load_rotary_model(
                    model_repo, revision, dtype=torch.float16 if device == "cuda" else torch.float32,
                )
            except OSError as exc:
                raise RuntimeError(
                    f"The pinned IndicTrans2 checkpoint '{model_repo}' is unavailable locally. "
                    "Prepare the pinned models as described in README or select TRANSLATION_PROVIDER=local."
                ) from exc
            model = model.to(device)
            model.eval()

            try:
                from IndicTransToolkit.processor import IndicProcessor
            except ImportError:
                from indictranstoolkit.processor import IndicProcessor
            ip = IndicProcessor(inference=True)

            bundle = (tokenizer, model, device, ip)
            _INDICTRANS2_CACHE[model_repo] = bundle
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

        tokenizer, model, device, processor = bundle
        results: list[str] = []

        for start in range(0, len(segments), batch_size):
            chunk = segments[start : start + batch_size]
            # The toolkit queues number/URL placeholders during preprocessing.
            # A failed tokenization or generation must not contaminate later calls.
            ip = type(processor)(inference=True)
            batch = ip.preprocess_batch(list(chunk), src_lang=src_code, tgt_lang=tgt_code)
            inputs = tokenizer(
                batch,
                padding="longest",
                return_tensors="pt",
            ).to(device)
            if inputs.input_ids.shape[1] > 256:
                raise ValueError("A source segment exceeds 256 model tokens. Split it into shorter paragraphs or sentences.")

            with torch.no_grad():
                generated = model.generate(
                    **inputs,
                    use_cache=False,
                    min_length=0,
                    max_length=256,
                    num_beams=5,
                    num_return_sequences=1,
                )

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

        if src_code == tgt_code:
            raise ValueError("Source and target languages must differ.")
        # Preprocessing and target-tokenizer mode both mutate the shared bundle.
        with _INDICTRANS2_INFERENCE_LOCK:
            if src_code != "eng_Latn":
                indic_en = self._load_bundle(settings.INDICTRANS2_INDIC_EN_MODEL)
                segments = self._run_batch(segments, src_code, "eng_Latn", indic_en)
            if tgt_code != "eng_Latn":
                en_indic = self._load_bundle(self.model_name)
                segments = self._run_batch(segments, "eng_Latn", tgt_code, en_indic)
        return segments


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
