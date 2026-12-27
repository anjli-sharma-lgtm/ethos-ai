"""Checks on the evaluation arithmetic and file handling, using invented placeholder rows."""
import csv

import pytest

import evaluate

HEADER = "id,type,question,expected_answer,expected_page\n"


def write_results(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, evaluate.RESULT_COLUMNS, restval="")
        writer.writeheader()
        writer.writerows(rows)
    return path


def row(kind, score, made_up, seconds, hit="", refused="no"):
    return {"id": f"{kind}-{seconds}", "type": kind, "score": score, "made_up": made_up, "seconds": seconds,
            "retrieval_hit": hit, "refused": refused, "peak_memory_mb": 2000 + seconds}


def test_summary_arithmetic(tmp_path):
    path = write_results(tmp_path / "r.csv", [
        row("easy", "1", "no", 10, "yes"), row("easy", "0.5", "no", 20, "yes"),
        row("hard", "0", "yes", 30, "no", "yes"), row("unanswerable", "1", "No", 0, "", "yes")])
    text = evaluate.summarise(path)
    assert "NOT FINAL" not in text
    for expected in ("easy          75% (1.5 of 2)", "hard          0% (0 of 1)", "unanswerable  100% (1 of 1)",
                     "all           62% (2.5 of 4)", "Made-up rate    25% (1 of 4)",
                     "Right page in top results     67% (2 of 3)", "Unanswerable, refused         100% (1 of 1)",
                     "Answerable, wrongly refused   33% (1 of 3)", "15.0 s (slowest 30.0 s)", "2030 MB"):
        assert expected in text


def test_unscored_rows_are_reported_and_not_counted(tmp_path):
    path = write_results(tmp_path / "r.csv", [row("easy", "1", "no", 10, "yes"), row("easy", "", "", 20, "yes")])
    text = evaluate.summarise(path)
    assert "NOT FINAL: 1 rows have no score, 1 have no made_up" in text
    assert "easy          100% (1 of 1)" in text


def test_invalid_scores_stop_the_summary(tmp_path):
    path = write_results(tmp_path / "r.csv", [row("easy", "2", "maybe", 10, "yes")])
    with pytest.raises(SystemExit, match="score must be"):
        evaluate.summarise(path)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_questions_saved_by_excel_can_be_read(tmp_path, encoding):
    path = tmp_path / "q.csv"
    path.write_bytes((HEADER + "1,Easy,Placeholder ’quote’?,x,50\r\n,,,,\r\n").encode(encoding))
    questions = evaluate.load_questions(path)
    assert len(questions) == 1
    assert (questions[0]["type"], questions[0]["question"]) == ("easy", "Placeholder ’quote’?")


def test_mistakes_in_questions_are_listed(tmp_path):
    path = tmp_path / "q.csv"
    path.write_text(HEADER + "1,easy,placeholder,x,\n1,medium,placeholder,x,5\n", encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        evaluate.load_questions(path)
    message = str(error.value)
    assert "row 2: expected_page" in message and "row 3: id is empty or repeated" in message and "row 3: type" in message


def test_header_only_file_is_reported(tmp_path):
    path = tmp_path / "q.csv"
    path.write_text(HEADER, encoding="utf-8")
    with pytest.raises(SystemExit, match="no questions yet"):
        evaluate.load_questions(path)


def test_result_row_leaves_scoring_to_the_person():
    q = {"id": "1", "type": "easy", "question": "q", "expected_answer": "a", "expected_page": "50"}
    result = {"text": "t", "status": "answered", "seconds": 1.0, "hits": [{"pdf_page": 50}, {"pdf_page": 13}],
              "citations": [{"pdf_page": 50}, {"pdf_page": 50}]}
    out = evaluate.result_row(q, result, 2000, "hybrid")
    assert (out["score"], out["made_up"], out["retrieval_mode"]) == ("", "", "hybrid")
    assert (out["cited_pages"], out["retrieval_hit"], out["refused"]) == ("50", "yes", "no")


@pytest.mark.parametrize("text, pages", [("50", {50}), ("38-40, 45", {38, 39, 40, 45}), ("49,50", {49, 50}), ("N/A", set()), ("", set())])
def test_page_ranges_are_expanded(text, pages):
    assert evaluate.page_numbers(text) == pages
