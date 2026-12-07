"""Offline tests for the Udemy transport: how an answer is read into the
error taxonomy, what a call sends, and which exit a session rides. No
network: the session is a fake.

    python -m pytest udemy/test_fetch.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from scraper_utils.testing import hosted_only  # noqa: E402
from udemy import fetch, queries  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self.text = body if isinstance(body, str) else json.dumps(body if body is not None else {})
        self.headers = headers or {}


class Cookies(dict):
    pass


class Session:
    """Answers the queued responses in order and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.cookies = Cookies(ud_locale="fr_FR")
        self.closed = False

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        answer = self.responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def close(self):
        self.closed = True


@pytest.fixture
def session(monkeypatch):
    """Installs the sessions a test hands in, one per new session asked."""
    made = []

    def install(*sessions):
        queue = list(sessions)
        monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate=None: (
            made.append((exit, impersonate)), queue.pop(0))[1])
        return made

    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    monkeypatch.setattr(fetch, "_local", fetch.threading.local())
    return install


def challenge():
    with open(os.path.join(FIXTURES, "refused.html"), encoding="utf-8") as f:
        return Response(403, f.read(), {"cf-mitigated": "challenge", "content-type": "text/html"})


# ---- what a call sends ---------------------------------------------------------------

def test_graphql_call(session):
    sess = Session(Response(200, {"data": {"course": {"id": "1"}}}))
    made = session(sess)
    assert fetch.fetch_course(1) == {"id": "1"}
    assert made == [(config.UDEMY_EXIT, "safari17_0")]
    method, url, kwargs = sess.requests[0]
    assert (method, url) == ("POST", "https://www.udemy.com/api/2024-01/graphql/")
    body = json.loads(kwargs["data"])
    assert body == {"query": queries.COURSE, "variables": {"id": "1"}}
    assert kwargs["headers"]["cookie"] == "ud_locale=en_US"
    assert kwargs["headers"]["content-type"] == "application/json"
    assert not any(name.lower() == "accept-language" for name in kwargs["headers"])   # the exit's own
    assert sess.cookies == {}                # what the site set is never sent back


def test_search_call_pages_from_zero(session):
    sess = Session(Response(200, {"data": {"courseSearch": {"results": [], "count": 0}}}))
    session(sess)
    fetch.fetch_search("python", 3, "TIME", {"price": ["FREE"]}, "USER_QUERY")
    variables = json.loads(sess.requests[0][2]["data"])["variables"]
    assert variables == {"queryString": "python", "page": 2, "pageSize": 50, "sortOrder": "TIME",
                         "filters": {"price": ["FREE"]}, "context": {"triggerType": "USER_QUERY"}}


def test_pricing_call_names_the_country_and_splits_at_fifty(session, monkeypatch):
    ids = [str(n) for n in range(1, 61)]
    first = Session(Response(200, {"courses": {"1": {"price": {"amount": 9.99}}}}),
                    Response(200, {"courses": {"51": {"price": {"amount": 1}}}}))
    session(first)
    monkeypatch.setattr(fetch, "side_by_side", lambda fns: [fn() for fn in fns])   # one thread: one fake session
    prices = fetch.fetch_prices(ids, "GB")
    assert set(prices) == {"1", "51"}
    params = [request[2]["params"] for request in first.requests]
    assert [len(p["course_ids"].split(",")) for p in params] == [50, 10]
    assert all(p["country"] == "GB" for p in params)
    assert first.requests[0][1] == "https://www.udemy.com/api-2.0/pricing/"
    assert fetch.fetch_prices([], "GB") == {}


def test_reviews_call(session, monkeypatch):
    sess = Session(Response(200, {"count": 0, "results": []}), Response(200, {"count": 0, "results": []}))
    session(sess)
    fetch.fetch_reviews("1565838", 2, "-created", rating=4, words="great")
    params = sess.requests[0][2]["params"]
    assert sess.requests[0][1] == "https://www.udemy.com/api-2.0/courses/1565838/reviews/"
    assert (params["page"], params["page_size"], params["ordering"], params["rating"], params["search"]) == \
        (2, 100, "-created", 4, "great")
    assert params["fields[user]"] == "@min,image_50x50,public_display_name"
    monkeypatch.setattr(config, "UDEMY_REVIEWER_IDENTITY", True)
    fetch.fetch_reviews("1565838", 1, "-created")
    params = sess.requests[1][2]["params"]
    assert params["fields[user]"].endswith(",url,job_title") and "rating" not in params and "search" not in params


# ---- reading an answer ---------------------------------------------------------------

def test_unknown_course_is_none(session):
    session(Session(Response(200, {"data": {"course": None}})))
    assert fetch.fetch_course("99999999999") is None


def test_an_id_the_site_cannot_read_is_none_too(session):
    body = {"errors": [{"message": "Could not fetch course", "extensions": {"code": "BAD_USER_INPUT"}}],
            "data": {"course": None}}
    session(Session(Response(200, body)))
    assert fetch.fetch_course("0") is None


def test_a_rejected_value_is_a_bad_request_and_is_not_retried(session):
    body = {"errors": [{"message": 'Value "XX" does not exist in "LanguageCode" enum.',
                        "extensions": {"code": "BAD_USER_INPUT"}}]}
    sess = Session(Response(400, body))
    session(sess)
    with pytest.raises(fetch.UdemyBadRequest, match="LanguageCode"):
        fetch.fetch_search("python", 1, "RELEVANCE", {"language": ["XX"]}, "USER_QUERY")
    assert len(sess.requests) == 1


def test_a_field_that_now_needs_sign_in_is_an_upstream_error(session, monkeypatch):
    monkeypatch.setattr(config, "MAX_RETRIES", 1)
    body = {"errors": [{"message": "Scope 'course:read' is required", "extensions": {"code": "UNAUTHENTICATED"}}],
            "data": {"course": None}}
    session(Session(Response(200, body)))
    with pytest.raises(fetch.UdemyUpstreamError, match="UNAUTHENTICATED"):
        fetch.fetch_course("1")


def test_the_bot_check_is_blocked_and_the_retry_rides_a_new_session(session):
    refused, fresh = Session(challenge()), Session(Response(200, {"data": {"topic": {"id": "7380"}}}))
    made = session(refused, fresh)
    assert fetch.fetch_topic("7380") == {"id": "7380"}
    assert refused.closed and len(made) == 2


@hosted_only
def test_a_refused_thread_rides_the_fallback_exit(session, monkeypatch):
    monkeypatch.setattr(config, "UDEMY_EXIT", "direct")
    monkeypatch.setattr(config, "UDEMY_FALLBACK_EXIT", "datacenter:isp")
    made = session(Session(challenge()), Session(Response(200, {"data": {"topic": None}})))
    assert fetch.fetch_topic("1") is None
    assert [exit for exit, _ in made] == ["direct", "datacenter:isp"]
    monkeypatch.setattr(config, "UDEMY_FALLBACK_EXIT", None)
    fetch._local.hold_until = 0
    assert fetch._exit() == "direct"


def test_blocked_every_time_surfaces_as_blocked(session, monkeypatch):
    monkeypatch.setattr(config, "MAX_RETRIES", 2)
    session(Session(challenge()), Session(Response(429, "slow down")))
    with pytest.raises(fetch.UdemyBlocked):
        fetch.fetch_nav_list()


def test_transport_failure_and_5xx_are_retried(session):
    sess = Session(RuntimeError("connection reset"))
    again = Session(Response(502, "bad gateway"))
    last = Session(Response(200, {"results": [{"id": 1}]}))
    session(sess, again, last)
    assert fetch.fetch_subcategory_topics(8) == [{"id": 1}]


def test_json_api_404_and_400(session):
    session(Session(Response(404, {"detail": "Resource not found."})))
    with pytest.raises(fetch.UdemyNotFound):
        fetch.fetch_reviews("99999999999", 1, "-created")
    session(Session(Response(400, {"non_field_errors": ["Ensure number of course ids is less than 50."]})))
    with pytest.raises(fetch.UdemyBadRequest, match="less than 50"):
        fetch._pricing(["1"], "US")


def test_instructor_courses_past_the_end_is_not_an_unknown_instructor(session):
    session(Session(Response(404, {"detail": "Invalid page."})))
    assert fetch.fetch_instructor_course_ids("9685726", 9, "").get("past_the_end") is True
    session(Session(Response(404, {"detail": "Resource not found."})))
    with pytest.raises(fetch.UdemyNotFound):
        fetch.fetch_instructor_course_ids("99999999999", 1, "")


def test_pages(session):
    sess = Session(Response(200, "<html>profile</html>"))
    session(sess)
    assert fetch.fetch_instructor_page("joseportilla") == "<html>profile</html>"
    assert sess.requests[0][1] == "https://www.udemy.com/user/joseportilla/"
    assert sess.requests[0][2]["headers"]["cookie"] == "ud_locale=en_US"
    session(Session(Response(404, "<html>home</html>")))
    assert fetch.fetch_instructor_page("nobody") is None
    session(Session(Response(301, "", {"location": "https://www.udemy.com/"})))
    assert fetch.fetch_topic_page("gone") is None
