"""Remote AI provider adapters (REST based, no vendor SDK required).

All adapters raise ``ProviderError`` on failure; the registry catches it and falls
back to local mode so the evidence workflow still works.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .base import EmbeddingProvider, LLMProvider, ProviderError, RerankProvider

logger = logging.getLogger("autopsy.remote")

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
VOYAGE_BASE = "https://api.voyageai.com/v1"
COHERE_BASE = "https://api.cohere.com"
ANTHROPIC_BASE = "https://api.anthropic.com/v1"


def _post(url: str, *, headers: dict[str, str], json: dict[str, Any], timeout: float, retries: int = 1) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=json)
            if resp.status_code >= 400:
                raise ProviderError(f"HTTP {resp.status_code} from {url.split('?')[0]}: {resp.text[:300]}")
            return resp.json()
        except ProviderError:
            raise
        except Exception as exc:  # network error / timeout
            last_exc = exc
            if attempt < retries:
                time.sleep(1.0 + attempt)
    raise ProviderError(f"Request to {url.split('?')[0]} failed: {last_exc}")


# --------------------------------------------------------------------------- #
# Embeddings
# --------------------------------------------------------------------------- #
class GeminiEmbeddings(EmbeddingProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, dim: int, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.dim = dim
        self.timeout = timeout

    def embed(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        if not texts:
            return []
        out: list[list[float]] = []
        # Batch in groups to stay well below request limits
        for start in range(0, len(texts), 64):
            batch = texts[start : start + 64]
            task_type = "RETRIEVAL_QUERY" if input_type == "query" else "RETRIEVAL_DOCUMENT"
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": t[:8000]}]},
                        "taskType": task_type,
                        "outputDimensionality": self.dim,
                    }
                    for t in batch
                ]
            }
            data = _post(
                f"{GEMINI_BASE}/models/{self.model}:batchEmbedContents",
                headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=self.timeout,
            )
            embeddings = data.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise ProviderError("Gemini embeddings response size mismatch")
            out.extend([list(map(float, e.get("values", []))) for e in embeddings])
        return out


class VoyageEmbeddings(EmbeddingProvider):
    name = "voyage"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def embed(self, texts: list[str], input_type: str = "document") -> list[list[float]]:
        if not texts:
            return []
        out: list[list[float]] = []
        for start in range(0, len(texts), 64):
            batch = texts[start : start + 64]
            data = _post(
                f"{VOYAGE_BASE}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "input": batch, "input_type": input_type},
                timeout=self.timeout,
            )
            items = sorted(data.get("data", []), key=lambda d: d.get("index", 0))
            if len(items) != len(batch):
                raise ProviderError("Voyage embeddings response size mismatch")
            out.extend([list(map(float, e.get("embedding", []))) for e in items])
        return out


# --------------------------------------------------------------------------- #
# Rerankers
# --------------------------------------------------------------------------- #
class CohereReranker(RerankProvider):
    name = "cohere"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        data = _post(
            f"{COHERE_BASE}/v2/rerank",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json={"model": self.model, "query": query, "documents": documents, "top_n": len(documents)},
            timeout=self.timeout,
        )
        scores = [0.0] * len(documents)
        for item in data.get("results", []):
            idx = item.get("index")
            if isinstance(idx, int) and 0 <= idx < len(documents):
                scores[idx] = max(0.0, min(1.0, float(item.get("relevance_score", 0.0))))
        return scores


class VoyageReranker(RerankProvider):
    name = "voyage"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        data = _post(
            f"{VOYAGE_BASE}/rerank",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json={"model": self.model, "query": query, "documents": documents, "top_k": len(documents)},
            timeout=self.timeout,
        )
        scores = [0.0] * len(documents)
        for item in data.get("data", []):
            idx = item.get("index")
            if isinstance(idx, int) and 0 <= idx < len(documents):
                scores[idx] = max(0.0, min(1.0, float(item.get("relevance_score", 0.0))))
        return scores


# --------------------------------------------------------------------------- #
# LLMs
# --------------------------------------------------------------------------- #
class GeminiLLM(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def generate(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = True,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> str:
        generation_config: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if json_mode:
            generation_config["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": generation_config,
        }
        data = _post(
            f"{GEMINI_BASE}/models/{self.model}:generateContent",
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=self.timeout,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(f"Gemini returned no candidates: {str(data)[:200]}")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ProviderError("Gemini returned an empty response")
        return text


class AnthropicLLM(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def generate(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = True,
        max_tokens: int = 2048,
        temperature: float = 0.0,
    ) -> str:
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        data = _post(
            f"{ANTHROPIC_BASE}/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        if not text:
            raise ProviderError("Anthropic returned an empty response")
        return text
