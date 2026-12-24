"""Ashby Job Posting API: public and documented. One request returns the whole board."""

from .base import Adapter, Posting, iso_day, pay_period, places, workplace

API = "https://api.ashbyhq.com/posting-api/job-board/{}"


def list_jobs(fetcher, company):
    data = fetcher.get_json(API.format(company.token), {"includeCompensation": "true"})
    return [_posting(job) for job in data["jobs"] if job.get("isListed", True)]


def _posting(job: dict) -> Posting:
    parts = (job.get("compensation") or {}).get("summaryComponents") or []
    pay = next((p for p in parts if p.get("compensationType") == "Salary"), {})
    return Posting(
        external_id=job["id"],
        title=job["title"],
        location=places(job.get("location"), *(s.get("location") for s in job.get("secondaryLocations") or [])),
        workplace=workplace(job.get("workplaceType")) or ("remote" if job.get("isRemote") else None),
        url=job["jobUrl"],
        apply_url=job["applyUrl"],
        description=job.get("descriptionHtml"),
        salary_min=pay.get("minValue"),
        salary_max=pay.get("maxValue"),
        salary_currency=pay.get("currencyCode"),
        salary_period=pay_period(pay.get("interval")),
        posted_on=iso_day(job.get("publishedAt")),
    )


ADAPTER = Adapter(list_jobs)
