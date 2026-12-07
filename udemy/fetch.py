"""Udemy transport: plain curl_cffi on the data calls www.udemy.com's own
pages make. No browser, no login, no token. One session per request thread
on the exit config.UDEMY_EXIT names (the server's own IP in production); a
retryable failure drops the session, so the retry rides a fresh connection.

The site stands behind a bot check that reads the TLS handshake: the
`safari17_0` profile passed every surface from every exit tried, `chrome`
was refused on the server's own IP for the GraphQL call and the pages
(2026-12-05). A refusal is HTTP 403 "Just a moment..." with the header
`cf-mitigated: challenge`. A thread whose call was refused rides
config.UDEMY_FALLBACK_EXIT for config.UDEMY_BLOCK_HOLD_S.

Three upstreams (every call below answered 200 on 2026-12-05):

  POST /api/2024-01/graphql/   {"query": <document>, "variables": {...}}
                       (queries.py): one course, courses by id or by link,
                       the course search that also lists a category, a
                       subcategory or a topic, the search box suggestions,
                       the category menu, topics. An unknown record answers
                       HTTP 200 with a null root; a wrong variable answers
                       HTTP 200 (or 400) with `errors`.
  GET  /api-2.0/...    JSON:
    pricing/?course_ids=a,b,c&country=US
                       prices of up to 50 courses for a country (without
                       `country` the price follows the caller's address);
                       unknown ids are simply absent. More than 50: 400.
    courses/<id>/reviews/?page&page_size&ordering[&rating][&search]
                       a page of reviews with the rating distribution;
                       10,000 reviews deep per filter. Unknown course: 404.
    users/<id>/taught-profile-courses/?page&page_size[&ordering]
                       the ids of an instructor's courses, 100 a page at
                       most. Unknown instructor, or a page past the end: 404.
    course-subcategories/<id>/labels/?page_size=60
                       the topics of a subcategory, 60 at most, no paging.
                       Unknown subcategory: 404.
  GET  /user/<slug>/   an instructor's profile page; its data is in the
                       page's flight text. An unknown slug (and a numeric
                       id in the slug's place) answers 404 with the home page.
  GET  /topic/<slug>/  a topic's page, read only for the topic's id.

Language and country. The site writes its labels (category, topic and
badge names) in the language of the Accept-Language header, which here
follows the exit. Its own language picker stores the choice in the cookie
`ud_locale`; every call carries `ud_locale=en_US` and nothing else, so the
labels are English from any exit. Prices follow the `country` param of the
pricing call, never the exit.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  UdemyUpstreamError  transport failure / 5xx / unexpected body      retryable
  UdemyBlocked        the bot check's page, a 403 or a 429           retryable
  UdemyBadRequest     the site rejected a value (a GraphQL
                      BAD_USER_INPUT, a 400 of the JSON API)          never retried
  UdemyNotFound       unknown course / instructor / subcategory       never retried
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import config
import egress
import fastjson
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import fanout, pages, retry, sessions
from udemy import queries
from udemy.refs import SITE

IMPERSONATE = "safari17_0"
API_TIMEOUT = 30
PAGE_TIMEOUT = 30

GRAPHQL = SITE + "/api/2024-01/graphql/"
API = SITE + "/api-2.0"

SEARCH_PAGE_SIZE = 50        # courses on one page of courses/search and courses/list (the site takes up to 249)
MAX_SEARCH_ROWS = 10000      # the search serves 10,000 rows per query and reports no count above that; a relevance
                             # search stopped a little short of it (9,860 rows for "python", 2026-12-05): its last pages are empty
MAX_SEARCH_PAGES = MAX_SEARCH_ROWS // SEARCH_PAGE_SIZE
REVIEWS_PAGE_SIZE = 100
MAX_REVIEW_ROWS = 10000      # the same depth for a course's reviews, per filter
MAX_REVIEW_PAGES = MAX_REVIEW_ROWS // REVIEWS_PAGE_SIZE
INSTRUCTOR_COURSES_PAGE_SIZE = 100   # the most the site gives on one page
MAX_INSTRUCTOR_COURSE_PAGES = 100
MAX_PRICED = 50              # "Ensure number of course ids is less than 50." (50 itself passes)
MAX_BULK = 50
SUGGESTIONS_LIMIT = 50
TOPIC_SEARCH_LIMIT = 10      # the site answers 10 topics at most, whatever is asked
SUBCATEGORY_TOPICS_LIMIT = 60        # "Ensure this value is less than or equal to 60."; the call has no paging

# The one cookie every call carries: the site's own language choice.
LOCALE_COOKIE = "ud_locale=en_US"

# The headers the site's own pages send with each kind of call (samples of
# 2026-12-05). The session adds the browser's own: user-agent,
# accept-encoding, and the Accept-Language of its exit.
GRAPHQL_HEADERS = {
    "accept": "*/*",
    "content-type": "application/json",
    "origin": SITE,
    "referer": SITE + "/",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "cookie": LOCALE_COOKIE,
}
API_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "referer": SITE + "/",
    "x-requested-with": "XMLHttpRequest",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "cookie": LOCALE_COOKIE,
}
PAGE_HEADERS = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "upgrade-insecure-requests": "1",
    "cookie": LOCALE_COOKIE,
}

PRICING_FIELDS = "price,discount_price,list_price,price_detail,discount_percent_for_display,code,campaign"
REVIEW_FIELDS = "@default,response"
REVIEW_USER_FIELDS = "@min,image_50x50,public_display_name"
# What the review call also knows about a reviewer and no course page
# shows: read only when config.UDEMY_REVIEWER_IDENTITY is on.
REVIEW_USER_IDENTITY_FIELDS = ",url,job_title"
REVIEW_RESPONSE_FIELDS = "@min,user"


class UdemyUpstreamError(UpstreamError):
    """Transport failure, 5xx, or an answer that is not the expected JSON / page — retryable."""


class UdemyBlocked(UdemyUpstreamError, Blocked):
    """The bot check's page, a 403 or a 429 — retried on a fresh session."""


class UdemyBadRequest(BadRequest):
    """The site rejected a value — never retried."""


class UdemyNotFound(NotFound):
    """No such course / instructor / subcategory — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per thread (a curl handle must not be shared across
# threads). Nothing else lives here: the site needs no token.
_local = threading.local()

# The calls one answer needs side by side (a course and its price, the
# price of a page in two halves). The pool's threads keep their sessions.
_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="udemy")


def side_by_side(fns):
    """Run zero-arg callables together on the site's pool; results align
    with `fns`, the first failure propagates."""
    if threading.current_thread().name.startswith("udemy"):
        return [fn() for fn in fns]         # already on the pool: no nesting
    return fanout.on_pool(_POOL, fns)


def _exit():
    """The exit this thread's next session rides: the fallback while its hold runs."""
    fallback = getattr(config, "UDEMY_FALLBACK_EXIT", None)
    if fallback and getattr(_local, "hold_until", 0) > time.monotonic():
        return fallback
    return config.UDEMY_EXIT


def _hold():
    """This thread's call was refused: its next sessions ride the fallback exit."""
    if getattr(config, "UDEMY_FALLBACK_EXIT", None):
        _local.hold_until = time.monotonic() + config.UDEMY_BLOCK_HOLD_S


def _session():
    sess = getattr(_local, "session", None)
    exit = _exit()
    if sess is not None and getattr(_local, "session_exit", None) != exit:
        _drop_session()                  # a hold began or ended: change exits
        sess = None
    if sess is None:
        sess = _local.session = egress.exit_session(exit, impersonate=IMPERSONATE)
        _local.session_exit = exit
    # No call needs a cookie the site set, and its own `ud_locale` (the
    # language of the exit's country) would undo the one every call sends.
    sess.cookies.clear()
    return sess


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _on_failure(error):
    if isinstance(error, UdemyBlocked):
        _hold()
    _drop_session()
    print(f"udemy: attempt failed: {error}")


def _retrying(fn):
    """fn() under the shared retry policy: UdemyUpstreamError only (Blocked
    included), each retry on a fresh session; BadRequest and NotFound
    surface at once."""
    return retry.run(fn, config, UdemyUpstreamError, _on_failure)


# ---- one request ---------------------------------------------------------------------

def _send(method, url, label, headers, params=None, body=None, timeout=API_TIMEOUT):
    """One request -> the response. A transport failure is retryable; the
    bot check's page (whatever its status) and a 429 are Blocked."""
    try:
        resp = _session().request(method, url, headers=headers, params=params, data=body, timeout=timeout,
                                  allow_redirects=False)
    except Exception as e:
        raise UdemyUpstreamError(f"{label}: request failed: {type(e).__name__}: {e}")
    status = resp.status_code
    if status == 429 or pages.is_challenged(status, resp.headers, resp.text if status >= 400 else ""):
        raise UdemyBlocked(f"HTTP {status} for {label}")
    if status >= 500:
        raise UdemyUpstreamError(f"HTTP {status} for {label}")
    return resp


def _json(resp, label):
    try:
        payload = fastjson.loads(resp.text)
    except Exception:
        if resp.status_code == 403:
            raise UdemyBlocked(f"HTTP 403 for {label}")
        raise UdemyUpstreamError(f"{label}: HTTP {resp.status_code}, not JSON: {resp.text[:120]!r}")
    if not isinstance(payload, dict):
        raise UdemyUpstreamError(f"{label}: unexpected payload: {resp.text[:120]!r}")
    return payload


# ---- GraphQL ---------------------------------------------------------------------------

def _graphql_once(document, variables, label, lenient):
    body = fastjson.dumps({"query": document, "variables": variables})
    resp = _send("POST", GRAPHQL, label, GRAPHQL_HEADERS, body=body)
    payload = _json(resp, label)
    errors = payload.get("errors")
    if errors:
        first = errors[0] if isinstance(errors[0], dict) else {}
        message = str(first.get("message") or "")[:300]
        code = (first.get("extensions") or {}).get("code")
        if lenient and message in lenient:
            return None
        if code == "BAD_USER_INPUT":
            raise UdemyBadRequest(message or f"the site rejected {label}")
        raise UdemyUpstreamError(f"{label}: GraphQL error {code}: {message}")
    data = payload.get("data")
    if resp.status_code != 200 or not isinstance(data, dict):
        if resp.status_code == 403:
            raise UdemyBlocked(f"HTTP 403 for {label}")
        raise UdemyUpstreamError(f"{label}: HTTP {resp.status_code}, no data: {resp.text[:120]!r}")
    return data


def graphql(document, variables, label, lenient=()):
    """POST one document -> its `data`. An error whose message is listed in
    `lenient` answers None (the site's way of saying "no such record" for
    an id it cannot read)."""
    return _retrying(lambda: _graphql_once(document, variables, label, lenient))


_NO_COURSE = ("Could not fetch course",)


def fetch_course(course_id):
    """One course in full by id -> the raw record, or None for an unknown id."""
    data = graphql(queries.COURSE, {"id": str(course_id)}, f"course {course_id}", lenient=_NO_COURSE)
    return (data or {}).get("course")


def fetch_course_by_link(link):
    """One course in full by its landing link -> the raw record, or None."""
    data = graphql(queries.COURSE_BY_LINK, {"landingURL": link}, f"course {link}")
    return data.get("courseByLandingURL")


def fetch_courses(ids):
    """Courses in full by id -> the raw records in the order asked, None
    for each id the site does not know."""
    data = graphql(queries.COURSES, {"ids": [str(i) for i in ids]}, f"{len(ids)} courses", lenient=_NO_COURSE)
    rows = (data or {}).get("courses")
    return rows if isinstance(rows, list) and len(rows) == len(ids) else [None] * len(ids)


def fetch_courses_by_link(links):
    """Courses in full by landing link -> the raw records in the order
    asked, None for each link the site does not know."""
    data = graphql(queries.COURSES_BY_LINK, {"landingURLs": list(links)}, f"{len(links)} course links")
    rows = data.get("coursesByLandingURLs")
    return rows if isinstance(rows, list) and len(rows) == len(links) else [None] * len(links)


def fetch_course_cards(ids):
    """Courses as search rows by id, in the order asked, None for an unknown id."""
    data = graphql(queries.COURSE_CARDS, {"ids": [str(i) for i in ids]}, f"{len(ids)} course rows",
                   lenient=_NO_COURSE)
    rows = (data or {}).get("courses")
    return rows if isinstance(rows, list) and len(rows) == len(ids) else [None] * len(ids)


def fetch_course_names(ids):
    """{id, title, urlCourseLanding} per id, in the order asked, None for an unknown id."""
    data = graphql(queries.COURSE_NAMES, {"ids": [str(i) for i in ids]}, f"{len(ids)} course names",
                   lenient=_NO_COURSE)
    rows = (data or {}).get("courses")
    return rows if isinstance(rows, list) and len(rows) == len(ids) else [None] * len(ids)


def fetch_course_names_by_link(links):
    """{id, title, urlCourseLanding} per landing link, in the order asked, None for an unknown one."""
    data = graphql(queries.COURSE_NAMES_BY_LINK, {"landingURLs": list(links)}, f"{len(links)} course links")
    rows = data.get("coursesByLandingURLs")
    return rows if isinstance(rows, list) and len(rows) == len(links) else [None] * len(links)


def fetch_search(words, page, sort, filters, trigger):
    """One page of the course search (page is 1-based here, 0-based
    upstream) -> the raw `courseSearch` object."""
    variables = {"queryString": words, "page": max(page - 1, 0), "pageSize": SEARCH_PAGE_SIZE, "sortOrder": sort,
                 "filters": filters, "context": {"triggerType": trigger}}
    label = f"search {words!r}" if words else f"list {trigger} {filters.get('pageId')}"
    result = graphql(queries.SEARCH, variables, label).get("courseSearch")
    if not isinstance(result, dict):
        raise UdemyUpstreamError(f"{label}: no courseSearch in the answer")
    return result


def fetch_suggestions(words):
    data = graphql(queries.SUGGESTIONS, {"searchedPhrase": words, "filters": {}, "limit": SUGGESTIONS_LIMIT},
                   f"suggestions {words!r}")
    return data.get("searchAutocomplete") or []


def fetch_nav_list():
    """The category menu: every category with its subcategories."""
    rows = graphql(queries.NAV_LIST, {}, "category menu").get("navList")
    if not rows:
        raise UdemyUpstreamError("category menu: the answer has no categories")
    return rows


def fetch_topic_search(words):
    return graphql(queries.TOPIC_SEARCH, {"query": words, "limit": TOPIC_SEARCH_LIMIT},
                   f"topics {words!r}").get("topicSearch") or []


def fetch_topic(topic_id):
    """One topic by id -> the raw record, or None."""
    return graphql(queries.TOPIC, {"id": str(topic_id)}, f"topic {topic_id}").get("topic")


# ---- the JSON API ----------------------------------------------------------------------

def _api_message(payload):
    """What a 400 / 404 of the JSON API says: {"detail": ...} or {"<field>": [...]}."""
    for value in payload.values():
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, str) and value:
            return value[:300]
    return ""


def _api_once(path, params, label, missing):
    resp = _send("GET", API + path, label, API_HEADERS, params=params)
    status = resp.status_code
    if status == 404:
        if missing is not None:
            return missing
        raise UdemyNotFound(f"{label} not found")
    if status == 400:
        try:
            message = _api_message(_json(resp, label))
        except UdemyUpstreamError:
            message = ""
        raise UdemyBadRequest(message or f"the site rejected {label}")
    if status == 403:
        raise UdemyBlocked(f"HTTP 403 for {label}")
    if status != 200:
        raise UdemyUpstreamError(f"HTTP {status} for {label}")
    return _json(resp, label)


def _api(path, params, label, missing=None):
    """GET a JSON API path -> the decoded object. A 404 raises UdemyNotFound,
    or answers `missing` when one is given."""
    return _retrying(lambda: _api_once(path, params, label, missing))


def _pricing(ids, country):
    params = {"course_ids": ",".join(str(i) for i in ids), "fields[pricing_result]": PRICING_FIELDS,
              "country": country}
    courses = _api("/pricing/", params, f"prices of {len(ids)} courses").get("courses")
    return courses if isinstance(courses, dict) else {}


def fetch_prices(ids, country):
    """{course id (text): the raw price record} for the ids the site
    knows, MAX_PRICED ids per call, the calls side by side."""
    ids = [str(i) for i in ids]
    if not ids:
        return {}
    chunks = [ids[i:i + MAX_PRICED] for i in range(0, len(ids), MAX_PRICED)]
    merged = {}
    for part in side_by_side([lambda chunk=chunk: _pricing(chunk, country) for chunk in chunks]):
        merged.update(part)
    return merged


def fetch_reviews(course_id, page, ordering, rating=None, words=None):
    """One page of a course's written reviews with its rating distribution.
    Unknown course -> UdemyNotFound."""
    user_fields = REVIEW_USER_FIELDS
    if getattr(config, "UDEMY_REVIEWER_IDENTITY", False):
        user_fields += REVIEW_USER_IDENTITY_FIELDS
    params = {"courseId": course_id, "page": page, "page_size": REVIEWS_PAGE_SIZE, "is_text_review": 1,
              "include_rating_distribution": 1, "ordering": ordering,
              "fields[course_review]": REVIEW_FIELDS, "fields[user]": user_fields,
              "fields[course_review_response]": REVIEW_RESPONSE_FIELDS}
    if rating:
        params["rating"] = rating
    if words:
        params["search"] = words
    payload = _api(f"/courses/{course_id}/reviews/", params, f"reviews of course {course_id}")
    if not isinstance(payload.get("results"), list):
        raise UdemyUpstreamError(f"reviews of course {course_id}: no results in the answer")
    return payload


_PAST_THE_END = {"past_the_end": True}


def fetch_instructor_course_ids(instructor_id, page, ordering, fields="id", page_size=INSTRUCTOR_COURSES_PAGE_SIZE):
    """One page of the ids of an instructor's courses -> {count, results}.
    The site answers 404 both for an unknown instructor and for a page past
    the end: page 1 raises UdemyNotFound, a later page answers
    {"past_the_end": True}."""
    params = {"page": page, "page_size": page_size, "fields[course]": fields}
    if ordering:
        params["ordering"] = ordering
    payload = _api(f"/users/{instructor_id}/taught-profile-courses/", params, f"courses of instructor {instructor_id}",
                   missing=_PAST_THE_END if page > 1 else None)
    if payload is not _PAST_THE_END and not isinstance(payload.get("results"), list):
        raise UdemyUpstreamError(f"courses of instructor {instructor_id}: no results in the answer")
    return payload


def fetch_subcategory_topics(subcategory_id):
    """The topics of a subcategory. Unknown subcategory -> UdemyNotFound."""
    params = {"page_size": SUBCATEGORY_TOPICS_LIMIT, "locale": "en_US", "navigation_locale": "en_US"}
    payload = _api(f"/course-subcategories/{subcategory_id}/labels/", params, f"topics of subcategory {subcategory_id}")
    if not isinstance(payload.get("results"), list):
        raise UdemyUpstreamError(f"topics of subcategory {subcategory_id}: no results in the answer")
    return payload["results"]


# ---- pages -----------------------------------------------------------------------------

def _page_once(path, label):
    resp = _send("GET", SITE + path, label, PAGE_HEADERS, timeout=PAGE_TIMEOUT)
    status = resp.status_code
    if status == 404:
        return None
    if status in (301, 302, 307, 308):
        return {"redirect": resp.headers.get("location") or ""}
    if status == 403:
        raise UdemyBlocked(f"HTTP 403 for {label}")
    if status != 200:
        raise UdemyUpstreamError(f"HTTP {status} for {label}")
    return resp.text


def fetch_page(path, label):
    """A page's HTML; None for a 404; {"redirect": <location>} for a redirect."""
    return _retrying(lambda: _page_once(path, label))


def fetch_instructor_page(slug):
    """An instructor's profile page -> its HTML, or None for an unknown slug."""
    html = fetch_page(f"/user/{quote(str(slug))}/", f"instructor {slug}")
    return html if isinstance(html, str) else None


def fetch_topic_page(slug):
    """A topic's page -> its HTML, or None for an unknown slug."""
    html = fetch_page(f"/topic/{quote(str(slug))}/", f"topic {slug}")
    return html if isinstance(html, str) else None
