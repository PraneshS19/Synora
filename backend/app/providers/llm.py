from abc import ABC, abstractmethod
import re
from app.config import settings


class LLMProvider(ABC):
    @abstractmethod
    def generate(self, prompt: str, system_instruction: str = "") -> str:
        pass


class LocalExtractiveLLMProvider(LLMProvider):
    """
    Built-in local grounded extractive synthesizer.
    Produces answers strictly by locating direct evidence in the retrieved passages.
    Never hallucinates or fabricates citations.
    """
    _STOPWORDS = {
        "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
        "is", "are", "was", "were", "the", "a", "an", "in", "on", "at", "to",
        "for", "of", "with", "by", "does", "do", "did", "can", "could", "should",
        "would", "about", "any", "and", "or", "if", "that", "this", "these", "those",
    }

    def generate(self, prompt: str, system_instruction: str = "") -> str:
        context_match = re.search(r"Context:\s*(.*?)\s*Question:\s*(.*)", prompt, re.DOTALL | re.IGNORECASE)
        if not context_match:
            return "Based on the available evidence, no direct statement was found to answer this inquiry."

        context = context_match.group(1).strip()
        question = context_match.group(2).strip()

        q_words = [
            w.lower()
            for w in re.findall(r"\w+", question)
            if w.lower() not in self._STOPWORDS and len(w) > 1
        ]
        if not q_words:
            q_words = [w.lower() for w in re.findall(r"\w+", question)]

        # Strip passage header markers like "[file.pdf | Page 2]: " before sentence scoring
        cleaned_blocks = [
            re.sub(r"^\[[^\]]+\]:\s*", "", block.strip())
            for block in re.split(r"\n\s*\n", context)
            if block.strip()
        ]
        sentences: list[str] = []
        for block in cleaned_blocks:
            protected = re.sub(
                r"\b(Dr|Mr|Mrs|Ms|Prof|St|Sr|Jr|Rs|No|vs|etc|e\.g|i\.e)\.",
                r"\1<DOT>",
                block,
            )
            for sent in re.split(r"(?<=[.!?])\s+|\n+", protected):
                s = sent.replace("<DOT>", ".").strip()
                if len(s) > 15:
                    sentences.append(s)

        scored: list[tuple[float, int, str]] = []
        for idx, sentence in enumerate(sentences):
            s_words = set(w.lower() for w in re.findall(r"\w+", sentence))
            overlap = sum(1 for qw in q_words if qw in s_words)
            if overlap > 0:
                score = overlap / (len(q_words) + 1e-5)
                scored.append((score, idx, sentence))

        scored.sort(key=lambda x: (-x[0], x[1]))

        if not scored or scored[0][0] < 0.2:
            return "No sufficient evidence was found in the private collection to answer this question."

        # Keep top 3 sentences, deduplicated and ordered naturally
        chosen: list[tuple[int, str]] = []
        seen_norm: set[str] = set()
        for _, idx, sent in scored:
            norm = sent.lower()
            if norm not in seen_norm:
                seen_norm.add(norm)
                chosen.append((idx, sent))
            if len(chosen) >= 3:
                break
        chosen.sort(key=lambda x: x[0])
        return " ".join(sent for _, sent in chosen)


class OpenAILLMProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", model_name: str = "gpt-4o-mini"):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is not set.")
        import httpx
        self.client = httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {api_key}"}, timeout=60.0)
        self.model_name = model_name

    def generate(self, prompt: str, system_instruction: str = "") -> str:
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        res = self.client.post("/chat/completions", json={
            "model": self.model_name,
            "messages": messages,
            "temperature": 0.1
        })
        res.raise_for_status()
        data = res.json()
        return data["choices"][0]["message"]["content"].strip()


class OllamaLLMProvider(LLMProvider):
    """Local Ollama OpenAI-compatible/native chat provider."""
    def __init__(self, base_url: str = "http://localhost:11434", model_name: str = "llama3.2"):
        import httpx
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=120.0)
        self.model_name = model_name

    def generate(self, prompt: str, system_instruction: str = "") -> str:
        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})
        res = self.client.post("/api/chat", json={
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0.1},
        })
        res.raise_for_status()
        data = res.json()
        return data.get("message", {}).get("content", "").strip()


def get_llm_provider() -> LLMProvider:
    provider_name = settings.LLM_PROVIDER.lower()
    if provider_name == "local":
        return LocalExtractiveLLMProvider()
    elif provider_name == "ollama":
        return OllamaLLMProvider(settings.OLLAMA_BASE_URL, settings.OLLAMA_MODEL)
    elif provider_name == "openai":
        if not settings.OPENAI_API_KEY:
            raise RuntimeError(
                "OpenAI LLM provider requested, but OPENAI_API_KEY is not configured in .env."
            )
        return OpenAILLMProvider(settings.OPENAI_API_KEY, settings.OPENAI_BASE_URL, settings.OPENAI_MODEL)
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: '{provider_name}'. Supported: 'local', 'ollama', 'openai'.")
