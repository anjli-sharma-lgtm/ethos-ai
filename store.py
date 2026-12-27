"""Conversations and the activity log, in one SQLite file on this laptop."""
import csv
import io
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (id INTEGER PRIMARY KEY, created TEXT, title TEXT);
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, conversation_id INTEGER, created TEXT,
    question TEXT, searched_for TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, time TEXT, action TEXT, why TEXT, question TEXT,
    chunks TEXT, pages TEXT, scores TEXT, refused TEXT, seconds REAL);
"""
LOG_COLUMNS = ["time", "action", "why", "question", "chunks", "pages", "scores", "refused", "seconds"]


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA secure_delete = ON")     # overwrite deleted text on disk
    db.executescript(SCHEMA)
    try:
        with db:                                # commit, or roll back on an error
            yield db
    finally:
        db.close()


def now():
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def save_message(conversation_id, question, searched_for, result):
    """Save one question and its answer. Starts a new conversation when the id is None."""
    with connect() as db:
        if conversation_id is None:
            conversation_id = db.execute("INSERT INTO conversations (created, title) VALUES (?, ?)",
                                         (now(), question)).lastrowid
        db.execute("INSERT INTO messages (conversation_id, created, question, searched_for, result)"
                   " VALUES (?, ?, ?, ?, ?)", (conversation_id, now(), question, searched_for, json.dumps(result)))
    return conversation_id


def conversations():
    with connect() as db:
        return [dict(r) for r in db.execute("SELECT * FROM conversations ORDER BY id DESC LIMIT 30")]


def messages(conversation_id):
    with connect() as db:
        rows = db.execute("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,))
        return [{**dict(r), "result": json.loads(r["result"])} for r in rows]


def last_full_question(conversation_id):
    """The latest question that made sense on its own, used to expand a follow-up."""
    with connect() as db:
        row = db.execute("SELECT question FROM messages WHERE conversation_id = ? AND question = searched_for"
                         " ORDER BY id DESC LIMIT 1", (conversation_id,)).fetchone()
    return row["question"] if row else None


def log_activity(action, why, question, result):
    hits = result["hits"]
    row = (now(), action or "none", why, question, " ".join(h["id"] for h in hits),
           " ".join(str(h["pdf_page"]) for h in hits), " ".join(f"{h['score']:.3f}" for h in hits),
           f"yes ({result['refused_by']})" if result["status"] == "refused" else "no", result["seconds"])
    with connect() as db:
        db.execute(f"INSERT INTO activity ({', '.join(LOG_COLUMNS)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)


def activity():
    with connect() as db:
        return [dict(r) for r in db.execute(f"SELECT {', '.join(LOG_COLUMNS)} FROM activity ORDER BY id DESC")]


def activity_csv():
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(LOG_COLUMNS)
    for row in activity():
        # A leading ' stops Excel from running text such as =1+1 as a formula.
        writer.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@" and v else v for v in row.values()])
    return out.getvalue()


def clear():
    """Forget everything: conversations, answers and the activity log."""
    with connect() as db:
        for table in ("messages", "conversations", "activity"):
            db.execute(f"DELETE FROM {table}")
