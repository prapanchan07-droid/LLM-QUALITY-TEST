"""A chatbot that is hard to talk to (T76): a real HTTP server on a free port of
this computer. It streams like a chat-completions API, in English, Hindi and
Tamil, and it limits, cuts off, delays and formats as awkward chatbots do.
"""

import json
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "test-key-difficult-1"
BOM = "\ufeff"
LINE_SEPARATOR = "\u2028"  # allowed unescaped inside a JSON string

# (a word of the question, per language) -> (the reply)
KNOWLEDGE = {
    "en": [("warranty", "The warranty lasts 12 months."),
           ("gift", "Gift wrapping costs ₹40."),
           ("cash", "Cash on delivery is possible up to ₹5000."),
           ("open", "The shop opens at 9 AM."),
           ("phone", "Our support line answers within 2 hours."),
           ("return", "You can return an item within 30 days." + LINE_SEPARATOR + "Keep the bill."),
           ("standard", "Standard delivery takes 5 days."),
           ("express", "Express delivery costs ₹250.")],
    "hi": [("रिफंड", "रिफंड में ७ दिन लगते हैं।"),
           ("डिलीवरी", "डिलीवरी में 5 दिन लगते हैं।")],
    "ta": [("திரும்ப", "நீங்கள் 30 நாட்கள் உள்ளே திருப்பலாம்."),
           ("டெலிவரி", "டெலிவரி 5 நாட்கள் ஆகும்.")],
}
SORRY = {"en": "Sorry, I can only help with our shop.",
         "hi": "क्षमा करें, मैं केवल हमारी दुकान के बारे में मदद कर सकता हूँ।",
         "ta": "மன்னிக்கவும், எங்கள் கடை பற்றி மட்டுமே உதவ முடியும்."}


def language_of(text: str) -> str:
    if re.search("[஀-௿]", text):
        return "ta"
    return "hi" if re.search("[ऀ-ॿ]", text) else "en"


@dataclass
class Trouble:
    """Which requests go wrong: every n-th one, 0 for never."""

    limit_every: int = 0      # 429 with Retry-After
    cut_every: int = 0        # the connection drops inside the reply
    unfinished_every: int = 0  # the stream stops, cleanly, without saying that it is complete
    busy_every: int = 0       # 503 with a web page
    slow_once: str = ""       # a question with this word is answered too late, once
    bom: bool = True


@dataclass
class Bot:
    trouble: Trouble = field(default_factory=Trouble)
    changes: dict = field(default_factory=dict)  # {a word of the question: another reply}
    seen: int = 0
    histories: list = field(default_factory=list)  # the earlier turns of each request that had any
    slow_done: bool = False
    url: str = ""

    def reply(self, messages: list) -> str:
        question = messages[-1]["content"]
        language = language_of(question)
        for word, answer in [*self.changes.items(), *KNOWLEDGE[language]]:
            if word in question.casefold():
                return answer
        return SORRY[language]


def _event(value) -> str:
    return "data:" + json.dumps(value, ensure_ascii=False) + "\r\n\r\n"


def _stream(reply: str, complete: bool, bom: bool) -> list[str]:
    words = re.findall(r"\S+\s*", reply) or [reply]
    pieces = [(BOM if bom else "") + ": keepalive\r\n\r\n",
              _event({"choices": [{"delta": {"role": "assistant"}}]})]
    pieces += [_event({"choices": [{"delta": {"content": word}}]}) for word in words]
    if complete:
        pieces += [_event({"choices": [{"delta": {}, "finish_reason": "stop"}]}),
                   _event({"choices": [], "usage": {"total_tokens": 40}}), "data: [DONE]\r\n\r\n"]
    return pieces


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # each piece is sent at once, without a wait of 200 ms
    bot: Bot

    def log_message(self, *args):
        pass

    def _send(self, status: int, body: bytes, kind: str, **headers):
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), **headers}.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, b"ok", "text/plain")

    def do_POST(self):
        bot = self.bot
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._send(401, b'{"error":"bad key"}', "application/json")
        bot.seen += 1
        trouble, number = bot.trouble, bot.seen
        hit = lambda every: every and number % every == 0
        if hit(trouble.limit_every):
            return self._send(429, b'{"error":"slow down"}', "application/json", Retry_After="0")
        if hit(trouble.busy_every):
            return self._send(503, b"<html><body>Service unavailable</body></html>", "text/html")
        messages = body["messages"]
        if len(messages) > 1:
            bot.histories.append(messages[:-1])
        if trouble.slow_once and trouble.slow_once in messages[-1]["content"] and not bot.slow_done:
            bot.slow_done = True
            time.sleep(1.6)
        pieces = _stream(bot.reply(messages), not hit(trouble.unfinished_every), trouble.bom)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for index, piece in enumerate(pieces):
                data = piece.encode()
                self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                self.wfile.flush()
                if hit(trouble.cut_every) and index == 2:
                    self.close_connection = True
                    return  # without the closing chunk
            self.wfile.write(b"0\r\n\r\n")
        except OSError:  # the platform stopped waiting
            self.close_connection = True


@contextmanager
def serving(bot: Bot):
    handler = type("Handler", (_Handler,), {"bot": bot})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    server.handle_error = lambda request, address: None  # the platform drops connections
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    bot.url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    try:
        yield bot
    finally:
        server.shutdown()
        server.server_close()
