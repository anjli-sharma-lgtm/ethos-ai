"""Setup step: embed every chunk and save the FAISS index.

Run after ingest.py:  python build_index.py
Downloads the embedding model the first time. Nothing else in the app downloads it.
"""
import json
import os

os.environ["HF_HUB_OFFLINE"] = "0"   # setup only; retrieval.py stays offline

import faiss

import config
from retrieval import embed, file_hash, load_embedder


def main():
    chunks = json.loads(config.CHUNKS_PATH.read_text(encoding="utf-8"))
    vectors = embed(load_embedder(), [c["text"] for c in chunks])
    index = faiss.IndexFlatIP(vectors.shape[1])   # exact search by dot product
    index.add(vectors)
    faiss.write_index(index, str(config.INDEX_PATH))
    config.INDEX_HASH_PATH.write_text(file_hash(config.CHUNKS_PATH))
    print(f"Indexed {index.ntotal} chunks, {index.d} dimensions, saved to {config.INDEX_PATH}")


if __name__ == "__main__":
    main()
