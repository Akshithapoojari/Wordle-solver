"""Equivalence-class Wordle Solver Bot with three selectable strategies.

Strategies:
  - "random":    Baseline picker (used for benchmarking comparisons).
  - "frequency": Scores candidates by overall + positional letter frequencies.
  - "partition": Uses expected partition reduction (information gain) over the
                 243 possible base-3 feedback buckets, falling back to
                 frequency pre-ranking when the candidate pool is very large.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from backend.engine.evaluate import WORD_LENGTH, Feedback, encode_feedback, evaluate_guess

NUM_BUCKETS = 243  # 3^5 possible tile patterns
OPENING_WORDS = (
    ("SLATE", 100.0),
    ("CRANE", 98.0),
    ("TRACE", 95.0),
)
FULL_PARTITION_LIMIT = 250
HYBRID_PARTITION_LIMIT = 1200
HYBRID_PROBE_COUNT = 80


@dataclass(frozen=True, slots=True)
class RankedWord:
    word: str
    score: float
    entropy_bits: float | None = None


@dataclass(frozen=True, slots=True)
class SolverMove:
    remaining_count: int
    chosen: RankedWord | None


def _encode_observed(feedback: Sequence[str]) -> int:
    """Converts a string feedback list into its matching base-3 key (0..242)."""
    key = 0
    power = 1
    for state in feedback:
        if state == Feedback.CORRECT.value:
            key += 2 * power
        elif state == Feedback.PRESENT.value:
            key += power
        power *= 3
    return key


def filter_candidates(
    word_list: Sequence[str],
    history: Sequence[tuple[str, Sequence[str]]],
) -> list[str]:
    """Filters words consistent with every observed (guess, feedback) pair.

    Core insight (Equivalence-Class Consistency):
    A word C can still be the secret target iff simulating evaluate_guess(C, g)
    reproduces the EXACT feedback observed for every past guess g. That single
    invariant automatically enforces greens, yellows, grays, duplicate letters,
    and all Hard Mode rules.
    """
    if not history:
        return list(word_list)

    encoded_history = [(guess.upper(), _encode_observed(fb)) for guess, fb in history]
    return [
        candidate
        for candidate in word_list
        if all(encode_feedback(candidate, g) == key for g, key in encoded_history)
    ]


def rank_by_frequency(candidates: Sequence[str]) -> list[RankedWord]:
    """Ranks candidates by unique overall letter frequency + positional frequency."""
    overall: dict[str, int] = {}
    positional: list[dict[str, int]] = [{} for _ in range(WORD_LENGTH)]

    for word in candidates:
        seen: set[str] = set()
        for i in range(WORD_LENGTH):
            ch = word[i]
            pos_map = positional[i]
            pos_map[ch] = pos_map.get(ch, 0) + 1
            if ch not in seen:
                seen.add(ch)
                overall[ch] = overall.get(ch, 0) + 1

    scored: list[tuple[int, str]] = []
    for word in candidates:
        score = 0
        seen = set()
        for i in range(WORD_LENGTH):
            ch = word[i]
            score += positional[i][ch]
            if ch not in seen:
                seen.add(ch)
                score += overall[ch]
        scored.append((score, word))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [RankedWord(word=word, score=float(score)) for score, word in scored]


def rank_by_partition(
    probe_pool: Sequence[str],
    candidates: Sequence[str],
) -> list[RankedWord]:
    """Ranks probes by expected partition reduction and Shannon entropy.

    For each candidate guess g, we group all n remaining answers by the base-3
    feedback pattern they would produce. If bucket k has size c_k:
      - Expected remaining answers: E[R] = sum(c_k^2) / n
      - Expected elimination score: n - E[R]
      - Shannon entropy (bits):     H = -sum((c_k/n) * log2(c_k/n))

    We minimize E[R] (equivalently maximizing expected eliminations), breaking
    ties by smallest worst-case bucket size and then alphabetically.
    """
    n = len(candidates)
    results: list[tuple[float, int, str, float, float]] = []

    for guess in probe_pool:
        buckets = [0] * NUM_BUCKETS
        for target in candidates:
            buckets[encode_feedback(target, guess)] += 1

        sum_squares = 0
        worst_case = 0
        entropy = 0.0
        for count in buckets:
            if count > 0:
                sum_squares += count * count
                if count > worst_case:
                    worst_case = count
                p = count / n
                entropy -= p * math.log2(p)

        expected_remaining = sum_squares / n
        score = round(n - expected_remaining, 2)
        results.append((expected_remaining, worst_case, guess, score, round(entropy, 3)))

    results.sort(key=lambda item: (item[0], item[1], item[2]))
    return [
        RankedWord(word=word, score=score, entropy_bits=entropy)
        for _, _, word, score, entropy in results
    ]


def rank_candidates(
    candidates: Sequence[str],
    limit: int = 5,
    strategy: str = "partition",
) -> list[RankedWord]:
    """Ranks candidate words according to the chosen strategy."""
    if not candidates:
        return []
    if len(candidates) == 1:
        return [RankedWord(word=candidates[0], score=100.0, entropy_bits=0.0)]

    if strategy == "frequency":
        return rank_by_frequency(candidates)[:limit]

    if strategy != "partition":
        raise ValueError(f"Unknown solver strategy: {strategy}")

    if len(candidates) <= FULL_PARTITION_LIMIT:
        return rank_by_partition(candidates, candidates)[:limit]

    freq_ranked = rank_by_frequency(candidates)
    if len(candidates) <= HYBRID_PARTITION_LIMIT:
        top_probes = [item.word for item in freq_ranked[:HYBRID_PROBE_COUNT]]
        return rank_by_partition(top_probes, candidates)[:limit]

    return freq_ranked[:limit]


def get_bot_move(
    word_list: Sequence[str],
    history: Sequence[tuple[str, Sequence[str]]],
    strategy: str = "partition",
    rng: random.Random | None = None,
) -> SolverMove:
    """Selects the next Hard-Mode-compliant guess for the Solver Bot."""
    candidates = filter_candidates(word_list, history)
    if not candidates:
        return SolverMove(remaining_count=0, chosen=None)

    if strategy == "random":
        chooser = rng if rng is not None else random
        return SolverMove(
            remaining_count=len(candidates),
            chosen=RankedWord(word=chooser.choice(candidates), score=0.0),
        )

    if not history:
        word_set = set(word_list)
        for word, score in OPENING_WORDS:
            if word in word_set:
                return SolverMove(
                    remaining_count=len(candidates),
                    chosen=RankedWord(word=word, score=score),
                )

    ranked = rank_candidates(candidates, limit=1, strategy=strategy)
    return SolverMove(remaining_count=len(candidates), chosen=ranked[0] if ranked else None)


def feedback_matches(candidate: str, guess: str, expected: Sequence[str]) -> bool:
    """Readable helper validating evaluate_guess equality (useful for tests/docs)."""
    return evaluate_guess(candidate, guess) == list(expected)
