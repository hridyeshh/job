import pytest
from conftest import load

from jobpilot.sources.detect import BoardLink, find_boards, parse_link

ID = "7d9af9b5-c1c7-48ec-bbb5-9b25e49f6596"


@pytest.mark.parametrize(("link", "expected"), [
    ("https://job-boards.greenhouse.io/razorpay/jobs/123?x=1", ("greenhouse", "razorpay", "123")),
    ("https://job-boards.eu.greenhouse.io/groww", ("greenhouse", "groww", None)),
    ("https://boards.greenhouse.io/embed/job_app?for=pinterest&token=99", ("greenhouse", "pinterest", "99")),
    ('<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>', ("greenhouse", "acme", None)),
    (f"https://jobs.lever.co/meesho/{ID}/apply", ("lever", "meesho", ID)),
    (f"https://jobs.ashbyhq.com/Acme%20Labs/{ID}/application", ("ashby", "Acme Labs", ID)),
])
def test_parse_link(link, expected):
    assert parse_link(link) == BoardLink(*expected)


def test_other_links_are_not_boards():
    assert parse_link("https://www.google.com/about/careers/applications/jobs/results/1") is None


def test_link_on_the_company_site_is_confirmed(api, fetcher):
    api.get("https://acme.test/careers").respond(html='<a href="https://jobs.lever.co/acme-hq">Jobs</a>')
    api.get("https://api.lever.co/v0/postings/acme-hq").respond(json=load("lever_meesho"))
    (board,) = find_boards(fetcher, "Acme", "https://acme.test")
    assert (board.platform, board.token, board.confirmed, board.jobs) == ("lever", "acme-hq", True, 2)


def test_name_match_is_only_a_guess(api, fetcher):
    api.get("https://api.ashbyhq.com/posting-api/job-board/sarvam").respond(json=load("ashby_sarvam"))
    api.route().respond(404)
    (board,) = find_boards(fetcher, "Sarvam AI")
    assert (board.platform, board.token, board.confirmed) == ("ashby", "sarvam", False)
