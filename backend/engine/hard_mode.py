"""Hard Mode constraint extraction and guess validation."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from backend.engine.evaluate import WORD_LENGTH, Feedback


@dataclass(frozen=True, slots=True)
class HardModeConstraints:
    """Cumulative Hard Mode constraints derived from previous turns."""

    locked_positions: list[str | None]
    min_letter_counts: dict[str, int]
    guessed_words: frozenset[str]


@dataclass(frozen=True, slots=True)
class ValidationResult:
    valid: bool
    reason: str | None = None


def extract_hard_mode_constraints(
    history: Sequence[tuple[str, Sequence[str]]],
) -> HardModeConstraints:
    """Extracts locked green slots, minimum required letter counts, and prior words.

    For each turn, a letter's proven minimum count is the number of times it
    received Green or Yellow *in that single turn*. Across turns, we keep the
    maximum proven count per letter (not the sum, because turns refer to the
    same secret word).
    """
    locked_positions: list[str | None] = [None] * WORD_LENGTH
    min_letter_counts: dict[str, int] = {}
    guessed_words: set[str] = set()

    for raw_word, feedback in history:
        word = raw_word.upper()
        guessed_words.add(word)
        turn_counts: dict[str, int] = {}

        for i in range(WORD_LENGTH):
            ch = word[i]
            state = feedback[i]
            if state == Feedback.CORRECT.value:
                locked_positions[i] = ch
                turn_counts[ch] = turn_counts.get(ch, 0) + 1
            elif state == Feedback.PRESENT.value:
                turn_counts[ch] = turn_counts.get(ch, 0) + 1

        for ch, count in turn_counts.items():
            if count > min_letter_counts.get(ch, 0):
                min_letter_counts[ch] = count

    return HardModeConstraints(
        locked_positions=locked_positions,
        min_letter_counts=min_letter_counts,
        guessed_words=frozenset(guessed_words),
    )


def validate_hard_mode_guess(
    raw_guess: str,
    history: Sequence[tuple[str, Sequence[str]]],
) -> ValidationResult:
    """Validates a guess against Hard Mode rules:
    1. Cannot repeat a previously guessed word.
    2. All revealed Green letters must stay in their exact positions.
    3. All revealed Green/Yellow letters must appear at least as many times
       as proven by prior feedback.
    """
    if not history:
        return ValidationResult(valid=True)

    guess = raw_guess.strip().upper()
    constraints = extract_hard_mode_constraints(history)

    if guess in constraints.guessed_words:
        return ValidationResult(valid=False, reason=f"You already guessed {guess}.")

    for i, required in enumerate(constraints.locked_positions):
        if required is not None and guess[i] != required:
            return ValidationResult(
                valid=False,
                reason=f"Hard Mode: Position {i + 1} must be {required}.",
            )

    guess_counts = Counter(guess)
    for ch in sorted(constraints.min_letter_counts):
        min_required = constraints.min_letter_counts[ch]
        if guess_counts[ch] < min_required:
            if min_required == 1:
                reason = f"Hard Mode: Guess must include {ch}."
            else:
                reason = f"Hard Mode: Guess must include at least {min_required} {ch}'s."
            return ValidationResult(valid=False, reason=reason)

    return ValidationResult(valid=True)
