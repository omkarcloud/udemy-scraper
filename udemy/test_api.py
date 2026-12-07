"""Offline tests for the /udemy/* endpoint functions: how the calls of one
answer fit together. No network: fetch.py's functions are replaced with the
captured fixtures.

    python -m pytest udemy/test_api.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cache  # noqa: E402
import config  # noqa: E402
from udemy import api, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# Only the service's cache.py keeps answers in a database behind storage(); the
# open-source kit ships a stand-in that keeps them in memory, without one.
HOSTED_CACHE = hasattr(cache, "storage")


def fx(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read() if name.endswith(".html") else json.load(f)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No response cache, no memo, calls on the caller's thread, and a
    category menu from the fixture. Returns the list every replaced call
    is recorded in."""
    calls = []
    monkeypatch.setattr(cache, "storage", lambda: None, raising=False)
    monkeypatch.setattr(config, "CACHE_ENABLED", False, raising=False)
    monkeypatch.setattr(api, "_memo", {})
    monkeypatch.setattr(api, "side_by_side", lambda fns: [fn() for fn in fns])
    monkeypatch.setattr(api, "fetch_nav_list", lambda: fx("nav_list.json"))

    def prices(ids, country):
        calls.append(("prices", [str(i) for i in ids], country))
        known = {**fx("prices_us.json"), "567828": fx("prices_in.json")["567828"]}
        return {str(i): known[str(i)] for i in ids if str(i) in known}

    monkeypatch.setattr(api, "fetch_prices", prices)
    return calls


def search_data(**over):
    data = {"query": "python", "sort_by": "RELEVANCE", "topic": None, "price": None, "level": None, "language": None,
            "min_rating": None, "duration": None, "subtitles": None, "features": None, "certification_prep": None,
            "practice_tests_only": None, "country": "US", "page": 1}
    return {**data, **over}


# ---- courses/search, courses/list ----------------------------------------------------

def test_search_page_is_one_search_call_plus_one_pricing_call(monkeypatch, offline):
    seen = []
    monkeypatch.setattr(api, "fetch_search", lambda *args: (seen.append(args), fx("search_python.json"))[1])
    out = api.courses_search(**search_data(page=3, sort_by="TIME", country="GB"))
    assert list(out) == ["query", "sort_by", "results", "filters", "is_truncated", "pagination"]
    assert seen == [("python", 3, "TIME", {}, "USER_QUERY")]
    assert offline == [("prices", [str(row["id"]) for row in out["results"]], "GB")]
    assert out["sort_by"] == "newest" and len(out["results"]) == 6
    assert out["results"][0]["price_country"] == "GB" and out["results"][0]["price"] is not None
    assert out["results"][0]["category"]["id"] == 288
    assert out["is_truncated"] is True
    assert out["pagination"] == {"page": 3, "items_per_page": 50, "total_pages": 200, "total_count": 10000}


def test_search_filters_reach_the_site_under_its_own_names(monkeypatch):
    seen = []
    monkeypatch.setattr(api, "fetch_search", lambda *args: (seen.append(args), fx("search_nothing.json"))[1])
    monkeypatch.setattr(api, "fetch_topic", lambda topic_id: fx("topic_7380.json"))
    out = api.courses_search(**search_data(
        topic="7380", price="FREE", level=["BEGINNER"], language=["EN", "ES"], min_rating=4.5, duration=["SHORT"],
        subtitles=["DE"], features=["mustHaveQuiz"], certification_prep=True, practice_tests_only=True))
    assert seen[0][3] == {
        "price": ["FREE"], "level": ["BEGINNER"], "language": ["EN", "ES"], "videoLength": ["SHORT"],
        "closedCaptionLanguage": ["DE"], "minAverageRating": 4.5, "mustHaveQuiz": True, "isCertificationPrep": True,
        "showPracticeTestCoursesOnly": True, "topicIds": ["7380"]}
    assert out["results"] == [] and out["is_truncated"] is False
    assert out["pagination"] == {"page": 1, "items_per_page": 50, "total_pages": 0, "total_count": 0}


def test_a_language_the_site_does_not_list_is_said_plainly(monkeypatch):
    def refuse(*args):
        raise api.UdemyBadRequest('Variable "$filters" got invalid value "XX" at "filters.language[0]"; '
                                  'Value "XX" does not exist in "LanguageCode" enum.')
    monkeypatch.setattr(api, "fetch_search", refuse)
    with pytest.raises(api.UdemyBadRequest, match="^language: Udemy lists no such language among: xx"):
        api.courses_search(**search_data(language=["XX"]))


def list_data(**over):
    data = search_data(sort_by="REVIEWS", category=None, subcategory=None)
    data.pop("query")
    return {**data, **over}


def test_list_by_category_subcategory_and_topic(monkeypatch):
    seen = []
    monkeypatch.setattr(api, "fetch_search", lambda *args: (seen.append(args), fx("list_subcategory_8_free.json"))[1])
    monkeypatch.setattr(api, "fetch_topic_search", lambda words: fx("topic_search_python.json"))
    out = api.courses_list(**list_data(category="development"))
    assert seen[-1] == (None, 1, "REVIEWS", {"pageId": "288"}, "BROWSE_CATEGORY")
    assert list(out) == ["category", "subcategory", "topic", "sort_by", "results", "filters", "is_truncated",
                         "pagination"]
    assert out["category"] == {"id": 288, "name": "Development", "slug": "development",
                               "link": "https://www.udemy.com/courses/development"}
    assert out["subcategory"] is None and out["topic"] is None and out["sort_by"] == "most_reviewed"

    out = api.courses_list(**list_data(subcategory="development/web-development", price="FREE"))
    assert seen[-1] == (None, 1, "REVIEWS", {"price": ["FREE"], "pageId": "8"}, "BROWSE_SUBCATEGORY")
    assert out["category"]["id"] == 288 and out["subcategory"]["id"] == 8

    out = api.courses_list(**list_data(topic="python"))
    assert seen[-1] == (None, 1, "REVIEWS", {"pageId": "7380"}, "BROWSE_TOPIC")
    assert out["topic"]["name"] == "Python" and out["category"] is None


def test_a_subcategory_the_menu_lists_under_two_categories_is_one_subcategory():
    """577 "Esoteric Practices" stands under Personal Development and under
    Lifestyle: its slug names one subcategory, so it is not refused."""
    category, record = api._subcategory("esoteric-practices")
    assert record["id"] == 577 and category["slug"] == "personal-development"
    assert api._subcategory("lifestyle/esoteric-practices")[0]["slug"] == "lifestyle"
    assert api._subcategory("577")[1]["slug"] == "esoteric-practices"
    two = [{"id": 1, "slug": "a", "subcategories": [{"id": 10, "slug": "other"}]},
           {"id": 2, "slug": "b", "subcategories": [{"id": 20, "slug": "other"}]}]
    api._memo["menu"] = (float("inf"), two)
    with pytest.raises(api.UdemyBadRequest, match="send one of: a/other, b/other"):
        api._subcategory("other")
    assert api._subcategory("b/other")[1]["id"] == 20


def test_unknown_category_subcategory_and_topic_are_not_found(monkeypatch):
    monkeypatch.setattr(api, "fetch_topic_search", lambda words: [])
    monkeypatch.setattr(api, "fetch_topic_page", lambda slug: None)
    monkeypatch.setattr(api, "fetch_topic", lambda topic_id: None)
    for params in ({"category": "nope"}, {"category": "999"}, {"subcategory": "nope"},
                   {"subcategory": "business/web-development"}, {"topic": "nope"}, {"topic": "999999999"}):
        with pytest.raises(api.UdemyNotFound):
            api.courses_list(**list_data(**params))


def test_a_topic_the_search_does_not_rank_is_read_from_its_page(monkeypatch):
    monkeypatch.setattr(api, "fetch_topic_search", lambda words: [])
    monkeypatch.setattr(api, "fetch_topic_page", lambda slug: fx("topic_page_python.html"))
    monkeypatch.setattr(api, "fetch_topic", lambda topic_id: fx("topic_7380.json") if topic_id == "7380" else None)
    assert api._topic("python")["id"] == 7380


# ---- courses/details, bulk, prices ---------------------------------------------------

def test_details_by_id_and_by_slug(monkeypatch, offline):
    monkeypatch.setattr(api, "fetch_course", lambda course: fx("course_1565838.json") if course == "1565838" else None)
    links = []
    monkeypatch.setattr(api, "fetch_course_by_link",
                        lambda link: (links.append(link), fx("course_1565838.json"))[1] if "bootcamp" in link else None)
    by_id = api.course_details(course="1565838", country="US")
    assert by_id["id"] == 1565838 and by_id["price"] is not None and by_id["price_country"] == "US"
    by_slug = api.course_details(course="the-complete-web-development-bootcamp", country="US")
    assert by_slug == by_id
    assert links == ["https://www.udemy.com/course/the-complete-web-development-bootcamp/"]
    assert offline == [("prices", ["1565838"], "US")] * 2
    for course in ("99999999999", "no-such-course"):
        with pytest.raises(api.UdemyNotFound, match="not found on Udemy"):
            api.course_details(course=course, country="US")


def test_bulk_keeps_the_order_asked_and_lists_what_is_unknown(monkeypatch, offline):
    by_id = {"433798": fx("course_free_433798.json"), "1565838": fx("course_1565838.json")}
    monkeypatch.setattr(api, "fetch_courses", lambda ids: [by_id.get(i) for i in ids])
    monkeypatch.setattr(api, "fetch_courses_by_link", lambda links: [
        fx("course_sparse_7261825.json") if "band-weaving" in link else None for link in links])
    out = api.courses_bulk(courses=["band-weaving-x", "1565838", "nope", "99999999999", "433798"], country="US")
    assert list(out) == ["count", "results", "not_found"]
    assert [row["id"] for row in out["results"]] == [7261825, 1565838, 433798] and out["count"] == 3
    assert out["not_found"] == ["nope", "99999999999"]
    assert offline == [("prices", ["7261825", "1565838", "433798"], "US")]
    assert out["results"][0]["price"] is None and out["results"][2]["price"] == 0


def test_prices_of_ids_and_slugs(monkeypatch, offline):
    monkeypatch.setattr(api, "fetch_course_names_by_link", lambda links: [
        {"id": "2776760"} if "100-days-of-code" in link else None for link in links])
    out = api.courses_prices(courses=["1565838", "100-days-of-code", "nope", "99999999999"], country="US")
    assert [row["course_id"] for row in out["results"]] == [1565838, 2776760] and out["count"] == 2
    assert list(out["results"][0]) == ["course_id", "price", "list_price", "currency", "price_country",
                                       "discount_percent", "deal"]
    assert out["not_found"] == ["nope", "99999999999"]
    assert offline == [("prices", ["1565838", "2776760", "99999999999"], "US")]


# ---- courses/reviews -----------------------------------------------------------------

def test_reviews(monkeypatch):
    seen = []
    monkeypatch.setattr(api, "fetch_reviews", lambda *args: (seen.append(args),
                                                             fx("reviews_567828_rating1_refund.json"))[1])
    out = api.course_reviews(course="567828", rating=1, query="refund", sort_by=refs.REVIEW_SORTS["oldest"], page=1)
    assert seen == [("567828", 1, "created", 1, "refund")]
    assert list(out) == ["course_id", "sort_by", "rating_distribution", "reviews", "is_truncated", "pagination"]
    assert out["course_id"] == 567828 and out["sort_by"] == "oldest" and len(out["reviews"]) == 16
    assert out["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 1, "total_count": 16}
    assert "full_name" not in out["reviews"][0]["reviewer"]
    monkeypatch.setattr(config, "UDEMY_REVIEWER_IDENTITY", True)
    out = api.course_reviews(course="567828", rating=None, query=None, sort_by="-created", page=1)
    assert out["reviews"][0]["reviewer"]["full_name"] == "RK Fullname0"


def test_reviews_cached_with_the_reviewers_identity_are_not_served_once_the_switch_is_off(monkeypatch):
    if not HOSTED_CACHE:
        pytest.skip("needs the hosted response cache (cache.storage); this cache.py is the kit's stand-in")

    class Store:
        rows = {}

        def get(self, namespace, data):
            row = self.rows.get((namespace, json.dumps(data, sort_keys=True)))
            return None if row is None else {"data": json.loads(row)}

        def put(self, namespace, data, result, ttl):
            self.rows[(namespace, json.dumps(data, sort_keys=True))] = json.dumps(result)

    monkeypatch.setattr(cache, "storage", Store)
    monkeypatch.setattr(api, "fetch_reviews", lambda *args: fx("reviews_567828_rating1_refund.json"))
    data = {"course": "567828", "rating": None, "query": None, "sort_by": "-created", "page": 1}
    monkeypatch.setattr(config, "UDEMY_REVIEWER_IDENTITY", True)
    assert api.course_reviews(**data)["reviews"][0]["reviewer"]["full_name"] == "RK Fullname0"
    monkeypatch.setattr(config, "UDEMY_REVIEWER_IDENTITY", False)
    assert list(api.course_reviews(**data)["reviews"][0]["reviewer"]) == ["name", "image"]
    monkeypatch.setattr(config, "UDEMY_REVIEWER_IDENTITY", True)
    assert "full_name" in api.course_reviews(**data)["reviews"][0]["reviewer"]


def test_reviews_of_a_slug_and_of_an_unknown_course(monkeypatch):
    monkeypatch.setattr(api, "fetch_course_names_by_link", lambda links: [
        {"id": "7261825"} if "band-weaving" in links[0] else None])
    monkeypatch.setattr(api, "fetch_reviews", lambda course_id, *rest: fx("reviews_none_7261825.json"))
    out = api.course_reviews(course="band-weaving-x", rating=None, query=None, sort_by="-created", page=1)
    assert out["course_id"] == 7261825 and out["reviews"] == [] and out["is_truncated"] is False
    assert out["pagination"]["total_pages"] == 0
    with pytest.raises(api.UdemyNotFound, match="course 'nope' not found"):
        api.course_reviews(course="nope", rating=None, query=None, sort_by="-created", page=1)

    def missing(*args):
        raise api.UdemyNotFound("reviews of course 99999999999 not found")
    monkeypatch.setattr(api, "fetch_reviews", missing)
    with pytest.raises(api.UdemyNotFound, match="course '99999999999' not found on Udemy"):
        api.course_reviews(course="99999999999", rating=None, query=None, sort_by="-created", page=1)


# ---- instructors ---------------------------------------------------------------------

def test_instructor_by_slug_and_by_id(monkeypatch):
    pages = []
    monkeypatch.setattr(api, "fetch_instructor_page", lambda slug: (
        pages.append(slug), fx("instructor_joseportilla.html") if slug == "joseportilla" else None)[1])
    monkeypatch.setattr(api, "fetch_instructor_course_ids", lambda instructor, page, ordering, **kw: {
        "count": 1, "results": [{"id": 1, "visible_instructors": [{"id": 9685726, "url": "/user/joseportilla/"}]}]})
    by_slug = api.instructor_details(instructor="joseportilla")
    assert by_slug["id"] == 9685726 and by_slug["website"] == "https://www.pieriantraining.com"
    assert api.instructor_details(instructor="9685726") == by_slug          # the id's slug comes from a course row
    assert pages == ["joseportilla", "joseportilla"]
    with pytest.raises(api.UdemyNotFound):
        api.instructor_details(instructor="nobody")
    monkeypatch.setattr(api, "fetch_instructor_course_ids", lambda *a, **kw: {"count": 0, "results": []})
    with pytest.raises(api.UdemyNotFound, match="send the profile link or slug"):
        api.instructor_details(instructor="123")


def test_instructor_courses_are_search_rows_with_prices(monkeypatch, offline):
    seen = []

    def ids(instructor, page, ordering, **kw):
        seen.append((instructor, page, ordering, kw))
        if page > 1 and not kw:
            return {"past_the_end": True}
        return {"count": 85, "results": [{"id": 2776760}, {"id": 567828}, {"id": 5}]}

    cards = {str(row["course"]["id"]): row["course"] for row in fx("search_python.json")["results"]}
    monkeypatch.setattr(api, "fetch_instructor_course_ids", ids)
    monkeypatch.setattr(api, "fetch_course_cards", lambda course_ids: [cards.get(i) for i in course_ids])
    out = api.instructor_courses(instructor="31334738", sort_by="", country="US", page=1)
    assert list(out) == ["instructor_id", "sort_by", "results", "pagination"]
    assert out["instructor_id"] == 31334738 and out["sort_by"] == "newest"
    assert [row["id"] for row in out["results"]] == [2776760, 567828]      # an id the site has no record for is left out
    assert out["results"][0]["price"] is not None and out["results"][0]["instructors"]
    assert out["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 1, "total_count": 85}
    assert offline == [("prices", ["2776760", "567828", "5"], "US")]

    out = api.instructor_courses(instructor="31334738", sort_by="", country="US", page=4)
    assert out["results"] == [] and out["pagination"]["total_count"] == 85
    assert seen[-1] == ("31334738", 1, "", {"page_size": 1})


# ---- categories, topics, suggestions -------------------------------------------------

def test_categories_list():
    out = api.categories_list()
    assert out["count"] == 13 and out["results"][0]["subcategories"][0]["slug"] == "web-development"


def test_topics(monkeypatch):
    monkeypatch.setattr(api, "fetch_topic_search", lambda words: fx("topic_search_python.json"))
    out = api.topics_search(query="python")
    assert list(out) == ["query", "count", "results"] and out["count"] == 10
    seen = []
    monkeypatch.setattr(api, "fetch_subcategory_topics", lambda sub: (seen.append(sub), fx("subcategory_topics_8.json"))[1])
    out = api.topics_list(subcategory="web-development")
    assert seen == [8]
    assert list(out) == ["category", "subcategory", "count", "results"]
    assert out["category"]["slug"] == "development" and out["subcategory"]["id"] == 8 and out["count"] == 60
    with pytest.raises(api.UdemyNotFound):
        api.topics_list(subcategory="99999")


def test_suggestions(monkeypatch):
    monkeypatch.setattr(api, "fetch_suggestions", lambda words: fx("suggestions_angela.json"))
    out = api.courses_suggestions(query="angela")
    assert list(out) == ["query", "count", "results"] and out["count"] == len(out["results"]) > 5
    monkeypatch.setattr(api, "fetch_suggestions", lambda words: [])
    assert api.courses_suggestions(query="zz") == {"query": "zz", "count": 0, "results": []}
