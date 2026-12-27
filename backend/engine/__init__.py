"""Core Wordle game logic, Hard Mode validator, Solver Bot, and logical hints."""

from backend.engine.dictionary import Dictionary, DEFAULT_DICT_PATH, load_dictionary
from backend.engine.evaluate import Feedback, evaluate_guess, encode_feedback
from backend.engine.hard_mode import (
    HardModeConstraints,
    ValidationResult,
    extract_hard_mode_constraints,
    validate_hard_mode_guess,
)
from backend.engine.hints import (
    AUTO_SOLVE_MIN_ATTEMPTS,
    MAX_HINTS_PER_GAME,
    MIN_ATTEMPTS_FOR_HINT,
    GeneratedHint,
    generate_logical_hint,
)
from backend.engine.solver import (
    RankedWord,
    SolverMove,
    filter_candidates,
    get_bot_move,
    rank_candidates,
)

__all__ = [
    "AUTO_SOLVE_MIN_ATTEMPTS",
    "DEFAULT_DICT_PATH",
    "MAX_HINTS_PER_GAME",
    "MIN_ATTEMPTS_FOR_HINT",
    "Dictionary",
    "Feedback",
    "GeneratedHint",
    "HardModeConstraints",
    "RankedWord",
    "SolverMove",
    "ValidationResult",
    "encode_feedback",
    "evaluate_guess",
    "extract_hard_mode_constraints",
    "filter_candidates",
    "generate_logical_hint",
    "get_bot_move",
    "load_dictionary",
    "rank_candidates",
    "validate_hard_mode_guess",
]
