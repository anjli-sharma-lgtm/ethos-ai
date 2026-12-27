# ETHOS AI

ETHOS answers questions about one policy document, shows the page behind each answer, and says so when the answer is not there. Everything runs on the laptop: after setup, no question or document text leaves it.

The document is NITI Aayog's [Responsible AI #AIForAll, Approach Document for India Part 1: Principles](https://www.niti.gov.in/sites/default/files/2021-02/Responsible-AI-22022021.pdf) (February 2021).

This is an independent project, built as an internship assignment. It is not affiliated with or endorsed by NITI Aayog, Reducate.ai or Planto.

I built it with the help of Claude Code, an AI coding assistant. ETHOS itself does not use Claude or any other cloud service. The test questions and scores are my own.

[University_Scoring_Sheet.xlsx](University_Scoring_Sheet.xlsx) is my Part C scoring sheet.

## What works

- **Ask workspace:** streaming answers with citations. Selecting a citation opens the passage and an image of its PDF page.
- **Refusals:** if the document does not contain the answer, ETHOS says so.
- **Follow-up questions:** "How is it different?" is combined with your previous question, and the combined search is shown as "Searched for: ...".
- **Conversation memory:** saved on the laptop, with one button to delete everything.
- **Activity log:** every request with the pages searched, scores, refusal reason and time. Exports to CSV.
- **Two search modes:** vector (the default) and hybrid, which adds keyword matching.
- **Evaluation script:** runs a set of test questions and summarises scores given by hand.

## Not built

These were planned but not built in the time available:

- Explain and Compare
- Risk Assessment
- Checklist
- Summaries

## Setup

You need Windows 10 or 11, Python 3.12 and about 3 GB of free disk space. No GPU is needed. It was built and tested on a Windows 11 laptop with an Intel i5-1335U and 16 GB of RAM.

From the project folder, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

Setup is the only step that uses the internet. It downloads pinned versions of the Python packages, the PDF, llama.cpp and two models (about 1.2 GB in total for the models), and checks the SHA-256 of the PDF, llama.cpp and both models. If Python is somewhere unusual, add `-Python "C:\path\to\python.exe"`.

Downloads, the search index and the database are kept outside the project, in `%USERPROFILE%\ethos-ai-data`.

## Run

```powershell
& "$env:USERPROFILE\ethos-ai-data\venv\Scripts\python.exe" app.py
```

Open http://127.0.0.1:8000. Press Ctrl+C in PowerShell to stop.

To use hybrid search instead of vector search, set this first in the same PowerShell window. It applies to `app.py` and `evaluate.py` until you close the window:

```powershell
$env:ETHOS_RETRIEVAL_MODE = "hybrid"
```

## How it works

1. **Read the PDF** (`ingest.py`). The text is split into 90 passages. A passage never crosses a page, so each one has an exact page number. Each question in the Appendix 1 self-assessment tables stays together with its own mitigation strategies.
2. **Search** (`retrieval.py`). The question is turned into a vector, and FAISS finds the 4 closest passages by cosine similarity. In hybrid mode, BM25 also ranks passages by exact words, and the two rankings are merged with reciprocal rank fusion.
3. **First refusal check** (`answer.py`). If the best score is under 0.60, ETHOS refuses without calling the model.
4. **Answer.** The model sees only those 4 passages and must cite them. If they do not contain the answer, it is told to reply `NOT_FOUND`, which is the second refusal check. Temperature is 0.
5. **Check the citations.** Code, not the model, checks that at least half of a sentence's key words appear in the passage it cites. If not, the citation is moved to the passage that fits best, or removed. If no citation is left, the answer is marked "Unverified". Numbers that appear in none of the passages are flagged.

| Part | Choice | Why |
|---|---|---|
| Language model | Qwen2.5-1.5B-Instruct, Q4_K_M | Small enough to answer on a laptop CPU |
| Model server | llama.cpp, build b13368 | Runs on the CPU with no installation |
| Embeddings | bge-small-en-v1.5 through FastEmbed | Small and runs offline |
| Search | FAISS, exact search | 90 passages need no approximation |
| Keyword search | rank-bm25, hybrid mode only | Catches exact names and terms |
| Web app | FastAPI with plain HTML, CSS and JavaScript | No build step and no outside scripts |
| Storage | SQLite | One local file |

### Privacy and limits on the agent

- The app and the model server listen only on 127.0.0.1. The model server also needs a random key that changes on every start.
- The web page loads nothing from other sites, and requests addressed to any other host name are rejected.
- ETHOS can only answer questions from the document. It has no tools for running commands, browsing the web or opening your files, and it politely refuses requests that start with commands like these.

## Evaluation

The test set is 25 questions in `eval/questions.csv`: 10 easy, 10 hard and 5 unanswerable. I wrote them and scored the answers by hand: 1 for correct, 0.5 for partly correct, 0 for wrong. Each question runs with no conversation memory. All numbers come from runs on the laptop described above.

| Measure | Vector (default) | Hybrid |
|---|---|---|
| Accuracy, easy | 100% (10 of 10) | not scored |
| Accuracy, hard | 85% (8.5 of 10) | not scored |
| Accuracy, unanswerable | 100% (5 of 5) | not scored |
| Accuracy, all questions | 94% (23.5 of 25) | not scored |
| Made-up rate | 4% (1 of 25) | not scored |
| Right page in the top 4 passages | 90% (18 of 20) | 90% (18 of 20) |
| Unanswerable questions refused | 100% (5 of 5) | 100% (5 of 5) |
| Answerable questions wrongly refused | 0% (0 of 20) | 0% (0 of 20) |
| Average time per question | 8.4 s | 9.1 s |
| Peak memory (Python and llama-server) | 2061 MB | 2061 MB |

Accuracy adds up the scores, so a partly correct answer counts as half.

**Vector and hybrid tie.** Both found the right page for 18 of 20 answerable questions and missed the same two. On this test, hybrid search gave no measurable benefit, so vector stays the default. I have not scored the hybrid answers, so this compares search only, not answer quality.

**What went wrong**

- **One made-up detail (question 19).** Asked what the self-assessment guide covers, the model mentioned "opening hours" and "membership fees". These are not in the document. They leaked from a worked example about a library in the model's instructions, and the answer still carried a citation.
- **One answer got stuck repeating itself (question 11).** Asked how Equality differs from Inclusivity and Non-discrimination, the model repeated the same phrase and never explained a difference. ETHOS marked it "Unverified". I first scored it 0.5, then lowered it to 0 when I reread it.
- **Two search misses (questions 4 and 11).** Both ask about the Inclusivity and Non-discrimination principle. Its definition shares a passage with other principles, and neither search mode ranked that passage in the top 4.

**How far to trust these numbers**

- **I corrected page numbers in my answer key after the first run.** I had entered printed page numbers instead of PDF page numbers, and five of them were also one page off. I checked them against the PDF. This changed only the "right page" figures, not the answers or my scores.
- **Some test questions are close to practice ones.** The prompt and refusal threshold were tuned on 12 practice questions (`eval/dev_questions.csv`). Test questions 6 and 12 are close to two of them, so they are easier than truly new questions.
- **The test is small, and I scored it myself.** One question moves the total by 4 points.

To repeat it, stop the app first, because both use the same model server port:

```powershell
$python = "$env:USERPROFILE\ethos-ai-data\venv\Scripts\python.exe"
& $python evaluate.py             # writes a results file in eval/results
& $python evaluate.py --summary   # after filling in the score and made_up columns
```

## Known limitations

- **The citation check compares words, not meaning.** A sentence that twists what a passage says can still keep its citation. Open the page before relying on an answer.
- **Comparisons are weak.** When asked how two principles differ, the model can mix up their wording.
- **Some answers miss the point.** In practice runs, a question about how training data leaks was answered with ways to protect it.
- **Prompt injection is not solved.** In a test with a fake passage containing a hidden instruction, the model obeyed it on one of two questions. The risk is limited here because ETHOS reads only one fixed document.
- **Some content is not searchable:** footnotes, the cover, the contents page and text inside images.
- **One document, in English only.** The reading rules in `ingest.py` were written for the layout of this PDF.

## Tests

```powershell
& "$env:USERPROFILE\ethos-ai-data\venv\Scripts\python.exe" -m pytest -q
```

There are 86 tests. Four of them use the real model, so stop the app first.

## Files

| File | Purpose |
|---|---|
| `setup.ps1` | One-time setup |
| `config.py` | Paths and settings |
| `ingest.py`, `build_index.py` | PDF to passages, passages to search index |
| `retrieval.py` | Search |
| `llm.py` | Starts and calls the local model |
| `answer.py` | Prompt, refusals, citation and number checks |
| `agent.py` | Rules for what a request may do, and follow-up questions |
| `store.py` | Conversations and activity log |
| `app.py`, `static/` | Web app |
| `evaluate.py` | Test questions and summary |
| `dev_check.py` | Tuning on the practice questions |
| `tests/` | Automated tests |
