"""
Dense Vector Index — Phase 3.2

Wraps ChromaDB with a local sentence-transformers embedding model for
semantic similarity search. Runs 100% locally — no API key required.

Model: all-MiniLM-L6-v2
  - 80MB download (cached after first run at ~/.cache/huggingface)
  - 384-dimensional embeddings
  - Excellent quality for English SRE/observability text

When an OpenAI API key is available, swap `EMBED_MODEL` to
"text-embedding-3-small" and use the OpenAI path instead.
"""

from contextlib import suppress

import chromadb
from sentence_transformers import SentenceTransformer  # type: ignore[import-untyped]

# Local model — downloads once to HuggingFace cache, then fully offline
EMBED_MODEL = "all-MiniLM-L6-v2"


class DenseSearch:
    """ChromaDB-backed dense vector search using local sentence-transformers embeddings."""

    def __init__(self, db_folder: str = "data/chroma_db") -> None:
        self.client = chromadb.PersistentClient(path=db_folder)

        # Delete stale collection to guarantee a clean rebuild every run.
        # ChromaDB <1.0 raises ValueError; >=1.5 raises NotFoundError
        with suppress(Exception):
            self.client.delete_collection("runbooks")

        self.collection = self.client.create_collection("runbooks")

        print(f"   Loading embedding model: {EMBED_MODEL} (downloads once on first run)...")
        self.model = SentenceTransformer(EMBED_MODEL)

    def add_chunks(self, chunks: list[dict]) -> None:
        """
        Embeds all chunks locally and upserts into ChromaDB.

        Args:
            chunks: List of dicts with keys: id, text, source.
        """
        texts = [c["text"] for c in chunks]
        ids = [c["id"] for c in chunks]
        metadatas = [{"source": c["source"]} for c in chunks]

        # Batch encode locally — no rate limits, no cost
        embeddings = self.model.encode(texts, show_progress_bar=False).tolist()

        self.collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        """
        Embeds the query locally and returns top-k nearest neighbours.

        Args:
            query: Free-text incident description.
            top_k: Number of results to return.

        Returns:
            List of dicts with keys: id, text, source.
        """
        query_vector = self.model.encode(query).tolist()

        results = self.collection.query(
            query_embeddings=[query_vector],
            n_results=top_k,
        )

        search_results = []
        # ChromaDB returns lists of lists — unpack the first (only) query index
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
