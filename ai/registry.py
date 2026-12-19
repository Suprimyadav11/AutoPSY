"""Provider registry: picks configured remote providers and falls back to local mode."""
from __future__ import annotations

import logging
import threading

from ..config import Settings, get_settings
from .base import EmbeddingProvider, LLMProvider, ProviderError, RerankProvider
from .local import LocalEmbeddings, LocalReranker
from .remote import (
    AnthropicLLM,
    CohereReranker,
    GeminiEmbeddings,
    GeminiLLM,
    VoyageEmbeddings,
    VoyageReranker,
)

logger = logging.getLogger("autopsy.registry")

_lock = threading.RLock()
_local_embedder: LocalEmbeddings | None = None
_local_reranker: LocalReranker | None = None
_rerank_provider_cache: dict[str, RerankProvider | None] = {}


def local_embedder() -> LocalEmbeddings:
    global _local_embedder
    with _lock:
        if _local_embedder is None:
            _local_embedder = LocalEmbeddings()
    return _local_embedder


def local_reranker() -> LocalReranker:
    global _local_reranker
    with _lock:
        if _local_reranker is None:
            _local_reranker = LocalReranker(local_embedder())
    return _local_reranker


def _configured_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    mode = settings.embedding_provider
    if mode == "local":
        return None
    if mode in ("auto", "gemini") and settings.gemini_api_key:
        return GeminiEmbeddings(
            settings.gemini_api_key,
            settings.embedding_model or settings.gemini_embedding_model,
            settings.gemini_embedding_dim,
            settings.provider_timeout,
        )
    if mode in ("auto", "voyage") and settings.voyage_api_key:
        return VoyageEmbeddings(
            settings.voyage_api_key,
            settings.embedding_model or settings.voyage_embedding_model,
            settings.provider_timeout,
        )
    if mode not in ("auto", "local", "gemini", "voyage"):
        logger.warning("Unknown EMBEDDING_PROVIDER '%s'; using local embeddings", mode)
    return None


def _configured_rerank_provider(settings: Settings) -> RerankProvider | None:
    mode = settings.rerank_provider
    key = f"{mode}:{settings.cohere_rerank_model}:{settings.voyage_rerank_model}"
    if key in _rerank_provider_cache:
        return _rerank_provider_cache[key]
    provider: RerankProvider | None = None
    if mode == "local":
        provider = None
    elif mode in ("auto", "cohere") and settings.cohere_api_key:
        provider = CohereReranker(settings.cohere_api_key, settings.cohere_rerank_model, settings.provider_timeout)
    elif mode in ("auto", "voyage") and settings.voyage_api_key:
        provider = VoyageReranker(settings.voyage_api_key, settings.voyage_rerank_model, settings.provider_timeout)
    elif mode not in ("auto", "local", "cohere", "voyage"):
        logger.warning("Unknown RERANK_PROVIDER '%s'; using local reranker", mode)
    _rerank_provider_cache[key] = provider
    return provider


def embed_texts(texts: list[str], input_type: str = "document", settings: Settings | None = None) -> tuple[list[list[float]], str]:
    """Embed texts with the configured provider; fall back to local embeddings on failure."""
    settings = settings or get_settings()
    remote = _configured_embedding_provider(settings)
    if remote is not None:
        try:
            vectors = remote.embed(texts, input_type)
            return vectors, f"{remote.name}:{remote.model}"
        except ProviderError as exc:
            logger.warning("Remote embedding provider failed (%s); falling back to local embeddings", exc)
    local = local_embedder()
    vectors = local.embed(texts, input_type)
    return vectors, f"local:{local.active_model}"


def rerank_scores(
    query: str,
    documents: list[str],
    settings: Settings | None = None,
    expanded_query: str | None = None,
) -> tuple[list[float], str]:
    """Score candidates with the configured reranker; fall back to the local reranker on failure.

    Remote rerankers receive the entity-expanded query (so badge IDs / door codes match);
    the local reranker uses the original question for semantic similarity and the
    expanded query for IDF-weighted term coverage.
    """
    settings = settings or get_settings()
    remote = _configured_rerank_provider(settings)
    if remote is not None:
        try:
            scores = remote.rerank(expanded_query or query, documents)
            return scores, f"{remote.name}:{remote.model}"
        except ProviderError as exc:
            logger.warning("Remote reranker failed (%s); falling back to local reranker", exc)
    local = local_reranker()
    scores = local.score(query, documents, expanded_query=expanded_query)
    return scores, f"local:{LocalReranker.name}"


# --------------------------------------------------------------------------- #
# LLM selection (None => local deterministic mode)
# --------------------------------------------------------------------------- #
def _llm_for(mode: str, explicit_model: str | None, settings: Settings) -> LLMProvider | None:
    if mode == "local":
        return None
    if mode in ("auto", "gemini") and settings.gemini_api_key:
        model = explicit_model or settings.gemini_reasoning_model
        return GeminiLLM(settings.gemini_api_key, model, settings.provider_timeout)
    if mode in ("auto", "anthropic") and settings.anthropic_api_key:
        model = explicit_model or settings.anthropic_reasoning_model
        return AnthropicLLM(settings.anthropic_api_key, model, settings.provider_timeout)
    if mode not in ("auto", "local", "gemini", "anthropic"):
        logger.warning("Unknown LLM provider '%s'; using local mode", mode)
    return None


def reasoning_llm(settings: Settings | None = None) -> LLMProvider | None:
    settings = settings or get_settings()
    return _llm_for(settings.reasoning_provider, settings.reasoning_model, settings)


def verification_llm(settings: Settings | None = None) -> LLMProvider | None:
    settings = settings or get_settings()
    return _llm_for(settings.verification_provider, settings.verification_model, settings)


def provider_summary(settings: Settings | None = None) -> dict[str, str]:
    """Describe the active providers without invoking (or loading) any model."""
    settings = settings or get_settings()
    emb = _configured_embedding_provider(settings)
    rer = _configured_rerank_provider(settings)
    reas = reasoning_llm(settings)
    ver = verification_llm(settings)
    return {
        "embedding": f"{emb.name}:{emb.model}" if emb else "local:all-MiniLM-L6-v2 (ONNX, hashed fallback)",
        "rerank": f"{rer.name}:{rer.model}" if rer else "local:semantic + term-coverage heuristic",
        "reasoning": f"{reas.name}:{reas.model}" if reas else "local:extractive grounded generator",
        "verification": f"{ver.name}:{ver.model} + deterministic checks" if ver else "deterministic (citation, metadata, verbatim, claim support)",
        "mode": "remote providers configured" if (emb or rer or reas or ver) else "local mode (no AI API keys configured)",
    }
