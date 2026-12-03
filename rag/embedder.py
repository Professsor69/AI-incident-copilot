"""
Dense Vector Index — Phase 3.2

Wraps ChromaDB with a local sentence-transformers embedding model for
semantic similarity search. Runs 100% locally — no API key required.

Model default: all-MiniLM-L6-v2 (from api.config.settings.embedding_model)
  - 80MB download (cached after first run at ~/.cache/huggingface)
  - 384-dimensional embeddings
  - Excellent quality for English SRE/observability text
"""

from contextlib import suppress

import chromadb
from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]

from api.config import settings

EMBED_MODEL = "all-MiniLM-L6-v2"


def _resolve_local_model(model_name: str | None) -> str:
    """Resolve the local SentenceTransformer model, ignoring OpenAI model IDs in .env."""
    candidate = model_name or settings.embedding_model
    if not candidate or candidate.startswith("text-embedding-"):
        return EMBED_MODEL
    return candidate


class DenseSearch:
    """ChromaDB-backed dense vector search using local sentence-transformers embeddings."""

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

        self._model: SentenceTransformer | None = None

    def _get_model(self) -> SentenceTransformer:
        """Lazily load and cache the local SentenceTransformer model."""
        if self._model is None:
            print(f"   Loading embedding model: {self.model_name} (downloads once on first run)...")
            self._model = SentenceTransformer(self.model_name)
        return self._model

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

        model = self._get_model()
        embeddings = model.encode(texts, show_progress_bar=False).tolist()

        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,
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

        model = self._get_model()
        query_vector = model.encode(query).tolist()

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
