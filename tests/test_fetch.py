import httpx
import pytest

from jobpilot.fetch import FetchError

URL = "https://site.test/page"


def test_most_specific_robots_rule_wins(api, fetcher):
    api["robots"].respond(text="User-agent: *\nDisallow: /\nAllow: /api/apply")
    api.get("https://site.test/api/apply/jobs").respond(text="ok")
    blocked = api.get(URL)
    assert fetcher.get("https://site.test/api/apply/jobs").text == "ok"
    with pytest.raises(FetchError, match="robots.txt does not allow"):
        fetcher.get(URL)
    assert not blocked.called


def test_robots_401_means_no_rules(api, fetcher):
    api["robots"].respond(401)
    api.get(URL).respond(text="ok")
    assert fetcher.get(URL).text == "ok"


def test_robots_server_error_means_stay_away(api, fetcher):
    api["robots"].respond(500)
    page = api.get(URL)
    with pytest.raises(FetchError, match="robots.txt"):
        fetcher.get(URL)
    assert not page.called


def test_retries_with_backoff_then_succeeds(api, fetcher, sleeps):
    route = api.get(URL).mock(side_effect=[httpx.Response(503), httpx.ConnectTimeout("slow"), httpx.Response(200, text="ok")])
    assert fetcher.get(URL).text == "ok"
    assert route.call_count == 3
    assert [w for w in sleeps if 1 <= w < 2] and [w for w in sleeps if 2 <= w < 3]


def test_honours_retry_after(api, fetcher, sleeps):
    api.get(URL).mock(side_effect=[httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200)])
    fetcher.get(URL)
    assert 7 in sleeps


def test_gives_up_with_the_reason(api, fetcher):
    route = api.get(URL).respond(500)
    with pytest.raises(FetchError, match="gave up after 3 tries: HTTP 500"):
        fetcher.get(URL)
    assert route.call_count == 3


def test_404_is_not_retried(api, fetcher):
    route = api.get(URL).respond(404)
    with pytest.raises(FetchError) as caught:
        fetcher.get(URL)
    assert (route.call_count, caught.value.status) == (1, 404)


def test_crawl_delay_spaces_requests_to_one_host(api, fetcher, sleeps):
    api["robots"].respond(text="User-agent: *\nCrawl-delay: 5")
    api.get(URL).respond(200)
    fetcher.get(URL)
    sleeps.clear()
    fetcher.get(URL)
    assert 4 < max(sleeps) <= 10


def test_bad_links_and_bad_json_are_clear_errors(api, fetcher):
    for bad in ("jobs.lever.co/acme", "file:///etc/passwd", "https://"):
        with pytest.raises(FetchError, match="not a valid link"):
            fetcher.get(bad)
    api.get(URL).respond(text="<html>")
    with pytest.raises(FetchError, match="not JSON"):
        fetcher.get_json(URL)
