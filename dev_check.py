"""Try the pipeline on the practice questions only, to tune MIN_SCORE and the prompt.

Run:  python dev_check.py            search scores only (fast)
      python dev_check.py --answers  also run the model and print every answer

Never point this at eval/questions.csv: tuning on the real test would make its score meaningless.
"""
import csv
import sys
from pathlib import Path

import config
from answer import answer, best_score
from llm import LocalLLM
from retrieval import Retriever

DEV_FILE = Path(__file__).parent / "eval" / "dev_questions.csv"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with open(DEV_FILE, encoding="utf-8", newline="") as f:
        questions = list(csv.DictReader(f))
    retriever = Retriever()
    print(f"MIN_SCORE = {config.MIN_SCORE}, mode = {retriever.mode}")
    for q in questions:
        hits = retriever.search(q["question"])
        pages = [h["pdf_page"] for h in hits]
        found = "" if q["type"] == "unanswerable" else f"page {q['expected_page']} found: {int(q['expected_page']) in pages}"
        print(f"{q['id']:>3} {q['type']:<12} best score {best_score(hits):.3f}  {found}")
    if "--answers" not in sys.argv:
        return
    with LocalLLM() as llm:
        for q in questions:
            r = answer(q["question"], retriever, llm)
            print(f"\n{q['id']} ({q['type']}) {q['question']}\n  {r['status']} {r['refused_by'] or ''} {r['seconds']} s"
                  f"  cited PDF pages {[c['pdf_page'] for c in r['citations']]}  unsupported numbers {r['unsupported_numbers']}"
                  f"\n  {r['text']}")


if __name__ == "__main__":
    main()
