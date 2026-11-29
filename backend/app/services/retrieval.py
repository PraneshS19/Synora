"""Unicode BM25 and reciprocal-rank fusion over existing collection passages."""

from collections import Counter
import math

import regex


def lexical_tokens(text: str) -> list[str]:
    return regex.findall(r"[\p{L}\p{M}\p{N}]+(?:[._/-][\p{L}\p{M}\p{N}]+)*", text.casefold())


def bm25_scores(query: str, texts: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Okapi BM25 with positive Robertson IDF; documents are not normalized away."""
    documents = [Counter(lexical_tokens(text)) for text in texts]
    lengths = [sum(doc.values()) for doc in documents]
    average = sum(lengths) / len(lengths) if lengths else 0
    stopwords = set("the a an is are was were what when where which who why how do does did of on at to in for with and".split())
    terms = set(lexical_tokens(query)) - stopwords
    frequencies = Counter(term for doc in documents for term in doc if term in terms)
    result = []
    for doc, length in zip(documents, lengths):
        score = 0.0
        for term in terms:
            frequency = doc.get(term, 0)
            if frequency:
                idf = math.log(1 + (len(documents) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
                denominator = frequency + k1 * (1 - b + b * length / (average or 1))
                score += idf * frequency * (k1 + 1) / denominator
        result.append(score)
    return result


def reciprocal_rank_fusion(rankings: list[list[str]], limit: int = 12, k: int = 60) -> list[tuple[str, float]]:
    if k < 1 or limit < 1:
        raise ValueError("Rank fusion requires positive limits.")
    totals: dict[str, float] = {}
    best_rank: dict[str, int] = {}
    for ranking in rankings:
        # Duplicates within one retriever cannot amplify a passage's score.
        for rank, identity in enumerate(dict.fromkeys(ranking), 1):
            totals[identity] = totals.get(identity, 0) + 1 / (k + rank)
            best_rank[identity] = min(best_rank.get(identity, rank), rank)
    return sorted(totals.items(), key=lambda pair: (-pair[1], best_rank[pair[0]], pair[0]))[:limit]
