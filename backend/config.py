"""Env-driven settings (integration contract §3). Owner: M1.

Nothing is hardcoded anywhere else: provider choices, model ids, paths and
feature flags all come from .env via this module. Import the singleton:

    from backend.config import settings
"""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Anthropic ---
    anthropic_api_key: str = ""
    enrich_model: str = "claude-haiku-4-5-20251001"     # high-volume batched enrichment
    answer_model: str = "claude-sonnet-5"               # query answers + skill synthesis

    # --- embeddings / reranking (local by default: no keys, offline) ---
    embedding_provider: str = "sentence_transformers"
    embedding_model: str = "all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # --- paths ---
    chroma_dir: str = "./data/chroma"
    data_dir: str = "./data"

    # --- feature flags / tuning ---
    enrich_batch_size: int = 15
    enrich_enabled: bool = True
    rerank_enabled: bool = True

    # ---- derived paths (never configured directly) ----
    @property
    def uploads_dir(self) -> Path:
        return Path(self.data_dir) / "uploads"

    @property
    def manifests_dir(self) -> Path:
        return Path(self.data_dir) / "manifests"

    @property
    def status_dir(self) -> Path:
        return Path(self.data_dir) / "status"

    @property
    def enrich_cache_dir(self) -> Path:
        return Path(self.data_dir) / "cache" / "enrich"

    @property
    def fixtures_dir(self) -> Path:
        return Path(self.data_dir) / "fixtures"

    def ensure_dirs(self) -> None:
        """Create every runtime directory. Safe to call repeatedly."""
        for p in (self.uploads_dir, self.manifests_dir, self.status_dir,
                  self.enrich_cache_dir, Path(self.chroma_dir)):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.ensure_dirs()
    return s


settings = get_settings()
