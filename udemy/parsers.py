"""Raw Udemy answers -> clean dicts for every /udemy/* endpoint.

Pure functions: no network, no config. Every key of a record is always
present; a value the site does not give is null. Links are full links,
dates are ISO text, HTML becomes plain text.

Three raw shapes come in (fetch.py): GraphQL records (a course, a search
page, the category menu, topics, suggestions), the JSON API's records
(prices, reviews, a subcategory's topics) and the instructor page, whose
data sits in the page's flight text.
"""
import json
import re

from scraper_utils import flight
from scraper_utils.dates import epoch_utc, iso_day, iso_utc
from scraper_utils.text import clean, html_to_text, lower_snake, multiline, text_list
from scraper_utils.values import amount, as_dict, as_list, bool_or_none, count, g, rating, to_int

from udemy import refs

_LEVELS = {site: public for public, site in refs.LEVELS.items()}

# The search answer's filter groups -> the request param that applies each
# one, and the site's option values -> the values that param takes.
_FILTER_PARAMS = {
    "ratings": "min_rating", "language": "language", "closed_captions": "subtitles", "price": "price",
    "instructional_level": "level", "duration": "duration", "features": "features", "courseLabel": "topic",
    "certification_topics": "certification_prep",
}
_FILTER_VALUES = {
    "price": {"price-paid": "paid", "price-free": "free"},
    "duration": {"extraShort": "extra_short", "short": "short", "medium": "medium", "long": "long",
                 "extraLong": "extra_long"},
    "features": {"has_simple_quiz": "quizzes", "has_coding_exercises": "coding_exercises",
                 "has_practice_test": "practice_tests", "has_roleplay": "role_plays"},
}


def _id(value):
    """An id as a number when the site writes digits, else as it is."""
    number = to_int(value)
    return number if number is not None else clean(value)


def _named(raw):
    """{id, name, url} of a category / subcategory / topic -> {id, name, slug, link}, or None."""
    raw = as_dict(raw)
    if raw.get("id") is None and not raw.get("name"):
        return None
    link = refs.absolute(raw.get("url"))
    return {"id": _id(raw.get("id")), "name": clean(raw.get("name")), "slug": refs.last_segment(link), "link": link}


_LONE_DASH_RE = re.compile(r"^-[ \t]*\n+(?=\S)", re.M)


def _rich_text(value):
    """A description / bio the site keeps as HTML -> plain text. Udemy wraps
    each list item in a paragraph, which html_to_text writes as a dash on a
    line of its own: the dash is put back in front of its text."""
    text = html_to_text(value)
    return _LONE_DASH_RE.sub("- ", text) if text else None


# What a writer types to fill a box they have nothing to say in.
_NOTHING_SAID = {"na", "n/a", "n.a.", "none", "nil", "null", "undefined", "-", "--", "."}


def _said(text):
    """A text a person wrote, or None when it only says there is nothing
    ("NA" as a review, "None" as a course requirement)."""
    return None if text is None or text.strip().lower() in _NOTHING_SAID else text


def _said_list(values):
    """text_list() without the entries that only say there is nothing."""
    return [text for text in text_list(as_list(values)) if _said(text)]


def _locale(value):
    """'en_US' / 'en-US' -> 'en-US'."""
    value = clean(value)
    return value.replace("_", "-") if value else None


# ---- prices ----------------------------------------------------------------------------

def parse_price(raw, country=None):
    """One record of the pricing call -> the price keys of a course. None
    (an id the site has no price for) -> the same keys, all null but
    `price_country`, the country the price was asked for.

    `price` is what a buyer pays today, `list_price` the full price; a
    running deal or coupon fills `deal`."""
    raw = as_dict(raw)
    price = amount(g(raw, "price", "amount"))
    list_price = amount(g(raw, "list_price", "amount"))
    campaign = as_dict(raw.get("campaign"))
    code = clean(raw.get("code")) or clean(campaign.get("code"))
    deal = None
    if campaign or code:
        deal = {
            "code": code,
            "type": clean(campaign.get("campaign_type")),
            "starts_at": iso_utc(campaign.get("start_time")),
            "ends_at": iso_utc(campaign.get("end_time")),
            "is_public": bool_or_none(campaign.get("is_public")),
            "is_instructor_created": bool_or_none(campaign.get("is_instructor_created")),
            "is_code_shown": bool_or_none(campaign.get("show_code")),
            "uses_remaining": to_int(campaign.get("uses_remaining")),
            "maximum_uses": to_int(campaign.get("maximum_uses")),
        }
    discounted = price is not None and list_price is not None and list_price > price
    return {
        "price": price,
        "list_price": list_price,
        "currency": clean(g(raw, "price", "currency")),
        "price_country": country,
        # The site writes 100 for a free course; a discount is only one when the price is under the list price.
        "discount_percent": to_int(raw.get("discount_percent_for_display")) if discounted else (0 if raw else None),
        "deal": deal,
    }


# ---- courses ---------------------------------------------------------------------------

def _badges(raw):
    """The badge names a course card shows ("Bestseller", "Highest Rated"),
    each once: the site sends one badge per list it was earned in."""
    return text_list([g(badge, "name") for badge in as_list(raw)])


def _subtitles(raw):
    return [{
        "language": _locale(item.get("locale")),
        "type": (clean(item.get("type")) or "").lower() or None,
        "is_auto_generated": bool_or_none(item.get("automaticallyGenerated")),
    } for item in as_list(raw) if isinstance(item, dict)]


def _content_counts(raw):
    raw = as_dict(raw)
    return {
        "lectures_count": to_int(raw.get("lecturesCount")),
        "quizzes_count": to_int(raw.get("quizzesCount")),
        "coding_exercises_count": to_int(raw.get("codingExercisesCount")),
        "practice_tests_count": to_int(raw.get("practiceTestsCount")),
        "practice_test_questions_count": to_int(raw.get("practiceTestQuestionsCount")),
        "assignments_count": to_int(raw.get("practiceAssignmentsCount")),
        "role_plays_count": to_int(raw.get("rolePlaysCount")),
        "downloadable_resources_count": to_int(raw.get("downloadableResourcesCount")),
    }


def _card_instructor(raw):
    link = refs.absolute(raw.get("url"))
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "slug": refs.last_segment(link),
        "link": link,
        "image": clean(g(raw, "images", "px50x50")),
    }


def _full_instructor(raw):
    return {
        **_card_instructor(raw),
        "rating": rating(raw.get("averageRating")),
        "courses_count": to_int(raw.get("courseCount")),
        "students_count": to_int(raw.get("learnerCount")),
        "topics": [topic for topic in (_named(t) for t in as_list(raw.get("courseTopics"))) if topic],
    }


def _categories(raw, main_categories):
    """A course's categories -> (its category, the others). A course sits in
    one category of the site's menu and, some of them, in partner
    collections the site also files as categories ("Vodafone", "Udemy Free
    Resource Center"). `main_categories` is the set of the menu's category
    ids; without it the first category counts as the course's own."""
    rows = [row for row in as_list(raw) if isinstance(row, dict)]
    main = next((row for row in rows if main_categories and _id(row.get("id")) in main_categories), None)
    if main is None and rows and not main_categories:
        main = rows[0]
    return main, [row for row in rows if row is not main]


def _base(raw, main_categories=None):
    """The keys a search row and a full record share, without instructors,
    content counts and price."""
    link = clean(raw.get("urlCourseLanding"))
    category, others = _categories(raw.get("categories"), main_categories)
    images = as_dict(raw.get("images"))
    return {
        "id": _id(raw.get("id")),
        "title": clean(raw.get("title")),
        "headline": clean(raw.get("headline")),
        "slug": refs.last_segment(link),
        "link": link,
        "image": clean(images.get("px750x422")),
        "thumbnail": clean(images.get("px240x135")),
        "rating": rating(g(raw, "rating", "average")),
        "ratings_count": to_int(g(raw, "rating", "count")),
        "students_count": to_int(g(raw, "enrollments", "count")),
        "badges": _badges(raw.get("badges")),
        "is_free": bool_or_none(raw.get("isFree")),
        "is_practice_test_course": bool_or_none(raw.get("isPracticeTestCourse")),
        "has_certificate": bool_or_none(raw.get("hasCertificate")),
        "is_enrollable": bool_or_none(raw.get("enrollable")),
        "level": _LEVELS.get(raw.get("level"), (clean(raw.get("level")) or "").lower() or None),
        "language": _locale(raw.get("locale")),
        "duration_seconds": to_int(raw.get("durationInSeconds")),
        "published_date": iso_day(raw.get("publishedOn")),
        "updated_date": iso_day(raw.get("updatedOn")),
        "category": _named(category),
        "subcategory": _named(g(category, "subcategories", 0)),
        "other_categories": [named for named in (_named(row) for row in others) if named],
        "topic": _named(raw.get("primaryTopic")),
        "what_you_will_learn": _said_list(raw.get("learningOutcomes")),
        "requirements": _said_list(raw.get("prerequisites")),
        "target_audience": _said_list(raw.get("targetAudience")),
        "subtitles": _subtitles(raw.get("captions")),
    }


def parse_card(raw, price=None, country=None, main_categories=None):
    """A course of a search / list / instructor page -> one row. `price` is
    its raw pricing record (None = the site sent none) for `country`;
    `main_categories` the ids of the menu's categories (_categories)."""
    return {
        **_base(raw, main_categories),
        "instructors": [_card_instructor(i) for i in as_list(raw.get("instructors")) if isinstance(i, dict)],
        "content": _content_counts(g(raw, "curriculum", "contentCounts")),
        **parse_price(price, country),
    }


def _item(raw):
    """One curriculum item. `type` is the site's own kind: video_lecture,
    article_lecture, quiz, coding_exercise, practice_test, ..."""
    return {
        "id": _id(raw.get("id")),
        "type": lower_snake(_snake_words(raw.get("__typename"))),
        "title": clean(raw.get("title")),
        "is_previewable": bool_or_none(raw.get("isPreviewable")),
        "duration_seconds": to_int(raw.get("durationInSeconds")),
        "questions_count": to_int(raw.get("questionsCount")),
        "link": clean(raw.get("urlLanding")),
    }


def _snake_words(name):
    """'VideoLecture' -> 'Video Lecture' (lower_snake does the rest)."""
    out = []
    for char in str(name or ""):
        if char.isupper() and out:
            out.append(" ")
        out.append(char)
    return "".join(out)


def _section(raw):
    items = [_item(i) for i in as_list(raw.get("items")) if isinstance(i, dict)]
    return {
        "id": _id(raw.get("id")) or None,      # a practice-test course has one section, numbered 0
        "title": clean(raw.get("title")),
        "description": _rich_text(raw.get("description")),
        "items_count": len(items),
        "duration_seconds": sum(item["duration_seconds"] or 0 for item in items),
        "items": items,
    }


def _accreditation(raw):
    return {
        "type": clean(raw.get("type")),
        "subject": clean(raw.get("subject")),
        "level": clean(raw.get("level")),
        "credits": amount(raw.get("creditCount")),
        "compliant_since": iso_day(raw.get("compliantSince")),
    }


def _owner(raw):
    """The account a course belongs to (one of its instructors)."""
    raw = as_dict(raw)
    if raw.get("id") is None:
        return None
    link = refs.absolute(raw.get("url"))
    return {"id": _id(raw.get("id")), "name": clean(raw.get("name")), "slug": refs.last_segment(link), "link": link}


def parse_course(raw, price=None, country=None, main_categories=None):
    """A full course record -> the details answer (None stays None)."""
    if not isinstance(raw, dict):
        return None
    base = _base(raw, main_categories)
    promo = as_dict(raw.get("promoVideo"))
    sections = [_section(s) for s in as_list(g(raw, "curriculum", "sections")) if isinstance(s, dict)]
    record = {}
    for key, value in base.items():
        record[key] = value
        if key == "headline":
            record["description"] = _rich_text(raw.get("description"))
        elif key == "link":
            record["learn_link"] = clean(raw.get("urlCourseTaking"))
            record["enroll_link"] = clean(raw.get("urlAutoEnroll"))
        elif key == "is_enrollable":
            record["is_published"] = bool_or_none(raw.get("isPublished"))
            record["is_private"] = bool_or_none(raw.get("private"))
        elif key == "duration_seconds":
            record["video_duration_seconds"] = to_int(raw.get("durationVideoContent"))
        elif key == "topic":
            record["topics"] = [topic for topic in (_named(t) for t in as_list(raw.get("topics"))) if topic]
    record.update({
        "accreditations": [_accreditation(a) for a in as_list(raw.get("accreditations")) if isinstance(a, dict)],
        "promo_video": {"link": clean(promo.get("url")), "expires_at": epoch_utc(promo.get("expiresOn"))}
        if promo.get("url") else None,
        "owner": _owner(raw.get("owner")),
        "instructors": [_full_instructor(i) for i in as_list(raw.get("instructors")) if isinstance(i, dict)],
        **parse_price(price, country),
        "content": _content_counts(g(raw, "curriculum", "contentCounts")),
        "curriculum": sections,
    })
    return record


def _filter(raw):
    key = raw.get("key")
    values = _FILTER_VALUES.get(key, {})
    return {
        "param": _FILTER_PARAMS.get(key),
        "name": clean(raw.get("label")),
        "options": [{
            "value": values.get(bucket.get("value"), clean(bucket.get("value"))),
            "name": clean(bucket.get("label")),
            "count": to_int(bucket.get("countWithFilterApplied")),
            "is_selected": bool_or_none(bucket.get("isSelected")),
        } for bucket in as_list(raw.get("buckets")) if isinstance(bucket, dict)],
    }


def parse_search(result):
    """The raw `courseSearch` object -> {courses (raw records, for
    parse_card once their prices are known), total_count, filters}."""
    courses = [row["course"] for row in as_list(result.get("results"))
               if isinstance(row, dict) and isinstance(row.get("course"), dict)]
    return {
        "courses": courses,
        "total_count": count(to_int(result.get("count")) or 0),
        "filters": [_filter(f) for f in as_list(result.get("filterOptions")) if isinstance(f, dict)],
    }


# ---- reviews ---------------------------------------------------------------------------

def _reviewer(raw, identity):
    """The reviewer as a course page shows them: the short name ("Gavin
    M.") and picture. `identity` adds what the call also knows and no page
    shows (config.UDEMY_REVIEWER_IDENTITY)."""
    raw = as_dict(raw)
    reviewer = {
        "name": clean(raw.get("public_display_name")),
        "image": clean(raw.get("image_50x50")),
    }
    if identity:
        reviewer["full_name"] = clean(raw.get("display_name"))
        reviewer["job_title"] = clean(raw.get("job_title"))
        reviewer["link"] = refs.absolute(raw.get("url"))
    return reviewer


def _reply(raw):
    if not isinstance(raw, dict):
        return None
    author = as_dict(raw.get("user"))
    return {
        "text": multiline(raw.get("content")),
        "created_at": iso_utc(raw.get("created")),
        "updated_at": iso_utc(raw.get("modified")),
        # The instructor answers under their public name.
        "author": {"name": clean(author.get("display_name")) or clean(author.get("title")),
                   "image": clean(author.get("image_50x50"))},
    }


def parse_review(raw, identity=False):
    return {
        "id": _id(raw.get("id")),
        "rating": rating(raw.get("rating")),
        "text": _said(multiline(raw.get("content"))),
        "created_at": iso_utc(raw.get("created")),
        "updated_at": iso_utc(raw.get("user_modified")) or iso_utc(raw.get("modified")),
        "reviewer": _reviewer(raw.get("user"), identity),
        "reply": _reply(raw.get("response")),
    }


def parse_reviews(payload, identity=False):
    """A page of the review call -> {reviews, matching_count,
    rating_distribution}. The distribution counts every rating of the
    course, written or not, whatever the filter."""
    distribution = sorted((
        {"rating": to_int(item.get("rating")), "count": count(to_int(item.get("count")) or 0)}
        for item in as_list(payload.get("rating_distribution")) if isinstance(item, dict)),
        key=lambda item: -(item["rating"] or 0))
    return {
        "matching_count": count(to_int(payload.get("count")) or 0),
        "rating_distribution": distribution,
        "reviews": [parse_review(r, identity) for r in as_list(payload.get("results")) if isinstance(r, dict)],
    }


# ---- instructors -----------------------------------------------------------------------

_SOCIAL = (("twitter", "url_twitter"), ("facebook", "url_facebook"), ("linkedin", "url_linkedin"),
           ("youtube", "url_youtube"), ("instagram", "url_instagram"), ("tiktok", "url_tiktok"))
_COVERS = ("cover_photo_2880x974", "cover_photo_1440x487", "cover_photo_1280x433", "cover_photo_1080x365",
           "cover_photo_960x400")


def instructor_profile(html):
    """The raw profile object of an instructor page plus what stands beside
    it: (profile, slug, is_partner). (None, None, None) for a page that
    carries no profile (the site's not-found page)."""
    rows = flight.rows(html or "")
    holders = flight.props_with(rows, "profile", "isInstructorPartner")
    profile = as_dict(g(holders, 0, "profile"))
    if not profile.get("id"):
        return None, None, None
    slug = None
    for props in flight.props_with(rows, "instructorId", "urlTitle"):
        if str(props.get("instructorId")) == str(profile.get("id")):
            slug = clean(props.get("urlTitle"))
            break
    return profile, slug, bool_or_none(g(holders, 0, "isInstructorPartner"))


def _featured_course(raw):
    """A course an instructor pins to the top of their profile."""
    link = (refs.absolute(raw.get("url")) or "").rstrip("/") or None
    return {
        "id": _id(raw.get("id")),
        "title": clean(raw.get("title")),
        "headline": clean(raw.get("headline")),
        "slug": refs.last_segment(link),
        "link": link,
        "image": clean(raw.get("image_750x422")) or clean(raw.get("image_100x100")),
        "rating": rating(raw.get("rating")),
        "ratings_count": to_int(raw.get("num_reviews")),
        "students_count": to_int(raw.get("num_subscribers")),
    }


def parse_instructor(html):
    """An instructor page -> the details answer; None for a page without a
    published instructor's profile."""
    profile, slug, is_partner = instructor_profile(html)
    if not profile or profile.get("is_published_instructor") is False:
        return None
    video = clean(profile.get("video_intro_url"))
    return {
        "id": _id(profile.get("id")),
        "name": clean(profile.get("display_name")),
        "slug": slug,
        "link": refs.instructor_link(slug) if slug else None,
        "job_title": clean(profile.get("job_title")),
        "bio": _rich_text(profile.get("description")),
        "image": clean(profile.get("image_200_H")) or clean(profile.get("image_100x100")),
        "cover_image": next((clean(profile.get(key)) for key in _COVERS if clean(profile.get(key))), None),
        "intro_video": {"link": video, "thumbnail": clean(profile.get("video_intro_thumbnail_url"))} if video else None,
        "language": _locale(profile.get("locale")),
        "is_partner": is_partner,
        "rating": rating(profile.get("avg_rating")),
        "reviews_count": to_int(profile.get("total_num_reviews")),
        "students_count": to_int(profile.get("total_num_students")),
        "courses_count": to_int(profile.get("num_published_courses")),
        "skills": text_list([g(skill, "skill_title") for skill in as_list(profile.get("skills"))]),
        "featured_courses": [_featured_course(c) for c in as_list(profile.get("featured_courses"))
                             if isinstance(c, dict)],
        "website": clean(profile.get("url_personal_website")),
        "social": {name: clean(profile.get(key)) for name, key in _SOCIAL},
    }


def instructor_slug_of(rows, instructor_id):
    """The profile slug of an instructor, read from the `visible_instructors`
    of their course rows; None when no row names them."""
    for row in as_list(rows):
        for person in as_list(g(row, "visible_instructors")):
            if str(g(person, "id")) == str(instructor_id):
                slug = refs.last_segment(g(person, "url"))
                if slug:
                    return slug
    return None


# ---- categories, topics, suggestions ---------------------------------------------------

def parse_categories(rows):
    """The category menu -> [{id, name, slug, link, subcategories: [...]}]."""
    categories = []
    for row in as_list(rows):
        category = _named(g(row, "category"))
        if not category:
            continue
        category["subcategories"] = [sub for sub in (_named(g(child, "subcategory"))
                                                     for child in as_list(g(row, "children"))) if sub]
        categories.append(category)
    return categories


def parse_topic(raw):
    """A topic record -> {id, name, slug, link, learners_count, groups}; None stays None."""
    topic = _named(raw)
    if not topic:
        return None
    topic["learners_count"] = to_int(g(raw, "stats", "learnerCount"))
    topic["groups"] = [{"id": _id(group.get("id")), "name": clean(group.get("name"))}
                       for group in as_list(g(raw, "groups")) if isinstance(group, dict)]
    return topic


def parse_topics(rows):
    return [topic for topic in (parse_topic(row) for row in as_list(rows)) if topic]


def parse_subcategory_topics(rows):
    """The topics of a subcategory -> [{id, name, slug, link}]."""
    topics = []
    for row in as_list(rows):
        if not isinstance(row, dict):
            continue
        link = (refs.absolute(row.get("url") or row.get("topic_channel_url")) or "").rstrip("/") or None
        topics.append({"id": _id(row.get("id")), "name": clean(row.get("display_name")) or clean(row.get("title")),
                       "slug": refs.last_segment(link), "link": link})
    return topics


_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def topic_id_of_page(html):
    """The id of the topic a topic page is about, from the page's own data; None when it has none."""
    match = _NEXT_DATA_RE.search(html or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return None
    return clean(g(data, "props", "pageProps", "topic", "id"))


_SUGGESTION_TYPES = {"SearchAutocompleteLogItem": "search", "Course": "course", "CourseInstructor": "instructor"}


def parse_suggestions(rows):
    """The search box's suggestions -> rows of one shape: a `search` phrase,
    a `course` or an `instructor` (id, link and image are null for a phrase)."""
    suggestions = []
    for row in as_list(rows):
        item = as_dict(g(row, "item"))
        kind = _SUGGESTION_TYPES.get(item.get("__typename"))
        if not kind:
            continue
        link = refs.absolute(item.get("urlCourseLanding") or item.get("url"))
        suggestions.append({
            "type": kind,
            "text": clean(item.get("phrase") or item.get("title") or item.get("name")),
            "id": _id(item.get("id")) if kind != "search" else None,
            "slug": refs.last_segment(link),
            "link": link,
            "image": clean(g(item, "images", "px50x50")),
            "instructor_names": text_list([g(person, "name") for person in as_list(item.get("instructors"))]),
        })
    return suggestions
