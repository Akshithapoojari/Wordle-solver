# Interview Study Guide — Pure-Python Wordle & Solver Bot

Use this guide to **truly understand** every design decision in your project so you can walk through it naturally and answer follow-up questions in interviews.

---

## 1. Your 60-Second Project Pitch

> "I built a full-stack **Hard Mode Wordle game and Solver Bot** using **pure Python standard library** — no Flask, Django, or third-party dependencies — paired with a vanilla HTML/CSS/JS frontend and SQLite persistence.
>
> The hardest engineering problem was the core evaluation and solver engine: handling duplicate letters accurately with a two-pass algorithm, enforcing Hard Mode constraints on the server, and implementing an equivalence-class solver that encodes feedback patterns into base-3 integers (0–242) to pick guesses that minimize expected remaining candidates.
>
> I also wrote an automated unit and API test suite (`unittest`) and a deterministic benchmark script comparing random, frequency, and partition-reduction strategies across 200 Hard Mode games against a 12,479-word dictionary."

---

## 2. File-by-File Map (What You Should Be Able to Open & Explain)

| File | One-Sentence Job | Key Concept to Mention |
|------|------------------|------------------------|
| [dictionary.py](backend/engine/dictionary.py) | Loads `words_5.txt` once into memory | `tuple` for sampling/iteration + `frozenset` for `O(1)` lookup |
| [evaluate.py](backend/engine/evaluate.py) | Scores guesses & encodes feedback | Two-pass duplicate-letter handling + base-3 encoding (`3^5 = 243`) |
| [hard_mode.py](backend/engine/hard_mode.py) | Extracts & enforces Hard Mode rules | Per-turn max letter counts (not sum across turns) |
| [solver.py](backend/engine/solver.py) | Filters & ranks candidate words | Equivalence-class filtering + expected partition reduction + Shannon entropy |
| [hints.py](backend/engine/hints.py) | Generates up to 2 indirect clues | Deterministic FNV-1a hash (stable across Python processes) |
| [database.py](backend/database.py) | Persists games, guesses, hints, stats | SQLite WAL mode, foreign keys, `RLock` thread safety, parameterized SQL |
| [app.py](backend/app.py) | REST API + static file server | `ThreadingHTTPServer`, `WordleService` separation, path-traversal guard |
| [server.py](backend/server.py) | Startup & graceful shutdown | Env config (`HOST`, `PORT`, `DB_PATH`), `SIGINT`/`SIGTERM` handling |
| [benchmark.py](scripts/benchmark.py) | Compares 3 solver strategies fairly | Fixed target seed + separate bot seed for unbiased evaluation |

---

## 3. Core Algorithms You Must Know Cold

### A. Why Two-Pass Evaluation? (`evaluate.py`)

Suppose:
- **Target:** `APPLE`
- **Guess:** `PAPPY`

If you used a naive **single loop** left-to-right:
1. Index 0 (`P` vs `A`): sees `P` exists in `APPLE`, marks **Yellow** and uses one `P`.
2. Index 2 (`P` vs `P`): exact match **Green** — works here, **but** what about `target = "ROBOT"`, `guess = "FLOOR"`?
   - Naive left-to-right sees index 2 (`O` vs `B`) and marks it Yellow using one `O`. Wait, `ROBOT` has two `O`s. Try `target = "CRANE"`, `guess = "EERIE"`:
   - Naive loop marks index 0 (`E`) as **Yellow** and consumes the only `E` in `CRANE`.
   - Then index 4 (`E` vs `E`) would be wrongly marked **Gray** instead of **Green**!

**How two passes fix it:**
1. **Pass 1:** Lock all exact **Green** matches first. Only count *unmatched* target letters in `remaining_counts`.
2. **Pass 2:** For every non-Green index, assign **Yellow** only if `remaining_counts[letter] > 0`, and decrement that count. Otherwise it stays **Gray**.

**Complexity:** `O(L)` time and `O(L)` space where `L = 5` (effectively `O(1)`).

---

### B. Base-3 Feedback Encoding (`evaluate.py` & `solver.py`)

Each of the 5 tiles has 3 possible states:
- `absent` = `0`
- `present` = `1`
- `correct` = `2`

So any feedback pattern maps uniquely to a base-3 integer between **`0` and `242`** (`3^5 = 243`).

**Why do this?**
Inside the solver's inner loop we run tens of thousands of comparisons. Comparing integers and indexing a fixed-size list `buckets = [0] * 243` is much simpler and faster than creating strings, tuples, or dicts on every `(target, guess)` pair.

---

### C. Equivalence-Class Filtering (`solver.py`)

Instead of writing dozens of brittle `if/else` rules for greens, yellows, duplicate counts, and grays, the solver uses one clean mathematical invariant:

> A candidate word `C` can still be the secret target **if and only if** simulating `encode_feedback(C, past_guess)` gives the **exact same feedback key** we already observed for every past guess.

That single check automatically handles:
- Green position locks
- Yellow "must exist, not here"
- Gray "not present" (including tricky duplicate cases like 1 Green + 1 Gray for the same letter!)
- Hard Mode consistency

---

### D. How the Solver Ranks Guesses (`solver.py`)

Given `n` remaining candidate answers and a probe guess `g`, we simulate `g` against every candidate `t` and count how many fall into each of the 243 feedback buckets.

If bucket `k` has size `c_k`:
- If the true answer happens to land in bucket `k` (probability `c_k / n`), we will have `c_k` words left.
- Therefore, the **expected remaining candidates** is:
  $$E[R] = \sum_{k=0}^{242} \frac{c_k}{n} \cdot c_k = \frac{\sum c_k^2}{n}$$
- We **minimize `E[R]`** (equivalently maximize `n - E[R]`).
- Ties are broken by **smallest worst-case bucket** `max(c_k)` (minimax safety), then alphabetically.
- We also compute **Shannon entropy** in bits:
  $$H = -\sum_{c_k > 0} \frac{c_k}{n} \log_2\left(\frac{c_k}{n}\right)$$

**Hybrid performance tradeoff (great interview talking point!):**
- `n <= 250`: Full partition scoring over all remaining candidates (`<= 62,500` checks).
- `251 <= n <= 1,200`: Pre-rank with `O(n)` letter frequency, then run partition scoring on the top **80** probes (`<= 96,000` checks).
- `n > 1,200`: Fast `O(n)` frequency scoring only (overall unique letter frequency + positional frequency).
- Turn 0: Known strong opener (`SLATE`).

---

### E. Hard Mode Letter Counts (`hard_mode.py`)

A subtle bug people miss:
- Turn 1 reveals **1 Yellow `E`**.
- Turn 2 reveals **1 Green `E`**.
- How many `E`s are required in Turn 3? **At least 1**, NOT 2! Because both turns describe the *same* secret word.
- We take the **max** count seen in any single turn (`max(min_letter_counts[ch], turn_counts[ch])`), never the sum.

---

## 4. Likely Interview Questions & Crisp Answers

### Q1: Why did you use pure Python stdlib instead of FastAPI or Flask?
> "The project scope is compact and algorithmic. Using only `http.server`, `sqlite3`, `dataclasses`, `enum`, and `unittest` keeps zero external dependencies, demonstrates I understand HTTP routing, JSON parsing, CORS, static file security, and SQL transactions directly, and makes the repo run anywhere with Python 3.11+. If this grew into a multi-user production service, I'd migrate the API layer to FastAPI for OpenAPI docs, Pydantic validation, and async concurrency."

### Q2: How do you prevent players from cheating by inspecting the network tab?
> "`serialize_game()` never includes `targetWord` in any API response while `status == 'PLAYING'`. Hint generation, Hard Mode checks, and the 4-attempt Auto-Solve gate are all enforced server-side (returning HTTP `400` or `403`), not just disabled in frontend JavaScript."

### Q3: How is your SQLite database safe under concurrent requests?
> "`ThreadingHTTPServer` handles requests on worker threads. In `WordleDatabase`, I wrap SQLite access with a `threading.RLock`, enable `PRAGMA journal_mode = WAL` and `PRAGMA foreign_keys = ON`, use parameterized `?` queries to prevent SQL injection, and wrap multi-statement writes (`INSERT guess` + `UPDATE game status`) in transactions via `with self._conn:`."

### Q4: How do you prevent path traversal when serving static files?
> "I resolve both the static root and the requested path using `Path.resolve()`, then verify `resolved.is_relative_to(static_root)` before reading the file. Requests like `/../../etc/passwd` return `403 Forbidden`."

### Q5: Why did you write a custom FNV-1a hash in `hints.py` instead of Python's built-in `hash()`?
> "Python randomizes `hash()` across runs using `PYTHONHASHSEED` for security. A deterministic FNV-1a hash ensures the same game state always produces the same logical hint even after a server restart."

### Q6: What's the difference between minimizing expected remaining candidates and maximizing Shannon entropy?
> "Both measure how evenly a guess splits the remaining candidates across feedback buckets. Minimizing `sum(c_k^2) / n` directly minimizes the *average number of words left* on the next turn (and doesn't need `log2`). Maximizing Shannon entropy measures average *bits of information gained*. They strongly agree on strong probes, though entropy penalizes giant single buckets slightly differently."

### Q7: What limitation does your solver have, and how would you improve it?
> "Three honest improvements:
> 1. **Full-dictionary probes (non-Hard Mode):** In normal Wordle, guessing an already-eliminated word with 5 fresh letters often splits candidates faster than a Hard Mode word.
> 2. **Precomputed opening table & caching:** Precomputing the optimal Turn-1 and Turn-2 lookup table (plus caching `encode_feedback` results or using integer bitmasks / NumPy) would cut runtime dramatically.
> 3. **Answer-list vs guess-list separation:** Official Wordle draws secret targets from ~2,315 common words while allowing ~12,000+ valid guesses. Using one combined list of 12,479 words makes Hard Mode noticeably harder because obscure words like `VIVID` or rare plurals are possible targets."

### Q8: How did you structure your code for testability?
> "I separated business rules from HTTP transport: `WordleService` and the `backend/engine/` modules are pure Python functions/classes with zero HTTP dependency. `create_server()` accepts injected `db` and `dictionary` objects, so `test_api.py` runs end-to-end tests against an isolated `:memory:` SQLite database on an ephemeral port (`port=0`) without ever touching real user data."

### Q9: What bug did you catch while building the benchmark?
> "When I first wrote `scripts/benchmark.py`, I accidentally reused the same PRNG seed (`42`) for both picking target words and initializing the `random` bot baseline. Separating the target-sampling seed from the bot seed fixed the bias and produced an honest comparison between `random`, `frequency`, and `partition`."

### Q10: What are the time and space complexities of your main operations?
- Dictionary validation (`is_valid_word`): `O(1)` average (`frozenset` lookup)
- Guess evaluation (`evaluate_guess`): `O(L) = O(1)` for `L = 5`
- Candidate filtering (`filter_candidates`): `O(N * T)` where `N` = dictionary size, `T` = turns played (`<= 6`)
- Frequency ranking (`rank_by_frequency`): `O(n)` where `n` = remaining candidates
- Partition ranking (`rank_by_partition`): `O(P * n)` where `P` = probe pool size (`n` when `n <= 250`, else `80`)

---

## 5. Practice Drill Before Your Interview

1. Run `python3 -m unittest discover -s tests -v` and trace one test from `test_engine.py`.
2. Open [evaluate.py](backend/engine/evaluate.py) and hand-trace `evaluate_guess("ROBOT", "FLOOR")`.
3. Open [solver.py](backend/engine/solver.py) and explain why `sum(c^2) / n` works using a tiny example of 4 words split into `[2, 1, 1]` vs `[4]`:
   - Split `[4]`: expected remaining = `16 / 4 = 4.0` (useless guess)
   - Split `[2, 1, 1]`: expected remaining = `(4 + 1 + 1) / 4 = 1.5` (great guess!)
4. Run `python3 -m scripts.benchmark --games 200 --seed 42` and be ready to explain why `partition` beats `frequency` and `random`.
