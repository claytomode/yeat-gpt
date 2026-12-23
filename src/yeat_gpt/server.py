"""Local chat server for the Yeat persona agent."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from yeat_gpt.agent import run_turn
from yeat_gpt.config import PROJECT_ROOT
from yeat_gpt.lyrics import load_songs
from yeat_gpt.prompts import load_system_prompt

WEB_DIR = PROJECT_ROOT / "web"
MAX_MESSAGE = 500


class ChatApp:
    def __init__(self, backend=None, songs: list[dict] | None = None) -> None:
        self.backend = backend
        self.songs = songs if songs is not None else load_songs()
        self.system = load_system_prompt()
        self.sessions: dict[str, list[dict]] = {}

    def history(self, session_id: str) -> list[dict]:
        if session_id not in self.sessions:
            self.sessions[session_id] = [{"role": "system", "content": self.system}]
        return self.sessions[session_id]

    def reply(self, session_id: str, message: str) -> dict:
        text = " ".join(message.split())
        if not text:
            raise ValueError("empty message")
        if len(text) > MAX_MESSAGE:
            raise ValueError("message too long")
        history = self.history(session_id)
        history.append({"role": "user", "content": text})

        def backend(messages: list[dict]) -> str:
            if self.backend is None:
                raise RuntimeError("model backend is not loaded")
            return self.backend(messages)

        try:
            answer = run_turn(text, history, backend, songs=self.songs)
        except RuntimeError:
            history.pop()
            raise
        history.append({"role": "assistant", "content": answer})
        source = "lyrics" if _looks_like_lyrics(answer) else "chat"
        return {"reply": answer, "source": source}


def _looks_like_lyrics(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    return len(lines) >= 2


def make_handler(app: ChatApp):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, payload: dict) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self._send(code, raw, "application/json; charset=utf-8")

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/api/health":
                self._json(200, {"ok": True, "model": app.backend is not None})
                return
            target = WEB_DIR / "index.html" if path in {"/", "/index.html"} else None
            if path in {"/app.css", "/app.js"}:
                target = WEB_DIR / path.lstrip("/")
            if target is None or not target.is_file():
                self._json(404, {"error": "not found"})
                return
            kind = {
                ".html": "text/html; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
            }[target.suffix]
            self._send(200, target.read_bytes(), kind)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            if length > 4000:
                self._json(413, {"error": "request too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid json"})
                return
            if path == "/api/reset":
                session = str(payload.get("session") or "default")[:80]
                app.sessions.pop(session, None)
                self._json(200, {"ok": True})
                return
            if path != "/api/chat":
                self._json(404, {"error": "not found"})
                return
            session = str(payload.get("session") or "default")[:80]
            message = str(payload.get("message") or "")
            try:
                result = app.reply(session, message)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            except RuntimeError as exc:
                self._json(503, {"error": str(exc)})
                return
            self._json(200, result)

    return Handler


def serve(backend=None, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    app = ChatApp(backend)
    server = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"YeatGPT chat on http://{host}:{port}")
    server.serve_forever()
