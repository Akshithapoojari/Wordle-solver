"""Thread-safe SQLite persistence layer for Wordle games, guesses, hints, and stats."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "wordle.db"

FEEDBACK_PRIORITY: dict[str, int] = {
    "absent": 1,
    "present": 2,
    "correct": 3,
}


class GameStatus(StrEnum):
    PLAYING = "PLAYING"
    WON = "WON"
    LOST = "LOST"


@dataclass(frozen=True, slots=True)
class GuessRecord:
    attempt_number: int
    guess: str
    feedback: list[str]
    created_at: str


@dataclass(frozen=True, slots=True)
class HintRecord:
    hint_number: int
    hint_type: str
    title: str
    clue: str
    created_at: str


@dataclass(frozen=True, slots=True)
class GameRecord:
    id: str
    target_word: str
    status: str
    max_attempts: int
    guesses: list[GuessRecord]
    hints: list[HintRecord]
    keyboard_state: dict[str, str]
    created_at: str
    updated_at: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_keyboard_state(guesses: Sequence[tuple[str, Sequence[str]]]) -> dict[str, str]:
    """Computes the highest-priority tile state per letter (correct > present > absent)."""
    keyboard: dict[str, str] = {}
    for guess, feedback in guesses:
        for letter, next_state in zip(guess, feedback):
            prev_state = keyboard.get(letter)
            if prev_state is None or FEEDBACK_PRIORITY[next_state] > FEEDBACK_PRIORITY[prev_state]:
                keyboard[letter] = next_state
    return keyboard


class WordleDatabase:
    """SQLite repository using parameterized queries and a mutex for thread safety.

    Why a mutex?
    Python's ThreadingHTTPServer handles requests on worker threads. Serializing
    SQLite operations behind threading.RLock prevents concurrent write conflicts
    while keeping the code simple and dependency-free.
    """

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self._lock = threading.RLock()
        self._is_memory = str(db_path) == ":memory:"

        if not self._is_memory:
            path = Path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            target = str(path)
        else:
            target = ":memory:"

        self._conn = sqlite3.connect(target, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode = WAL;
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS games (
                    id TEXT PRIMARY KEY,
                    target_word TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('PLAYING', 'WON', 'LOST')),
                    max_attempts INTEGER NOT NULL DEFAULT 6,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS guesses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    guess_word TEXT NOT NULL,
                    feedback_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
                    UNIQUE (game_id, attempt_number)
                );

                CREATE INDEX IF NOT EXISTS idx_guesses_game_id
                    ON guesses(game_id, attempt_number);

                CREATE TABLE IF NOT EXISTS game_hints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    hint_number INTEGER NOT NULL,
                    hint_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    clue_text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (game_id) REFERENCES games(id) ON DELETE CASCADE,
                    UNIQUE (game_id, hint_number)
                );

                CREATE INDEX IF NOT EXISTS idx_game_hints_game_id
                    ON game_hints(game_id, hint_number);
                """
            )

    def create_game(self, target_word: str, max_attempts: int = 6) -> GameRecord:
        game_id = str(uuid.uuid4())
        now = _utc_now_iso()
        normalized_target = target_word.strip().upper()

        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO games (id, target_word, status, max_attempts, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (game_id, normalized_target, GameStatus.PLAYING.value, max_attempts, now, now),
            )

        return GameRecord(
            id=game_id,
            target_word=normalized_target,
            status=GameStatus.PLAYING.value,
            max_attempts=max_attempts,
            guesses=[],
            hints=[],
            keyboard_state={},
            created_at=now,
            updated_at=now,
        )

    def get_game_by_id(self, game_id: str) -> GameRecord | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, target_word, status, max_attempts, created_at, updated_at
                FROM games
                WHERE id = ?
                """,
                (game_id,),
            ).fetchone()
            if row is None:
                return None

            guess_rows = self._conn.execute(
                """
                SELECT attempt_number, guess_word, feedback_json, created_at
                FROM guesses
                WHERE game_id = ?
                ORDER BY attempt_number ASC
                """,
                (game_id,),
            ).fetchall()

            hint_rows = self._conn.execute(
                """
                SELECT hint_number, hint_type, title, clue_text, created_at
                FROM game_hints
                WHERE game_id = ?
                ORDER BY hint_number ASC
                """,
                (game_id,),
            ).fetchall()

        guesses = [
            GuessRecord(
                attempt_number=g["attempt_number"],
                guess=g["guess_word"],
                feedback=json.loads(g["feedback_json"]),
                created_at=g["created_at"],
            )
            for g in guess_rows
        ]
        hints = [
            HintRecord(
                hint_number=h["hint_number"],
                hint_type=h["hint_type"],
                title=h["title"],
                clue=h["clue_text"],
                created_at=h["created_at"],
            )
            for h in hint_rows
        ]
        keyboard = build_keyboard_state([(g.guess, g.feedback) for g in guesses])

        return GameRecord(
            id=row["id"],
            target_word=row["target_word"],
            status=row["status"],
            max_attempts=row["max_attempts"],
            guesses=guesses,
            hints=hints,
            keyboard_state=keyboard,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def record_guess(
        self,
        game_id: str,
        attempt_number: int,
        guess_word: str,
        feedback: Sequence[str],
        new_status: str,
    ) -> GameRecord:
        now = _utc_now_iso()
        feedback_json = json.dumps(list(feedback))

        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO guesses (game_id, attempt_number, guess_word, feedback_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (game_id, attempt_number, guess_word, feedback_json, now),
            )
            self._conn.execute(
                "UPDATE games SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, now, game_id),
            )

        updated = self.get_game_by_id(game_id)
        if updated is None:
            raise KeyError(f"Game {game_id} not found after recording guess.")
        return updated

    def record_hint(
        self,
        game_id: str,
        hint_number: int,
        hint_type: str,
        title: str,
        clue_text: str,
    ) -> GameRecord:
        now = _utc_now_iso()

        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO game_hints (game_id, hint_number, hint_type, title, clue_text, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (game_id, hint_number, hint_type, title, clue_text, now),
            )
            self._conn.execute(
                "UPDATE games SET updated_at = ? WHERE id = ?",
                (now, game_id),
            )

        updated = self.get_game_by_id(game_id)
        if updated is None:
            raise KeyError(f"Game {game_id} not found after recording hint.")
        return updated

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            completed = self._conn.execute(
                """
                SELECT g.id, g.target_word, g.status, g.max_attempts, g.created_at, g.updated_at,
                       COUNT(gs.id) AS attempt_count
                FROM games g
                LEFT JOIN guesses gs ON gs.game_id = g.id
                WHERE g.status IN ('WON', 'LOST')
                GROUP BY g.id
                ORDER BY g.updated_at ASC, g.rowid ASC
                """
            ).fetchall()

        distribution: dict[str, int] = {str(i): 0 for i in range(1, 7)}
        wins = 0
        current_streak = 0
        max_streak = 0

        for game in completed:
            if game["status"] == GameStatus.WON.value:
                wins += 1
                current_streak += 1
                if current_streak > max_streak:
                    max_streak = current_streak
                attempts = int(game["attempt_count"])
                if 1 <= attempts <= 6:
                    distribution[str(attempts)] += 1
            else:
                current_streak = 0

        total_played = len(completed)
        losses = total_played - wins
        win_percentage = round((wins / total_played) * 100) if total_played > 0 else 0

        recent_games = [
            {
                "gameId": g["id"],
                "status": g["status"],
                "attempts": int(g["attempt_count"]),
                "maxAttempts": g["max_attempts"],
                "targetWord": g["target_word"],
                "completedAt": g["updated_at"],
            }
            for g in reversed(completed[-10:])
        ]

        return {
            "totalPlayed": total_played,
            "wins": wins,
            "losses": losses,
            "winPercentage": win_percentage,
            "currentStreak": current_streak,
            "maxStreak": max_streak,
            "guessDistribution": distribution,
            "recentGames": recent_games,
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
