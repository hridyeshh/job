import json

import pytest
from conftest import load

from jobpilot import JobPilotError, db, pipeline
from jobpilot.config import Company, Config

ACME = Company(name="Acme", platform="lever", token="acme")
BOARD = "https://api.lever.co/v0/postings/acme"
ID = "7d9af9b5-c1c7-48ec-bbb5-9b25e49f6596"
OTHER = "00000000-c1c7-48ec-bbb5-9b25e49f6596"


def lever(job_id):
    url = f"https://jobs.lever.co/acme/{job_id}"
    return {"id": job_id, "text": "Engineer", "hostedUrl": url, "applyUrl": url + "/apply", "description": "<p>Hi</p>"}


def scan(conn, fetcher, *companies):
    return {r.company: r for r in pipeline.scan(conn, fetcher, list(companies))}


def test_second_scan_finds_nothing_new_and_closes_what_is_gone(api, conn, fetcher):
    api.get(BOARD).respond(json=[lever(ID), lever(OTHER)])
    first = scan(conn, fetcher, ACME)["Acme"]
    assert (first.found, first.new, first.closed) == (2, 2, 0)
    api.get(BOARD).respond(json=[lever(ID)])
    second = scan(conn, fetcher, ACME)["Acme"]
    assert (second.found, second.new, second.closed) == (1, 0, 1)


def test_one_broken_source_does_not_stop_the_others(api, conn, fetcher):
    api.get(BOARD).respond(json=[lever(ID)])
    api.get("https://api.lever.co/v0/postings/gone").respond(404)
    api.get("https://www.amazon.jobs/en/search.json").respond(json={"changed": True})
    results = scan(conn, fetcher, ACME, Company(name="Gone", platform="lever", token="gone"), Company(name="Amazon", platform="amazon"), Company(name="Google"))
    assert results["Acme"].new == 1
    assert "HTTP 404" in results["Gone"].error
    assert "unexpected reply" in results["Amazon"].error and "unofficial" in results["Amazon"].error
    assert "Google" not in results  # manual companies have no board
    assert len(db.find_jobs(conn)) == 1


def test_a_failed_scan_closes_nothing(api, conn, fetcher):
    api.get(BOARD).respond(json=[lever(ID)])
    scan(conn, fetcher, ACME)
    api.get(BOARD).respond(500)
    assert scan(conn, fetcher, ACME)["Acme"].error
    assert len(db.find_jobs(conn)) == 1


def test_search_sources_never_close_jobs(api, conn, fetcher):
    amazon = Company(name="Amazon", platform="amazon")
    data = load("amazon_search")
    api.get("https://www.amazon.jobs/en/search.json").respond(json=data)
    scan(conn, fetcher, amazon)
    api.get("https://www.amazon.jobs/en/search.json").respond(json={**data, "jobs": []})
    assert scan(conn, fetcher, amazon)["Amazon"].closed == 0


def test_pasted_board_link_is_the_same_job_a_scan_finds(api, conn, fetcher):
    cfg = Config(companies=[ACME])
    api.get(BOARD).respond(json=[lever(ID)])
    job, is_new = pipeline.add(conn, fetcher, cfg, f"https://jobs.lever.co/acme/{ID}?utm_source=x")
    assert (job["company"], job["platform"], is_new) == ("Acme", "lever", True)
    assert scan(conn, fetcher, ACME)["Acme"].new == 0
    again, is_new = pipeline.add(conn, fetcher, cfg, f"https://jobs.lever.co/acme/{ID}/apply")
    assert (again["id"], is_new) == (job["id"], False)
    with pytest.raises(JobPilotError, match="no longer lists"):
        pipeline.add(conn, fetcher, cfg, f"https://jobs.lever.co/acme/{OTHER}")


def test_page_with_structured_data(api, conn, fetcher):
    data = {"@graph": [{"@type": "Organization"}, {
        "@type": "JobPosting", "title": "Dev &amp; Ops", "description": "&lt;p&gt;Run\nthings&lt;/p&gt;", "datePosted": "2026-12-01T10:00",
        "hiringOrganization": {"name": "Netflix"}, "jobLocation": {"address": {"addressLocality": "Mumbai", "addressCountry": {"name": "India"}}},
        "baseSalary": {"currency": "INR", "value": {"minValue": "3000000", "maxValue": 4500000, "unitText": "YEAR"}}}]}
    api.get("https://jobs.test/1").respond(html=f'<script type="application/ld+json">{json.dumps(data)}</script>')
    job, _ = pipeline.add(conn, fetcher, Config(), "https://jobs.test/1")
    assert (job["company"], job["title"], job["location"], job["posted_on"]) == ("Netflix", "Dev & Ops", "Mumbai, India", "2026-12-01")
    assert (job["salary_min"], job["salary_max"], job["salary_period"], job["platform"]) == (3_000_000, 4_500_000, "year", "manual")
    assert job["description"].startswith("<p>Run")


def test_plain_page_uses_visible_text_and_the_configured_site(api, conn, fetcher):
    cfg = Config(companies=[Company(name="Google", website="https://www.google.com/careers")])
    url = "https://careers.google.com/jobs/1"
    broken = '<script type="application/ld+json">{"@type": "JobPosting"}</script>'  # no title: ignored, not fatal
    api.get(url).respond(html=f"<title>Engineer, Cloud - India — Google Careers</title>{broken}<p>{'Build things. ' * 50}</p>")
    job, _ = pipeline.add(conn, fetcher, cfg, url)
    assert (job["company"], job["title"]) == ("Google", "Engineer, Cloud - India")


def test_javascript_page_asks_for_the_text(api, conn, fetcher):
    url = "https://jobs.test/spa"
    api.get(url).respond(html="<title>Careers</title><div id=root></div>")
    with pytest.raises(JobPilotError, match="--text"):
        pipeline.add(conn, fetcher, Config(), url)
    job, is_new = pipeline.add(conn, fetcher, Config(), url, text="Line 1\nLine 2", company="Acme", title="Dev")
    assert is_new and (job["url"], job["description"]) == (url, "Line 1\nLine 2")


def test_add_says_what_is_missing(conn, fetcher):
    for kwargs, message in (({}, "Give a job link"), ({"text": " "}, "empty"), ({"text": "x"}, "--title"), ({"text": "x", "title": "Dev"}, "--company")):
        with pytest.raises(JobPilotError, match=message):
            pipeline.add(conn, fetcher, Config(), **kwargs)
