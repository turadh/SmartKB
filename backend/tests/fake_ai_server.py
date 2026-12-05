"""Local stand-in for the embedding and chat APIs. Binds to 127.0.0.1 only.

Run it, then point EMBEDDING_BASE_URL and LLM_BASE_URL at http://127.0.0.1:8765/v1.
It is not used by pytest. Tests replace the client functions instead.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8765
DIMENSIONS = 4


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        body = json.loads(raw.decode("utf-8")) if raw else {}
        if self.path.rstrip("/").endswith("/embeddings"):
            self._embeddings(body)
            return
        if self.path.rstrip("/").endswith("/chat/completions"):
            self._chat(body)
            return
        self.send_error(404)

    def _embeddings(self, body: dict) -> None:
        incoming = body.get("input", [])
        if isinstance(incoming, str):
            incoming = [incoming]
        data = []
        for index, text in enumerate(incoming):
            data.append(
                {
                    "index": index,
                    "embedding": [float(str(text).count("退")), float(str(text).count("款")), 1.0, 1.0],
                }
            )
        self._json({"data": data})

    def _chat(self, body: dict) -> None:
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for part in ("三天内", "可以退款。"):
                chunk = {"choices": [{"delta": {"content": part}}]}
                self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return
        self._json({"choices": [{"message": {"content": "三天内可以退款。"}}]})

    def _json(self, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[fake-ai] {self.address_string()} {fmt % args}")


def main() -> None:
    if DIMENSIONS != 4:
        raise RuntimeError("Keep DIMENSIONS aligned with EMBEDDING_DIMENSIONS when using this server.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Fake AI listening on http://{HOST}:{PORT}/v1")
    server.serve_forever()


if __name__ == "__main__":
    main()
