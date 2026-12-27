"""Run the test questions and summarise the results after they are scored by hand.

1. Fill in eval/questions.csv. Close the ETHOS app and Excel.
2. python evaluate.py             runs every question, writes eval/results/results_<time>.csv
3. In that file, fill in score (1, 0.5 or 0) and made_up (yes or no) for every row.
4. python evaluate.py --summary   prints the numbers for the newest results file

Each question goes straight to the answer pipeline, with no conversation memory.
"""
import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

import psutil

EVAL_DIR = Path(__file__).parent / "eval"
TYPES = ("easy", "hard", "unanswerable")
QUESTION_COLUMNS = ["id", "type", "question", "expected_answer", "expected_page"]
RESULT_COLUMNS = QUESTION_COLUMNS + ["answer", "status", "cited_pages", "retrieved_pages", "retrieval_hit",
                                     "refused", "seconds", "peak_memory_mb", "retrieval_mode", "score", "made_up"]


def read_csv(path):
    """Read a CSV saved by Excel, either as UTF-8 or in the older Windows encoding. Skips blank rows."""
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    rows = csv.DictReader(text.splitlines(keepends=True))
    return [{k: (v or "").strip() for k, v in row.items() if k} for row in rows if any(row.values())]


def page_numbers(text):
    """'38-40, 45' means pages 38, 39, 40 and 45."""
    pages = set()
    for first, last in re.findall(r"(\d+)(?:\s*[-\u2013]\s*(\d+))?", text):
        pages.update(range(int(first), int(last or first) + 1))
    return pages


def load_questions(path):
    """Read the questions and stop with a clear list if something is wrong."""
    questions, problems, seen = read_csv(path), [], set()
    if not questions:
        sys.exit(f"{path} has no questions yet.")
    for line, q in enumerate(questions, 2):
        missing = [c for c in QUESTION_COLUMNS if c not in q]
        if missing:
            sys.exit(f"{path} is missing the columns: {', '.join(missing)}")
        q["type"] = q["type"].lower()
        if not q["id"] or q["id"] in seen:
            problems.append(f"row {line}: id is empty or repeated")
        seen.add(q["id"])
        if q["type"] not in TYPES:
            problems.append(f"row {line}: type must be easy, hard or unanswerable, not '{q['type']}'")
        if not q["question"]:
            problems.append(f"row {line}: question is empty")
        if q["type"] in ("easy", "hard") and not page_numbers(q["expected_page"]):
            problems.append(f"row {line}: expected_page needs a PDF page number")
    if problems:
        sys.exit("Please fix these in " + str(path) + ":\n  " + "\n  ".join(problems))
    return questions


def peak_memory_mb(pids):
    """Highest memory each process has used so far, added up (Windows keeps this number)."""
    return round(sum(psutil.Process(pid).memory_info().peak_wset for pid in pids) / 1024 ** 2)


def result_row(q, result, memory, mode):
    retrieved = [h["pdf_page"] for h in result["hits"]]
    cited = list(dict.fromkeys(c["pdf_page"] for c in result["citations"]))
    hit = ""                                       # does not apply to unanswerable questions
    if q["type"] != "unanswerable":
        hit = "yes" if page_numbers(q["expected_page"]) & set(retrieved) else "no"
    return {**{c: q[c] for c in QUESTION_COLUMNS}, "answer": result["text"], "status": result["status"],
            "cited_pages": " ".join(map(str, cited)), "retrieved_pages": " ".join(map(str, retrieved)),
            "retrieval_hit": hit, "refused": "yes" if result["status"] == "refused" else "no",
            "seconds": result["seconds"], "peak_memory_mb": memory, "retrieval_mode": mode, "score": "", "made_up": ""}


def run(questions_path, results_dir):
    from answer import answer
    from llm import LocalLLM
    from retrieval import Retriever
    questions = load_questions(questions_path)
    results_dir.mkdir(parents=True, exist_ok=True)
    out = results_dir / f"results_{datetime.now():%Y%m%d_%H%M%S}.csv"
    retriever = Retriever()
    try:
        with LocalLLM() as llm, open(out, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, RESULT_COLUMNS)
            writer.writeheader()
            for n, q in enumerate(questions, 1):
                result = answer(q["question"], retriever, llm)
                memory = peak_memory_mb([psutil.Process().pid, llm.process.pid])
                writer.writerow(result_row(q, result, memory, retriever.mode))
                f.flush()                          # keep finished rows if the run is interrupted
                print(f"{n}/{len(questions)}  {q['id']}  {result['status']}  {result['seconds']} s")
    except RuntimeError as error:                  # for example: the app is still running
        sys.exit(f"Could not run: {error}")
    print(f"\nSaved {out}\nNow fill in score (1, 0.5, 0) and made_up (yes, no), then run: python evaluate.py --summary")
    return out


def percent(part, whole):
    return f"{100 * part / whole:.0f}% ({part:g} of {whole})" if whole else "no rows"


def summarise(path):
    """Return the report as text. Uses only the scores filled in by hand."""
    rows, problems = read_csv(path), []
    if not rows:
        sys.exit(f"{path} has no rows.")
    for r in rows:
        r["made_up"] = r["made_up"].lower()
        if r["score"] not in ("", "0", "0.5", "1", "0.0", "1.0"):
            problems.append(f"{r['id']}: score must be 1, 0.5 or 0, not '{r['score']}'")
        if r["made_up"] not in ("", "yes", "no"):
            problems.append(f"{r['id']}: made_up must be yes or no, not '{r['made_up']}'")
    if problems:
        sys.exit("Please fix these in " + str(path) + ":\n  " + "\n  ".join(problems))

    scored = [r for r in rows if r["score"]]
    checked = [r for r in rows if r["made_up"]]
    lines = [f"Results: {path.name}, {len(rows)} questions, {rows[0].get('retrieval_mode') or 'vector'} search"]
    if len(scored) < len(rows) or len(checked) < len(rows):
        lines.append(f"NOT FINAL: {len(rows) - len(scored)} rows have no score, {len(rows) - len(checked)} have no made_up")
    lines.append("\nAccuracy (your scores)")
    for name in TYPES + ("all",):
        group = [r for r in scored if name in (r["type"], "all")]
        lines.append(f"  {name:<13} {percent(sum(float(r['score']) for r in group), len(group))}")
    lines.append(f"Made-up rate    {percent(sum(r['made_up'] == 'yes' for r in checked), len(checked))}")

    answerable = [r for r in rows if r["type"] != "unanswerable"]
    unanswerable = [r for r in rows if r["type"] == "unanswerable"]
    seconds = [float(r["seconds"]) for r in rows]
    lines += ["\nMeasured by the program",
              f"  Right page in top results     {percent(sum(r['retrieval_hit'] == 'yes' for r in answerable), len(answerable))}",
              f"  Unanswerable, refused         {percent(sum(r['refused'] == 'yes' for r in unanswerable), len(unanswerable))}",
              f"  Answerable, wrongly refused   {percent(sum(r['refused'] == 'yes' for r in answerable), len(answerable))}",
              f"  Average time                  {sum(seconds) / len(seconds):.1f} s (slowest {max(seconds):.1f} s)",
              f"  Peak memory                   {max(int(float(r['peak_memory_mb'])) for r in rows)} MB (Python + llama-server)"]
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary", nargs="?", const="newest", metavar="FILE", help="summarise a scored results file")
    args = parser.parse_args()
    if not args.summary:
        run(EVAL_DIR / "questions.csv", EVAL_DIR / "results")
        return
    files = sorted((EVAL_DIR / "results").glob("results_*.csv"))
    if args.summary == "newest" and not files:
        sys.exit("No results yet. Run: python evaluate.py")
    print(summarise(files[-1] if args.summary == "newest" else Path(args.summary)))


if __name__ == "__main__":
    main()
