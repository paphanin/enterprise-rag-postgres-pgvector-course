from __future__ import annotations

from math import sqrt
from typing import Protocol, Sequence


class EmbeddingProvider(Protocol):
    name: str
    dimensions: int

    def embed(self, text: str) -> Sequence[float]: ...


    def passages(self, texts: list[str]) -> list[list[float]]: ...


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

    def passages(self, texts):
        return [self.embed(text) for text in texts]

    def queries(self, texts):
        return self.passages(texts), {"tokenizer": 0.0, "truncations": 0}


E5_REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
E5_NAME = f"intfloat/multilingual-e5-small@{E5_REV}:mean-l2-v1"


def create_provider():
    from app.config import settings
    if settings.provider == "demo":
        return DemoEmbeddingProvider()
    from app.e5 import E5
    return E5(settings)
