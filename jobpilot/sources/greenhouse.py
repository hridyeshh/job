"""Greenhouse Job Board API: public and documented. One request returns the whole board."""

from html import unescape

from .base import Adapter, Posting, iso_day

API = "https://boards-api.greenhouse.io/v1/boards/{}/jobs"


def list_jobs(fetcher, company):
    data = fetcher.get_json(API.format(company.token), {"content": "true", "pay_transparency": "true"})
    return [_posting(job) for job in data["jobs"]]


def _posting(job: dict) -> Posting:
    # A job can list one pay range per region. Report the overall span in the first range's currency.
    ranges = job.get("pay_input_ranges") or []
    currency = ranges[0]["currency_type"] if ranges else None
    ranges = [r for r in ranges if r["currency_type"] == currency]
    lows = [r["min_cents"] / 100 for r in ranges if r.get("min_cents")]
    highs = [r["max_cents"] / 100 for r in ranges if r.get("max_cents")]
    return Posting(
        external_id=job["id"],
        title=job["title"],
        location=(job.get("location") or {}).get("name"),
        url=job["absolute_url"],
        apply_url=job["absolute_url"],
        description=unescape(job.get("content") or "") or None,  # the API escapes its HTML once
        salary_min=min(lows, default=None),
        salary_max=max(highs, default=None),
        salary_currency=currency,  # the API gives no pay period, so that stays unknown
        posted_on=iso_day(job.get("first_published")),
    )


ADAPTER = Adapter(list_jobs)
