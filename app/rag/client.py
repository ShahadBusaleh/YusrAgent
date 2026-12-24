"""Qdrant client: a server when QDRANT_URL is set, else inside this process."""

from __future__ import annotations

import logging
import threading

from qdrant_client import QdrantClient

from app.config import get_settings

logger = logging.getLogger(__name__)

_local_client: QdrantClient | None = None
_local_lock = threading.Lock()


def _build_local_client() -> QdrantClient:
    from app.rag.ingest import index_policies

    client = QdrantClient(":memory:")
    count = index_policies(client)
    logger.info("Built the in-process policy index: %d chunks", count)
    return client


def get_qdrant_client() -> QdrantClient:
    """Without QDRANT_URL, policy_texts/ is indexed in memory on first use and
    kept for the life of the process, so the app needs no vector service."""
    settings = get_settings()
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None)

    global _local_client
    with _local_lock:
        if _local_client is None:
            _local_client = _build_local_client()
        return _local_client
