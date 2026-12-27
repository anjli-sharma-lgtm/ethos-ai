"""Checks on the real PDF. Run: python -m pytest -q"""
import pytest

import ingest


@pytest.fixture(scope="module")
def built():
    return ingest.build()


def page_text(chunks, pdf_page):
    return "\n".join(c["text"] for c in chunks if c["pdf_page"] == pdf_page)


def test_pdf_is_long_enough_and_selectable(built):
    _, report = built
    assert len(report) >= ingest.MIN_PAGES
    assert sum(r["words"] for r in report) > 5000


def test_printed_page_is_pdf_page_minus_nine(built):
    _, report = built
    numbered = [r for r in report if r["printed_page"]]
    assert len(numbered) == 54
    assert all(r["pdf_page"] - r["printed_page"] == 9 for r in numbered)


def test_every_page_with_text_is_chunked_except_contents(built):
    _, report = built
    missing = [r["pdf_page"] for r in report if r["words"] >= ingest.LOW_TEXT_WORDS and not r["chunks"]]
    assert missing == [8]


def test_chunk_ids_are_unique_and_sizes_are_bounded(built):
    chunks, _ = built
    assert len({c["id"] for c in chunks}) == len(chunks)
    for c in chunks:
        body = [line for line in c["text"].split("\n") if not line.startswith("[")]
        assert len(" ".join(body).split()) <= ingest.MAX_WORDS + 10, c["id"]


def test_guide_questions_keep_their_own_strategies(built):
    chunks, _ = built
    rows = [line for c in chunks for line in c["text"].split("\n") if line.startswith("Question:")]
    assert len(rows) == 16          # counted by eye on PDF pages 53-58
    assert all(c["text"].count("Question:") <= 1 for c in chunks)
    assert all(r.split("Mitigation strategies: (1)")[0] != "Question:  " for r in rows)
    bias = next(r for r in rows if "adequately evaluated for bias" in r)
    assert "Organize a diverse focus user group" in bias and "such situations are not harmed" in bias
    assert "memorize" not in bias
    text = page_text(chunks, 57)
    assert text.index("Training]") < text.index("Evaluation]") < text.index("adequately evaluated for bias")


@pytest.mark.parametrize("page, issue, implication", [
    (26, "variety of means of assessing", "May lead to exclusion"),
    (31, "highly reliant on data", "Infringement of Right to Privacy"),
])
def test_issue_column_is_read_before_implications(built, page, issue, implication):
    text = page_text(built[0], page)
    assert text.index("The Issue:") < text.index(issue) < text.index("Its Implications:") < text.index(implication)


def test_split_box_title_does_not_become_a_section(built):
    chunks, _ = built
    assert "Box 6: Ensuring no one is left behind- Fraud Detection in Health Insurance" in page_text(chunks, 26)
    assert all("Constitution" not in c["section"] for c in chunks if c["pdf_page"] in (50, 51))
