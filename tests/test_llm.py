"""Checks with the real model. Needs the setup downloads; takes about a minute."""
import json
import urllib.error
import urllib.request

import psutil
import pytest

from answer import answer
from llm import OPENER, LocalLLM
from retrieval import Retriever


@pytest.fixture(scope="module")
def llm():
    with LocalLLM() as server:
        yield server


@pytest.fixture(scope="module")
def retriever():
    return Retriever()


def test_server_listens_on_this_laptop_only(llm):
    listening = [c.laddr.ip for c in psutil.Process(llm.process.pid).net_connections() if c.status == "LISTEN"]
    assert listening == ["127.0.0.1"]


def test_server_rejects_requests_without_the_key(llm):
    request = urllib.request.Request(llm.url + "/v1/chat/completions", json.dumps({"messages": []}).encode(),
                                     {"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as error:
        OPENER.open(request)
    assert error.value.code == 401


def test_real_answer_cites_the_right_page(llm, retriever):
    result = answer("What does the principle of accountability require from stakeholders?", retriever, llm)
    assert result["status"] == "answered"
    assert 50 in [c["pdf_page"] for c in result["citations"]]


def test_real_model_refuses_a_question_near_the_topic(llm, retriever):
    result = answer("How many AI start-ups are there in India?", retriever, llm)
    assert (result["status"], result["refused_by"]) == ("refused", "model")
