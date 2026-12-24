"""SQLite storage. MIGRATIONS only grows: add a new entry, never edit one that has shipped."""

import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

from . import JobPilotError
from .places import city_names
from .sources.base import Posting

MIGRATIONS = [
    """
    CREATE TABLE jobs (
      id              INTEGER PRIMARY KEY,
      company         TEXT NOT NULL COLLATE NOCASE,
      platform        TEXT NOT NULL,
      external_id     TEXT NOT NULL,
      title           TEXT NOT NULL,
      location        TEXT,
      workplace       TEXT CHECK (workplace IN ('remote', 'hybrid', 'onsite')),
      url             TEXT,
      apply_url       TEXT,
      description     TEXT,
      salary_min      REAL,
      salary_max      REAL,
      salary_currency TEXT,
      salary_period   TEXT CHECK (salary_period IN ('year', 'month', 'week', 'day', 'hour')),
      posted_on       TEXT,
      first_seen      TEXT NOT NULL,
      last_seen       TEXT NOT NULL,
      closed_at       TEXT,
      status          TEXT NOT NULL DEFAULT 'new' CHECK (status IN (
        'new', 'shortlisted', 'resume_ready', 'applied', 'apply_manually', 'interviewing', 'rejected', 'offer')),
      UNIQUE (company, external_id)
    )
    """,
]

_FIELDS = list(Posting.model_fields)
# A rescan refreshes what the platform says but never touches first_seen or status,
# and a field the platform leaves out keeps its old value.
_UPSERT = f"""
INSERT INTO jobs (company, platform, first_seen, last_seen, {", ".join(_FIELDS)})
VALUES (:company, :platform, :now, :now, {", ".join(f":{f}" for f in _FIELDS)})
ON CONFLICT (company, external_id) DO UPDATE SET
  last_seen = excluded.last_seen, closed_at = NULL,
  {", ".join(f"{f} = COALESCE(excluded.{f}, {f})" for f in _FIELDS if f != "external_id")}
"""


def now() -> str:
    """UTC. Microseconds keep two quick scans apart, which close_missing relies on."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")  # lets the CLI and the web server share the file
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise JobPilotError(f"{path} was made by a newer JobPilot. Update the code before using it.")
    for number, sql in enumerate(MIGRATIONS[version:], start=version + 1):
        conn.executescript(f"BEGIN; {sql}; PRAGMA user_version = {number}; COMMIT;")
    return conn


def known_ids(conn: sqlite3.Connection, company: str) -> set[str]:
    return {row[0] for row in conn.execute("SELECT external_id FROM jobs WHERE company = ?", (company,))}


def save_jobs(conn: sqlite3.Connection, company: str, platform: str, postings: Iterable[Posting], when: str) -> None:
    conn.executemany(_UPSERT, [{"company": company, "platform": platform, "now": when, **p.model_dump()} for p in postings])


def close_missing(conn: sqlite3.Connection, company: str, platform: str, when: str) -> int:
    """Marks jobs closed if a full scan at `when` no longer listed them. Returns how many."""
    return conn.execute(
        "UPDATE jobs SET closed_at = ? WHERE company = ? AND platform = ? AND closed_at IS NULL AND last_seen < ?",
        (when, company, platform, when),
    ).rowcount


def get_job(conn: sqlite3.Connection, job_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise JobPilotError(f"No job with ID {job_id}. See: jobpilot jobs")
    return row


def job_by_key(conn: sqlite3.Connection, company: str, external_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM jobs WHERE company = ? AND external_id = ?", (company, external_id)).fetchone()


def job_by_url(conn: sqlite3.Connection, url: str, greenhouse_id: str | None = None) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM jobs WHERE url = ? OR apply_url = ? OR (platform = 'greenhouse' AND external_id = ?)",
        (url, url, greenhouse_id),
    ).fetchone()


def find_jobs(
    conn: sqlite3.Connection,
    *,
    city: str | None = None,
    company: str | None = None,
    search: str | None = None,
    since: str | None = None,
    closed: bool = False,
    limit: int = 50,
) -> list[sqlite3.Row]:
    """Newest first. Every row also carries `total`, the number of matches before the limit."""
    where, args = ["1"], []
    if not closed:
        where.append("closed_at IS NULL")
    if city:
        names = sorted(city_names(city))
        where.append("(" + " OR ".join(["location LIKE ?"] * len(names)) + ")")
        args += [f"%{n}%" for n in names]
    for column, value in (("company", company), ("title", search)):
        if value:
            where.append(f"{column} LIKE ?")
            args.append(f"%{value}%")
    if since:
        where.append("first_seen >= ?")
        args.append(since)
    return conn.execute(
        f"SELECT *, COUNT(*) OVER () AS total FROM jobs WHERE {' AND '.join(where)} "
        "ORDER BY COALESCE(posted_on, substr(first_seen, 1, 10)) DESC, id DESC LIMIT ?",
        (*args, limit),
    ).fetchall()
