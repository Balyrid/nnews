import httpx
import pytest
import respx

from app.http import FetchError, PoliteClient, RobotsDisallowed
from tests.conftest import fixture_bytes


def make(**kw):
    sleeps = []
    c = PoliteClient("ua", min_delay=0, backoff=1, sleep=sleeps.append, **kw)
    return c, sleeps


@respx.mock
def test_robots_disallow_respected():
    respx.get("https://www.bloomberght.com/robots.txt").mock(
        return_value=httpx.Response(200, content=fixture_bytes("bloomberght_robots.txt")))
    c, _ = make()
    assert c.allowed("https://www.bloomberght.com/rss")
    assert not c.allowed("https://www.bloomberght.com/most-read-news")
    with pytest.raises(RobotsDisallowed):
        c.get("https://www.bloomberght.com/most-read-news")


@respx.mock
def test_robots_cloudflare_page_treated_as_unknown():
    respx.get("https://cf.example/robots.txt").mock(
        return_value=httpx.Response(403, text="<!DOCTYPE html><html><title>Just a moment...</title>"))
    respx.get("https://cf.example/rss").mock(return_value=httpx.Response(200, text="ok"))
    c, _ = make()
    assert c.get("https://cf.example/rss").text == "ok"


@respx.mock
def test_retries_on_503_then_succeeds():
    route = respx.get("https://e.example/x").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, text="ok")])
    c, sleeps = make(retries=2, respect_robots=False)
    assert c.get("https://e.example/x").text == "ok"
    assert route.call_count == 2 and sleeps


@respx.mock
def test_gives_up_after_retries():
    respx.get("https://e.example/x").mock(return_value=httpx.Response(502))
    c, _ = make(retries=1, respect_robots=False)
    with pytest.raises(FetchError):
        c.get("https://e.example/x")


@respx.mock
def test_network_error_becomes_fetch_error():
    respx.get("https://e.example/x").mock(side_effect=httpx.ConnectError("boom"))
    c, _ = make(retries=1, respect_robots=False)
    with pytest.raises(FetchError):
        c.get("https://e.example/x")


def test_min_delay_between_same_host_requests():
    t = [100.0]
    sleeps = []
    c = PoliteClient("ua", min_delay=2.0, respect_robots=False, sleep=sleeps.append, clock=lambda: t[0])
    c._wait_for_host("https://a.example/1")
    c._wait_for_host("https://a.example/2")
    c._wait_for_host("https://b.example/1")
    assert sleeps == [2.0]
