const KEYBOARD_ROWS = [
  ['Q', 'W', 'E', 'R', 'T', 'Y', 'U', 'I', 'O', 'P'],
  ['A', 'S', 'D', 'F', 'G', 'H', 'J', 'K', 'L'],
  ['ENTER', 'Z', 'X', 'C', 'V', 'B', 'N', 'M', 'BACKSPACE'],
];

const WIN_MESSAGES = ['Genius!', 'Magnificent!', 'Impressive!', 'Splendid!', 'Great!', 'Phew!'];
const STORAGE_GAME_KEY = 'wordle_active_game_id';

const state = {
  gameId: null,
  status: 'PLAYING',
  maxAttempts: 6,
  guesses: [],
  keyboardState: {},
  targetWord: null,
  currentGuess: '',
  isSubmitting: false,
  autoSolving: false,
  autoSolveTimer: null,
  lastRevealedRow: -1,
  autoSolveMinAttempts: 4,
  autoSolveUnlocked: false,
  hintMinAttempts: 1,
  maxHints: 2,
  hintsUsed: 0,
  hintsRemaining: 2,
  hintsUnlocked: false,
  hints: [],
  constraints: { lockedPositions: [null, null, null, null, null], requiredLetters: {} },
  remainingCount: 12479,
};

const boardEl = document.getElementById('board');
const keyboardEl = document.getElementById('keyboard');
const toastContainerEl = document.getElementById('toast-container');
const statusPillEl = document.getElementById('game-status-pill');
const attemptsLabelEl = document.getElementById('attempts-label');
const remainingBadgeEl = document.getElementById('remaining-count-badge');
const constraintsBoxEl = document.getElementById('constraints-box');
const hintsListEl = document.getElementById('hints-list');
const hintsCounterEl = document.getElementById('hints-counter');
const solverLockNoteEl = document.getElementById('solver-lock-note');

const newGameBtn = document.getElementById('new-game-btn');
const hintBtn = document.getElementById('hint-btn');
const botStepBtn = document.getElementById('bot-step-btn');
const autoSolveBtn = document.getElementById('auto-solve-btn');
const statsBtn = document.getElementById('stats-btn');
const helpBtn = document.getElementById('help-btn');

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`);
  }
  return data;
}

function showToast(message, durationMs = 2200) {
  toastContainerEl.innerHTML = '';
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.textContent = message;
  toastContainerEl.appendChild(toast);

  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    toastContainerEl.innerHTML = '';
  }, durationMs);
}

function shakeCurrentRow() {
  const rowIndex = state.guesses.length;
  const rowEl = boardEl.children[rowIndex];
  if (!rowEl) return;
  rowEl.classList.remove('shake');
  void rowEl.offsetWidth; // trigger reflow so repeated shakes animate
  rowEl.classList.add('shake');
}

function buildStaticBoardAndKeyboard() {
  boardEl.innerHTML = '';
  for (let r = 0; r < 6; r++) {
    const row = document.createElement('div');
    row.className = 'board-row';
    for (let c = 0; c < 5; c++) {
      const tile = document.createElement('div');
      tile.className = 'tile';
      tile.setAttribute('role', 'gridcell');
      row.appendChild(tile);
    }
    boardEl.appendChild(row);
  }

  keyboardEl.innerHTML = '';
  for (const keys of KEYBOARD_ROWS) {
    const row = document.createElement('div');
    row.className = 'key-row';
    for (const key of keys) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'key';
      button.dataset.key = key;
      if (key === 'ENTER' || key === 'BACKSPACE') {
        button.classList.add('wide');
      }
      button.textContent = key === 'BACKSPACE' ? '⌫' : key;
      button.addEventListener('click', () => handleKeyInput(key));
      row.appendChild(button);
    }
    keyboardEl.appendChild(row);
  }
}

function renderBoard() {
  const activeRowIndex = state.guesses.length;

  for (let r = 0; r < state.maxAttempts; r++) {
    const rowEl = boardEl.children[r];
    const submitted = state.guesses[r];

    for (let c = 0; c < 5; c++) {
      const tile = rowEl.children[c];
      tile.className = 'tile';
      tile.style.animationDelay = '0ms';

      if (submitted) {
        tile.textContent = submitted.guess[c];
        tile.classList.add(submitted.feedback[c]);

        if (r === state.lastRevealedRow) {
          tile.classList.add('flip');
          tile.style.animationDelay = `${c * 90}ms`;
        }
        if (state.status === 'WON' && r === state.guesses.length - 1) {
          tile.classList.add('bounce');
          tile.style.animationDelay = `${c * 75}ms`;
        }
      } else if (r === activeRowIndex && state.status === 'PLAYING') {
        const letter = state.currentGuess[c] || '';
        tile.textContent = letter;
        if (letter) {
          tile.classList.add('filled');
        }
      } else {
        tile.textContent = '';
      }
    }
  }

  state.lastRevealedRow = -1;
}

function renderKeyboard() {
  const buttons = keyboardEl.querySelectorAll('.key');
  for (const btn of buttons) {
    const key = btn.dataset.key;
    btn.classList.remove('correct', 'present', 'absent');
    const feedback = state.keyboardState[key];
    if (feedback) {
      btn.classList.add(feedback);
    }
  }
}

function renderStatus() {
  statusPillEl.textContent = state.status;
  statusPillEl.className = `pill pill-${state.status.toLowerCase()}`;

  if (state.status === 'PLAYING') {
    attemptsLabelEl.textContent = `Attempt ${state.guesses.length + 1} of ${state.maxAttempts}`;
  } else if (state.status === 'WON') {
    attemptsLabelEl.textContent = `Solved in ${state.guesses.length}/${state.maxAttempts}`;
  } else {
    attemptsLabelEl.textContent = `Answer: ${state.targetWord || '?'}`;
  }

  const isPlaying = state.status === 'PLAYING';
  const attemptsNeededForBot = Math.max(0, state.autoSolveMinAttempts - state.guesses.length);
  const botReady = isPlaying && state.autoSolveUnlocked;

  hintBtn.disabled = !isPlaying || state.isSubmitting || !state.hintsUnlocked;
  if (state.hintsRemaining <= 0) {
    hintBtn.textContent = 'Hints Exhausted (0 left)';
  } else if (state.guesses.length < state.hintMinAttempts) {
    hintBtn.textContent = `Get Hint (After ${state.hintMinAttempts} Try)`;
  } else {
    hintBtn.textContent = `Get Hint (${state.hintsRemaining} left)`;
  }

  botStepBtn.disabled = !botReady || state.isSubmitting || state.autoSolving;
  autoSolveBtn.disabled = state.autoSolving ? false : (!botReady || state.isSubmitting);

  if (state.autoSolving) {
    autoSolveBtn.textContent = 'Stop Auto-Solve';
  } else if (!isPlaying) {
    autoSolveBtn.textContent = 'Auto-Solve';
  } else if (!botReady) {
    autoSolveBtn.textContent = `Auto-Solve (Locked: ${attemptsNeededForBot} more)`;
  } else {
    autoSolveBtn.textContent = 'Auto-Solve (Unlocked)';
  }

  if (!isPlaying) {
    solverLockNoteEl.textContent = 'Game finished. Start a new game to play again.';
  } else if (!botReady) {
    solverLockNoteEl.textContent = `Complete ${state.autoSolveMinAttempts} attempts to unlock Bot & Auto-Solve (${attemptsNeededForBot} remaining).`;
  } else {
    solverLockNoteEl.textContent = 'Bot & Auto-Solve unlocked for remaining attempts.';
  }
}

function renderAssistantPanel() {
  remainingBadgeEl.textContent = `${state.remainingCount.toLocaleString()} left`;

  const locked = state.constraints?.lockedPositions || [null, null, null, null, null];
  const requiredMap = state.constraints?.requiredLetters || {};
  const patternStr = locked.map((ch) => ch || '_').join(' ');
  const requiredEntries = Object.entries(requiredMap).sort(([a], [b]) => a.localeCompare(b));
  const requiredStr =
    requiredEntries.length === 0
      ? 'None yet'
      : requiredEntries
          .map(([ch, count]) => (count > 1 ? `${ch} (×${count})` : ch))
          .join(', ');

  constraintsBoxEl.innerHTML = '';
  const patternRow = document.createElement('div');
  patternRow.textContent = 'Locked Positions: ';
  const patternSpan = document.createElement('span');
  patternSpan.className = 'constraint-pattern';
  patternSpan.textContent = patternStr;
  patternRow.appendChild(patternSpan);

  const reqRow = document.createElement('div');
  reqRow.textContent = `Must Include: ${requiredStr}`;

  constraintsBoxEl.append(patternRow, reqRow);

  hintsCounterEl.textContent = `${state.hintsUsed} / ${state.maxHints} used`;
  hintsListEl.innerHTML = '';

  if (state.hints.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'muted';
    empty.textContent =
      state.guesses.length < state.hintMinAttempts
        ? `Make at least ${state.hintMinAttempts} guess to unlock indirect logical hints.`
        : 'Click "Get Hint" for a logical clue (no direct letters or word lists).';
    hintsListEl.appendChild(empty);
  } else {
    for (const item of state.hints) {
      const card = document.createElement('div');
      card.className = 'hint-card';

      const title = document.createElement('div');
      title.className = 'hint-title';
      title.textContent = `Hint ${item.hintNumber}: ${item.title}`;

      const clue = document.createElement('div');
      clue.className = 'hint-clue';
      clue.textContent = item.clue;

      card.append(title, clue);
      hintsListEl.appendChild(card);
    }
  }
}

function applyGameState(gameData, revealNewRow = false) {
  state.gameId = gameData.gameId;
  state.status = gameData.status;
  state.maxAttempts = gameData.maxAttempts;
  state.guesses = gameData.guesses;
  state.keyboardState = gameData.keyboardState || {};
  state.targetWord = gameData.targetWord || null;
  state.autoSolveMinAttempts = gameData.autoSolveMinAttempts ?? 4;
  state.autoSolveUnlocked = Boolean(gameData.autoSolveUnlocked);
  state.hintMinAttempts = gameData.hintMinAttempts ?? 1;
  state.maxHints = gameData.maxHints ?? 2;
  state.hintsUsed = gameData.hintsUsed ?? 0;
  state.hintsRemaining = gameData.hintsRemaining ?? 2;
  state.hintsUnlocked = Boolean(gameData.hintsUnlocked);
  state.hints = gameData.hints || [];
  state.constraints = gameData.constraints || {
    lockedPositions: [null, null, null, null, null],
    requiredLetters: {},
  };
  state.remainingCount = gameData.remainingCount ?? 12479;

  state.currentGuess = '';
  if (revealNewRow) {
    state.lastRevealedRow = gameData.guesses.length - 1;
  }

  localStorage.setItem(STORAGE_GAME_KEY, gameData.gameId);
  renderBoard();
  renderKeyboard();
  renderStatus();
  renderAssistantPanel();
}

async function requestHint() {
  if (!state.gameId || state.status !== 'PLAYING' || state.isSubmitting) return;
  try {
    const result = await apiRequest(`/api/games/${state.gameId}/hint`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    applyGameState(result.game);
    showToast(`Hint ${result.hintNumber} unlocked!`);
  } catch (err) {
    showToast(err.message);
  }
}

async function startNewGame() {
  stopAutoSolve();
  try {
    const gameData = await apiRequest('/api/games', {
      method: 'POST',
      body: JSON.stringify({}),
    });
    applyGameState(gameData);
    showToast('New Hard Mode game started!');
  } catch (err) {
    showToast(err.message);
  }
}

async function loadInitialGame() {
  const savedId = localStorage.getItem(STORAGE_GAME_KEY);
  if (savedId) {
    try {
      const existing = await apiRequest(`/api/games/${savedId}`);
      applyGameState(existing);
      return;
    } catch {
      localStorage.removeItem(STORAGE_GAME_KEY);
    }
  }
  await startNewGame();
}

async function submitCurrentGuess() {
  if (state.isSubmitting || state.status !== 'PLAYING') return;

  if (state.currentGuess.length !== 5) {
    shakeCurrentRow();
    showToast('Not enough letters');
    return;
  }

  state.isSubmitting = true;
  renderStatus();

  try {
    const result = await apiRequest(`/api/games/${state.gameId}/guess`, {
      method: 'POST',
      body: JSON.stringify({ guess: state.currentGuess }),
    });
    applyGameState(result.game, true);
    announceEndIfFinished(result.game);
  } catch (err) {
    shakeCurrentRow();
    showToast(err.message);
  } finally {
    state.isSubmitting = false;
    renderStatus();
  }
}

function announceEndIfFinished(game) {
  if (game.status === 'WON') {
    const msg = WIN_MESSAGES[Math.min(game.guesses.length - 1, WIN_MESSAGES.length - 1)];
    showToast(`${msg} Solved in ${game.guesses.length}`, 3500);
    stopAutoSolve();
  } else if (game.status === 'LOST') {
    showToast(`Out of tries! Word was ${game.targetWord}`, 4000);
    stopAutoSolve();
  }
}

async function runBotStep() {
  if (state.isSubmitting || state.status !== 'PLAYING') return;

  state.isSubmitting = true;
  renderStatus();

  try {
    const result = await apiRequest(`/api/games/${state.gameId}/bot-step`, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    applyGameState(result.game, true);
    announceEndIfFinished(result.game);
  } catch (err) {
    showToast(err.message);
    stopAutoSolve();
  } finally {
    state.isSubmitting = false;
    renderStatus();
  }
}

function stopAutoSolve() {
  state.autoSolving = false;
  clearTimeout(state.autoSolveTimer);
  state.autoSolveTimer = null;
  renderStatus();
}

async function autoSolveTick() {
  if (!state.autoSolving || state.status !== 'PLAYING') {
    stopAutoSolve();
    return;
  }
  await runBotStep();
  if (state.autoSolving && state.status === 'PLAYING') {
    state.autoSolveTimer = setTimeout(autoSolveTick, 700);
  }
}

function toggleAutoSolve() {
  if (state.autoSolving) {
    stopAutoSolve();
    return;
  }
  if (state.status !== 'PLAYING') return;
  if (!state.autoSolveUnlocked) {
    showToast(`Auto-Solve unlocks after ${state.autoSolveMinAttempts} attempts.`);
    return;
  }
  state.autoSolving = true;
  renderStatus();
  autoSolveTick();
}

function handleKeyInput(rawKey) {
  if (state.status !== 'PLAYING' || state.isSubmitting || state.autoSolving) return;

  const key = rawKey.toUpperCase();
  if (key === 'ENTER') {
    submitCurrentGuess();
    return;
  }
  if (key === 'BACKSPACE') {
    if (state.currentGuess.length > 0) {
      state.currentGuess = state.currentGuess.slice(0, -1);
      renderBoard();
    }
    return;
  }
  if (/^[A-Z]$/.test(key) && state.currentGuess.length < 5) {
    state.currentGuess += key;
    renderBoard();
  }
}

async function openStatsModal() {
  const modal = document.getElementById('stats-modal');
  const summaryEl = document.getElementById('stats-summary');
  const distEl = document.getElementById('stats-distribution');
  const recentEl = document.getElementById('recent-games');

  try {
    const stats = await apiRequest('/api/stats');

    summaryEl.innerHTML = '';
    const metrics = [
      ['Played', stats.totalPlayed],
      ['Win %', `${stats.winPercentage}%`],
      ['Streak', stats.currentStreak],
      ['Max Streak', stats.maxStreak],
    ];
    for (const [label, value] of metrics) {
      const box = document.createElement('div');
      box.className = 'stat-box';
      const valEl = document.createElement('div');
      valEl.className = 'stat-value';
      valEl.textContent = String(value);
      const lblEl = document.createElement('div');
      lblEl.className = 'stat-label';
      lblEl.textContent = label;
      box.append(valEl, lblEl);
      summaryEl.appendChild(box);
    }

    distEl.innerHTML = '';
    const maxCount = Math.max(1, ...Object.values(stats.guessDistribution));
    for (let attempt = 1; attempt <= 6; attempt++) {
      const count = stats.guessDistribution[attempt] || 0;
      const pct = Math.max(8, Math.round((count / maxCount) * 100));

      const row = document.createElement('div');
      row.className = 'dist-row';

      const num = document.createElement('span');
      num.textContent = String(attempt);

      const wrap = document.createElement('div');
      wrap.className = 'dist-bar-wrap';

      const bar = document.createElement('div');
      bar.className = 'dist-bar';
      bar.style.width = `${count === 0 ? 8 : pct}%`;
      bar.textContent = String(count);

      wrap.appendChild(bar);
      row.append(num, wrap);
      distEl.appendChild(row);
    }

    recentEl.innerHTML = '';
    if (stats.recentGames.length === 0) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'Finish a game to see history saved in SQLite.';
      recentEl.appendChild(empty);
    } else {
      for (const game of stats.recentGames) {
        const row = document.createElement('div');
        row.className = 'recent-row';
        const left = document.createElement('span');
        left.textContent = `${game.targetWord} • ${game.status}`;
        const right = document.createElement('span');
        right.className = 'muted';
        right.textContent = `${game.attempts}/${game.maxAttempts} tries`;
        row.append(left, right);
        recentEl.appendChild(row);
      }
    }

    modal.showModal();
  } catch (err) {
    showToast(err.message);
  }
}

document.addEventListener('keydown', (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (document.querySelector('dialog[open]')) {
    if (event.key === 'Escape') {
      document.querySelectorAll('dialog[open]').forEach((d) => d.close());
    }
    return;
  }
  handleKeyInput(event.key);
});

newGameBtn.addEventListener('click', startNewGame);
hintBtn.addEventListener('click', requestHint);
botStepBtn.addEventListener('click', runBotStep);
autoSolveBtn.addEventListener('click', toggleAutoSolve);
statsBtn.addEventListener('click', openStatsModal);
helpBtn.addEventListener('click', () => document.getElementById('help-modal').showModal());

document.querySelectorAll('[data-close-modal]').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.getElementById(btn.dataset.closeModal).close();
  });
});

document.querySelectorAll('dialog.modal').forEach((dialog) => {
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
});

buildStaticBoardAndKeyboard();
loadInitialGame();
