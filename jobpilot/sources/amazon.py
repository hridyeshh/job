"""amazon.jobs search. Unofficial: this is the site's own search endpoint, so it can change without notice."""

from datetime import datetime

from ..places import city_names
from .base import Adapter, Posting

SITE = "https://www.amazon.jobs"


def list_jobs(fetcher, company):
    # normalized_city_name[] is the filter that works; the endpoint ignores loc_query on its own.
    cities = sorted({name.title() for city in company.locations for name in city_names(city)})
    found: dict[str, Posting] = {}
    for query in company.queries or [""]:
        # ponytail: newest 100 matches per search. Page with "offset" if older ones matter.
        params = {"base_query": query, "normalized_city_name[]": cities, "sort": "recent", "result_limit": 100}
        data = fetcher.get_json(f"{SITE}/en/search.json", params)
        found |= {p.external_id: p for p in map(_posting, data["jobs"])}
    return list(found.values())


def _posting(job: dict) -> Posting:
    sections = {
        "Description": job.get("description"),
        "Basic qualifications": job.get("basic_qualifications"),
        "Preferred qualifications": job.get("preferred_qualifications"),
    }
    posted = job.get("posted_date")
    return Posting(
        external_id=job["id_icims"],
        title=job["title"],
        location=job.get("normalized_location") or job.get("location"),
        url=SITE + job["job_path"],
        apply_url=job.get("url_next_step"),
        description="\n".join(f"<h3>{name}</h3><p>{text}</p>" for name, text in sections.items() if text) or None,
        posted_on=datetime.strptime(posted, "%B %d, %Y").date().isoformat() if posted else None,
    )


ADAPTER = Adapter(list_jobs, full_board=False, fragile=True)
