"""What every job source shares: the Posting model, the Adapter shape and HTML reading."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ..config import Company
from ..fetch import Fetcher


class Posting(BaseModel):
    """One job as its source describes it. None means the source did not say; never guess."""

    model_config = ConfigDict(coerce_numbers_to_str=True, str_strip_whitespace=True)

    external_id: str
    title: str
    location: str | None = None
    workplace: Literal["remote", "hybrid", "onsite"] | None = None
    url: str | None = None
    apply_url: str | None = None
    description: str | None = None  # as the source gives it, usually HTML
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: Literal["year", "month", "week", "day", "hour"] | None = None
    posted_on: str | None = None  # YYYY-MM-DD

    @model_validator(mode="after")
    def _zero_pay_is_unknown(self):
        """Some boards send 0 when they mean "not stated"."""
        self.salary_min, self.salary_max = self.salary_min or None, self.salary_max or None
        if self.salary_min is None and self.salary_max is None:
            self.salary_currency = self.salary_period = None
        return self


@dataclass(frozen=True)
class Adapter:
    list_jobs: Callable[[Fetcher, Company], list[Posting]]
    # False when list_jobs is a search: a job missing from the results may still be open.
    full_board: bool = True
    # True for unofficial endpoints that can change without notice.
    fragile: bool = False


def workplace(value: str | None) -> str | None:
    """'OnSite', 'on-site', 'Remote'... to our three values. Anything else is unknown."""
    word = re.sub(r"[^a-z]", "", (value or "").lower())
    return word if word in ("remote", "hybrid", "onsite") else None


def pay_period(value: str | None) -> str | None:
    """Ashby '1 YEAR', Lever 'per-year-salary', JSON-LD 'YEAR'. Odd ones like 'bi-weekly' stay unknown."""
    match = re.fullmatch(r"(?:1 |per-)?(year|month|week|day|hour)(?:-(?:salary|wage))?", (value or "").lower())
    return match[1] if match else None


def places(*names: str | None) -> str | None:
    return "; ".join(dict.fromkeys(n.strip() for n in names if n and n.strip())) or None


def iso_day(value: str | None) -> str | None:
    """The YYYY-MM-DD part of an ISO timestamp."""
    match = re.match(r"\d{4}-\d{2}-\d{2}", value or "")
    return match[0] if match else None


def to_text(description: str | None) -> str:
    """Job text for reading. Text that was pasted in, not HTML, comes back unchanged."""
    if re.search(r"</?[a-z][a-z0-9]*[\s/>]", description or "", re.I):
        return Page(description).text
    return description or ""


class Page(HTMLParser):
    """The readable text, title and JSON-LD blocks of some HTML."""

    _BREAKS = {"article", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ol", "p", "section", "table", "tr", "ul"}
    _HIDDEN = {"noscript", "script", "style", "svg", "template"}

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.json_ld: list[str] = []
        self._parts: list[str] = []
        self._hidden = 0
        self._inside: str | None = None
        self.feed(html)
        self.close()
        lines = (" ".join(line.split()) for line in "".join(self._parts).split("\n"))
        self.text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    def handle_starttag(self, tag, attrs):
        if tag in self._HIDDEN:
            self._hidden += 1
            if tag == "script" and "ld+json" in (dict(attrs).get("type") or ""):
                self.json_ld.append("")
                self._inside = "json_ld"
        elif tag == "title" and not self._hidden and not self.title:
            self._inside = "title"
        elif tag in self._BREAKS:
            self._parts.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if tag in self._HIDDEN:
            self._hidden = max(0, self._hidden - 1)
            self._inside = None
        elif tag == "title":
            self._inside = None
        elif tag in self._BREAKS - {"br", "li"}:
            self._parts.append("\n")

    def handle_data(self, data):
        if self._inside == "json_ld":
            self.json_ld[-1] += data
        elif self._inside == "title":
            self.title += data
        elif not self._hidden:
            self._parts.append(re.sub(r"\s+", " ", data))
