"""Jobs you bring in yourself: a link to any job page, or pasted job text."""

import hashlib
import json
import re
from collections.abc import Iterator
from html import unescape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .. import JobPilotError
from .base import Page, Posting, iso_day, pay_period, places

MIN_TEXT = 400  # a page with less text than this is built by JavaScript, or is not a job
_TRACKING = re.compile(r"utm_|gh_src$|lever-(?:source|origin)$")


def clean_url(url: str) -> str:
    """Drops tracking parameters, so the same job pasted twice is recognised."""
    parts = urlsplit(url.strip())
    query = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(k, v) for k, v in query if not _TRACKING.match(k)]
    return url.strip() if kept == query else urlunsplit(parts._replace(query=urlencode(kept)))


def from_text(text: str, title: str | None, url: str | None = None) -> Posting:
    if not text.strip():
        raise JobPilotError("The job text is empty.")
    if not title:
        raise JobPilotError("Add the job title with --title.")
    return Posting(external_id=_id(url or text.strip()), title=title, url=url, apply_url=url, description=text)


def from_url(fetcher, url: str, title: str | None = None) -> tuple[Posting, str | None]:
    """Reads any job page. Returns the posting, and the company if the page names it."""
    page = Page(fetcher.get(url).text)
    for job in _structured_jobs(page.json_ld):
        try:
            return _from_structured(job, url, title)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue  # malformed markup: fall back to the visible text
    title = title or re.split(r"\s+[|—–]\s+", page.title.strip())[0]
    if len(page.text) < MIN_TEXT or not title:
        raise JobPilotError(
            "Could not read a job from that page; it is probably built by JavaScript. "
            "Copy the job text, then run: pbpaste | jobpilot add URL --text - --title TITLE --company COMPANY"
        )
    return Posting(external_id=_id(url), title=title, url=url, apply_url=url, description=page.text), None


def _id(text: str) -> str:
    return "manual-" + hashlib.sha256(text.encode()).hexdigest()[:12]


def _structured_jobs(blocks: list[str]) -> Iterator[dict]:
    """schema.org JobPosting objects, which many career sites embed for Google's job search."""
    for block in blocks:
        try:
            data = json.loads(block, strict=False)  # real pages put raw line breaks inside strings
        except ValueError:
            continue
        nodes = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for node in nodes:
            if isinstance(node, dict) and "JobPosting" in (node.get("@type") or ""):
                yield node


def _from_structured(job: dict, url: str, title: str | None) -> tuple[Posting, str | None]:
    company = job.get("hiringOrganization")
    spots = job.get("jobLocation") or []
    pay = job.get("baseSalary") or {}
    amount = pay.get("value")
    amount = amount if isinstance(amount, dict) else {"value": amount}
    description = job.get("description") or ""
    posting = Posting(
        external_id=_id(url),
        title=title or unescape(job["title"]),
        location=places(*map(_place, spots if isinstance(spots, list) else [spots])),
        workplace="remote" if job.get("jobLocationType") == "TELECOMMUTE" else None,
        url=url,
        apply_url=url,
        description=(unescape(description) if "&lt;" in description else description) or None,
        salary_min=amount.get("minValue") or amount.get("value"),
        salary_max=amount.get("maxValue") or amount.get("value"),
        salary_currency=pay.get("currency"),
        salary_period=pay_period(amount.get("unitText")),
        posted_on=iso_day(job.get("datePosted")),
    )
    return posting, company.get("name") if isinstance(company, dict) else company


def _place(spot: dict | str) -> str | None:
    address = spot.get("address") if isinstance(spot, dict) else spot
    if not isinstance(address, dict):
        return address
    country = address.get("addressCountry")
    country = country.get("name") if isinstance(country, dict) else country
    return ", ".join(p for p in (address.get("addressLocality"), address.get("addressRegion"), country) if p)
