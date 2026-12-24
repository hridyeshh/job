"""The work behind every command. The CLI and the web server both call these functions."""

import logging
import sqlite3
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from urllib.parse import parse_qs, urlsplit

from . import JobPilotError, db
from .config import Company, Config
from .fetch import Fetcher, FetchError
from .sources import ADAPTERS, manual
from .sources.base import Posting
from .sources.detect import BoardLink, parse_link

WORKERS = 8  # Fetcher paces each host, so this only bounds how many hosts are busy at once

log = logging.getLogger(__name__)


@dataclass
class ScanResult:
    company: str
    platform: str
    found: int = 0
    new: int = 0
    closed: int = 0
    error: str | None = None


def pick(companies: list[Company], name: str | None) -> list[Company]:
    """Companies whose name or board contains `name`, or all of them when it is None."""
    needle = (name or "").lower()
    chosen = [c for c in companies if needle in c.name.lower() or needle in (c.token or "").lower()]
    if not chosen:
        raise JobPilotError(f'No company matching "{name}" in config.yaml.' if name else "config.yaml lists no companies.")
    return chosen


def scan(conn: sqlite3.Connection, fetcher: Fetcher, companies: list[Company]) -> Iterator[ScanResult]:
    """Scans every board, yielding each result as it finishes. One failing source never stops the others."""
    boards = [c for c in companies if c.platform in ADAPTERS]
    with ThreadPoolExecutor(WORKERS) as pool:
        running = {pool.submit(ADAPTERS[c.platform].list_jobs, fetcher, c): c for c in boards}
        for future in as_completed(running):
            company = running[future]
            try:
                postings = future.result()
            except Exception as e:  # anything a source can throw, including a changed reply shape
                log.warning("scan failed", exc_info=e, extra={"data": {"company": company.name}})
                yield ScanResult(company.name, company.platform, error=_explain(e, company))
            else:
                yield _store(conn, company, postings)


def _store(conn: sqlite3.Connection, company: Company, postings: list[Posting]) -> ScanResult:
    when, known = db.now(), db.known_ids(conn, company.name)
    with conn:
        db.save_jobs(conn, company.name, company.platform, postings, when)
        full_board = ADAPTERS[company.platform].full_board
        closed = db.close_missing(conn, company.name, company.platform, when) if full_board else 0
    ids = {p.external_id for p in postings}
    result = ScanResult(company.name, company.platform, len(ids), len(ids - known), closed)
    log.info("scanned", extra={"data": asdict(result)})
    return result


def _explain(error: Exception, company: Company) -> str:
    text = str(error) if isinstance(error, FetchError) else f"unexpected reply ({type(error).__name__}: {error})"
    if ADAPTERS[company.platform].fragile:
        text += ". This source is unofficial and may have changed"
    return " ".join(text.split())[:300]


def add(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    cfg: Config,
    url: str | None = None,
    text: str | None = None,
    company: str | None = None,
    title: str | None = None,
) -> tuple[sqlite3.Row, bool]:
    """Adds one job from a link, from pasted text, or both. Returns the job and whether it is new."""
    if url is None and text is None:
        raise JobPilotError("Give a job link, or the job text with --text.")
    link = None
    if url:
        url = manual.clean_url(url)
        greenhouse_id = parse_qs(urlsplit(url).query).get("gh_jid", [None])[0]
        if row := db.job_by_url(conn, url, greenhouse_id):
            return row, False
        link = parse_link(url)
    if text is None and link and link.job_id:
        owner, posting = _from_board(fetcher, cfg, link, company)
        name, platform = owner.name, owner.platform
    else:
        if text is None:
            posting, named = manual.from_url(fetcher, url, title)
        else:
            posting, named = manual.from_text(text, title, url), None
        name, platform = company or named or _site_owner(cfg, url), "manual"
    if not name:
        raise JobPilotError("Which company is this? Add --company NAME.")
    is_new = db.job_by_key(conn, name, posting.external_id) is None
    with conn:
        db.save_jobs(conn, name, platform, [posting], db.now())
    return db.job_by_key(conn, name, posting.external_id), is_new


def _from_board(fetcher: Fetcher, cfg: Config, link: BoardLink, company: str | None) -> tuple[Company, Posting]:
    """Reads a pasted Greenhouse, Lever or Ashby link through the platform's API, so scans recognise it."""
    board = (link.platform, link.token.lower())
    configured = (c for c in cfg.companies if (c.platform, (c.token or "").lower()) == board)
    owner = next(configured, None) or Company(name=company or link.token, platform=link.platform, token=link.token)
    posting = next((p for p in ADAPTERS[link.platform].list_jobs(fetcher, owner) if p.external_id == link.job_id), None)
    if posting is None:
        raise JobPilotError(f"{owner.name} no longer lists that job.")
    return owner, posting


def _site_owner(cfg: Config, url: str | None) -> str | None:
    """The configured company whose website this link is on."""
    host = urlsplit(url or "").hostname or ""
    for company in cfg.companies:
        site = (urlsplit(company.website or "").hostname or "").removeprefix("www.")
        if site and (host == site or host.endswith(f".{site}")):
            return company.name
    return None
