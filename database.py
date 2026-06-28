"""SQLite database operations for paper metadata and survey status."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from config import DB_PATH, STATUS_UNREAD, VALID_STATUSES


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_columns(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(papers)")}
    if "volume" not in columns:
        conn.execute("ALTER TABLE papers ADD COLUMN volume TEXT")
    if "issue" not in columns:
        conn.execute("ALTER TABLE papers ADD COLUMN issue TEXT")


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS papers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                authors TEXT,
                abstract_en TEXT,
                keywords TEXT,
                journal TEXT NOT NULL,
                published_date TEXT,
                volume TEXT,
                issue TEXT,
                japanese_translation TEXT,
                japanese_summary TEXT,
                status TEXT NOT NULL DEFAULT 'unread',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        _ensure_columns(conn)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_papers_status ON papers(status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_papers_journal ON papers(journal)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_papers_published ON papers(published_date DESC)"
        )
        conn.execute("UPDATE papers SET status = 'flag' WHERE status = 'archived'")


def clear_all_papers() -> int:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM papers")
        return cursor.rowcount


def url_exists(url: str) -> bool:
    with get_connection() as conn:
        row = conn.execute("SELECT 1 FROM papers WHERE url = ?", (url,)).fetchone()
        return row is not None


def insert_paper(paper: dict[str, Any]) -> int:
    now = _utc_now()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO papers (
                url, title, authors, abstract_en, keywords, journal,
                published_date, volume, issue,
                japanese_translation, japanese_summary,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                paper["url"],
                paper["title"],
                paper.get("authors", ""),
                paper.get("abstract_en", ""),
                paper.get("keywords", ""),
                paper["journal"],
                paper.get("published_date", ""),
                paper.get("volume", ""),
                paper.get("issue", ""),
                paper.get("japanese_translation", ""),
                paper.get("japanese_summary", ""),
                paper.get("status", STATUS_UNREAD),
                now,
                now,
            ),
        )
        return int(cursor.lastrowid)


def _build_filters(status: str, journal: str | None) -> tuple[str, list[Any]]:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status: {status}")

    query = "SELECT * FROM papers WHERE status = ?"
    params: list[Any] = [status]
    if journal:
        query += " AND journal = ?"
        params.append(journal)
    query += " ORDER BY published_date DESC, created_at DESC"
    return query, params


def get_papers_by_status(status: str, journal: str | None = None) -> list[dict[str, Any]]:
    query, params = _build_filters(status, journal)
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def get_paper_by_id(paper_id: int) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    return dict(row) if row else None


def update_paper_keywords(paper_id: int, keywords: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE papers
            SET keywords = ?, updated_at = ?
            WHERE id = ?
            """,
            (keywords, _utc_now(), paper_id),
        )
        return cursor.rowcount > 0


def update_paper(paper_id: int, fields: dict[str, Any]) -> bool:
    allowed = {
        "authors",
        "abstract_en",
        "keywords",
        "volume",
        "issue",
        "japanese_translation",
        "japanese_summary",
        "status",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return False

    assignments = ", ".join(f"{column} = ?" for column in updates)
    values = list(updates.values()) + [_utc_now(), paper_id]
    with get_connection() as conn:
        cursor = conn.execute(
            f"""
            UPDATE papers
            SET {assignments}, updated_at = ?
            WHERE id = ?
            """,
            values,
        )
        return cursor.rowcount > 0


def update_paper_status(paper_id: int, status: str) -> bool:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status: {status}")

    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE papers
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, _utc_now(), paper_id),
        )
        return cursor.rowcount > 0


def count_papers_by_status(journal: str | None = None) -> dict[str, int]:
    query = "SELECT status, COUNT(*) AS count FROM papers"
    params: list[Any] = []
    if journal:
        query += " WHERE journal = ?"
        params.append(journal)
    query += " GROUP BY status"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    counts = {status: 0 for status in VALID_STATUSES}
    for row in rows:
        counts[row["status"]] = row["count"]
    return counts
