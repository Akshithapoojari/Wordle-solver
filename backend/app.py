"""Pure-Python REST API + static file server using http.server.ThreadingHTTPServer."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from backend.database import GameRecord, GameStatus, WordleDatabase
from backend.engine import (
    AUTO_SOLVE_MIN_ATTEMPTS,
    MAX_HINTS_PER_GAME,
    MIN_ATTEMPTS_FOR_HINT,
    Dictionary,
    Feedback,
    evaluate_guess,
    extract_hard_mode_constraints,
    filter_candidates,
    generate_logical_hint,
    get_bot_move,
    validate_hard_mode_guess,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FRONTEND_DIR = PROJECT_ROOT / "frontend"
MAX_BODY_BYTES = 64 * 1024
WORD_REGEX = re.compile(r"^[A-Z]{5}$")

GAME_ROUTE = re.compile(r"^/api/games/([^/]+)$")
GUESS_ROUTE = re.compile(r"^/api/games/([^/]+)/guess$")
HINT_ROUTE = re.compile(r"^/api/games/([^/]+)/hint$")
BOT_STEP_ROUTE = re.compile(r"^/api/games/([^/]+)/bot-step$")

EXTRA_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


class ApiError(Exception):
    """Domain/HTTP error mapped directly to a JSON error response."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _history_from_game(game: GameRecord) -> list[tuple[str, list[str]]]:
    return [(g.guess, g.feedback) for g in game.guesses]


def serialize_game(game: GameRecord, dictionary: Dictionary) -> dict[str, Any]:
    """Serializes game state while stripping targetWord until the game finishes."""
    history = _history_from_game(game)
    constraints = extract_hard_mode_constraints(history)
    remaining_count = (
        dictionary.size if not history else len(filter_candidates(dictionary.words, history))
    )

    payload: dict[str, Any] = {
        "gameId": game.id,
        "status": game.status,
        "maxAttempts": game.max_attempts,
        "remainingAttempts": max(0, game.max_attempts - len(game.guesses)),
        "guesses": [
            {
                "attemptNumber": g.attempt_number,
                "guess": g.guess,
                "feedback": g.feedback,
                "createdAt": g.created_at,
            }
            for g in game.guesses
        ],
        "keyboardState": game.keyboard_state,
        "hardMode": True,
        "autoSolveMinAttempts": AUTO_SOLVE_MIN_ATTEMPTS,
        "autoSolveUnlocked": (
            game.status == GameStatus.PLAYING.value
            and len(game.guesses) >= AUTO_SOLVE_MIN_ATTEMPTS
        ),
        "hintMinAttempts": MIN_ATTEMPTS_FOR_HINT,
        "maxHints": MAX_HINTS_PER_GAME,
        "hintsUsed": len(game.hints),
        "hintsRemaining": max(0, MAX_HINTS_PER_GAME - len(game.hints)),
        "hintsUnlocked": (
            game.status == GameStatus.PLAYING.value
            and len(game.guesses) >= MIN_ATTEMPTS_FOR_HINT
            and len(game.hints) < MAX_HINTS_PER_GAME
        ),
        "hints": [
            {
                "hintNumber": h.hint_number,
                "type": h.hint_type,
                "title": h.title,
                "clue": h.clue,
                "createdAt": h.created_at,
            }
            for h in game.hints
        ],
        "constraints": {
            "lockedPositions": constraints.locked_positions,
            "requiredLetters": constraints.min_letter_counts,
        },
        "remainingCount": remaining_count,
        "createdAt": game.created_at,
        "updatedAt": game.updated_at,
    }

    if game.status != GameStatus.PLAYING.value:
        payload["targetWord"] = game.target_word

    return payload


class WordleService:
    """Application service encapsulating game rules independently of HTTP."""

    def __init__(self, db: WordleDatabase, dictionary: Dictionary) -> None:
        self.db = db
        self.dictionary = dictionary

    def require_game(self, game_id: str) -> GameRecord:
        game = self.db.get_game_by_id(game_id)
        if game is None:
            raise ApiError(HTTPStatus.NOT_FOUND, "Game not found.")
        return game

    def create_game(self, body: dict[str, Any]) -> dict[str, Any]:
        target_word = self.dictionary.get_random_target()

        if "targetWord" in body and body["targetWord"] is not None:
            raw_target = body["targetWord"]
            if not isinstance(raw_target, str) or not self.dictionary.is_valid_word(raw_target):
                raise ApiError(
                    HTTPStatus.BAD_REQUEST,
                    "Provided targetWord is not a valid 5-letter dictionary word.",
                )
            target_word = raw_target.strip().upper()

        game = self.db.create_game(target_word, max_attempts=6)
        return serialize_game(game, self.dictionary)

    def apply_guess(self, game: GameRecord, raw_guess: Any) -> dict[str, Any]:
        if game.status != GameStatus.PLAYING.value:
            raise ApiError(
                HTTPStatus.BAD_REQUEST,
                f"Game is already finished ({game.status}). Start a new game.",
            )
        if not isinstance(raw_guess, str):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Guess must be a 5-letter word.")

        normalized = raw_guess.strip().upper()
        if not WORD_REGEX.match(normalized):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Guess must be exactly 5 letters (A-Z).")

        if not self.dictionary.is_valid_word(normalized):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Not in word list.")

        history = _history_from_game(game)
        hard_check = validate_hard_mode_guess(normalized, history)
        if not hard_check.valid:
            raise ApiError(HTTPStatus.BAD_REQUEST, hard_check.reason or "Hard Mode violation.")

        attempt_number = len(game.guesses) + 1
        feedback = evaluate_guess(game.target_word, normalized)
        is_win = all(tile == Feedback.CORRECT.value for tile in feedback)
        if is_win:
            next_status = GameStatus.WON.value
        elif attempt_number >= game.max_attempts:
            next_status = GameStatus.LOST.value
        else:
            next_status = GameStatus.PLAYING.value

        updated = self.db.record_guess(
            game.id,
            attempt_number,
            normalized,
            feedback,
            next_status,
        )
        return {
            "attemptNumber": attempt_number,
            "guess": normalized,
            "feedback": feedback,
            "game": serialize_game(updated, self.dictionary),
        }

    def get_hint_status(self, game_id: str) -> dict[str, Any]:
        serialized = serialize_game(self.require_game(game_id), self.dictionary)
        return {
            "gameId": serialized["gameId"],
            "status": serialized["status"],
            "hints": serialized["hints"],
            "hintsUsed": serialized["hintsUsed"],
            "hintsRemaining": serialized["hintsRemaining"],
            "maxHints": serialized["maxHints"],
            "hintMinAttempts": serialized["hintMinAttempts"],
            "hintsUnlocked": serialized["hintsUnlocked"],
            "remainingCount": serialized["remainingCount"],
        }

    def request_hint(self, game_id: str) -> dict[str, Any]:
        game = self.require_game(game_id)
        if game.status != GameStatus.PLAYING.value:
            raise ApiError(
                HTTPStatus.BAD_REQUEST,
                f"Game is already finished ({game.status}). Start a new game.",
            )
        if len(game.guesses) < MIN_ATTEMPTS_FOR_HINT:
            raise ApiError(
                HTTPStatus.FORBIDDEN,
                f"Hints unlock after at least {MIN_ATTEMPTS_FOR_HINT} attempt.",
            )
        if len(game.hints) >= MAX_HINTS_PER_GAME:
            raise ApiError(
                HTTPStatus.FORBIDDEN,
                f"Hint limit reached ({MAX_HINTS_PER_GAME} per game).",
            )

        generated = generate_logical_hint(
            target_word=game.target_word,
            history=_history_from_game(game),
            existing_hint_types=[h.hint_type for h in game.hints],
            game_id=game.id,
        )
        next_hint_number = len(game.hints) + 1
        updated = self.db.record_hint(
            game.id,
            next_hint_number,
            generated.hint_type,
            generated.title,
            generated.clue,
        )
        serialized = serialize_game(updated, self.dictionary)
        return {
            "hintNumber": next_hint_number,
            "hint": serialized["hints"][-1],
            "game": serialized,
        }

    def run_bot_step(self, game_id: str) -> dict[str, Any]:
        game = self.require_game(game_id)
        if game.status != GameStatus.PLAYING.value:
            raise ApiError(
                HTTPStatus.BAD_REQUEST,
                f"Game is already finished ({game.status}). Start a new game.",
            )
        if len(game.guesses) < AUTO_SOLVE_MIN_ATTEMPTS:
            remaining = AUTO_SOLVE_MIN_ATTEMPTS - len(game.guesses)
            raise ApiError(
                HTTPStatus.FORBIDDEN,
                (
                    f"Auto-Solve is locked until you complete {AUTO_SOLVE_MIN_ATTEMPTS} "
                    f"attempts ({remaining} more required)."
                ),
            )

        move = get_bot_move(self.dictionary.words, _history_from_game(game), strategy="partition")
        if move.chosen is None:
            raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, "Solver found no valid candidates.")

        result = self.apply_guess(game, move.chosen.word)
        result["solverUsed"] = {
            "candidatesBeforeGuess": move.remaining_count,
            "chosenWord": move.chosen.word,
            "score": move.chosen.score,
            "entropyBits": move.chosen.entropy_bits,
        }
        return result


def create_server(
    db: WordleDatabase,
    dictionary: Dictionary,
    host: str = "127.0.0.1",
    port: int = 3000,
    frontend_dir: Path | str = DEFAULT_FRONTEND_DIR,
) -> ThreadingHTTPServer:
    """Creates a configured ThreadingHTTPServer with injected dependencies."""
    service = WordleService(db=db, dictionary=dictionary)
    static_root = Path(frontend_dir).resolve()

    class WordleRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # Silence noisy request logging in unit tests; server.py keeps startup logs.
            return

        def _set_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send_json(self, status_code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status_code)
            self._set_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            raw_length = self.headers.get("Content-Length", "0")
            try:
                content_length = int(raw_length)
            except ValueError as exc:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid Content-Length header.") from exc

            if content_length > MAX_BODY_BYTES:
                raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request body too large.")
            if content_length <= 0:
                return {}

            raw = self.rfile.read(content_length).decode("utf-8").strip()
            if not raw:
                return {}

            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Invalid JSON request body.") from exc

            if not isinstance(data, dict):
                raise ApiError(HTTPStatus.BAD_REQUEST, "JSON request body must be an object.")
            return data

        def _serve_static(self, request_path: str, head_only: bool = False) -> None:
            relative = "index.html" if request_path == "/" else request_path.lstrip("/")
            resolved = (static_root / relative).resolve()

            # Block directory traversal attacks such as /../../etc/passwd
            if not resolved.is_relative_to(static_root):
                raise ApiError(HTTPStatus.FORBIDDEN, "Forbidden.")
            if not resolved.is_file():
                raise ApiError(HTTPStatus.NOT_FOUND, "Not found.")

            data = resolved.read_bytes()
            content_type = (
                EXTRA_MIME_TYPES.get(resolved.suffix.lower())
                or mimetypes.guess_type(str(resolved))[0]
                or "application/octet-stream"
            )
            self.send_response(HTTPStatus.OK)
            self._set_cors_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if not head_only:
                self.wfile.write(data)

        def _dispatch(self, method: str) -> None:
            path = unquote(urlsplit(self.path).path)

            if method == "OPTIONS":
                self.send_response(HTTPStatus.NO_CONTENT)
                self._set_cors_headers()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path == "/api/health" and method == "GET":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "dictionarySize": dictionary.size,
                        "dbReady": True,
                    },
                )
                return

            if path == "/api/stats" and method == "GET":
                self._send_json(HTTPStatus.OK, db.get_stats())
                return

            if path == "/api/games" and method == "POST":
                payload = service.create_game(self._read_json_body())
                self._send_json(HTTPStatus.CREATED, payload)
                return

            if (match := GAME_ROUTE.match(path)) and method == "GET":
                game = service.require_game(match.group(1))
                self._send_json(HTTPStatus.OK, serialize_game(game, dictionary))
                return

            if (match := GUESS_ROUTE.match(path)) and method == "POST":
                game = service.require_game(match.group(1))
                body = self._read_json_body()
                result = service.apply_guess(game, body.get("guess"))
                self._send_json(HTTPStatus.OK, result)
                return

            if (match := HINT_ROUTE.match(path)) and method == "GET":
                self._send_json(HTTPStatus.OK, service.get_hint_status(match.group(1)))
                return

            if (match := HINT_ROUTE.match(path)) and method == "POST":
                self._send_json(HTTPStatus.OK, service.request_hint(match.group(1)))
                return

            if (match := BOT_STEP_ROUTE.match(path)) and method == "POST":
                self._send_json(HTTPStatus.OK, service.run_bot_step(match.group(1)))
                return

            if path.startswith("/api/"):
                raise ApiError(HTTPStatus.NOT_FOUND, f"Unknown API endpoint: {method} {path}")

            if method not in ("GET", "HEAD"):
                raise ApiError(HTTPStatus.METHOD_NOT_ALLOWED, "Method not allowed.")

            self._serve_static(path, head_only=(method == "HEAD"))

        def _handle(self, method: str) -> None:
            try:
                self._dispatch(method)
            except ApiError as err:
                self._send_json(err.status_code, {"error": err.message})
            except Exception:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Internal server error."})

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._handle("OPTIONS")

        def do_GET(self) -> None:  # noqa: N802
            self._handle("GET")

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle("HEAD")

        def do_POST(self) -> None:  # noqa: N802
            self._handle("POST")

    return ThreadingHTTPServer((host, port), WordleRequestHandler)
