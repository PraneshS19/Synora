"""Conservative UTF-8 budgets preserve multilingual evidence and boundary context."""

import re


def evidence_chunks(text: str, max_bytes: int = 800, overlap_bytes: int = 120) -> list[str]:
    if max_bytes < 16 or not 0 <= overlap_bytes < max_bytes // 2:
        raise ValueError("Invalid evidence chunk budget.")
    # Whitespace normalization matches quotation verification; no words are
    # discarded. Exceptionally long tokens are split at Unicode boundaries.
    units = []
    for word in re.findall(r"\S+", text):
        part = ""
        for character in word:
            if len((part + character).encode()) > max_bytes:
                units.append(part)
                part = ""
            part += character
        if part:
            units.append(part)
    chunks, current = [], []
    for unit in units:
        if current and len(" ".join(current + [unit]).encode()) > max_bytes:
            chunks.append(" ".join(current))
            tail = []
            for word in reversed(current):
                if len(" ".join([word] + tail).encode()) > overlap_bytes:
                    break
                tail.insert(0, word)
            while tail and len(" ".join(tail + [unit]).encode()) > max_bytes:
                tail.pop(0)
            current = tail
        current.append(unit)
    if current:
        chunks.append(" ".join(current))
    return chunks
