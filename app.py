"""The ETHOS web app. Run:  python app.py   then open http://127.0.0.1:8000"""
import json
import threading
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import pymupdf
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agent
import config
import store
from answer import answer_stream
from llm import LocalLLM
from retrieval import Retriever

STATIC = Path(__file__).parent / "static"
pdf_lock = threading.Lock()      # PyMuPDF must be used by one thread at a time


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: int | None = None


@lru_cache(maxsize=16)
def page_image(number):
    with pdf_lock, pymupdf.open(config.PDF_PATH) as doc:
        if not 1 <= number <= len(doc):
            return None
        return doc[number - 1].get_pixmap(dpi=110).tobytes("png")


def run_ask(request, retriever, llm):
    """Yield one JSON object per line: start, then text pieces, then done."""
    question = request.question.strip()
    action, why = agent.route(question)
    previous = store.last_full_question(request.conversation_id) if request.conversation_id else None
    searched_for = agent.expand_follow_up(question, previous)
    yield {"type": "start", "action": action, "why": why, "searched_for": searched_for}
    if action is None:
        result = {"status": "refused", "refused_by": "scope", "text": agent.REFUSAL, "citations": [],
                  "unsupported_numbers": [], "hits": [], "seconds": 0}
    else:
        for item in answer_stream(searched_for, retriever, llm):
            if isinstance(item, str):
                yield {"type": "text", "text": item}
        result = item
    result.update(action=action, why=why)
    conversation_id = store.save_message(request.conversation_id, question, searched_for, result)
    store.log_activity(action, why, question, result)
    yield {"type": "done", "conversation_id": conversation_id, "result": result}


def as_lines(events):
    try:
        for event in events:
            yield json.dumps(event) + "\n"
    except Exception as error:       # the reply has started, so report the problem inside it
        print("Ask failed:", repr(error))
        yield json.dumps({"type": "error", "message": "The local model stopped responding. Restart ETHOS and try again."}) + "\n"


def create_app(engine=None):
    """engine = (retriever, llm). Tests pass fakes; normally both are loaded at startup."""

    @asynccontextmanager
    async def lifespan(app):
        if engine:
            app.state.retriever, app.state.llm = engine
            yield
        else:
            app.state.retriever = Retriever()
            with LocalLLM() as app.state.llm:
                yield

    # The built-in docs pages load scripts from a CDN, so they are switched off.
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    # Refuse requests addressed to any other host name, so a website cannot reach the app.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def only_local_resources(request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    def status():
        return {"model": config.LLM_PATH.stem, "chunks": len(app.state.retriever.chunks), "host": config.HOST,
                "mode": config.RETRIEVAL_MODE}

    @app.post("/api/ask")
    def ask(request: AskRequest):
        if not request.question.strip():
            raise HTTPException(422, "Type a question first.")
        return StreamingResponse(as_lines(run_ask(request, app.state.retriever, app.state.llm)),
                                 media_type="application/x-ndjson")

    @app.get("/api/pages/{number}.png")
    def page(number: int):
        image = page_image(number)
        if image is None:
            raise HTTPException(404, "No such page")
        return Response(image, media_type="image/png")

    @app.get("/api/conversations")
    def conversations():
        return store.conversations()

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: int):
        return store.messages(conversation_id)

    @app.get("/api/activity")
    def activity():
        return store.activity()

    @app.get("/api/activity.csv")
    def activity_csv():
        return Response(store.activity_csv().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=ethos-activity.csv"})

    @app.delete("/api/memory")
    def clear_memory():
        store.clear()
        return {"cleared": True}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


if __name__ == "__main__":
    print(f"Starting ETHOS. When it is ready, open http://{config.HOST}:{config.APP_PORT}  (Ctrl+C stops it)")
    uvicorn.run(create_app(), host=config.HOST, port=config.APP_PORT, log_level="warning")
