"""Application configuration.

All model names, API keys and the abstention threshold are configuration driven
(environment variables or a .env file) so AI providers stay swappable.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent

load_dotenv(ROOT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)) or default)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)) or default)
    except ValueError:
        return default


class Settings:
    """Runtime settings resolved from environment variables."""

    def __init__(self) -> None:
        self.data_dir = Path(_env("AUTOPSY_DATA_DIR", str(BACKEND_DIR / "data"))).resolve()
        self.uploads_dir = self.data_dir / "uploads"
        self.chroma_dir = self.data_dir / "chroma"
        self.reports_dir = self.data_dir / "reports"
        self.database_url = _env("DATABASE_URL", f"sqlite:///{self.data_dir / 'autopsy.db'}")

        # Retrieval parameters
        self.abstention_threshold = _env_float("ABSTENTION_THRESHOLD", 0.35)
        self.top_k_semantic = _env_int("TOP_K_SEMANTIC", 15)
        self.top_k_bm25 = _env_int("TOP_K_BM25", 15)
        self.top_k_final = _env_int("TOP_K_FINAL", 6)
        self.related_evidence_limit = _env_int("RELATED_EVIDENCE_LIMIT", 3)

        # Embeddings: auto | local | gemini | voyage
        self.embedding_provider = (_env("EMBEDDING_PROVIDER", "auto") or "auto").lower()
        self.embedding_model = _env("EMBEDDING_MODEL")  # provider specific default applied later
        self.gemini_api_key = _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY")
        self.voyage_api_key = _env("VOYAGE_API_KEY")
        self.gemini_embedding_model = _env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
        self.gemini_embedding_dim = _env_int("GEMINI_EMBEDDING_DIM", 768)
        self.voyage_embedding_model = _env("VOYAGE_EMBEDDING_MODEL", "voyage-3.5")
        self.local_embedding_enabled = (_env("LOCAL_EMBEDDING_ENABLED", "true") or "true").lower() != "false"

        # Reranker: auto | local | cohere | voyage
        self.rerank_provider = (_env("RERANK_PROVIDER", "auto") or "auto").lower()
        self.cohere_api_key = _env("COHERE_API_KEY")
        self.cohere_rerank_model = _env("COHERE_RERANK_MODEL", "rerank-v3.5")
        self.voyage_rerank_model = _env("VOYAGE_RERANK_MODEL", "rerank-2.5")

        # Reasoning LLM: auto | local | gemini | anthropic
        self.reasoning_provider = (_env("REASONING_PROVIDER", "auto") or "auto").lower()
        self.reasoning_model = _env("REASONING_MODEL")
        self.anthropic_api_key = _env("ANTHROPIC_API_KEY")
        self.gemini_reasoning_model = _env("GEMINI_REASONING_MODEL", "gemini-2.5-flash")
        self.anthropic_reasoning_model = _env("ANTHROPIC_REASONING_MODEL", "claude-sonnet-4-5")

        # Extraction / verification LLM: auto | local | gemini | anthropic
        self.verification_provider = (_env("VERIFICATION_PROVIDER", "auto") or "auto").lower()
        self.verification_model = _env("VERIFICATION_MODEL")
        self.gemini_verification_model = _env("GEMINI_VERIFICATION_MODEL", "gemini-2.5-flash-lite")
        self.anthropic_verification_model = _env("ANTHROPIC_VERIFICATION_MODEL", "claude-haiku-4-5")

        # Request timeouts for remote providers (seconds)
        self.provider_timeout = _env_float("PROVIDER_TIMEOUT", 60.0)

        # Default investigator identity shown in the UI
        self.default_investigator = _env("DEFAULT_INVESTIGATOR", "Suprit Yadav")

        # CORS origins for the Vite dev server
        self.cors_origins = [
            o.strip()
            for o in (_env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173") or "").split(",")
            if o.strip()
        ]

    def ensure_dirs(self) -> None:
        for directory in (self.data_dir, self.uploads_dir, self.chroma_dir, self.reports_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings


def reset_settings_cache() -> None:
    get_settings.cache_clear()
