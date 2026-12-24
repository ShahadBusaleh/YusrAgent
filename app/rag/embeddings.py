"""Shared embedding model loader (ONNX, so the app doesn't need PyTorch)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from app.config import get_settings


@lru_cache(maxsize=1)
def get_embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(
        get_settings().embedding_model,
        # The default is the temp folder, which would mean repeat downloads.
        cache_dir=os.getenv("FASTEMBED_CACHE_PATH") or str(Path.home() / ".cache" / "fastembed"),
        # Small hosts: one thread and no memory arena keep the API near 350 MB.
        threads=1,
        enable_cpu_mem_arena=False,
    )


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Unit-length vectors, one per text."""
    return [v.tolist() for v in get_embedder().embed(texts, batch_size=1)]


def embed_text(text: str) -> list[float]:
    return embed_texts([text])[0]


def embedding_dim() -> int:
    return int(get_embedder().embedding_size)
