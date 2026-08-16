"""SQLite schema and connection helper for the quiz system.

WHY SQLite and not Postgres: hard rule in CLAUDE.md is no Docker, no
Postgres, no Firebase. A single file (app.db) is also easier for an
examiner to inspect directly.

The questions table's status / was_edited / reject_reason columns exist
because they ARE the research measurement, not incidental bookkeeping —
do not simplify them away (see CLAUDE.md).
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    subject TEXT NOT NULL CHECK (subject IN ('safety', 'school')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id INTEGER NOT NULL REFERENCES lessons(id),
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL REFERENCES topics(id),
    question TEXT NOT NULL,
    options TEXT NOT NULL,                 -- JSON array of exactly 4 strings
    correct_index INTEGER NOT NULL,
    source_sentence TEXT NOT NULL,
    generator TEXT NOT NULL CHECK (generator IN ('llm', 'rule')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    partition TEXT CHECK (partition IN ('practice', 'holdback')),
    reject_reason TEXT,
    was_edited INTEGER NOT NULL DEFAULT 0,
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS children (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    age INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES children(id),
    question_id INTEGER NOT NULL REFERENCES questions(id),
    chosen_index INTEGER NOT NULL,
    correct INTEGER NOT NULL,
    seconds REAL NOT NULL,
    answered_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS knowledge (
    child_id INTEGER NOT NULL REFERENCES children(id),
    topic_id INTEGER NOT NULL REFERENCES topics(id),
    p_known REAL NOT NULL,
    half_life_hours REAL NOT NULL,
    last_success TEXT,
    PRIMARY KEY (child_id, topic_id)
);

-- not in the original schema: lets a teacher leave a free-text note after
-- reading a child's report ("needs more practice on road safety this week").
-- One-way (teacher to record), never shown to or editable by the child.
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    child_id INTEGER NOT NULL REFERENCES children(id),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


@contextmanager
def conn():
    """Open a connection with row access by column name (row['col'], not row[0]).

    Used as `with conn() as c: ...`. sqlite3.Connection's OWN context manager
    only commits or rolls back the transaction - it does not close the file
    handle, which left one connection open per request piling up (visible on
    Windows as "app.db: Device or resource busy" even after requests had
    finished). Wrapping it ourselves guarantees the connection is closed
    every time the `with` block exits, success or error.
    """
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init() -> None:
    """Create all tables if they do not already exist. Safe to call repeatedly."""
    with conn() as c:
        c.executescript(SCHEMA)


if __name__ == "__main__":
    init()
    with conn() as c:
        rows = c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    print(f"app.db ready at {DB_PATH}")
    print("Tables created:")
    for row in rows:
        print(f"  - {row['name']}")
