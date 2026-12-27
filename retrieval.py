"""Find the passages that best match a question. Runs fully offline.

"vector" mode ranks by meaning. "hybrid" mode also ranks by exact words (BM25)
and merges the two rankings.

Run:  python retrieval.py "What is the principle of equality?"
"""
import hashlib
import json
import os
import re
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # must be set before fastembed is imported

import faiss
import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

import config

RRF_K = 60   # usual constant for reciprocal rank fusion: softens the lead of the first few ranks


def load_embedder():
    return TextEmbedding(config.EMBED_MODEL, cache_dir=str(config.MODELS_DIR))


def embed(embedder, texts):
    """One row per text, scaled to length 1 so that dot product = cosine similarity."""
    vectors = np.array(list(embedder.embed(texts)), dtype="float32")
    faiss.normalize_L2(vectors)
    return vectors


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def merge_rankings(rankings):
    """Reciprocal rank fusion: a passage earns 1 / (RRF_K + rank) from each ranking it is in."""
    points = {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, 1):
            points[row] = points.get(row, 0) + 1 / (RRF_K + rank)
    return sorted(points, key=points.get, reverse=True)


class Retriever:
    def __init__(self, mode=None):
        self.mode = mode or config.RETRIEVAL_MODE
        if self.mode not in ("vector", "hybrid"):
            raise ValueError(f"Unknown RETRIEVAL_MODE: {self.mode}")
        if not config.INDEX_PATH.exists() or not config.INDEX_HASH_PATH.exists():
            raise RuntimeError("No index found. Run: python build_index.py")
        if config.INDEX_HASH_PATH.read_text() != file_hash(config.CHUNKS_PATH):
            raise RuntimeError("chunks.json changed after the index was built. Run: python build_index.py")
        self.chunks = json.loads(config.CHUNKS_PATH.read_text(encoding="utf-8"))
        self.index = faiss.read_index(str(config.INDEX_PATH))
        self.embedder = load_embedder()
        self.bm25 = BM25Okapi([words(c["text"]) for c in self.chunks])

    def search(self, question, k=config.TOP_K):
        """Return the k best chunks, best first. The score is always the cosine similarity."""
        scores, rows = self.index.search(embed(self.embedder, [question]), len(self.chunks))
        cosine = {int(row): float(score) for score, row in zip(scores[0], rows[0])}
        ranking = list(cosine)                         # already sorted, closest meaning first
        if self.mode == "hybrid":
            keyword = self.bm25.get_scores(words(question))
            by_words = [row for row in sorted(cosine, key=lambda r: -keyword[r]) if keyword[row] > 0]
            ranking = merge_rankings([ranking, by_words])
        return [{**self.chunks[row], "score": round(cosine[row], 4)} for row in ranking[:k]]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit('Usage: python retrieval.py "your question"')
    for hit in Retriever().search(sys.argv[1]):
        print(f"{hit['score']:.3f}  PDF {hit['pdf_page']} (printed {hit['printed_page'] or '-'})"
              f"  {hit['id']}  {hit['section']}")


if __name__ == "__main__":
    main()
