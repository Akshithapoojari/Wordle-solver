"""Dictionary loader with O(1) membership checks and deterministic sampling."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

WORD_PATTERN = re.compile(r"^[A-Z]{5}$")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DICT_PATH = PROJECT_ROOT / "data" / "words_5.txt"


@dataclass(frozen=True, slots=True)
class Dictionary:
    """Immutable 5-letter word dictionary loaded once into memory.

    Attributes:
        words: Ordered tuple of unique uppercase 5-letter words (used for
            random selection and solver iteration).
        word_set: Frozenset copy for O(1) guess validation.
    """

    words: tuple[str, ...]
    word_set: frozenset[str]

    @property
    def size(self) -> int:
        return len(self.words)

    def is_valid_word(self, word: str | None) -> bool:
        if not isinstance(word, str):
            return False
        return word.strip().upper() in self.word_set

    def get_random_target(self, rng: random.Random | None = None) -> str:
        chooser = rng if rng is not None else random
        return chooser.choice(self.words)


def load_dictionary(file_path: Path | str = DEFAULT_DICT_PATH) -> Dictionary:
    """Loads, normalizes, validates, and deduplicates 5-letter words from disk."""
    path = Path(file_path)
    seen: set[str] = set()
    unique_words: list[str] = []

    with path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            word = raw_line.strip().upper()
            if WORD_PATTERN.match(word) and word not in seen:
                seen.add(word)
                unique_words.append(word)

    if not unique_words:
        raise ValueError(f"No valid 5-letter words found in {path}")

    return Dictionary(words=tuple(unique_words), word_set=frozenset(seen))
