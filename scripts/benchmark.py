"""Deterministic benchmark comparing Wordle Solver Bot strategies.

Usage:
    python3 -m scripts.benchmark --games 100 --seed 42
"""

from __future__ import annotations

import argparse
import random
import time
from dataclasses import dataclass

from backend.engine import evaluate_guess, get_bot_move, load_dictionary

STRATEGIES = ("random", "frequency", "partition")


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    strategy: str
    games: int
    wins: int
    losses: int
    win_rate: float
    avg_guesses_wins: float
    avg_guesses_all: float
    total_seconds: float
    distribution: dict[int, int]


def run_strategy(
    strategy: str,
    targets: list[str],
    word_list: tuple[str, ...],
    seed: int,
    max_attempts: int = 6,
) -> BenchmarkResult:
    rng = random.Random(seed)
    distribution = {i: 0 for i in range(1, max_attempts + 1)}
    wins = 0
    total_guesses_wins = 0
    total_guesses_all = 0

    start = time.perf_counter()
    for target in targets:
        history: list[tuple[str, list[str]]] = []
        solved = False

        for attempt in range(1, max_attempts + 1):
            move = get_bot_move(word_list, history, strategy=strategy, rng=rng)
            if move.chosen is None:
                break
            guess = move.chosen.word
            fb = evaluate_guess(target, guess)
            history.append((guess, fb))
            if guess == target:
                wins += 1
                distribution[attempt] += 1
                total_guesses_wins += attempt
                total_guesses_all += attempt
                solved = True
                break

        if not solved:
            total_guesses_all += max_attempts

    elapsed = time.perf_counter() - start
    n = len(targets)
    return BenchmarkResult(
        strategy=strategy,
        games=n,
        wins=wins,
        losses=n - wins,
        win_rate=(wins / n) * 100 if n else 0.0,
        avg_guesses_wins=(total_guesses_wins / wins) if wins else 0.0,
        avg_guesses_all=(total_guesses_all / n) if n else 0.0,
        total_seconds=elapsed,
        distribution=distribution,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark Hard Mode Wordle solver strategies.")
    parser.add_argument("--games", type=int, default=100, help="Number of seeded games (default: 100)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    args = parser.parse_args()

    dictionary = load_dictionary()
    sampler = random.Random(args.seed)
    targets = sampler.sample(dictionary.words, k=min(args.games, dictionary.size))

    print(f"Benchmarking {len(targets)} deterministic Hard Mode games (seed={args.seed})\n")
    header = f"{'Strategy':<12} {'Win %':>7} {'Avg(All)':>9} {'Avg(Win)':>9} {'Time(s)':>9}  Distribution (1..6)"
    print(header)
    print("-" * len(header))

    bot_seed = args.seed + 10_000
    for strategy in STRATEGIES:
        res = run_strategy(strategy, targets, dictionary.words, seed=bot_seed)
        dist = " ".join(str(res.distribution[i]) for i in range(1, 7))
        print(
            f"{res.strategy:<12} {res.win_rate:>6.1f}% {res.avg_guesses_all:>9.2f} "
            f"{res.avg_guesses_wins:>9.2f} {res.total_seconds:>9.2f}  [{dist}]"
        )


if __name__ == "__main__":
    main()
