"""Unit tests for dictionary, evaluation, Hard Mode, hints, and Solver Bot."""

from __future__ import annotations

import unittest

from backend.engine import (
    Feedback,
    encode_feedback,
    evaluate_guess,
    filter_candidates,
    generate_logical_hint,
    get_bot_move,
    load_dictionary,
    rank_candidates,
    validate_hard_mode_guess,
)

G = Feedback.CORRECT.value
Y = Feedback.PRESENT.value
X = Feedback.ABSENT.value

DICTIONARY = load_dictionary()


class TestEngine(unittest.TestCase):
    def test_dictionary_loads_all_words_with_o1_lookup(self) -> None:
        self.assertEqual(DICTIONARY.size, 12479)
        self.assertTrue(DICTIONARY.is_valid_word("crane"))
        self.assertTrue(DICTIONARY.is_valid_word("CRANE"))
        self.assertFalse(DICTIONARY.is_valid_word("zzzzz"))
        self.assertFalse(DICTIONARY.is_valid_word("cat"))
        self.assertFalse(DICTIONARY.is_valid_word(None))

    def test_evaluate_guess_exact_and_all_absent(self) -> None:
        self.assertEqual(evaluate_guess("CRANE", "CRANE"), [G, G, G, G, G])
        self.assertEqual(evaluate_guess("CRANE", "BOILS"), [X, X, X, X, X])

    def test_evaluate_guess_handles_duplicate_letters(self) -> None:
        # Target: SPOON, Guess: TOOLS -> T(X), O(Y), O(G), L(X), S(Y)
        self.assertEqual(evaluate_guess("SPOON", "TOOLS"), [X, Y, G, X, Y])
        # Target: APPLE, Guess: PAPPY -> P(Y), A(Y), P(G), P(X), Y(X)
        self.assertEqual(evaluate_guess("APPLE", "PAPPY"), [Y, Y, G, X, X])
        # Yellow earlier must NOT steal a Green later!
        self.assertEqual(evaluate_guess("ROBOT", "FLOOR"), [X, X, Y, G, Y])
        # Guess has two E's early, one E at exact end
        self.assertEqual(evaluate_guess("CRANE", "EERIE"), [X, X, Y, X, G])

    def test_encode_feedback_matches_evaluate_guess(self) -> None:
        pairs = [
            ("APPLE", "PAPPY"),
            ("SPOON", "TOOLS"),
            ("ROBOT", "FLOOR"),
            ("CRANE", "CRANE"),
            ("CRANE", "BOILS"),
        ]
        value_map = {X: 0, Y: 1, G: 2}
        for target, guess in pairs:
            fb = evaluate_guess(target, guess)
            expected_key = sum(value_map[s] * (3**i) for i, s in enumerate(fb))
            self.assertEqual(encode_feedback(target, guess), expected_key)

    def test_evaluate_guess_rejects_bad_lengths(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_guess("CAT", "CRANE")

    def test_hard_mode_enforces_locks_counts_and_no_repeats(self) -> None:
        history = [("PAPPY", evaluate_guess("APPLE", "PAPPY"))]
        self.assertFalse(validate_hard_mode_guess("PAPPY", history).valid)
        self.assertIn("Position 3 must be P", validate_hard_mode_guess("CRANE", history).reason or "")
        self.assertIn("must include A", validate_hard_mode_guess("PIPER", history).reason or "")
        self.assertIn("at least 2 P", validate_hard_mode_guess("TAPES", history).reason or "")
        self.assertTrue(validate_hard_mode_guess("APPLE", history).valid)

    def test_solver_filters_and_ranks_candidates(self) -> None:
        history = [
            ("CRANE", evaluate_guess("APPLE", "CRANE")),
            ("PAPPY", evaluate_guess("APPLE", "PAPPY")),
        ]
        candidates = filter_candidates(DICTIONARY.words, history)
        self.assertIn("APPLE", candidates)
        self.assertNotIn("CRANE", candidates)
        self.assertNotIn("PAPPY", candidates)
        self.assertLess(len(candidates), 20)

        ranked = rank_candidates(candidates, limit=5, strategy="partition")
        self.assertGreater(len(ranked), 0)
        self.assertIsNotNone(ranked[0].entropy_bits)

    def test_get_bot_move_opening_and_followup(self) -> None:
        opening = get_bot_move(DICTIONARY.words, [], strategy="partition")
        self.assertEqual(opening.remaining_count, 12479)
        self.assertIsNotNone(opening.chosen)
        self.assertEqual(opening.chosen.word, "SLATE")

        history = [
            ("CRANE", evaluate_guess("APPLE", "CRANE")),
            ("PAPPY", evaluate_guess("APPLE", "PAPPY")),
        ]
        followup = get_bot_move(DICTIONARY.words, history, strategy="partition")
        self.assertIsNotNone(followup.chosen)
        self.assertTrue(DICTIONARY.is_valid_word(followup.chosen.word))

    def test_logical_hints_are_distinct_and_non_spoiling(self) -> None:
        history = [("SLATE", evaluate_guess("CRANE", "SLATE"))]
        h1 = generate_logical_hint("CRANE", history, existing_hint_types=[], game_id="g1")
        h2 = generate_logical_hint(
            "CRANE",
            history,
            existing_hint_types=[h1.hint_type],
            game_id="g1",
        )
        self.assertNotIn("CRANE", h1.clue)
        self.assertNotIn("CRANE", h2.clue)
        self.assertNotEqual(h1.hint_type, h2.hint_type)


if __name__ == "__main__":
    unittest.main()
