"""Paths shared by every script. Large or private files stay outside OneDrive."""
from pathlib import Path

DATA_DIR = Path.home() / "ethos-ai-data"
MODELS_DIR = DATA_DIR / "models"
DB_DIR = DATA_DIR / "db"
PDF_PATH = DATA_DIR / "pdf" / "responsible-ai.pdf"
CHUNKS_PATH = DATA_DIR / "index" / "chunks.json"

PDF_URL = "https://www.niti.gov.in/sites/default/files/2021-02/Responsible-AI-22022021.pdf"
