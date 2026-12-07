"""The /udemy/* endpoint functions (route_glue's route_table calls them with
the schema's loaded kwargs). Every endpoint caches through
cache.cached_call keyed on the validated params.

What the endpoints share:

  * prices. A course record carries no price; the pricing call gives the
    prices of up to 50 courses for one country. A page of search rows is
    one search call plus one pricing call.
  * the category menu. categories/list is the cached menu, and courses/list
    and topics/list look a category or subcategory slug up in it.
  * slug -> id. A course slug, an instructor slug and a topic slug are
    each asked once and remembered (cache_config.ID_CACHE).

The search serves 200 pages (10,000 courses) per query and reviews 100
pages (10,000) per filter, and the site reports no count above 10,000:
`total_pages` is capped there and `is_truncated` says when the real total
may be larger.
"""
import threading

import config
from cache import cached_call
from scraper_utils import memo
from udemy import cache_config as ttl
from udemy import parsers, refs
from udemy.fetch import (INSTRUCTOR_COURSES_PAGE_SIZE, MAX_INSTRUCTOR_COURSE_PAGES, MAX_REVIEW_PAGES, MAX_REVIEW_ROWS,
                         MAX_SEARCH_PAGES, MAX_SEARCH_ROWS, REVIEWS_PAGE_SIZE, SEARCH_PAGE_SIZE, UdemyBadRequest,
                         UdemyNotFound, fetch_course, fetch_course_by_link, fetch_course_cards,
                         fetch_course_names_by_link, fetch_courses, fetch_courses_by_link,
                         fetch_instructor_course_ids, fetch_instructor_page, fetch_nav_list, fetch_prices,
                         fetch_reviews, fetch_search, fetch_subcategory_topics, fetch_suggestions, fetch_topic,
                         fetch_topic_page, fetch_topic_search, side_by_side)

# The category menu is read by every answer that carries courses.
_memo, _memo_lock = {}, threading.Lock()
_MENU_MEMO_S = 600

_SEARCH_SORT_NAMES = {site: public for public, site in refs.SEARCH_SORTS.items()}
_REVIEW_SORT_NAMES = {site: public for public, site in refs.REVIEW_SORTS.items()}
_INSTRUCTOR_SORT_NAMES = {site: public for public, site in refs.INSTRUCTOR_COURSE_SORTS.items()}


def _pages(total, page_size, cap=None):
    pages = -(-total // page_size) if total else 0
    return min(pages, cap) if cap else pages


def _pagination(page, page_size, total, cap=None):
    return {"page": page, "items_per_page": page_size, "total_pages": _pages(total, page_size, cap),
            "total_count": total}


# ---- slug -> id ------------------------------------------------------------------------

def _course_ids_of(slugs):
    """{slug: id (text) or None} for course slugs, in one call."""
    if not slugs:
        return {}
    rows = fetch_course_names_by_link([refs.course_link(slug) for slug in slugs])
    return {slug: (str(row["id"]) if isinstance(row, dict) and row.get("id") else None)
            for slug, row in zip(slugs, rows)}


def _course_id_of_slug(slug):
    course_id = _course_ids_of([slug])[slug]
    if not course_id:
        raise UdemyNotFound(f"course {slug!r} not found on Udemy")
    return course_id


def _course_id(course):
    """A resolved `course` param (an id or a slug) -> the id."""
    if refs.is_id(course):
        return course
    return cached_call("udemy.course_id", {"slug": course}, _course_id_of_slug, ttl.ID_CACHE)


def _menu_record():
    return parsers.parse_categories(fetch_nav_list())


def _menu():
    """Every category with its subcategories (parsers.parse_categories):
    kept in the process for ten minutes, in the response cache for a day."""
    return memo.expiring(_memo, _memo_lock, "menu", _MENU_MEMO_S,
                         lambda: cached_call("udemy.menu", {}, _menu_record, ttl.MENU_CACHE))


def _main_categories():
    """The ids of the menu's categories: what tells a course's own category
    from the partner collections it is also filed under."""
    return {category["id"] for category in _menu()}


def _category(ref):
    """A resolved `category` param -> its menu record."""
    for category in _menu():
        if str(category["id"]) == ref or category["slug"] == ref:
            return category
    raise UdemyNotFound(f"category {ref!r} not found on Udemy (see categories/list)")


def _subcategory(ref):
    """A resolved `subcategory` param -> (its category, its record)."""
    parent, _, slug = ref.rpartition("/")
    matches = [(category, sub) for category in _menu() for sub in category["subcategories"]
               if (str(sub["id"]) == ref and not parent)
               or (sub["slug"] == slug and (not parent or category["slug"] == parent))]
    if not matches:
        raise UdemyNotFound(f"subcategory {ref!r} not found on Udemy (see categories/list)")
    # The menu lists one subcategory under two categories (577, "Esoteric
    # Practices"): only a slug that stands for different ids is ambiguous.
    if len({sub["id"] for _, sub in matches}) > 1 and not refs.is_id(ref):
        names = ", ".join(f"{category['slug']}/{sub['slug']}" for category, sub in matches)
        raise UdemyBadRequest(f"subcategory: {ref!r} names more than one subcategory, send one of: {names}")
    return matches[0]


def _topic_record(topic):
    if refs.is_id(topic):
        record = parsers.parse_topic(fetch_topic(topic))
    else:
        # The topic search finds a slug by its words; a topic it does not
        # rank in its ten rows is read from the topic's own page.
        found = [t for t in parsers.parse_topics(fetch_topic_search(topic.replace("-", " "))) if t["slug"] == topic]
        record = found[0] if found else None
        if record is None:
            html = fetch_topic_page(topic)
            topic_id = parsers.topic_id_of_page(html) if html else None
            record = parsers.parse_topic(fetch_topic(topic_id)) if topic_id else None
    if record is None:
        raise UdemyNotFound(f"topic {topic!r} not found on Udemy (see topics/search)")
    return record


def _topic(ref):
    """A resolved `topic` param -> its record {id, name, slug, link, ...}."""
    return cached_call("udemy.topic", {"topic": ref}, _topic_record, ttl.ID_CACHE)


def _instructor_slug_of_id(instructor):
    """The profile slug of an instructor id: the site has no page by id, so
    the slug is read from one of the instructor's own course rows."""
    try:
        payload = fetch_instructor_course_ids(instructor, 1, "", fields="id,visible_instructors", page_size=3)
    except UdemyNotFound:
        raise UdemyNotFound(f"instructor {instructor!r} not found on Udemy")
    slug = parsers.instructor_slug_of(payload.get("results"), instructor)
    if not slug:
        raise UdemyNotFound(f"instructor {instructor} has no public course, so Udemy shows no profile for the id: "
                            "send the profile link or slug")
    return slug


def _instructor_slug(instructor):
    if not refs.is_id(instructor):
        return instructor
    return cached_call("udemy.instructor_slug", {"instructor": instructor}, _instructor_slug_of_id, ttl.ID_CACHE)


# ---- courses/search, courses/list ------------------------------------------------------

def _site_filters(data):
    """The validated filter params -> the search call's `filters` object."""
    filters = {}
    for param, site in (("price", "price"), ("level", "level"), ("language", "language"),
                        ("duration", "videoLength"), ("subtitles", "closedCaptionLanguage")):
        value = data.get(param)
        if value:
            filters[site] = value if isinstance(value, list) else [value]
    if data.get("min_rating"):
        filters["minAverageRating"] = data["min_rating"]
    for flag in data.get("features") or []:
        filters[flag] = True
    if data.get("certification_prep"):
        filters["isCertificationPrep"] = True
    if data.get("practice_tests_only"):
        filters["showPracticeTestCoursesOnly"] = True
    return filters


def _search(words, page, sort, filters, trigger):
    """The search call; a language code the site does not list is said in
    the caller's own words (the site names its internal variable)."""
    try:
        return fetch_search(words, page, sort, filters, trigger)
    except UdemyBadRequest as e:
        message = str(e)
        for param, site, enum in (("subtitles", "closedCaptionLanguage", '"ClosedCaptionLanguageCode"'),
                                  ("language", "language", '"LanguageCode"')):
            if enum in message:
                codes = ", ".join(code.lower().replace("_", "-") for code in filters.get(site) or [])
                raise UdemyBadRequest(f"{param}: Udemy lists no such language among: {codes} "
                                      "(send codes such as en, es, pt, zh, pt-BR)")
        raise


def _course_page(words, page, sort, filters, trigger, country):
    """One page of the search call with the prices of its rows. A page
    past the last row is an empty page (the site answers it so)."""
    parsed = parsers.parse_search(_search(words, page, sort, filters, trigger))
    courses = parsed["courses"]
    prices = fetch_prices([course.get("id") for course in courses], country)
    total = parsed["total_count"]
    main = _main_categories() if courses else None
    return {
        "results": [parsers.parse_card(course, prices.get(str(course.get("id"))), country, main)
                    for course in courses],
        "filters": parsed["filters"],
        "is_truncated": total >= MAX_SEARCH_ROWS,
        "pagination": _pagination(page, SEARCH_PAGE_SIZE, total, MAX_SEARCH_PAGES),
    }


def _courses_search(**data):
    filters = _site_filters(data)
    topic = _topic(data["topic"]) if data.get("topic") else None
    if topic:
        filters["topicIds"] = [str(topic["id"])]
    page = _course_page(data["query"], data["page"], data["sort_by"], filters, refs.TRIGGERS["search"],
                        data["country"])
    return {"query": data["query"], "sort_by": _SEARCH_SORT_NAMES[data["sort_by"]], **page}


def courses_search(**data):
    """Courses that match the words and filters, 50 per page, each with its price."""
    return cached_call("udemy.courses_search", data, _courses_search, ttl.SEARCH_CACHE)


def _courses_list(**data):
    category = subcategory = topic = None
    if data.get("category"):
        category = _category(data["category"])
        kind, page_id = "category", category["id"]
    elif data.get("subcategory"):
        category, subcategory = _subcategory(data["subcategory"])
        kind, page_id = "subcategory", subcategory["id"]
    else:
        topic = _topic(data["topic"])
        kind, page_id = "topic", topic["id"]
    filters = {**_site_filters(data), "pageId": str(page_id)}
    page = _course_page(None, data["page"], data["sort_by"], filters, refs.TRIGGERS[kind], data["country"])
    return {
        "category": _without(category, "subcategories"),
        "subcategory": subcategory,
        "topic": topic,
        "sort_by": _SEARCH_SORT_NAMES[data["sort_by"]],
        **page,
    }


def _without(record, key):
    return {k: v for k, v in record.items() if k != key} if record else None


def courses_list(**data):
    """The courses of a category, a subcategory or a topic, 50 per page."""
    return cached_call("udemy.courses_list", data, _courses_list, ttl.SEARCH_CACHE)


# ---- courses/details, courses/bulk -----------------------------------------------------

def _course_details(course, country):
    if refs.is_id(course):
        raw, prices = side_by_side([lambda: fetch_course(course), lambda: fetch_prices([course], country)])
    else:
        raw = fetch_course_by_link(refs.course_link(course))
        prices = fetch_prices([raw["id"]], country) if raw else {}
    if not raw:
        raise UdemyNotFound(f"course {course!r} not found on Udemy")
    return parsers.parse_course(raw, prices.get(str(raw.get("id"))), country, _main_categories())


def course_details(**data):
    """Everything Udemy shows for one course: the description, what it
    teaches, the full curriculum, its instructors, rating and price."""
    return cached_call("udemy.course_details", data, _course_details, ttl.DETAILS_CACHE)


def _courses_bulk(courses, country):
    ids = [course for course in courses if refs.is_id(course)]
    slugs = [course for course in courses if not refs.is_id(course)]
    calls = []
    if ids:
        calls.append(lambda: fetch_courses(ids))
    if slugs:
        calls.append(lambda: fetch_courses_by_link([refs.course_link(slug) for slug in slugs]))
    answers = side_by_side(calls)
    raw = dict(zip(ids, answers[0])) if ids else {}
    raw.update(zip(slugs, answers[-1]) if slugs else ())
    found = [(course, raw[course]) for course in courses if isinstance(raw.get(course), dict)]
    prices = fetch_prices([record.get("id") for _, record in found], country)
    main = _main_categories() if found else None
    return {
        "count": len(found),
        "results": [parsers.parse_course(record, prices.get(str(record.get("id"))), country, main)
                    for _, record in found],
        "not_found": [course for course in courses if not isinstance(raw.get(course), dict)],
    }


def courses_bulk(**data):
    """Up to 50 courses in full, in the order asked; the ones Udemy does
    not know are listed in `not_found`."""
    return cached_call("udemy.courses_bulk", data, _courses_bulk, ttl.DETAILS_CACHE)


# ---- courses/prices --------------------------------------------------------------------

def _courses_prices(courses, country):
    slugs = [course for course in courses if not refs.is_id(course)]
    ids_of = _course_ids_of(slugs)
    resolved = [(course, course if refs.is_id(course) else ids_of.get(course)) for course in courses]
    prices = fetch_prices([course_id for _, course_id in resolved if course_id], country)
    results, not_found = [], []
    for course, course_id in resolved:
        if course_id and prices.get(course_id):
            results.append({"course_id": int(course_id), **parsers.parse_price(prices[course_id], country)})
        else:
            not_found.append(course)
    return {"count": len(results), "results": results, "not_found": not_found}


def courses_prices(**data):
    """Today's price, list price and running deal of up to 50 courses for one country."""
    return cached_call("udemy.courses_prices", data, _courses_prices, ttl.PRICES_CACHE)


# ---- courses/reviews -------------------------------------------------------------------

def _course_reviews(course, rating, query, sort_by, page):
    course_id = _course_id(course)
    identity = bool(getattr(config, "UDEMY_REVIEWER_IDENTITY", False))
    try:
        payload = fetch_reviews(course_id, page, sort_by, rating, query)
    except UdemyNotFound:
        raise UdemyNotFound(f"course {course!r} not found on Udemy")
    parsed = parsers.parse_reviews(payload, identity)
    matching = parsed.pop("matching_count")
    return {
        "course_id": int(course_id),
        "sort_by": _REVIEW_SORT_NAMES[sort_by],
        **parsed,
        "is_truncated": matching >= MAX_REVIEW_ROWS,
        "pagination": _pagination(page, REVIEWS_PAGE_SIZE, matching, MAX_REVIEW_PAGES),
    }


def course_reviews(**data):
    """A course's written reviews, 100 per page, with the rating distribution."""
    # A row cached while config.UDEMY_REVIEWER_IDENTITY was on carries the
    # reviewers' full names: each state of the switch has its own rows, so
    # turning it off takes them out of every answer at once.
    identity = bool(getattr(config, "UDEMY_REVIEWER_IDENTITY", False))
    return cached_call("udemy.course_reviews_identity" if identity else "udemy.course_reviews", data,
                       _course_reviews, ttl.REVIEWS_CACHE)


# ---- courses/suggestions ---------------------------------------------------------------

def _courses_suggestions(query):
    results = parsers.parse_suggestions(fetch_suggestions(query))
    return {"query": query, "count": len(results), "results": results}


def courses_suggestions(**data):
    """What the search box suggests for the first letters typed: search
    phrases, courses and instructors."""
    return cached_call("udemy.courses_suggestions", data, _courses_suggestions, ttl.SUGGESTIONS_CACHE)


# ---- instructors -----------------------------------------------------------------------

def _instructor_details(instructor):
    slug = _instructor_slug(instructor)
    html = fetch_instructor_page(slug)
    record = parsers.parse_instructor(html) if html else None
    if record is None:
        raise UdemyNotFound(f"instructor {instructor!r} not found on Udemy")
    if not record["slug"]:
        record["slug"], record["link"] = slug, refs.instructor_link(slug)
    return record


def instructor_details(**data):
    """An instructor's profile: name, job title, bio, totals, website and social links."""
    return cached_call("udemy.instructor_details", data, _instructor_details, ttl.INSTRUCTOR_CACHE)


def _instructor_id(instructor):
    if refs.is_id(instructor):
        return instructor
    return str(instructor_details(instructor=instructor)["id"])


def _instructor_courses(instructor, sort_by, country, page):
    instructor_id = _instructor_id(instructor)
    try:
        payload = fetch_instructor_course_ids(instructor_id, page, sort_by)
    except UdemyNotFound:
        raise UdemyNotFound(f"instructor {instructor!r} not found on Udemy")
    if payload.get("past_the_end"):
        # The site answers a page past the end like an unknown instructor;
        # the first page says which it is, and how many courses there are.
        total = fetch_instructor_course_ids(instructor_id, 1, "", page_size=1).get("count") or 0
        ids = []
    else:
        total = payload.get("count") or 0
        ids = [str(row["id"]) for row in payload["results"] if isinstance(row, dict) and row.get("id")]
    cards, prices = [], {}
    if ids:
        cards, prices = side_by_side([lambda: fetch_course_cards(ids), lambda: fetch_prices(ids, country)])
    main = _main_categories() if cards else None
    return {
        "instructor_id": int(instructor_id),
        "sort_by": _INSTRUCTOR_SORT_NAMES[sort_by],
        "results": [parsers.parse_card(card, prices.get(str(card.get("id"))), country, main)
                    for card in cards if isinstance(card, dict)],
        "pagination": _pagination(page, INSTRUCTOR_COURSES_PAGE_SIZE, total, MAX_INSTRUCTOR_COURSE_PAGES),
    }


def instructor_courses(**data):
    """An instructor's courses as search rows, 100 per page, each with its price."""
    return cached_call("udemy.instructor_courses", data, _instructor_courses, ttl.INSTRUCTOR_COURSES_CACHE)


# ---- categories, topics ----------------------------------------------------------------

def categories_list():
    """Every category with its subcategories."""
    categories = _menu()
    return {"count": len(categories), "results": categories}


def _topics_search(query):
    results = parsers.parse_topics(fetch_topic_search(query))
    return {"query": query, "count": len(results), "results": results}


def topics_search(**data):
    """Topics by name (10 at most, the site's own limit), with how many people learn each."""
    return cached_call("udemy.topics_search", data, _topics_search, ttl.TOPICS_CACHE)


def _topics_list(subcategory):
    category, record = _subcategory(subcategory)
    results = parsers.parse_subcategory_topics(fetch_subcategory_topics(record["id"]))
    return {"category": _without(category, "subcategories"), "subcategory": record, "count": len(results),
            "results": results}


def topics_list(**data):
    """The topics of a subcategory (60 at most, the site's own limit)."""
    return cached_call("udemy.topics_list", data, _topics_list, ttl.TOPICS_CACHE)
