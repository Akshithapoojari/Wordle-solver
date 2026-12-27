"""Non-spoiling logical hint generators for Hard Mode Wordle."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from backend.engine.evaluate import WORD_LENGTH, Feedback

MAX_HINTS_PER_GAME = 2
MIN_ATTEMPTS_FOR_HINT = 1
AUTO_SOLVE_MIN_ATTEMPTS = 4

VOWELS = frozenset({"A", "E", "I", "O", "U"})
ALPHABET = tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


@dataclass(frozen=True, slots=True)
class GeneratedHint:
    hint_type: str
    title: str
    clue: str


def _fnv1a_hash(text: str) -> int:
    """Deterministic 32-bit FNV-1a hash (stable across Python runs, unlike built-in hash())."""
    value = 2166136261
    for ch in text:
        value ^= ord(ch)
        value = (value * 16777619) & 0xFFFFFFFF
    return value


def _alphabet_range(ch: str) -> str:
    if ch <= "G":
        return "A–G"
    if ch <= "M":
        return "H–M"
    if ch <= "S":
        return "N–S"
    return "T–Z"


def _unsolved_positions(history: Sequence[tuple[str, Sequence[str]]]) -> list[int]:
    solved: set[int] = set()
    for _, feedback in history:
        for i in range(WORD_LENGTH):
            if feedback[i] == Feedback.CORRECT.value:
                solved.add(i)
    return [i for i in range(WORD_LENGTH) if i not in solved]


def _build_alphabet_order_hint(
    target_word: str,
    history: Sequence[tuple[str, Sequence[str]]],
    seed: int,
) -> GeneratedHint | None:
    unsolved = _unsolved_positions(history)
    if not unsolved:
        return None

    if len(unsolved) >= 2:
        p1, p2 = unsolved[0], unsolved[-1]
        found = False
        n = len(unsolved)
        for a in range(n):
            for b in range(a + 1, n):
                idx_a = unsolved[(a + seed) % n]
                idx_b = unsolved[(b + seed) % n]
                if idx_a != idx_b and target_word[idx_a] != target_word[idx_b]:
                    p1, p2 = min(idx_a, idx_b), max(idx_a, idx_b)
                    found = True
                    break
            if found:
                break

        c1, c2 = target_word[p1], target_word[p2]
        bucket = _alphabet_range(c1)
        if c1 < c2:
            relation = "comes alphabetically before"
        elif c1 > c2:
            relation = "comes alphabetically after"
        else:
            relation = "matches"

        return GeneratedHint(
            hint_type="alphabet_order",
            title="Alphabetical Logic",
            clue=f"Position {p1 + 1} falls in [{bucket}] and {relation} Position {p2 + 1}.",
        )

    pos = unsolved[0]
    ch = target_word[pos]
    kind = "a vowel" if ch in VOWELS else "a consonant"
    return GeneratedHint(
        hint_type="alphabet_order",
        title="Alphabetical Logic",
        clue=f"Position {pos + 1} falls in [{_alphabet_range(ch)}] and is {kind}.",
    )


def _build_letter_subset_hint(
    target_word: str,
    history: Sequence[tuple[str, Sequence[str]]],
    seed: int,
) -> GeneratedHint | None:
    guessed: set[str] = set()
    for word, _ in history:
        guessed.update(word.upper())

    target_set = set(target_word)
    unguessed_in_target = [ch for ch in ALPHABET if ch not in guessed and ch in target_set]
    unguessed_decoys = [ch for ch in ALPHABET if ch not in guessed and ch not in target_set]

    if not unguessed_in_target or len(unguessed_decoys) < 4:
        return None

    max_matches = min(2, len(unguessed_in_target))
    match_count = 2 if max_matches == 2 and seed % 2 == 0 else 1
    decoy_count = 6 - match_count

    if len(unguessed_decoys) < decoy_count:
        return None

    picked_targets = [
        unguessed_in_target[(seed + i) % len(unguessed_in_target)]
        for i in range(match_count)
    ]

    picked_decoys: list[str] = []
    step = max(1, len(unguessed_decoys) // decoy_count)
    for i in range(decoy_count):
        idx = (seed + i * step) % len(unguessed_decoys)
        while unguessed_decoys[idx] in picked_decoys:
            idx = (idx + 1) % len(unguessed_decoys)
        picked_decoys.append(unguessed_decoys[idx])

    subset = sorted(picked_targets + picked_decoys)
    plural = "" if match_count == 1 else "s"
    verb = "appears" if match_count == 1 else "appear"
    return GeneratedHint(
        hint_type="letter_subset",
        title="Set Deduction",
        clue=(
            f"Exactly {match_count} letter{plural} from "
            f"{{{', '.join(subset)}}} {verb} in the target word."
        ),
    )


def _build_vowel_structure_hint(
    target_word: str,
    history: Sequence[tuple[str, Sequence[str]]],
    seed: int,
) -> GeneratedHint:
    vowel_count = sum(1 for ch in target_word if ch in VOWELS)
    has_repeat = len(set(target_word)) < WORD_LENGTH
    vowel_word = "vowel" if vowel_count == 1 else "vowels"
    repeat_text = "repeats at least one letter" if has_repeat else "uses 5 distinct letters"
    return GeneratedHint(
        hint_type="vowel_structure",
        title="Word Structure",
        clue=f"Contains {vowel_count} {vowel_word} (A, E, I, O, U) and {repeat_text}.",
    )


def _build_pattern_symmetry_hint(
    target_word: str,
    history: Sequence[tuple[str, Sequence[str]]],
    seed: int,
) -> GeneratedHint:
    same_class = (target_word[0] in VOWELS) == (target_word[4] in VOWELS)
    has_adjacent_consonants = any(
        target_word[i] not in VOWELS and target_word[i + 1] not in VOWELS
        for i in range(WORD_LENGTH - 1)
    )
    class_text = (
        "the same class (both vowels or both consonants)"
        if same_class
        else "opposite classes (one vowel, one consonant)"
    )
    adj_text = (
        "includes adjacent consonants"
        if has_adjacent_consonants
        else "has no adjacent consonants"
    )
    return GeneratedHint(
        hint_type="pattern_symmetry",
        title="Pattern Logic",
        clue=f"First and last letters are {class_text}; {adj_text}.",
    )


HintBuilder = Callable[[str, Sequence[tuple[str, Sequence[str]]], int], GeneratedHint | None]

HINT_BUILDERS: tuple[HintBuilder, ...] = (
    _build_letter_subset_hint,
    _build_alphabet_order_hint,
    _build_vowel_structure_hint,
    _build_pattern_symmetry_hint,
)


def generate_logical_hint(
    target_word: str,
    history: Sequence[tuple[str, Sequence[str]]] = (),
    existing_hint_types: Sequence[str] = (),
    game_id: str = "wordle",
) -> GeneratedHint:
    """Generates an indirect, non-spoiling logical clue for the active game."""
    normalized_target = target_word.strip().upper()
    used_types = set(existing_hint_types)
    base_seed = _fnv1a_hash(f"{game_id}:{len(existing_hint_types)}:{len(history)}")

    for offset in range(len(HINT_BUILDERS)):
        builder = HINT_BUILDERS[(base_seed + offset) % len(HINT_BUILDERS)]
        candidate = builder(normalized_target, history, base_seed + offset)
        if candidate is not None and candidate.hint_type not in used_types:
            return candidate

    return _build_vowel_structure_hint(normalized_target, history, base_seed)
