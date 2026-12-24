"""Lever Postings API: public and documented. One request returns the whole board."""

from datetime import UTC, datetime
from html import escape

from .base import Adapter, Posting, pay_period, places, workplace

API = "https://api.lever.co/v0/postings/{}"


def list_jobs(fetcher, company):
    return [_posting(job) for job in fetcher.get_json(API.format(company.token), {"mode": "json"})]


def _posting(job: dict) -> Posting:
    about = job.get("categories") or {}
    pay = job.get("salaryRange") or {}
    # Requirements live in "lists", separate from the description.
    sections = [f"<h3>{escape(s['text'])}</h3><ul>{s['content']}</ul>" for s in job.get("lists") or []]
    created = job.get("createdAt")
    return Posting(
        external_id=job["id"],
        title=job["text"],
        location=places(*(about.get("allLocations") or [about.get("location")])),
        workplace=workplace(job.get("workplaceType")),
        url=job["hostedUrl"],
        apply_url=job["applyUrl"],
        description="\n".join([job.get("description") or "", *sections, job.get("additional") or ""]).strip() or None,
        salary_min=pay.get("min"),
        salary_max=pay.get("max"),
        salary_currency=pay.get("currency"),
        salary_period=pay_period(pay.get("interval")),
        posted_on=datetime.fromtimestamp(created / 1000, UTC).date().isoformat() if created else None,
    )


ADAPTER = Adapter(list_jobs)
