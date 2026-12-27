# Hard Mode Wordle & Equivalence-Class Solver Bot (Pure Python)

A full-stack **Hard Mode Wordle game, REST API, SQLite persistence layer, and algorithmic Solver Bot** built with **zero external dependencies** (pure Python 3.10+ standard library + vanilla HTML/CSS/JS frontend).

> Built to demonstrate clean backend architecture, thread-safe SQLite persistence, algorithmic problem solving, automated testing, and honest performance benchmarking.

---

## Features

- **Zero-Dependency Python Backend:** Built exclusively with Python stdlib (`http.server`, `sqlite3`, `dataclasses`, `enum`, `threading`, `unittest`).
- **Two-Pass Duplicate-Letter Evaluation:** Handles duplicate letters accurately so an early Yellow never steals a later Green (`O(1)` time for 5-letter words).
- **Server-Enforced Hard Mode:** Locks revealed Green positions, enforces minimum per-letter counts for Yellow/Green letters, and rejects repeated words.
- **Equivalence-Class Solver Bot:** Uses base-3 feedback encoding (`3^5 = 243` buckets) to filter candidates and rank guesses by **expected partition reduction** (`sum(c_k^2) / n`) and **Shannon entropy**, with a hybrid frequency pre-ranker for large candidate pools.
- **Indirect Logical Hints (max 2/game):** Deterministic FNV-1a-seeded clues (*Set Deduction*, *Alphabetical Logic*, *Word Structure*, *Pattern Logic*) that never reveal the target word or candidate lists.
- **Gated Auto-Solve:** Bot Play & Auto-Solve unlock only after **4 attempts** (enforced server-side with HTTP `403`).
- **Thread-Safe SQLite Persistence:** Stores games, guesses, hints, streaks, and guess distributions in WAL mode with foreign keys and parameterized SQL queries.
- **Security & Correctness:** Never leaks `targetWord` while `status == "PLAYING"`, validates JSON payload sizes, and blocks path traversal on static files.

---

## Architecture

```mermaid
flowchart LR
    UI["Frontend (HTML / CSS / JS)"] -->|REST JSON| API["backend/app.py\n(ThreadingHTTPServer)"]
    API --> SVC["WordleService\n(Game Rules & Gates)"]
    SVC --> ENG["backend/engine/\n(evaluate, hard_mode, solver, hints)"]
    SVC --> DB["backend/database.py\n(SQLite + RLock)"]
    ENG --> DICT["data/words_5.txt\n(12,479 words)"]
```

### Project Layout

```text
wordle_final/
├── backend/
│   ├── server.py            # Startup & graceful SIGINT/SIGTERM shutdown
│   ├── app.py               # REST API routes, WordleService & static server
│   ├── database.py          # Thread-safe SQLite repository & stats queries
│   └── engine/
│       ├── dictionary.py    # Loads words_5.txt into tuple + frozenset (O(1))
│       ├── evaluate.py      # Two-pass evaluate_guess & base-3 encode_feedback
│       ├── hard_mode.py     # Constraint extraction & Hard Mode validation
│       ├── hints.py         # 4 non-spoiling logical hint generators
│       └── solver.py        # Equivalence-class filter & 3 ranking strategies
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── data/
│   └── words_5.txt          # 12,479 unique uppercase 5-letter words
├── scripts/
│   └── benchmark.py         # Deterministic multi-strategy solver benchmark
├── tests/
│   ├── test_engine.py
│   ├── test_database.py
│   └── test_api.py
├── INTERVIEW_GUIDE.md       # Walkthrough, complexities & interview Q&As
└── README.md
```

---

## Quick Start

Requires **Python 3.11+** (uses `enum.StrEnum`). No `pip install` needed.

```bash
# Start the server at http://127.0.0.1:3000
python3 -m backend.server

# Run with custom host / port / database path
HOST=127.0.0.1 PORT=8080 DB_PATH=./data/my_wordle.db python3 -m backend.server
```

### Run Tests

```bash
python3 -m unittest discover -s tests -v
```

### Run Solver Benchmark

```bash
python3 -m scripts.benchmark --games 200 --seed 42
```

---

## Solver Benchmark Results

Measured across **200 deterministic Hard Mode games** (`seed=42`, separate bot PRNG seed) using the full **12,479-word** dictionary as both answer pool and guess pool:

| Strategy | Win % | Avg Guesses (All) | Avg Guesses (Wins) | Runtime (200 games) | Distribution (1..6) |
|----------|------:|------------------:|-------------------:|--------------------:|---------------------|
| `random` | 85.0% | 4.71 | 4.48 | 9.69s | `[0, 3, 24, 61, 53, 29]` |
| `frequency` | 89.0% | 4.47 | 4.29 | 9.36s | `[0, 2, 38, 71, 41, 26]` |
| `partition` | **89.5%** | **4.46** | **4.28** | 15.18s | `[0, 2, 39, 70, 42, 26]` |

**Key takeaway:** Both heuristic strategies outperform random selection by **+4.0 to +4.5 percentage points** in win rate and solve **~50% more games in ≤3 guesses** (41 vs 27 for `partition` vs `random`). `partition` edges out `frequency` narrowly here because Hard Mode restricts eliminating "burner" guesses inside tight rhyme families (e.g., `_ATCH`, `_IGHT`), and `frequency` already pre-ranks large pools (`n > 1,200`).

---

## REST API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Server health, dictionary size, DB readiness |
| `GET` | `/api/stats` | Played, wins, losses, win %, streaks, distribution, last 10 games |
| `POST` | `/api/games` | Create a new game (optional `{"targetWord": "CRANE"}` for testing) |
| `GET` | `/api/games/:id` | Fetch game state (`targetWord` omitted while `PLAYING`) |
| `POST` | `/api/games/:id/guess` | Submit and validate a 5-letter Hard Mode guess |
| `GET` | `/api/games/:id/hint` | Check hint usage & remaining candidate count |
| `POST` | `/api/games/:id/hint` | Generate & persist an indirect logical hint (≥1 attempt, max 2) |
| `POST` | `/api/games/:id/bot-step` | Execute one Solver Bot move (≥4 attempts required) |

---

## Resume Bullet Ideas

- *Engineered a zero-dependency full-stack Hard Mode Wordle platform in pure Python (`http.server`, `sqlite3`, `unittest`) with thread-safe WAL persistence, server-enforced game rules, and path-traversal protection.*
- *Implemented an equivalence-class Wordle Solver Bot using base-3 feedback encoding (`3^5 = 243` buckets) and hybrid expected partition reduction + Shannon entropy; benchmarked 200 seeded Hard Mode games across 12,479 words, raising win rate from 85.0% (random) to 89.5% and cutting average guesses from 4.71 to 4.46.*

---

## Learning & Interview Prep

See [INTERVIEW_GUIDE.md](INTERVIEW_GUIDE.md) for step-by-step algorithm walkthroughs, complexity analysis, and Q&A practice tailored to this codebase.

---

## Possible Future Improvements

- Separate the secret answer pool (~2,315 common words) from the valid guess pool (~12k+ words).
- Add an optional **Normal Mode** solver that can probe eliminated words for higher information gain.
- Precompute optimal Turn-1 and Turn-2 lookup tables to speed up opening solver turns.
- Add a GitHub Actions workflow running `python3 -m unittest discover -s tests -v` on every push.
