# ETHOS AI

ETHOS answers questions about one policy document, shows the page behind each answer, and says so when the answer is not there. Everything runs on the laptop: after setup, no question or document text leaves it.

The document is NITI Aayog's [Responsible AI #AIForAll, Approach Document for India Part 1: Principles](https://www.niti.gov.in/sites/default/files/2021-02/Responsible-AI-22022021.pdf) (February 2021).

This is an independent project, built as an internship assignment. It is not affiliated with or endorsed by NITI Aayog, Reducate.ai or Planto.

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

The test set is 25 questions in `eval/questions.csv`, marked easy, hard or unanswerable. I wrote them and scored the answers by hand: 1 for correct, 0.5 for partly correct, 0 for wrong. Each question runs with no conversation memory.

The prompt and the refusal threshold were tuned only on 12 separate practice questions (`eval/dev_questions.csv`), never on the test set.

<!-- Fill in from: python evaluate.py --summary -->

| Measure | Result |
|---|---|
| Accuracy, easy | _to be filled in_ |
| Accuracy, hard | _to be filled in_ |
| Accuracy, unanswerable | _to be filled in_ |
| Accuracy, all questions | _to be filled in_ |
| Made-up rate | _to be filled in_ |
| Right page in the top 4 passages | _to be filled in_ |
| Unanswerable questions refused | _to be filled in_ |
| Answerable questions wrongly refused | _to be filled in_ |
| Average time per question | _to be filled in_ |
| Peak memory (Python and llama-server) | _to be filled in_ |

**What went wrong and why:** _to be filled in after scoring_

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

There are 81 tests. Four of them use the real model, so stop the app first.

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
