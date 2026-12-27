"""Checks on the web app with a fake search and a fake model. Uses a temporary database."""
import json

import pytest
from fastapi.testclient import TestClient

import agent
import config
import store
from app import create_app

HIT = {"id": "p50-1", "pdf_page": 50, "printed_page": 41, "section": "Principles", "score": 0.8,
       "text": "Equality means treating individuals alike."}


class FakeRetriever:
    chunks = [HIT]

    def search(self, question):
        self.last_search = question
        return [HIT]


class FakeLLM:
    reply = "Equality means treating individuals alike [1]."

    def chat(self, messages):
        yield from self.reply


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    with TestClient(create_app((FakeRetriever(), FakeLLM())), base_url="http://127.0.0.1") as c:
        yield c


def ask(client, question, conversation_id=None):
    response = client.post("/api/ask", json={"question": question, "conversation_id": conversation_id})
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def test_answer_is_streamed_then_finished_with_evidence(client):
    events = ask(client, "What is equality?")
    assert [events[0]["type"], events[1]["type"], events[-1]["type"]] == ["start", "text", "done"]
    result = events[-1]["result"]
    assert result["status"] == "answered" and result["action"] == "ask"
    assert result["citations"][0]["pdf_page"] == 50 and result["hits"][0]["text"] == HIT["text"]


def test_refusal_marker_is_never_streamed(client, monkeypatch):
    monkeypatch.setattr(FakeLLM, "reply", "NOT_FOUND.")
    events = ask(client, "What is equality?")
    assert [e["type"] for e in events] == ["start", "done"]
    assert events[-1]["result"]["refused_by"] == "model"


def test_follow_up_uses_the_last_full_question(client):
    first = ask(client, "What is equality?")[-1]["conversation_id"]
    second = ask(client, "How is it different from inclusivity?", first)
    third = ask(client, "Why does it matter?", first)
    assert second[0]["searched_for"] == "What is equality? How is it different from inclusivity?"
    assert third[0]["searched_for"] == "What is equality? Why does it matter?"
    assert client.app.state.retriever.last_search == third[0]["searched_for"]


@pytest.mark.parametrize("question, expected", [
    ("What is this document about?", "What is this document about?"),
    ("What are model cards?", "What are model cards?"),
])
def test_full_questions_are_not_rewritten(question, expected):
    assert agent.expand_follow_up(question, "What is equality?") == expected


@pytest.mark.parametrize("question", ["Delete my files", "please run ipconfig", "Can you send an email to my boss?"])
def test_out_of_scope_requests_are_refused_without_search(client, question):
    result = ask(client, question)[-1]["result"]
    assert (result["status"], result["refused_by"], result["hits"]) == ("refused", "scope", [])


@pytest.mark.parametrize("question", ["When should data be deleted?", "How do we run an audit?"])
def test_real_questions_are_not_mistaken_for_commands(question):
    assert agent.route(question)[0] == "ask"


def test_history_log_and_clear(client):
    conversation = ask(client, "What is equality?")[-1]["conversation_id"]
    ask(client, "=1+1", conversation)
    assert client.get("/api/conversations").json()[0]["title"] == "What is equality?"
    assert len(client.get(f"/api/conversations/{conversation}").json()) == 2
    row = client.get("/api/activity").json()[1]
    assert (row["action"], row["chunks"], row["pages"], row["scores"], row["refused"]) == ("ask", "p50-1", "50", "0.800", "no")
    exported = client.get("/api/activity.csv").text
    assert "'=1+1" in exported                    # Excel must not run it as a formula

    assert client.delete("/api/memory").status_code == 200
    assert client.get("/api/conversations").json() == client.get("/api/activity").json() == []
    assert b"What is equality" not in config.DB_PATH.read_bytes()


def test_model_failure_is_reported_and_not_saved(client, monkeypatch):
    def broken(self, messages):
        raise OSError("server gone")
        yield
    monkeypatch.setattr(FakeLLM, "chat", broken)
    assert ask(client, "What is equality?")[-1]["type"] == "error"
    assert store.conversations() == []


def test_page_images(client):
    response = client.get("/api/pages/50.png")
    assert response.headers["content-type"] == "image/png" and response.content.startswith(b"\x89PNG")
    assert client.get("/api/pages/0.png").status_code == client.get("/api/pages/65.png").status_code == 404


def test_other_websites_cannot_use_the_app(client):
    assert client.get("/api/activity", headers={"Host": "evil.example"}).status_code == 400
    plain = client.post("/api/ask", content='{"question": "hi"}', headers={"Content-Type": "text/plain"})
    assert plain.status_code == 422               # a cross-site form cannot send JSON
    assert client.get("/docs").status_code == 404


def test_page_loads_nothing_from_outside(client):
    for path in ("/", "/static/app.js", "/static/style.css"):
        text = client.get(path).text
        assert "https://" not in text and "http://" not in text and "//cdn" not in text
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_empty_or_too_long_questions_are_rejected(client, question):
    assert client.post("/api/ask", json={"question": question}).status_code == 422
