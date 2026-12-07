"""Offline tests for the Udemy parsers and reference resolvers.

    python -m pytest udemy/test_parsers.py -q

The fixtures are answers of www.udemy.com captured on 2026-12-05 through
fetch.py (a search page is cut to its first rows). In the two review
fixtures the reviewers' full names are replaced with made-up ones.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from udemy import parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fx(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read() if name.endswith(".html") else json.load(f)


COURSE_KEYS = [
    "id", "title", "headline", "description", "slug", "link", "learn_link", "enroll_link", "image", "thumbnail",
    "rating", "ratings_count", "students_count", "badges", "is_free", "is_practice_test_course", "has_certificate",
    "is_enrollable", "is_published", "is_private", "level", "language", "duration_seconds", "video_duration_seconds",
    "published_date", "updated_date", "category", "subcategory", "other_categories", "topic", "topics",
    "what_you_will_learn",
    "requirements", "target_audience", "subtitles", "accreditations", "promo_video", "owner", "instructors", "price",
    "list_price", "currency", "price_country", "discount_percent", "deal", "content", "curriculum"]

CARD_KEYS = [
    "id", "title", "headline", "slug", "link", "image", "thumbnail", "rating", "ratings_count", "students_count",
    "badges", "is_free", "is_practice_test_course", "has_certificate", "is_enrollable", "level", "language",
    "duration_seconds", "published_date", "updated_date", "category", "subcategory", "other_categories", "topic",
    "what_you_will_learn",
    "requirements", "target_audience", "subtitles", "instructors", "content", "price", "list_price", "currency",
    "price_country", "discount_percent", "deal"]


# ---- a full course -------------------------------------------------------------------

def test_course_in_full():
    course = parsers.parse_course(fx("course_1565838.json"), fx("prices_us.json")["1565838"], "US")
    assert list(course) == COURSE_KEYS
    assert course["id"] == 1565838
    assert course["title"] == "The Complete Full-Stack Web Development Bootcamp"
    assert course["slug"] == "the-complete-web-development-bootcamp"
    assert course["link"] == "https://www.udemy.com/course/the-complete-web-development-bootcamp"
    assert course["learn_link"].endswith("/learn") and course["enroll_link"].endswith("/enroll")
    assert course["image"].startswith("https://img-c.udemycdn.com/course/750x422/")
    assert 4 < course["rating"] <= 5 and course["ratings_count"] > 400000 and course["students_count"] > 1500000
    assert course["badges"] == ["Bestseller"]                     # three badge records, one name
    assert course["level"] == "all" and course["language"] == "en-US"
    assert course["duration_seconds"] > course["video_duration_seconds"] > 200000
    assert course["published_date"] == "2018-10-25"
    assert course["category"] == {"id": 288, "name": "Development", "slug": "development",
                                  "link": "https://www.udemy.com/courses/development"}
    assert course["subcategory"]["slug"] == "web-development" and course["topic"]["id"] == 8322
    assert {t["slug"] for t in course["topics"]} >= {"nodejs", "javascript"}
    assert len(course["what_you_will_learn"]) == 8 and course["requirements"] and course["target_audience"]
    assert {"language": "en-US", "type": "subtitle", "is_auto_generated": False} in course["subtitles"]
    assert course["promo_video"]["link"].startswith("https://mp4-c.udemycdn.com/")
    assert course["promo_video"]["expires_at"].endswith("Z")
    assert course["owner"] == {"id": 31334738, "name": "Dr. Angela Yu, Developer and Lead Instructor",
                               "slug": "4b4368a3-b5c8-4529-aa65-2056ec31f37e",
                               "link": "https://www.udemy.com/user/4b4368a3-b5c8-4529-aa65-2056ec31f37e"}
    instructor = course["instructors"][0]
    assert list(instructor) == ["id", "name", "slug", "link", "image", "rating", "courses_count", "students_count",
                                "topics"]
    assert instructor["id"] == 31334738 and instructor["students_count"] > 3000000
    assert course["currency"] == "USD" and course["price_country"] == "US" and course["price"] > 0


def test_course_description_is_plain_text_with_its_list_dashes():
    description = parsers.parse_course(fx("course_1565838.json"))["description"]
    assert "<" not in description and "&nbsp;" not in description
    assert description.startswith("Welcome to the Complete Web Development Bootcamp")
    assert "\n- The course is taught by the lead instructor" in description
    assert "\n-\n" not in description


def test_course_curriculum():
    course = parsers.parse_course(fx("course_1565838.json"))
    assert course["content"]["lectures_count"] == 374 and course["content"]["coding_exercises_count"] == 7
    assert list(course["content"]) == [
        "lectures_count", "quizzes_count", "coding_exercises_count", "practice_tests_count",
        "practice_test_questions_count", "assignments_count", "role_plays_count", "downloadable_resources_count"]
    first = course["curriculum"][0]
    assert list(first) == ["id", "title", "description", "items_count", "duration_seconds", "items"]
    assert first["title"] == "Front-End Web Development" and first["items_count"] == len(first["items"]) == 9
    assert first["items"][0] == {
        "id": 12638830, "type": "video_lecture", "title": "What You'll Get in This Course", "is_previewable": True,
        "duration_seconds": 188, "questions_count": None,
        "link": "https://www.udemy.com/course/the-complete-web-development-bootcamp/learn/lecture/12638830"}
    kinds = {item["type"] for section in course["curriculum"] for item in section["items"]}
    assert kinds == {"video_lecture", "article_lecture", "quiz", "coding_exercise"}
    assert sum(section["items_count"] for section in course["curriculum"]) == 374 + 5 + 7


def test_practice_test_course():
    course = parsers.parse_course(fx("course_practice_test_4231468.json"))
    assert course["is_practice_test_course"] is True
    assert course["duration_seconds"] == 0 and course["video_duration_seconds"] == 0
    assert course["content"]["practice_tests_count"] == 5 and course["content"]["practice_test_questions_count"] == 150
    section = course["curriculum"][0]
    assert section["id"] is None                                  # the site numbers this one section 0
    assert section["items"][0]["type"] == "practice_test" and section["items"][0]["questions_count"] == 30
    assert section["items"][0]["is_previewable"] is None and section["items"][0]["duration_seconds"] is None
    assert section["items"][0]["link"].endswith("/learn/quiz/5309640")


def test_sparse_course_keeps_every_key_and_nulls_what_is_missing():
    course = parsers.parse_course(fx("course_sparse_7261825.json"), None, "US")
    assert list(course) == COURSE_KEYS
    assert course["rating"] is None and course["ratings_count"] == 0
    assert course["subtitles"] == [] and course["accreditations"] == []
    assert course["price"] is None and course["currency"] is None and course["price_country"] == "US"
    assert course["discount_percent"] is None and course["deal"] is None


def test_accreditations():
    course = parsers.parse_course(fx("course_accredited_640100.json"))
    assert course["accreditations"] == [{"type": "CPE", "subject": "Accounting", "level": "Basic", "credits": 6.2,
                                         "compliant_since": "2021-06-07"}]


def test_free_course_price_is_zero_not_a_discount():
    course = parsers.parse_course(fx("course_free_433798.json"), fx("prices_us.json")["433798"], "US")
    assert course["is_free"] is True
    assert (course["price"], course["list_price"], course["currency"], course["discount_percent"]) == (0, 0, "USD", 0)


def test_not_a_course():
    assert parsers.parse_course(None) is None
    rows = fx("courses_two_and_unknown.json")
    assert [bool(parsers.parse_course(row)) for row in rows] == [True, False, True]


# ---- prices --------------------------------------------------------------------------

def test_price_with_a_running_deal():
    price = parsers.parse_price(fx("prices_in_deal.json")["courses"]["1565838"], "IN")
    assert price == {
        "price": 459, "list_price": 3199, "currency": "INR", "price_country": "IN", "discount_percent": 86,
        "deal": {"code": "25BBPMXNVD35", "type": "deal", "starts_at": "2025-09-22T07:00:00Z",
                 "ends_at": "2026-12-05T16:11:44Z", "is_public": True, "is_instructor_created": False,
                 "is_code_shown": True, "uses_remaining": None, "maximum_uses": None}}


def test_price_without_a_record():
    assert parsers.parse_price(None, "GB") == {"price": None, "list_price": None, "currency": None,
                                               "price_country": "GB", "discount_percent": None, "deal": None}


# ---- search / list -------------------------------------------------------------------

def test_search_page():
    parsed = parsers.parse_search(fx("search_python.json"))
    assert parsed["total_count"] == 10000 and len(parsed["courses"]) == 6
    prices = fx("prices_us.json")
    rows = [parsers.parse_card(course, prices.get(str(course["id"])), "US") for course in parsed["courses"]]
    assert all(list(row) == CARD_KEYS for row in rows)
    first = rows[0]
    assert first["id"] == 2776760 and first["slug"] == "100-days-of-code"
    assert first["instructors"][0] == {
        "id": 31334738, "name": "Dr. Angela Yu, Developer and Lead Instructor",
        "slug": "4b4368a3-b5c8-4529-aa65-2056ec31f37e",
        "link": "https://www.udemy.com/user/4b4368a3-b5c8-4529-aa65-2056ec31f37e",
        "image": "https://img-c.udemycdn.com/user/50x50/31334738_a13c_3.jpg"}
    assert first["content"]["lectures_count"] > 500 and first["price"] > 0 and first["currency"] == "USD"
    assert all(row["link"].startswith("https://www.udemy.com/course/") for row in rows)


def test_search_filters_name_the_request_params_and_values():
    filters = {f["param"]: f for f in parsers.parse_search(fx("search_python.json"))["filters"]}
    assert set(filters) == {"min_rating", "language", "certification_prep", "features", "duration", "topic", "level",
                            "subtitles", "price"}
    assert [o["value"] for o in filters["price"]["options"]] == ["paid", "free"]
    assert [o["value"] for o in filters["duration"]["options"]] == ["extra_short", "short", "medium", "long",
                                                                    "extra_long"]
    assert [o["value"] for o in filters["features"]["options"]] == ["quizzes", "coding_exercises", "practice_tests",
                                                                    "role_plays"]
    assert [o["value"] for o in filters["level"]["options"]] == ["all", "beginner", "intermediate", "expert"]
    option = filters["language"]["options"][0]
    assert list(option) == ["value", "name", "count", "is_selected"]
    assert option["value"] == "en" and option["count"] > 0 and option["is_selected"] is False


def test_empty_search():
    assert parsers.parse_search(fx("search_nothing.json")) == {"courses": [], "total_count": 0, "filters": []}


def test_list_page_rows_are_free_courses():
    parsed = parsers.parse_search(fx("list_subcategory_8_free.json"))
    rows = [parsers.parse_card(course) for course in parsed["courses"]]
    assert len(rows) == 4 and all(row["is_free"] for row in rows)
    assert [o["is_selected"] for f in parsed["filters"] if f["param"] == "price" for o in f["options"]].count(True) == 1


def test_a_courses_own_category_is_the_one_of_the_menu():
    """A course may also be filed under partner collections ("Vodafone"),
    in any order: the menu's ids say which category is its own."""
    menu = {category["id"] for category in parsers.parse_categories(fx("nav_list.json"))}
    courses = parsers.parse_search(fx("list_subcategory_8_free.json"))["courses"]
    rows = [parsers.parse_card(course, main_categories=menu) for course in courses]
    assert all(row["category"]["id"] == 288 and row["subcategory"]["id"] == 8 for row in rows)
    assert [c["name"] for c in rows[0]["other_categories"]] == ["Vodafone"]
    assert [c["name"] for c in rows[3]["other_categories"]] == ["Vodafone", "Udemy Free Resource Center"]
    assert rows[1]["other_categories"] == []
    without_menu = parsers.parse_card(courses[0])                # no menu at hand: the first one listed
    assert without_menu["category"]["name"] == "Vodafone" and len(without_menu["other_categories"]) == 1
    only_partner = {"categories": [{"id": "330", "name": "Vodafone", "url": "https://www.udemy.com/courses/vodafone"}]}
    row = parsers.parse_card(only_partner, main_categories=menu)
    assert row["category"] is None and row["subcategory"] is None and len(row["other_categories"]) == 1


# ---- reviews -------------------------------------------------------------------------

def test_reviews_page():
    parsed = parsers.parse_reviews(fx("reviews_567828_rating1_refund.json"))
    assert parsed["matching_count"] == len(parsed["reviews"]) == 16
    assert [d["rating"] for d in parsed["rating_distribution"]] == [5, 4, 3, 2, 1]
    assert all(d["count"] > 0 for d in parsed["rating_distribution"])
    review = parsed["reviews"][0]
    assert list(review) == ["id", "rating", "text", "created_at", "updated_at", "reviewer", "reply"]
    assert review["id"] == 3967740 and review["rating"] == 1.0
    assert review["created_at"] == "2016-11-03T01:57:34Z"        # the site writes it with a -07:00 offset
    assert review["reviewer"] == {"name": "RK W.",
                                  "image": "https://img-c.udemycdn.com/user/50x50/5924708_4b55_2.jpg"}
    assert review["reply"]["author"] == {"name": "Jose Portilla",
                                         "image": "https://img-c.udemycdn.com/user/50x50/9685726_67e7_4.jpg"}
    assert review["reply"]["text"].startswith("Hi Ranlie,") and review["reply"]["created_at"].endswith("Z")


def test_a_reviewers_full_name_stays_out_unless_asked():
    payload = fx("reviews_1565838.json")
    text = json.dumps(parsers.parse_reviews(payload))
    assert "Fullname" not in text
    reviewer = parsers.parse_reviews(payload, identity=True)["reviews"][0]["reviewer"]
    assert list(reviewer) == ["name", "image", "full_name", "job_title", "link"]
    assert reviewer["name"] == "Adela F." and reviewer["full_name"] == "Adela Fullname0"


def test_a_text_that_only_says_nothing_is_null():
    raw = {"id": 1, "rating": 5.0, "content": " na ", "user": {"public_display_name": "Nikhil A.", "initials": "NA"}}
    review = parsers.parse_review(raw)
    assert review["text"] is None and review["reviewer"] == {"name": "Nikhil A.", "image": None}
    assert parsers.parse_review(dict(raw, content="Not a banana."))["text"] == "Not a banana."
    course = parsers.parse_card({"id": "1", "prerequisites": ["NA", "A laptop", "None"], "targetAudience": ["N/A"],
                                 "learningOutcomes": ["-", "Nothing is assumed"]})
    assert course["requirements"] == ["A laptop"] and course["target_audience"] == []
    assert course["what_you_will_learn"] == ["Nothing is assumed"]


def test_course_without_reviews():
    parsed = parsers.parse_reviews(fx("reviews_none_7261825.json"))
    assert parsed["matching_count"] == 0 and parsed["reviews"] == []
    assert parsed["rating_distribution"] == [{"rating": n, "count": 0} for n in (5, 4, 3, 2, 1)]


# ---- instructors ---------------------------------------------------------------------

INSTRUCTOR_KEYS = ["id", "name", "slug", "link", "job_title", "bio", "image", "cover_image", "intro_video",
                   "language", "is_partner", "rating", "reviews_count", "students_count", "courses_count", "skills",
                   "featured_courses", "website", "social"]


def test_instructor_page():
    record = parsers.parse_instructor(fx("instructor_joseportilla.html"))
    assert list(record) == INSTRUCTOR_KEYS
    assert record["id"] == 9685726 and record["name"] == "Jose Portilla" and record["slug"] == "joseportilla"
    assert record["link"] == "https://www.udemy.com/user/joseportilla"
    assert record["job_title"] == "Head of Data Science at Pierian Training"
    assert record["bio"].startswith("Jose Marcial Portilla has a BS and MS") and "<p>" not in record["bio"]
    assert record["image"] == "https://img-c.udemycdn.com/user/200_H/9685726_67e7_4.jpg"
    assert record["is_partner"] is True and record["language"] == "en-US"
    assert 4 < record["rating"] < 5 and record["students_count"] > 4000000 and record["courses_count"] > 50
    assert record["website"] == "https://www.pieriantraining.com"
    assert record["social"] == {"twitter": "https://twitter.com/JoseMPortilla", "facebook": None,
                                "linkedin": "https://linkedin.com/in/jmportilla", "youtube": None, "instagram": None,
                                "tiktok": None}
    assert record["skills"] == [] and record["featured_courses"] == [] and record["cover_image"] is None


def test_instructor_with_skills_featured_courses_and_cover():
    record = parsers.parse_instructor(fx("instructor_stephane_maarek.html"))
    assert len(record["skills"]) == 6 and record["skills"][2] == "Cloud Architecture"
    assert record["skills"][4] == "Apache Kafka"
    assert record["cover_image"].startswith("https://img-c.udemycdn.com/cover_photo/2880x974/")
    featured = record["featured_courses"][0]
    assert list(featured) == ["id", "title", "headline", "slug", "link", "image", "rating", "ratings_count",
                              "students_count"]
    assert featured["id"] == 3142166
    assert featured["link"] == "https://www.udemy.com/course/aws-certified-cloud-practitioner-new"


def test_sparse_instructor_and_company_account():
    sparse = parsers.parse_instructor(fx("instructor_weavempower.html"))
    assert list(sparse) == INSTRUCTOR_KEYS
    assert sparse["rating"] is None and sparse["reviews_count"] == 0 and sparse["is_partner"] is False
    assert sparse["website"] == "http://www.weavempower.com" and sparse["language"] == "zh-CN"
    company = parsers.parse_instructor(fx("instructor_pierian.html"))
    assert company["name"] == "Pierian Training" and company["website"] is None
    assert all(value is None for value in company["social"].values())


def test_the_not_found_page_is_no_instructor():
    assert parsers.parse_instructor(fx("instructor_not_found.html")) is None
    assert parsers.parse_instructor("") is None and parsers.parse_instructor(None) is None


def test_instructor_slug_from_their_course_rows():
    rows = fx("instructor_course_ids_31334738.json")["results"]
    assert parsers.instructor_slug_of(rows, "31334738") == "4b4368a3-b5c8-4529-aa65-2056ec31f37e"
    assert parsers.instructor_slug_of(rows, 31334738) == "4b4368a3-b5c8-4529-aa65-2056ec31f37e"
    assert parsers.instructor_slug_of(rows, 1) is None and parsers.instructor_slug_of(None, 1) is None


# ---- categories, topics, suggestions -------------------------------------------------

def test_categories():
    categories = parsers.parse_categories(fx("nav_list.json"))
    assert len(categories) == 13 and sum(len(c["subcategories"]) for c in categories) == 131
    development = categories[0]
    assert list(development) == ["id", "name", "slug", "link", "subcategories"]
    assert (development["id"], development["slug"]) == (288, "development")
    assert development["subcategories"][0] == {
        "id": 8, "name": "Web Development", "slug": "web-development",
        "link": "https://www.udemy.com/courses/development/web-development"}


def test_topics():
    topics = parsers.parse_topics(fx("topic_search_python.json"))
    assert len(topics) == 10
    python = next(t for t in topics if t["slug"] == "python")
    assert python["id"] == 7380 and python["learners_count"] > 50000000
    assert python["groups"] == [{"id": 518, "name": "Programming Languages"}]
    assert parsers.parse_topic(fx("topic_7380.json"))["link"] == "https://www.udemy.com/topic/python"
    assert parsers.parse_topic(None) is None and parsers.parse_topics(None) == []


def test_subcategory_topics():
    topics = parsers.parse_subcategory_topics(fx("subcategory_topics_8.json"))
    assert len(topics) == 60
    assert topics[0] == {"id": 8322, "name": "Web Development", "slug": "web-development",
                         "link": "https://www.udemy.com/topic/web-development"}


def test_topic_id_of_a_topic_page():
    assert parsers.topic_id_of_page(fx("topic_page_python.html")) == "7380"
    assert parsers.topic_id_of_page("<html></html>") is None and parsers.topic_id_of_page(None) is None


def test_suggestions_have_one_shape():
    rows = parsers.parse_suggestions(fx("suggestions_pyth.json"))
    assert {row["type"] for row in rows} == {"search", "course", "instructor"}
    assert all(list(row) == ["type", "text", "id", "slug", "link", "image", "instructor_names"] for row in rows)
    assert rows[0] == {"type": "search", "text": "python", "id": None, "slug": None, "link": None, "image": None,
                       "instructor_names": []}
    course = next(row for row in rows if row["type"] == "course")
    assert isinstance(course["id"], int) and course["link"].startswith("https://www.udemy.com/course/")
    assert course["instructor_names"]
    instructor = next(row for row in parsers.parse_suggestions(fx("suggestions_angela.json"))
                      if row["type"] == "instructor")
    assert instructor["id"] == 31334738 and instructor["link"].startswith("https://www.udemy.com/user/")


# ---- reference resolvers -------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("1565838", "1565838"),
    ("the-complete-web-development-bootcamp", "the-complete-web-development-bootcamp"),
    ("https://www.udemy.com/course/the-complete-web-development-bootcamp/", "the-complete-web-development-bootcamp"),
    ("https://www.udemy.com/course/100-days-of-code/learn/lecture/1?x=1#y", "100-days-of-code"),
    ("udemy.com/course/100-days-of-code", "100-days-of-code"),
    ("https://www.udemy.com/course/1565838/", "1565838"),
    ("https://www.udemy.com/course/курс-python/", "курс-python"),
    ("https://www.udemy.com/course/%D0%BA%D1%83%D1%80%D1%81-python/", "курс-python"),   # as a browser copies it
])
def test_resolve_course(value, expected):
    assert refs.resolve_course(value) == expected


@pytest.mark.parametrize("value", ["https://example.com/course/x/", "https://www.udemy.com/user/joseportilla/",
                                   "https://www.udemy.com/courses/search/?q=python", "two words", "a/b"])
def test_resolve_course_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_course(value)


def test_resolve_instructor():
    assert refs.resolve_instructor("9685726") == "9685726"
    assert refs.resolve_instructor("joseportilla") == "joseportilla"
    assert refs.resolve_instructor("https://www.udemy.com/user/4b4368a3-b5c8-4529-aa65-2056ec31f37e/") == \
        "4b4368a3-b5c8-4529-aa65-2056ec31f37e"
    for value in ("https://www.udemy.com/course/x/", "https://example.com/user/x/", "jose portilla"):
        with pytest.raises(ValueError):
            refs.resolve_instructor(value)


def test_resolve_category_subcategory_topic():
    assert refs.resolve_category("288") == "288"
    assert refs.resolve_category("Development") == "development"
    assert refs.resolve_category("https://www.udemy.com/courses/development/") == "development"
    with pytest.raises(ValueError, match="subcategory"):
        refs.resolve_category("https://www.udemy.com/courses/development/web-development/")
    assert refs.resolve_subcategory("8") == "8"
    assert refs.resolve_subcategory("web-development") == "web-development"
    assert refs.resolve_subcategory("Development/Web-Development") == "development/web-development"
    assert refs.resolve_subcategory("https://www.udemy.com/courses/development/web-development/?sort=newest") == \
        "development/web-development"
    with pytest.raises(ValueError, match="category link"):
        refs.resolve_subcategory("https://www.udemy.com/courses/development/")
    assert refs.resolve_topic("7380") == "7380"
    assert refs.resolve_topic("Python") == "python"
    assert refs.resolve_topic("https://www.udemy.com/topic/python/") == "python"
    with pytest.raises(ValueError):
        refs.resolve_topic("https://www.udemy.com/courses/development/")


def test_resolve_search_query():
    assert refs.resolve_search_query("python for beginners") == "python for beginners"
    assert refs.resolve_search_query("https://www.udemy.com/courses/search/?q=machine+learning&src=ukw") == \
        "machine learning"
    with pytest.raises(ValueError, match="filters"):
        refs.resolve_search_query("https://www.udemy.com/courses/search/?q=python&price=price-free")
    with pytest.raises(ValueError):
        refs.resolve_search_query("https://www.udemy.com/courses/search/?src=ukw")
    with pytest.raises(ValueError):
        refs.resolve_search_query("https://www.udemy.com/course/100-days-of-code/")
    with pytest.raises(ValueError):
        refs.resolve_search_query("https://example.com/?q=python")


def test_language_code():
    assert refs.language_code("en") == "EN" and refs.language_code(" pt-br ") == "PT_BR"
    assert refs.language_code("zh_CN") == "ZH_CN"
    for value in ("english", "e", "en-USA", ""):
        with pytest.raises(ValueError):
            refs.language_code(value)


def test_links():
    assert refs.course_link("100-days-of-code") == "https://www.udemy.com/course/100-days-of-code/"
    assert refs.instructor_link("joseportilla") == "https://www.udemy.com/user/joseportilla"
    assert refs.absolute("/topic/python/") == "https://www.udemy.com/topic/python/"
    assert refs.absolute("https://x.test/a") == "https://x.test/a" and refs.absolute("") is None
    assert refs.last_segment("https://www.udemy.com/courses/development/web-development") == "web-development"
    assert refs.last_segment(None) is None
