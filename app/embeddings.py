from __future__ import annotations

from math import sqrt
from typing import Protocol, Sequence


class EmbeddingProvider(Protocol):
    name: str
    dimensions: int

    def embed(self, text: str) -> Sequence[float]: ...


class DemoEmbeddingProvider:
    """Deterministic workshop provider; not a semantic model."""

    name = "educational-keyword-v1"
    dimensions = 3

    _topics = (
        {"password", "login", "account", "credential", "reset"},
        {"vpn", "network", "connection", "remote", "wifi"},
        {"expense", "travel", "receipt", "reimbursement", "claim"},
    )

    def embed(self, text: str) -> list[float]:
        words = {word.strip(".,?!:;()[]{}\"").lower() for word in text.split()}
        values = [1.0 + sum(word in words for word in topic) for topic in self._topics]
        length = sqrt(sum(value * value for value in values))
        return [value / length for value in values]


embedding_provider: EmbeddingProvider = DemoEmbeddingProvider()
