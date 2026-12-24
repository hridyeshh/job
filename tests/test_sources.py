"""Each adapter against a recorded reply from the real API."""

import pytest
from conftest import load

from jobpilot.config import Company
from jobpilot.sources import ADAPTERS
from jobpilot.sources.base import Page, Posting, pay_period, to_text, workplace


def jobs_from(fetcher, platform, **company):
    return ADAPTERS[platform].list_jobs(fetcher, Company(name="X", platform=platform, **{"token": "acme", **company}))


def test_greenhouse(api, fetcher):
    route = api.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").respond(json=load("greenhouse_razorpay"))
    job = jobs_from(fetcher, "greenhouse")[0]
    assert route.calls.last.request.url.params["content"] == "true"
    assert (job.location, job.posted_on) == ("Bengaluru", "2026-11-18")
    assert job.external_id.isdigit() and job.external_id in job.url
    assert job.description.startswith('<div class="content-intro"><p>Razorpay')
    assert (job.salary_min, job.salary_currency, job.workplace) == (None, None, None)


def test_greenhouse_pay_is_in_cents_and_spans_all_ranges(api, fetcher):
    data = load("greenhouse_pinterest")
    first = data["jobs"][0]["pay_input_ranges"][0]
    data["jobs"][0]["pay_input_ranges"] = [
        {**first, "min_cents": 10_000_000, "max_cents": 15_000_000},
        {**first, "min_cents": 9_000_000, "max_cents": 12_000_000},
        {**first, "min_cents": 100, "max_cents": 99_000_000, "currency_type": "CAD"},
    ]
    api.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs").respond(json=data)
    job = jobs_from(fetcher, "greenhouse")[0]
    assert (job.salary_min, job.salary_max, job.salary_currency) == (90_000, 150_000, "USD")
    assert job.salary_period is None  # Greenhouse does not say, so we do not guess


def test_lever(api, fetcher):
    api.get("https://api.lever.co/v0/postings/acme").respond(json=load("lever_meesho"))
    job = jobs_from(fetcher, "lever")[0]
    assert (job.location, job.workplace, job.posted_on) == ("Bangalore, Karnataka", "onsite", "2025-09-15")
    assert job.apply_url == job.url + "/apply"
    assert "<h3>What you will need</h3>" in job.description  # requirements come from "lists"


def test_lever_salary(api, fetcher):
    api.get("https://api.lever.co/v0/postings/acme").respond(json=load("lever_salary"))
    job = jobs_from(fetcher, "lever")[0]
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (85_000, 175_000, "USD", "year")


def test_ashby_skips_unlisted_jobs(api, fetcher):
    data = load("ashby_sarvam")
    data["jobs"][1]["isListed"] = False
    data["jobs"][0]["secondaryLocations"] = [{"location": "Mumbai"}]
    api.get("https://api.ashbyhq.com/posting-api/job-board/acme").respond(json=data)
    (job,) = jobs_from(fetcher, "ashby")
    assert (job.location, job.workplace, job.posted_on) == ("Delhi; Mumbai", "onsite", "2026-04-17")


def test_ashby_salary(api, fetcher):
    api.get("https://api.ashbyhq.com/posting-api/job-board/acme").respond(json=load("ashby_linear"))
    (job,) = jobs_from(fetcher, "ashby")
    assert job.salary_min and job.salary_max > job.salary_min
    assert (job.salary_currency, job.salary_period) == ("USD", "year")


def test_amazon_filters_by_city_and_merges_searches(api, fetcher):
    route = api.get("https://www.amazon.jobs/en/search.json").respond(json=load("amazon_search"))
    jobs = jobs_from(fetcher, "amazon", queries=["backend", "data"], locations=["Bangalore"])
    assert route.call_count == 2 and len(jobs) == 2
    assert route.calls.last.request.url.params.get_list("normalized_city_name[]") == ["Bangalore", "Bengaluru"]
    assert "Bengaluru" in jobs[0].location and jobs[0].posted_on.startswith("2026-")
    assert jobs[0].url == f"https://www.amazon.jobs/en/jobs/{jobs[0].external_id}/" + jobs[0].url.rsplit("/", 1)[1]


@pytest.mark.parametrize(("raw", "expected"), [("OnSite", "onsite"), ("on-site", "onsite"), ("Remote", "remote"), ("unspecified", None), (None, None)])
def test_workplace(raw, expected):
    assert workplace(raw) == expected


@pytest.mark.parametrize(("raw", "expected"), [("1 YEAR", "year"), ("per-hour-wage", "hour"), ("MONTH", "month"), ("bi-weekly", None), ("2 WEEK", None), (None, None)])
def test_pay_period(raw, expected):
    assert pay_period(raw) == expected


def test_zero_pay_means_not_stated():
    job = Posting(external_id="1", title="Dev", salary_min=0, salary_max=0, salary_currency="INR", salary_period="year")
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (None,) * 4


def test_html_becomes_readable_text():
    page = Page("<head><title>Dev &amp; Ops</title><style>x{}</style></head><h2>You</h2><ul><li>Know\n Go</li><li>3+ years</li></ul><script>bad()</script>")
    assert page.title == "Dev & Ops"
    assert page.text == "You\n\n- Know Go\n- 3+ years"
    assert to_text("plain\n\ntext, < 3 years") == "plain\n\ntext, < 3 years"
