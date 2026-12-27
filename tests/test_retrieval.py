"""Checks on the real index. Run build_index.py first.

The sample questions below are developer sanity checks, not the evaluation set.
"""
import socket

import pytest

import config
import retrieval


@pytest.fixture(scope="module")
def retriever():
    return retrieval.Retriever()


def test_index_matches_chunks(retriever):
    assert retriever.index.ntotal == len(retriever.chunks) > 0


def test_no_chunk_is_cut_off_by_the_embedding_model(retriever):
    tokenizer = retriever.embedder.model.tokenizer
    tokenizer.no_truncation()
    try:
        longest = max(len(tokenizer.encode(c["text"]).ids) for c in retriever.chunks)
    finally:
        tokenizer.enable_truncation(512)
    assert longest <= 512


def test_results_are_ranked_cosine_scores(retriever):
    hits = retriever.search("What is responsible AI?")
    scores = [h["score"] for h in hits]
    assert len(hits) == config.TOP_K == len({h["id"] for h in hits})
    assert scores == sorted(scores, reverse=True)
    assert all(-1 <= s <= 1 for s in scores)


@pytest.mark.parametrize("question, page", [
    ("What does the principle of equality say?", 50),
    ("Why was IBM Watson for Oncology abandoned?", 23),
    ("What happened in the Elaine Herzberg crash?", 28),
    ("How did Amazon's hiring system become biased?", 25),
    ("What is an adversarial patch?", 33),
    ("How should personal data be masked before training?", 55),
    ("What are model cards?", 62),
    ("What does GDPR require from entities processing personal data?", 59),
    ("Who should have access to sensitive data when employees leave?", 55),
    ("How can we reduce bias during data labelling?", 56),
    ("What should we do if explainable AI models cannot be used?", 56),
    ("How do we handle errors made by the AI system and vendor responsibility?", 54),
    ("Who should sit on the ethical committee?", 53),
    ("How should a deployed AI system be monitored over time?", 58),
    ("How do we test a system for bias before release?", 57),
    ("Does the dataset represent the real world population?", 56),
])
def test_expected_page_is_in_top_results(retriever, question, page):
    assert page in [h["pdf_page"] for h in retriever.search(question)]


def test_search_works_with_the_network_blocked(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("tried to use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert retrieval.Retriever().search("What is responsible AI?")


def test_stale_index_is_rejected(monkeypatch, tmp_path):
    old = tmp_path / "chunks.sha256"
    old.write_text("built from other chunks")
    monkeypatch.setattr(config, "INDEX_HASH_PATH", old)
    with pytest.raises(RuntimeError, match="build_index.py"):
        retrieval.Retriever()


def test_vector_is_the_default_mode(retriever):
    assert retriever.mode == "vector"


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError, match="RETRIEVAL_MODE"):
        retrieval.Retriever("magic")


def test_merged_ranking_rewards_agreement():
    # "b" is second in both lists, which beats being first in one and missing from the other.
    assert retrieval.merge_rankings([["a", "b"], ["c", "b"]])[0] == "b"


def test_hybrid_returns_ranked_passages_with_cosine_scores(retriever):
    question = "What happened in the Elaine Herzberg crash?"
    hybrid = retrieval.Retriever("hybrid").search(question)
    assert len(hybrid) == config.TOP_K == len({h["id"] for h in hybrid})
    assert 28 in [h["pdf_page"] for h in hybrid]
    everything = {h["id"]: h["score"] for h in retriever.search(question, len(retriever.chunks))}
    assert all(h["score"] == everything[h["id"]] for h in hybrid)
