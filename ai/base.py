"""Provider interfaces and shared helpers for the AI layer."""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod


class ProviderError(RuntimeError):
    """Raised when a remote AI provider fails; callers fall back to local mode."""


class EmbeddingProvider(ABC):
    name: str = "embedding"
    model: str = ""

    @abstractmethod
    def embed(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        """Return one embedding vector per input text."""


class RerankProvider(ABC):
    name: str = "rerank"
    model: str = ""

    @abstractmethod
    def rerank(self, query: str, documents: list[str]) -> list[float]:
        """Return a 0-1 relevance score aligned with ``documents``."""


class LLMProvider(ABC):
    name: str = "llm"
    model: str = ""

    @abstractmethod
    def generate(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = True,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> str:
        """Generate a completion and return the raw text."""


def extract_json(text: str) -> dict | None:
    """Extract the first JSON object from an LLM response."""
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(cleaned[start : end + 1])
        except Exception:
            return None
    return None
