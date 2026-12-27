"""Paths shared by every script. Large or private files stay outside OneDrive."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("ETHOS_DATA_DIR", Path.home() / "ethos-ai-data"))
MODELS_DIR = DATA_DIR / "models"
DB_PATH = DATA_DIR / "db" / "ethos.db"
PDF_PATH = DATA_DIR / "pdf" / "responsible-ai.pdf"
CHUNKS_PATH = DATA_DIR / "index" / "chunks.json"
INDEX_PATH = DATA_DIR / "index" / "chunks.faiss"
INDEX_HASH_PATH = DATA_DIR / "index" / "chunks.sha256"   # which chunks.json the index was built from

PDF_URL = "https://www.niti.gov.in/sites/default/files/2021-02/Responsible-AI-22022021.pdf"

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RETRIEVAL_MODE = os.environ.get("ETHOS_RETRIEVAL_MODE", "vector")   # "vector" or "hybrid"
TOP_K = 4
MIN_SCORE = 0.60            # refuse without calling the model below this. On eval/dev_questions.csv,
                            # unrelated questions scored up to 0.525 and answerable ones from 0.720

HOST = "127.0.0.1"          # this laptop only
APP_PORT = 8000
LLM_PORT = 8081
LLAMA_SERVER = DATA_DIR / "llama.cpp" / "b13368" / "llama-server.exe"   # pinned build
LLM_PATH = MODELS_DIR / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
LLM_THREADS = 8             # measured: nearly as fast as 10, leaves the laptop responsive
LLM_CONTEXT = 4096          # tokens: 4 passages + rules + answer
MAX_ANSWER_TOKENS = 200
MIN_SUPPORT = 0.5           # share of a sentence's key words that must be in the passage it cites
