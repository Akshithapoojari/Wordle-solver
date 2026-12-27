"""Unit tests for the SQLite persistence layer and keyboard priority logic."""

from __future__ import annotations

import unittest

from backend.database import WordleDatabase, build_keyboard_state
from backend.engine import evaluate_guess


class TestDatabase(unittest.TestCase):
    def test_build_keyboard_state_priority(self) -> None:
        state = build_keyboard_state(
            [
                ("CRANE", ["absent", "present", "absent", "absent", "present"]),
                ("SPOON", ["absent", "absent", "absent", "absent", "absent"]),
                ("EERIE", ["correct", "absent", "correct", "absent", "absent"]),
            ]
        )
        self.assertEqual(state["E"], "correct")
        self.assertEqual(state["R"], "correct")
        self.assertEqual(state["C"], "absent")
        self.assertEqual(state["S"], "absent")

    def test_crud_hints_and_stats_lifecycle(self) -> None:
        db = WordleDatabase(":memory:")
        try:
            g1 = db.create_game("CRANE", max_attempts=6)
            self.assertEqual(g1.status, "PLAYING")
            self.assertEqual(len(g1.guesses), 0)

            after1 = db.record_guess(g1.id, 1, "SLATE", evaluate_guess("CRANE", "SLATE"), "PLAYING")
            self.assertEqual(len(after1.guesses), 1)
            self.assertEqual(after1.status, "PLAYING")

            after2 = db.record_guess(g1.id, 2, "CRANE", evaluate_guess("CRANE", "CRANE"), "WON")
            self.assertEqual(after2.status, "WON")
            self.assertEqual(len(after2.guesses), 2)

            g2 = db.create_game("APPLE", max_attempts=6)
            for attempt in range(1, 7):
                status = "LOST" if attempt == 6 else "PLAYING"
                db.record_guess(g2.id, attempt, "CRANE", evaluate_guess("APPLE", "CRANE"), status)

            stats = db.get_stats()
            self.assertEqual(stats["totalPlayed"], 2)
            self.assertEqual(stats["wins"], 1)
            self.assertEqual(stats["losses"], 1)
            self.assertEqual(stats["winPercentage"], 50)
            self.assertEqual(stats["currentStreak"], 0)
            self.assertEqual(stats["maxStreak"], 1)
            self.assertEqual(stats["guessDistribution"]["2"], 1)
            self.assertEqual(len(stats["recentGames"]), 2)

            g3 = db.create_game("TRACE", max_attempts=6)
            db.record_hint(
                g3.id,
                1,
                "vowel_structure",
                "Word Structure",
                "Contains 2 vowels and uses 5 distinct letters.",
            )
            reloaded = db.get_game_by_id(g3.id)
            assert reloaded is not None
            self.assertEqual(len(reloaded.hints), 1)
            self.assertEqual(reloaded.hints[0].hint_type, "vowel_structure")
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
