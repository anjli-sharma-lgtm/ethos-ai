"""Checks on the answer rules, with a fake search and a fake model, so they are fast and exact."""
import pytest

import config
from answer import answer, build_messages, check_citations, unsupported_numbers

HITS = [
    {"id": "p15-1", "pdf_page": 15, "printed_page": 6, "section": "A", "score": 0.8,
     "text": "AI could add USD 957 billion, or 15 percent, by 2035. India has 1,100 cameras."},
    {"id": "p16-1", "pdf_page": 16, "printed_page": 7, "section": "B", "score": 0.7, "text": "Cameras help police manage crowds."},
]


class FakeRetriever:
    def __init__(self, score=0.8):
        self.score = score

    def search(self, question):
        return [{**HITS[0], "score": self.score}, {**HITS[1], "score": self.score - 0.1}]


class FakeLLM:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def chat(self, messages):
        self.calls += 1
        yield from self.reply          # one character at a time, like streaming


@pytest.fixture(autouse=True)
def fixed_threshold(monkeypatch):
    monkeypatch.setattr(config, "MIN_SCORE", 0.5)


def ask(reply, score=0.8):
    llm = FakeLLM(reply)
    return answer("q", FakeRetriever(score), llm), llm


def test_low_score_refuses_without_calling_the_model():
    result, llm = ask("anything [1]", score=0.49)
    assert (result["status"], result["refused_by"], llm.calls) == ("refused", "score", 0)


def test_threshold_uses_the_best_score_even_when_it_is_not_first():
    class Hybrid:
        def search(self, question):
            return [{**HITS[0], "score": 0.4}, {**HITS[1], "score": 0.7}]
    llm = FakeLLM("Cameras help police [2].")
    assert answer("q", Hybrid(), llm)["status"] == "answered" and llm.calls == 1


@pytest.mark.parametrize("reply", ["NOT_FOUND", "NOT_FOUND.", ""])
def test_model_can_refuse(reply):
    result, llm = ask(reply)
    assert (result["status"], result["refused_by"], llm.calls) == ("refused", "model", 1)
    assert result["citations"] == []


def test_valid_citation_comes_from_chunk_metadata():
    result, _ = ask("India has 1,100 cameras [1].")
    assert result["status"] == "answered"
    assert result["text"] == "India has 1,100 cameras [1]."
    assert result["citations"] == [{"n": 1, "id": "p15-1", "pdf_page": 15, "printed_page": 6, "section": "A"}]


@pytest.mark.parametrize("reply", ["Bananas are yellow.", "Bananas are yellow [1].", "Bananas are yellow [7]."])
def test_unsupported_answer_is_unverified_even_with_a_marker(reply):
    result, _ = ask(reply)
    assert (result["status"], result["text"], result["citations"]) == ("unverified", "Bananas are yellow.", [])


@pytest.mark.parametrize("reply, expected", [
    ("Cameras help police [1].", "Cameras help police [2]."),              # wrong passage: moved
    ("Cameras help police.", "Cameras help police [2]."),                  # missing: added
    ("Cameras help police [2, 9].", "Cameras help police [2]."),           # 9 does not exist: removed
    ("Cameras help police. [Passage 2]", "Cameras help police [2]."),      # odd format: tidied
    ("AI could add USD 957 billion [1]. Cameras help police [2].", "AI could add USD 957 billion [1]. Cameras help police [2]."),
    ("Cameras help police [2]. Bananas are yellow [2].", "Cameras help police [2]. Bananas are yellow."),
])
def test_each_sentence_ends_up_with_the_passage_that_supports_it(reply, expected):
    assert check_citations(reply, HITS)[0] == expected


def test_headings_are_not_shown_to_the_model_in_brackets():
    prompt = build_messages("q", [{"text": "[Chapter > Part]\nBody."}])[-1]["content"]
    assert "Section: Chapter > Part" in prompt and "[Chapter" not in prompt


def test_number_check_flags_only_invented_numbers():
    assert unsupported_numbers("1. USD 957 billion [1] and 1100 cameras by 2035.", HITS) == []
    assert unsupported_numbers("It adds 958 billion, or 15.5 percent [1].", HITS) == ["15.5", "958"]
