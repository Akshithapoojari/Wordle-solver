"""CLI entrypoint for the pure-Python Wordle & Solver Bot server."""

from __future__ import annotations

import os
import signal
import sys

from backend.app import create_server
from backend.database import DEFAULT_DB_PATH, WordleDatabase
from backend.engine import load_dictionary


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "3000"))
    db_path = os.environ.get("DB_PATH", str(DEFAULT_DB_PATH))

    dictionary = load_dictionary()
    db = WordleDatabase(db_path)
    server = create_server(db=db, dictionary=dictionary, host=host, port=port)

    def _shutdown(_signum: int, _frame: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    print(f"Wordle Python server running at http://{host}:{port}")
    print(f"Loaded {dictionary.size:,} unique 5-letter words.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Wordle server...")
    finally:
        server.server_close()
        db.close()
        sys.exit(0)


if __name__ == "__main__":
    main()
