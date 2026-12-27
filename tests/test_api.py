"""End-to-end HTTP API integration tests using an ephemeral port and in-memory SQLite."""

from __future__ import annotations

import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.app import create_server
from backend.database import WordleDatabase
from backend.engine import load_dictionary

DICTIONARY = load_dictionary()


class TestApi(unittest.TestCase):
    def setUp(self) -> None:
        self.db = WordleDatabase(":memory:")
        self.server = create_server(db=self.db, dictionary=DICTIONARY, host="127.0.0.1", port=0)
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.db.close()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
    ) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_full_game_lifecycle_hints_and_bot_gate(self) -> None:
        status, health = self._request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(health["ok"])
        self.assertEqual(health["dictionarySize"], 12479)

        status, created = self._request("POST", "/api/games", {"targetWord": "APPLE"})
        self.assertEqual(status, 201)
        game_id = created["gameId"]
        self.assertEqual(created["status"], "PLAYING")
        self.assertNotIn("targetWord", created)

        # Hints locked before attempt 1
        status, _ = self._request("POST", f"/api/games/{game_id}/hint", {})
        self.assertEqual(status, 403)

        # Bot locked before attempt 4
        status, _ = self._request("POST", f"/api/games/{game_id}/bot-step", {})
        self.assertEqual(status, 403)

        # Invalid word rejected
        status, _ = self._request("POST", f"/api/games/{game_id}/guess", {"guess": "ZZZZZ"})
        self.assertEqual(status, 400)

        # Attempt 1: PAPPY vs APPLE
        status, g1 = self._request("POST", f"/api/games/{game_id}/guess", {"guess": "PAPPY"})
        self.assertEqual(status, 200)
        self.assertEqual(g1["feedback"], ["present", "present", "correct", "absent", "absent"])
        self.assertTrue(g1["game"]["hintsUnlocked"])
        self.assertFalse(g1["game"]["autoSolveUnlocked"])
        self.assertNotIn("targetWord", g1["game"])

        # Hard Mode blocks duplicate & missing green/yellow
        status, _ = self._request("POST", f"/api/games/{game_id}/guess", {"guess": "PAPPY"})
        self.assertEqual(status, 400)
        status, _ = self._request("POST", f"/api/games/{game_id}/guess", {"guess": "CRANE"})
        self.assertEqual(status, 400)

        # Hints: allow 2, reject 3rd
        status, hint1 = self._request("POST", f"/api/games/{game_id}/hint", {})
        self.assertEqual(status, 200)
        self.assertEqual(hint1["hintNumber"], 1)
        status, hint2 = self._request("POST", f"/api/games/{game_id}/hint", {})
        self.assertEqual(status, 200)
        self.assertEqual(hint2["hintNumber"], 2)
        status, _ = self._request("POST", f"/api/games/{game_id}/hint", {})
        self.assertEqual(status, 403)

        # Valid Hard Mode win reveals targetWord and records stats
        status, win = self._request("POST", f"/api/games/{game_id}/guess", {"guess": "APPLE"})
        self.assertEqual(status, 200)
        self.assertEqual(win["game"]["status"], "WON")
        self.assertEqual(win["game"]["targetWord"], "APPLE")

        status, stats = self._request("GET", "/api/stats")
        self.assertEqual(status, 200)
        self.assertEqual(stats["totalPlayed"], 1)
        self.assertEqual(stats["wins"], 1)

    def test_bot_unlocks_after_four_attempts(self) -> None:
        status, created = self._request("POST", "/api/games", {"targetWord": "CRANE"})
        self.assertEqual(status, 201)
        game_id = created["gameId"]

        for word in ("BOILS", "SHOUT", "DUMPY", "FIGHT"):
            status, res = self._request("POST", f"/api/games/{game_id}/guess", {"guess": word})
            self.assertEqual(status, 200)

        self.assertTrue(res["game"]["autoSolveUnlocked"])
        status, bot_res = self._request("POST", f"/api/games/{game_id}/bot-step", {})
        self.assertEqual(status, 200)
        self.assertIn("solverUsed", bot_res)
        self.assertTrue(DICTIONARY.is_valid_word(bot_res["guess"]))
        self.assertEqual(bot_res["attemptNumber"], 5)

    def test_static_serving_and_path_traversal_block(self) -> None:
        with urlopen(f"{self.base_url}/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Wordle", html)

        status, _ = self._request("GET", "/../../etc/passwd")
        self.assertIn(status, (403, 404))


if __name__ == "__main__":
    unittest.main()
