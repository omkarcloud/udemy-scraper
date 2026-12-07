"""Offline tests for `website_contacts_crawl_mode` on /udemy/instructors/details
(contact_client.with_crawl_mode + with_website_contacts, as routes.py
registers it). No network: the crawl itself is replaced. Runs in the
service's own tree only: the open-source repo ships without the contact
scraper.

    python -m pytest udemy/test_website_option.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

cc = pytest.importorskip("contact_client")

import cache  # noqa: E402
from udemy import api, parsers, schemas  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def page(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(autouse=True)
def _no_response_cache(monkeypatch):
    monkeypatch.setattr(cache, "storage", lambda: None)


@pytest.fixture
def crawls(monkeypatch):
    """Replaces the crawl: records (website, mode) and answers a small result."""
    seen = []

    def crawl(website, mode="key_pages"):
        seen.append((website, mode))
        return {"domain": website.split("//")[-1], "emails": [{"value": "hello@example.com"}]}

    monkeypatch.setattr(cc, "get_website_contacts", crawl)
    return seen


def impl(monkeypatch, fixture):
    monkeypatch.setattr(api, "fetch_instructor_page", lambda slug: page(fixture))
    return cc.with_website_contacts(api.instructor_details, "udemy", None, after=("social",))


def test_the_route_schema_gains_the_option_off_by_default():
    schema = cc.with_crawl_mode(schemas.InstructorSchema)
    assert schema().load({"instructor": "joseportilla"}) == {"instructor": "joseportilla",
                                                             "website_contacts_crawl_mode": "off"}
    assert "website_contacts_crawl_mode" not in schemas.InstructorSchema().fields


def test_off_returns_the_profile_untouched(monkeypatch, crawls):
    out = impl(monkeypatch, "instructor_joseportilla.html")(instructor="joseportilla",
                                                            website_contacts_crawl_mode="off")
    assert out == parsers.parse_instructor(page("instructor_joseportilla.html"))
    assert "website_contacts" not in out and crawls == []


def test_the_contacts_close_the_profiles_contact_block(monkeypatch, crawls):
    out = impl(monkeypatch, "instructor_joseportilla.html")(instructor="joseportilla",
                                                            website_contacts_crawl_mode="homepage")
    keys = list(out)
    assert keys[-3:] == ["website", "social", "website_contacts"]
    assert out["website_contacts"]["emails"] == [{"value": "hello@example.com"}]
    assert crawls == [("https://www.pieriantraining.com", "homepage")]


def test_an_instructor_without_a_website_gets_a_null_key(monkeypatch, crawls):
    out = impl(monkeypatch, "instructor_pierian.html")(instructor="pierian-training-2",
                                                       website_contacts_crawl_mode="deep")
    assert out["website"] is None and out["website_contacts"] is None and crawls == []
