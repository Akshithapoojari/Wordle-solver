"""Two-pass Wordle guess evaluation and base-3 feedback encoding."""

from __future__ import annotations

from enum import StrEnum

WORD_LENGTH = 5
POW3 = (1, 3, 9, 27, 81)  # 3^5 = 243 possible feedback patterns


class Feedback(StrEnum):
    """Per-tile evaluation states matching standard Wordle colors."""

    CORRECT = "correct"  # Green: right letter, right position
    PRESENT = "present"  # Yellow: letter exists in an unmatched target slot
    ABSENT = "absent"    # Gray: no remaining unmatched occurrences


def evaluate_guess(target: str, guess: str) -> list[str]:
    """Evaluates a 5-letter guess against a 5-letter target using two passes.

    Why two passes?
    A single pass fails on duplicate letters because an early Yellow could
    consume a letter that actually matches a Green later in the word.
    Example: target="APPLE", guess="PAPPY"
      - Pass 1 locks position 3 ('P' == 'P') as CORRECT. Remaining target: A, P, L, E.
      - Pass 2 marks pos 1 ('P') and pos 2 ('A') PRESENT; pos 4 ('P') and pos 5 ('Y') ABSENT.

    Complexity:
        Time:  O(L) where L = 5 (constant time)
        Space: O(L) for the result list and unmatched target-letter counts
    """
    t = target.upper()
    g = guess.upper()

    if len(t) != WORD_LENGTH or len(g) != WORD_LENGTH:
        raise ValueError("Target and guess must both be 5 characters long.")

    result = [Feedback.ABSENT.value] * WORD_LENGTH
    remaining_counts: dict[str, int] = {}

    # Pass 1: Lock exact Green matches and count only unmatched target letters.
    for i in range(WORD_LENGTH):
        if g[i] == t[i]:
            result[i] = Feedback.CORRECT.value
        else:
            ch = t[i]
            remaining_counts[ch] = remaining_counts.get(ch, 0) + 1

    # Pass 2: Assign Yellow only when unmatched occurrences remain.
    for i in range(WORD_LENGTH):
        if result[i] == Feedback.CORRECT.value:
            continue
        letter = g[i]
        available = remaining_counts.get(letter, 0)
        if available > 0:
            result[i] = Feedback.PRESENT.value
            remaining_counts[letter] = available - 1

    return result


def encode_feedback(target: str, guess: str) -> int:
    """Encodes the feedback pattern into a base-3 integer in [0, 242].

    Digit encoding per position i: 0 = absent, 1 = present, 2 = correct.
    Using an integer key avoids allocating string/list objects inside the
    solver's inner partition loop.
    """
    key = 0
    matched_mask = 0
    rem = [0] * 26

    for i in range(WORD_LENGTH):
        gc = ord(guess[i])
        tc = ord(target[i])
        if gc == tc:
            key += 2 * POW3[i]
            matched_mask |= 1 << i
        else:
            rem[tc - 65] += 1

    for i in range(WORD_LENGTH):
        if matched_mask & (1 << i):
            continue
        idx = ord(guess[i]) - 65
        if rem[idx] > 0:
            key += POW3[i]
            rem[idx] -= 1

    return key
