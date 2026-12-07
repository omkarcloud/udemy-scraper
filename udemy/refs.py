"""Reference resolvers and the request value tables for /udemy/*.

ONE param per input: each takes a bare id, a slug or a udemy.com link, and
a resolver hands api.py one string. Resolvers raise ValueError with a
user-facing message (RefField turns it into a 400).

    course        "1565838"                       -> "1565838"   (an id is all digits)
                  "the-complete-web-development-bootcamp", or any link of
                  the course (/course/<slug>/, /course/<slug>/learn/...)
                                                  -> the slug
                  /course/1565838/ (the site redirects it) -> "1565838"
    instructor    "9685726"                       -> "9685726"
                  "joseportilla", /user/joseportilla/ -> "joseportilla"
                  (some slugs are a UUID: /user/4b4368a3-b5c8-.../)
    category      "288", "development", /courses/development/
    subcategory   "8", "web-development", "development/web-development",
                  /courses/development/web-development/
    topic         "7380", "python", /topic/python/

Which id a slug stands for is the site's to say (api.py asks it); a
resolver only settles the shape.
"""
import re
from urllib.parse import parse_qsl, quote, unquote, urlparse

SITE = "https://www.udemy.com"

_ID_RE = re.compile(r"^[0-9]{1,12}$")
# Slugs as the site writes them: letters of any script, digits, dashes,
# underscores and dots (a course slug may carry Cyrillic or CJK letters).
_SLUG_RE = re.compile(r"^[\w.\-]{1,150}$", re.UNICODE)

_NOT_A_COURSE = {"search", "draft"}


def is_id(value):
    return bool(_ID_RE.match(value or ""))


def _segments(value, what):
    """The path segments of a udemy.com link; ValueError for another site's.
    None when `value` is not a link at all."""
    value = value.strip()
    if value.startswith("//"):
        value = "https:" + value
    elif re.match(r"^(www\.)?udemy\.com/", value, re.I):
        value = "https://" + value
    if not value.lower().startswith(("http://", "https://")):
        return None
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if host != "udemy.com" and not host.endswith(".udemy.com"):
        raise ValueError(f"Must be {what}, or a udemy.com link.")
    # A copied link writes a slug's non-Latin letters percent-encoded.
    return [unquote(segment) for segment in parsed.path.split("/") if segment]


def _slug(value, message):
    if not _SLUG_RE.match(value):
        raise ValueError(message)
    return value


def resolve_course(value):
    """A course id, slug or link -> the id (digits) or the slug."""
    message = ("Must be a course id (1565838), a course slug (the-complete-web-development-bootcamp) "
               "or a udemy.com course link.")
    value = (value or "").strip()
    segments = _segments(value, "a course id or slug")
    if segments is None:
        return value if is_id(value) else _slug(value, message)
    if len(segments) < 2 or segments[0] != "course" or segments[1] in _NOT_A_COURSE:
        raise ValueError("Must be a udemy.com course link (https://www.udemy.com/course/<name>/).")
    return _slug(segments[1], message)


def resolve_instructor(value):
    """An instructor id, slug or link -> the id (digits) or the slug."""
    message = "Must be an instructor id (9685726), a profile slug (joseportilla) or a udemy.com/user/ link."
    value = (value or "").strip()
    segments = _segments(value, "an instructor id or slug")
    if segments is None:
        return value if is_id(value) else _slug(value, message)
    if len(segments) < 2 or segments[0] != "user":
        raise ValueError("Must be a udemy.com instructor link (https://www.udemy.com/user/<name>/).")
    return _slug(segments[1], message)


def resolve_category(value):
    """A category id, slug or link -> the id (digits) or the slug."""
    message = "Must be a category id (288), a slug (development) or a udemy.com/courses/ link (see categories/list)."
    value = (value or "").strip()
    segments = _segments(value, "a category id or slug")
    if segments is None:
        return value if is_id(value) else _slug(value.lower(), message)
    if len(segments) == 2 and segments[0] == "courses" and segments[1] != "search":
        return _slug(segments[1].lower(), message)
    if len(segments) > 2 and segments[0] == "courses":
        raise ValueError("That is a subcategory link: send it as `subcategory`.")
    raise ValueError("Must be a udemy.com category link (https://www.udemy.com/courses/development/).")


def resolve_subcategory(value):
    """A subcategory id, slug, category/slug pair or link -> the id
    (digits), "slug" or "category-slug/slug"."""
    message = ("Must be a subcategory id (8), a slug (web-development or development/web-development) "
               "or a udemy.com/courses/ link (see categories/list).")
    value = (value or "").strip()
    segments = _segments(value, "a subcategory id or slug")
    if segments is None:
        if is_id(value):
            return value
        segments = [segment for segment in value.split("/") if segment]
        if not 1 <= len(segments) <= 2:
            raise ValueError(message)
    elif len(segments) == 3 and segments[0] == "courses":
        segments = segments[1:]
    elif len(segments) == 2 and segments[0] == "courses":
        raise ValueError("That is a category link: send it as `category`.")
    else:
        raise ValueError("Must be a udemy.com subcategory link "
                         "(https://www.udemy.com/courses/development/web-development/).")
    return "/".join(_slug(segment.lower(), message) for segment in segments)


def resolve_topic(value):
    """A topic id, slug or link -> the id (digits) or the slug."""
    message = "Must be a topic id (7380), a slug (python) or a udemy.com/topic/ link (see topics/search)."
    value = (value or "").strip()
    segments = _segments(value, "a topic id or slug")
    if segments is None:
        return value if is_id(value) else _slug(value.lower(), message)
    if len(segments) < 2 or segments[0] != "topic":
        raise ValueError("Must be a udemy.com topic link (https://www.udemy.com/topic/python/).")
    return _slug(segments[1].lower(), message)


# What a pasted search link may carry besides its words: the site's own
# source markers and campaign tags. A filter in the link is refused (the
# filters are params of their own), so it is never silently dropped.
_SEARCH_LINK_NOISE = {"src", "kw", "locale", "persist_locale", "ref"}


def resolve_search_query(value):
    """Search words, or a udemy.com search link -> the words."""
    value = (value or "").strip()
    try:
        segments = _segments(value, "search words")
    except ValueError:
        raise ValueError("Must be search words or a udemy.com search link.")
    if segments is None:
        return value
    if segments[:2] != ["courses", "search"]:
        raise ValueError("Must be search words or a udemy.com search link (https://www.udemy.com/courses/search/?q=python).")
    params = parse_qsl(urlparse(value if "://" in value else "https://" + value.lstrip("/")).query,
                       keep_blank_values=False)
    words = " ".join(v for k, v in params if k == "q").strip()
    extra = sorted({k for k, _ in params if k != "q" and k not in _SEARCH_LINK_NOISE and not k.startswith("utm_")})
    if extra:
        raise ValueError(f"The link carries filters ({', '.join(extra)}): send the filters as params of this endpoint.")
    if not words:
        raise ValueError("The search link has no words (its q is empty).")
    return " ".join(words.split())


# ---- links -----------------------------------------------------------------------------

def course_link(slug):
    """The landing link of a course slug, as the site's own lookup wants it."""
    return f"{SITE}/course/{quote(slug)}/"


def instructor_link(slug):
    """An instructor's profile link, written as the site's own answers write it."""
    return f"{SITE}/user/{quote(str(slug))}"


def absolute(link):
    """A site-relative link ("/topic/python/") -> the full link; a full one
    as it is; None for None and ''."""
    if not link or not isinstance(link, str):
        return None
    if link.startswith("//"):
        return "https:" + link
    if link.startswith("/"):
        return SITE + link
    return link


def last_segment(link):
    """The last path segment of a link: the slug of a course, an instructor,
    a category or a topic. None when there is none."""
    if not link or not isinstance(link, str):
        return None
    segments = [segment for segment in urlparse(link).path.split("/") if segment]
    return segments[-1] if segments else None


# ---- request values --------------------------------------------------------------------
# Public value -> the site's own (the GraphQL enums of its search call).

SEARCH_SORTS = {"relevance": "RELEVANCE", "most_reviewed": "REVIEWS", "highest_rated": "RATING", "newest": "TIME"}
# A category / subcategory / topic list has no relevance order ("You cannot
# use relevance sort order with browse page trigger type").
LIST_SORTS = {name: value for name, value in SEARCH_SORTS.items() if name != "relevance"}
DEFAULT_SEARCH_SORT = "relevance"
DEFAULT_LIST_SORT = "most_reviewed"     # the site's own default on these pages

PRICES = {"free": "FREE", "paid": "PAID"}
LEVELS = {"all": "ALL_LEVELS", "beginner": "BEGINNER", "intermediate": "INTERMEDIATE", "expert": "EXPERT"}
DURATIONS = {"extra_short": "EXTRA_SHORT", "short": "SHORT", "medium": "MEDIUM", "long": "LONG",
             "extra_long": "EXTRA_LONG"}
MIN_RATINGS = {"3.0": 3.0, "3": 3.0, "3.5": 3.5, "4.0": 4.0, "4": 4.0, "4.5": 4.5}
FEATURES = {"quizzes": "mustHaveQuiz", "coding_exercises": "mustHaveCodingExercise",
            "practice_tests": "mustHavePracticeTest", "role_plays": "mustHaveRoleplay",
            "subtitles": "mustHaveClosedCaption"}

# The context the search call wants for each kind of list.
TRIGGERS = {"search": "USER_QUERY", "category": "BROWSE_CATEGORY", "subcategory": "BROWSE_SUBCATEGORY",
            "topic": "BROWSE_TOPIC"}

REVIEW_SORTS = {"most_relevant": "course_review_score__rank,-created", "newest": "-created", "oldest": "created"}
DEFAULT_REVIEW_SORT = "most_relevant"   # what a course page shows first

INSTRUCTOR_COURSE_SORTS = {"popular": "lang,-course_performance__revenue_30days", "newest": ""}
DEFAULT_INSTRUCTOR_COURSE_SORT = "popular"   # the order of the instructor's own page

DEFAULT_COUNTRY = "US"

_LANGUAGE_RE = re.compile(r"^[a-z]{2,3}([-_][a-z]{2})?$", re.I)


def language_code(value):
    """'en', 'pt-BR', 'zh_cn' -> the site's code (EN, PT_BR, ZH_CN).
    ValueError for anything that is not shaped like a language code; whether
    the site lists the language is its to say."""
    value = (value or "").strip()
    if not _LANGUAGE_RE.match(value):
        raise ValueError(f"'{value}' is not a language code (en, es, pt-BR, ...).")
    return value.replace("-", "_").upper()
