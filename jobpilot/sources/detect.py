"""Works out which job board a link or a company uses."""

import re
from dataclasses import dataclass
from urllib.parse import unquote, urljoin

from ..config import NEEDS_TOKEN, Company
from ..fetch import FetchError
from . import ADAPTERS

_UUID = r"[0-9a-f]{8}-[0-9a-f-]{27}"
_LINKS = [
    ("greenhouse", r"greenhouse\.io/embed/job_\w+(?:/js)?\?(?:[^\s\"']*?&(?:amp;)?)?for=(?P<token>[\w-]+)(?:&(?:amp;)?token=(?P<job>\d+))?"),
    ("greenhouse", r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?!embed\b)(?P<token>[\w-]+)(?:/jobs/(?P<job>\d+))?"),
    ("lever", rf"jobs\.lever\.co/(?P<token>[\w.-]+)(?:/(?P<job>{_UUID}))?"),
    ("ashby", rf"jobs\.ashbyhq\.com/(?P<token>[\w.%-]+)(?:/(?P<job>{_UUID}))?"),
]


@dataclass(frozen=True)
class BoardLink:
    platform: str
    token: str
    job_id: str | None


@dataclass(frozen=True)
class Board:
    platform: str
    token: str
    confirmed: bool  # linked from the company's own site, so it is certainly theirs
    jobs: int
    example: str


def parse_link(text: str) -> BoardLink | None:
    """The first job-board link in a URL, or in a page's HTML."""
    for platform, pattern in _LINKS:
        if match := re.search(pattern, text, re.I):
            return BoardLink(platform, unquote(match["token"]), match["job"])
    return None


def find_boards(fetcher, name: str, website: str | None = None) -> list[Board]:
    """Looks for a board link on the company's site, then tries its name on every platform.

    A name match is only a guess: "Porter" and "Slice" are also the boards of unrelated firms.
    """
    for path in ("careers", "jobs", "") if website else ():
        try:
            html = fetcher.get(urljoin(website.rstrip("/") + "/", path)).text
        except FetchError:
            continue
        if (link := parse_link(html)) and (board := _probe(fetcher, name, link.platform, link.token, confirmed=True)):
            return [board]
    words = re.findall(r"[a-z0-9]+", name.lower())
    tokens = dict.fromkeys(["".join(words), "-".join(words), *words[:1]]) if words else ()
    tries = (_probe(fetcher, name, platform, token, confirmed=False) for platform in NEEDS_TOKEN for token in tokens)
    return [board for board in tries if board]


def _probe(fetcher, name: str, platform: str, token: str, confirmed: bool) -> Board | None:
    try:
        jobs = ADAPTERS[platform].list_jobs(fetcher, Company(name=name, platform=platform, token=token))
    except FetchError as e:
        if e.status in (400, 404):
            return None
        raise
    if not jobs and not confirmed:
        return None
    example = f"{jobs[0].title} ({jobs[0].location or 'no location'})" if jobs else "no open jobs right now"
    return Board(platform, token, confirmed, len(jobs), example)
