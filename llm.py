"""Start the local llama-server and stream text from it. It listens on 127.0.0.1 only."""
import json
import secrets
import socket
import subprocess
import time
import urllib.request

import config

# Talk to 127.0.0.1 directly, even if Windows has a proxy configured.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LocalLLM:
    """Use as:  with LocalLLM() as llm: ...   The server stops at the end of the block."""

    def __init__(self):
        for path in (config.LLAMA_SERVER, config.LLM_PATH):
            if not path.exists():
                raise RuntimeError(f"Missing file: {path}")
        self.url = f"http://{config.HOST}:{config.LLM_PORT}"
        self.key = secrets.token_hex(16)   # new on every start, so other programs cannot use the server
        self.process = None

    def __enter__(self):
        with socket.socket() as s:
            if s.connect_ex((config.HOST, config.LLM_PORT)) == 0:
                raise RuntimeError(f"Port {config.LLM_PORT} is in use. Is another copy running?")
        self.log = open(config.DATA_DIR / "llama-server.log", "w", encoding="utf-8")
        self.process = subprocess.Popen(
            [str(config.LLAMA_SERVER), "--model", str(config.LLM_PATH),
             "--host", config.HOST, "--port", str(config.LLM_PORT), "--api-key", self.key,
             "--ctx-size", str(config.LLM_CONTEXT), "--parallel", "1", "--threads", str(config.LLM_THREADS),
             "--cache-ram", "0", "--offline", "--no-ui", "--no-slots"],
            stdout=self.log, stderr=subprocess.STDOUT)
        try:
            self.wait_until_ready()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        self.process.terminate()
        self.process.wait(timeout=10)
        self.log.close()

    def wait_until_ready(self, seconds=90):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"llama-server stopped. See {self.log.name}")
            try:
                OPENER.open(self.url + "/health", timeout=2).close()
                return
            except OSError:          # refused, or 503 while the model is loading
                time.sleep(0.3)
        raise RuntimeError("llama-server did not start in time")

    def chat(self, messages, max_tokens=config.MAX_ANSWER_TOKENS):
        """Yield the reply piece by piece. Temperature 0: always take the most likely word."""
        body = {"messages": messages, "temperature": 0, "max_tokens": max_tokens, "stream": True}
        request = urllib.request.Request(
            self.url + "/v1/chat/completions", json.dumps(body).encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        with OPENER.open(request, timeout=300) as response:
            for line in response:
                if not line.startswith(b"data: {"):
                    continue
                choices = json.loads(line[6:]).get("choices")
                if choices and choices[0]["delta"].get("content"):
                    yield choices[0]["delta"]["content"]
