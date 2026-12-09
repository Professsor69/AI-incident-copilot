"""
Dense Vector Index — Phase 3.2

Wraps ChromaDB with a local sentence-transformers embedding model for
semantic similarity search, plus a lightweight zero-PyTorch 384-dim
hashed subword/token embedding fallback for 512 MB cloud containers (e.g. Render Free).
"""

import hashlib
import math
import os
import re
from contextlib import suppress
from typing import Any

import chromadb

from api.config import settings

EMBED_MODEL = "all-MiniLM-L6-v2"
LIGHTWEIGHT_DIM = 384


def _use_lightweight_mode() -> bool:
    return os.getenv("RAG_LIGHTWEIGHT", "").strip().lower() in {"1", "true", "yes"}


def _resolve_local_model(model_name: str | None) -> str:
    """Resolve the local SentenceTransformer model, ignoring OpenAI model IDs in .env."""
    candidate = model_name or settings.embedding_model
    if not candidate or candidate.startswith("text-embedding-"):
        return EMBED_MODEL
    return candidate


def _lightweight_embed(text: str, dim: int = LIGHTWEIGHT_DIM) -> list[float]:
    """Deterministic 384-dim L2-normalized token + char-trigram projection (zero PyTorch)."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9_]+", text.lower())
    features: list[tuple[str, float]] = [(tok, 1.5) for tok in tokens]
    for tok in tokens:
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append((f"tri:{tok[i : i + 3]}", 0.5))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class DenseSearch:
    """ChromaDB-backed dense vector search (SentenceTransformer or lightweight fallback)."""

    COLLECTION_NAME = "runbooks"

    def __init__(
        self,
        db_folder: str | None = None,
        model_name: str | None = None,
        reset: bool = False,
    ) -> None:
        self.db_folder = db_folder or settings.chroma_db_path
        self.model_name = _resolve_local_model(model_name)
        self.client = chromadb.PersistentClient(path=self.db_folder)

        if reset:
            self.reset_collection()
        else:
            self.collection = self.client.get_or_create_collection(self.COLLECTION_NAME)

        self._model: Any = None
        self._lightweight = _use_lightweight_mode()

    def _get_model(self) -> Any | None:
        """Lazily load SentenceTransformer if available and not in lightweight mode."""
        if self._lightweight:
            return None
        if self._model is not None:
            return self._model

        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]

            print(f"   Loading embedding model: {self.model_name} (downloads once on first run)...")
            self._model = SentenceTransformer(self.model_name)
            return self._model
        except ImportError:
            self._lightweight = True
            return None

    def _encode_texts(self, texts: list[str]) -> list[list[float]]:
        model = self._get_model()
        if model is None:
            return [_lightweight_embed(t) for t in texts]
        vectors: list[list[float]] = model.encode(texts, show_progress_bar=False).tolist()
        return vectors

    def reset_collection(self) -> None:
        """Delete and recreate the ChromaDB collection for a clean re-index."""
        with suppress(Exception):
            self.client.delete_collection(self.COLLECTION_NAME)
        self.collection = self.client.create_collection(self.COLLECTION_NAME)

    def count(self) -> int:
        """Return the number of vectors currently stored in ChromaDB."""
        return int(self.collection.count())

    def add_chunks(self, chunks: list[dict]) -> None:
        """
        Embeds all chunks locally and upserts into ChromaDB.

        Args:
            chunks: List of dicts with keys: id, text, source.
        """
        if not chunks:
            return

        texts = [c["text"] for c in chunks]
        ids = [c["id"] for c in chunks]
        metadatas = [{"source": c["source"]} for c in chunks]
        embeddings = self._encode_texts(texts)

        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,  # type: ignore[arg-type]
            documents=texts,
            metadatas=metadatas,  # type: ignore[arg-type]
        )

    def get_all_chunks(self) -> list[dict]:
        """Return all stored chunks from ChromaDB (used to hydrate BM25 without re-embedding)."""
        stored = self.collection.get(include=["documents", "metadatas"])
        ids = stored.get("ids") or []
        docs = stored.get("documents") or []
        metas = stored.get("metadatas") or []

        chunks: list[dict] = []
        for idx, chunk_id in enumerate(ids):
            meta = metas[idx] if idx < len(metas) and metas[idx] else {}
            chunks.append(
                {
                    "id": chunk_id,
                    "text": docs[idx] if idx < len(docs) else "",
                    "source": meta.get("source", ""),
                }
            )
        return chunks

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        """
        Embeds the query locally and returns top-k nearest neighbours.

        Args:
            query: Free-text incident description.
            top_k: Maximum number of results to return.

        Returns:
            List of dicts with keys: id, text, source.
        """
        total = self.count()
        if total == 0 or top_k <= 0:
            return []

        query_vector = self._encode_texts([query])[0]

        results = self.collection.query(
            query_embeddings=[query_vector],  # type: ignore[arg-type]
            n_results=min(top_k, total),
        )

        search_results = []
        if results["ids"] and results["ids"][0]:
            for i in range(len(results["ids"][0])):
                search_results.append(
                    {
                        "id": results["ids"][0][i],
                        "text": results["documents"][0][i],  # type: ignore[index]
                        "source": results["metadatas"][0][i]["source"],  # type: ignore[index]
                    }
                )
        return search_results
