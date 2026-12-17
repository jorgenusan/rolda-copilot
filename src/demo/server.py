"""A small server for one person on one machine. It only listens there, because it spends the key of who starts it."""

import json
from collections import OrderedDict
from decimal import Decimal
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from typing import Any, cast

from anthropic import Anthropic, APIError

from demo.session import Event, Session
from fictional_company.models import Company
from fictional_company.permissions import MANAGERS

HOST = "127.0.0.1"
MAX_SESSIONS = 20
MAX_QUESTION = 1000
MAX_BODY = 10_000


class BadRequestError(Exception):
    """The page sent something that makes no sense."""


class App:
    """The conversations going on, and the money they may spend."""

    def __init__(self, client: Anthropic, model: str, company: Company, *, max_cost: Decimal) -> None:
        """Start without conversations."""
        self.model = model
        self._client = client
        self._company = company
        self._left = max_cost
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._sessions_lock = Lock()
        # One question at a time: there is one person, and questions at once could spend more than the limit.
        self._turn = Lock()

    def start(self, manager: object) -> str:
        """Start a conversation and return its key. The oldest one is forgotten when there are too many."""
        if not isinstance(manager, str) or manager not in MANAGERS:
            raise BadRequestError("Nobody is called that.")
        session = Session(self._client, self.model, self._company, manager)
        key = token_urlsafe()
        with self._sessions_lock:
            self._sessions[key] = session
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        return key

    def ask(self, key: object, question: object, emit: Any) -> None:
        """Ask in a conversation, unless the money is spent."""
        if not isinstance(question, str) or not 0 < len(question.strip()) <= MAX_QUESTION:
            raise BadRequestError(f"A question has between 1 and {MAX_QUESTION} characters.")
        session = self._find(key)
        with self._turn:
            if self._left <= 0:
                raise BadRequestError("The money for this session is spent. Start the server again to go on.")
            before = session.spent_usd
            try:
                session.ask(question.strip(), emit)
            finally:
                self._left -= session.spent_usd - before

    def decide(self, key: object, proposal: object, approved: object) -> Event:
        """Approve or turn down a proposal."""
        if not isinstance(approved, bool):
            raise BadRequestError("A proposal is approved or not.")
        session = self._find(key)
        with self._turn:
            try:
                return session.decide(str(proposal), approved=approved)
            except KeyError as error:
                raise BadRequestError("That proposal is not waiting for anybody.") from error

    def _find(self, key: object) -> Session:
        """Return a conversation."""
        with self._sessions_lock:
            if not isinstance(key, str) or key not in self._sessions:
                raise BadRequestError("That conversation is over. Start another one.")
            return self._sessions[key]


class Handler(SimpleHTTPRequestHandler):
    """Serves the page and its few calls."""

    protocol_version = "HTTP/1.1"

    def __init__(self, *args: Any, app: App, **kwargs: Any) -> None:
        """Keep the application at hand."""
        self._app = app
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:
        """Serve the page, or tell it that it is live."""
        if not self._is_local():
            return
        if self.path == "/api/status":
            self._send_json({"model": self._app.model, "managers": list(MANAGERS)})
        else:
            super().do_GET()

    def do_POST(self) -> None:
        """Start a conversation, ask in it or decide on a proposal."""
        if not self._is_local():
            return
        try:
            body = self._read_json()
            match self.path:
                case "/api/start":
                    self._send_json({"session": self._app.start(body.get("manager"))})
                case "/api/decide":
                    event = self._app.decide(body.get("session"), body.get("proposal"), body.get("approved"))
                    self._send_json(event)
                case "/api/ask":
                    self._stream(body)
                case _:
                    self.send_error(HTTPStatus.NOT_FOUND)
        except BadRequestError as error:
            self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except ConnectionError:
            # Whoever asked has closed the page. The question is left out of the conversation.
            self.close_connection = True

    def _is_local(self) -> bool:
        """Refuse what comes from another site open in the same browser, which could spend the key."""
        port = cast(ThreadingHTTPServer, self.server).server_port
        hosts = {f"{name}:{port}" for name in (HOST, "localhost")}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and origin in (None, *(f"http://{host}" for host in hosts)):
            return True
        self.close_connection = True
        self.send_error(HTTPStatus.FORBIDDEN)
        return False

    def _read_json(self) -> dict[str, Any]:
        """Read the body, which has to be a small JSON object."""
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            raise BadRequestError("The request is too long, or has no length.")
        try:
            body = json.loads(self.rfile.read(length))
        except ValueError as error:
            raise BadRequestError("The request is not JSON.") from error
        if not isinstance(body, dict):
            raise BadRequestError("The request is not a JSON object.")
        return body

    def _stream(self, body: dict[str, Any]) -> None:
        """Send each event in a line as soon as it happens. The end of the connection is the end of the answer."""
        started = False

        def emit(event: Event) -> None:
            nonlocal started
            if not started:
                started = True
                self.close_connection = True
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
            self.wfile.write(json.dumps(event, ensure_ascii=False, default=str).encode() + b"\n")
            self.wfile.flush()

        try:
            self._app.ask(body.get("session"), body.get("question"), emit)
        except APIError as error:
            emit({"type": "error", "text": f"The API did not answer: {error}"})

    def _send_json(self, content: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        """Send JSON."""
        payload = json.dumps(content, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        """Stay quiet: the terminal is for the address and the errors."""


def serve(client: Anthropic, model: str, company: Company, page: Path, *, port: int, max_cost: Decimal) -> None:
    """Serve the demo until it is stopped.

    Args:
        client (Anthropic): The API client, with the key of who starts it.
        model (str): The agent's model.
        company (Company): The fictional company.
        page (Path): The folder with the page.
        port (int): Where to listen.
        max_cost (Decimal): The US dollars after which no question is answered.
    """
    server = create_server(App(client, model, company, max_cost=max_cost), page, port=port)
    print(f"Open http://{HOST}:{server.server_port}. It stops answering after ${max_cost}. Ctrl+C to end.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


def create_server(app: App, page: Path, *, port: int) -> ThreadingHTTPServer:
    """Build the server without starting it."""
    return ThreadingHTTPServer((HOST, port), partial(Handler, app=app, directory=str(page)))
