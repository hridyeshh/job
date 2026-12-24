import pytest

from jobpilot import JobPilotError, db
from jobpilot.sources.base import Posting


def save(conn, *postings, when="2026-01-01"):
    db.save_jobs(conn, "Acme", "lever", postings, when)


def test_reopening_keeps_data_and_newer_databases_are_refused(tmp_path):
    path = tmp_path / "data" / "x.db"
    with db.connect(path) as conn:
        save(conn, Posting(external_id="1", title="Dev"))
    conn.close()
    conn = db.connect(path)
    assert db.get_job(conn, 1)["title"] == "Dev"
    conn.execute("PRAGMA user_version = 99")
    conn.close()
    with pytest.raises(JobPilotError, match="newer JobPilot"):
        db.connect(path)


def test_rescan_updates_facts_but_not_your_status_or_first_seen(conn):
    save(conn, Posting(external_id="1", title="Dev", description="text", salary_min=5))
    conn.execute("UPDATE jobs SET status = 'applied'")
    save(conn, Posting(external_id="1", title="Senior Dev"), when="2026-02-01")
    job = db.get_job(conn, 1)
    assert (job["title"], job["status"], job["first_seen"], job["last_seen"]) == ("Senior Dev", "applied", "2026-01-01", "2026-02-01")
    assert (job["description"], job["salary_min"]) == ("text", 5)  # a thinner reply does not erase these


def test_missing_jobs_close_and_come_back(conn):
    a, b = Posting(external_id="a", title="A"), Posting(external_id="b", title="B")
    save(conn, a, b)
    save(conn, a, when="2026-02-01")
    assert db.close_missing(conn, "Acme", "lever", "2026-02-01") == 1
    assert [r["external_id"] for r in db.find_jobs(conn)] == ["a"]
    save(conn, b, when="2026-03-01")
    assert len(db.find_jobs(conn)) == 2


def test_find_jobs_filters(conn):
    save(conn, Posting(external_id="1", title="Backend Engineer", location="Bengaluru, India"), Posting(external_id="2", title="Designer", location="Bangalore"), Posting(external_id="3", title="Backend Engineer", location="Pune"))
    assert {r["external_id"] for r in db.find_jobs(conn, city="Bangalore")} == {"1", "2"}
    assert [r["external_id"] for r in db.find_jobs(conn, city="bengaluru", search="backend")] == ["1"]
    assert db.find_jobs(conn, limit=1)[0]["total"] == 3
    assert db.find_jobs(conn, since="2026-01-02") == []


def test_unknown_status_is_rejected(conn):
    save(conn, Posting(external_id="1", title="Dev"))
    with pytest.raises(db.sqlite3.IntegrityError):
        conn.execute("UPDATE jobs SET status = 'maybe'")
