"""Find the passages closest in meaning to a question. Runs fully offline.

Run:  python retrieval.py "What is the principle of equality?"
"""
import hashlib
import json
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # must be set before fastembed is imported

import faiss
import numpy as np
from fastembed import TextEmbedding

import config


def load_embedder():
    return TextEmbedding(config.EMBED_MODEL, cache_dir=str(config.MODELS_DIR))


def embed(embedder, texts):
    """One row per text, scaled to length 1 so that dot product = cosine similarity."""
    vectors = np.array(list(embedder.embed(texts)), dtype="float32")
    faiss.normalize_L2(vectors)
    return vectors


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Retriever:
    def __init__(self):
        if config.RETRIEVAL_MODE != "vector":
            raise ValueError(f"Unknown RETRIEVAL_MODE: {config.RETRIEVAL_MODE}")
        if not config.INDEX_PATH.exists() or not config.INDEX_HASH_PATH.exists():
            raise RuntimeError("No index found. Run: python build_index.py")
        if config.INDEX_HASH_PATH.read_text() != file_hash(config.CHUNKS_PATH):
            raise RuntimeError("chunks.json changed after the index was built. Run: python build_index.py")
        self.chunks = json.loads(config.CHUNKS_PATH.read_text(encoding="utf-8"))
        self.index = faiss.read_index(str(config.INDEX_PATH))
        self.embedder = load_embedder()

    def search(self, question, k=config.TOP_K):
        """Return the k best chunks, best first, each with its cosine score."""
        scores, rows = self.index.search(embed(self.embedder, [question]), k)
        return [{**self.chunks[row], "score": round(float(score), 4)}
                for score, row in zip(scores[0], rows[0])]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit('Usage: python retrieval.py "your question"')
    for hit in Retriever().search(sys.argv[1]):
        print(f"{hit['score']:.3f}  PDF {hit['pdf_page']} (printed {hit['printed_page'] or '-'})"
              f"  {hit['id']}  {hit['section']}")


if __name__ == "__main__":
    main()
