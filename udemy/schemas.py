"""Marshmallow request schemas for every /udemy/* route.

ONE param per input (never a sibling `url` / `id` pair), each an id, a
slug or a udemy.com link (refs.py):

    course        1565838, the-complete-web-development-bootcamp, or a course link
    courses       up to 50 of them, comma-separated
    instructor    9685726, joseportilla, or a /user/ link
    category      288, development, or a /courses/development/ link
    subcategory   8, web-development, development/web-development, or its link
    topic         7380, python, or a /topic/python/ link
    query         search words; courses/search also takes a search link

The choice params hand api.py the site's own value (the tables in refs.py).
`country` is the country the prices are for (US by default); the site
prices a course per country, in that country's currency.
"""
from marshmallow import ValidationError, fields, pre_load, validate, validates_schema

from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, CommaListField, CountryCodeField, PageField, PositiveInt,
                           QueryField, RefField, StrippedString, TrueOnlyFlag)
from scraper_utils.schema import max_length
from udemy import refs
from udemy.fetch import (INSTRUCTOR_COURSES_PAGE_SIZE, MAX_BULK, MAX_INSTRUCTOR_COURSE_PAGES, MAX_PRICED,
                         MAX_REVIEW_PAGES, MAX_SEARCH_PAGES, REVIEWS_PAGE_SIZE, SEARCH_PAGE_SIZE)

QUERY_MAX = 200


class CourseRefField(RefField):
    resolver = staticmethod(refs.resolve_course)


class InstructorRefField(RefField):
    resolver = staticmethod(refs.resolve_instructor)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class SubcategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_subcategory)


class TopicRefField(RefField):
    resolver = staticmethod(refs.resolve_topic)


class SearchQueryField(RefField):
    """Search words, or a udemy.com search link (its words are used)."""
    resolver = staticmethod(refs.resolve_search_query)


class CourseListField(fields.Field):
    """'1565838, 100-days-of-code, https://www.udemy.com/course/x/' -> the
    resolved courses, in the order given, each once."""

    def __init__(self, max_items, **kwargs):
        kwargs.setdefault("required", True)
        super().__init__(**kwargs)
        self.max_items = max_items

    def _deserialize(self, value, attr, data, **kwargs):
        courses = []
        for raw in str(value).split(","):
            item = raw.strip()
            if not item:
                continue
            try:
                course = refs.resolve_course(item)
            except ValueError as e:
                raise ValidationError(f"'{item[:80]}': {e}")
            if course not in courses:
                courses.append(course)
        if not courses:
            raise ValidationError("Must not be empty.")
        if len(courses) > self.max_items:
            raise ValidationError(f"At most {self.max_items} courses.")
        return courses


class LanguageListField(fields.Field):
    """'en, pt-BR' -> the site's language codes (['EN', 'PT_BR'])."""

    def __init__(self, max_items=10, **kwargs):
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)
        self.max_items = max_items

    def _deserialize(self, value, attr, data, **kwargs):
        codes = []
        for raw in str(value).split(","):
            if not raw.strip():
                continue
            try:
                code = refs.language_code(raw)
            except ValueError as e:
                raise ValidationError(str(e))
            if code not in codes:
                codes.append(code)
        if len(codes) > self.max_items:
            raise ValidationError(f"At most {self.max_items} languages.")
        return codes or None


class DefaultedChoice(ChoiceField):
    """A choice whose empty value means its default, as a missing one does."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        return self.load_default if value is None else value


class DefaultedCountry(CountryCodeField):
    """A country code whose empty value means its default, as a missing one does."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        return self.load_default if value is None else value


def _country():
    return DefaultedCountry(load_default=refs.DEFAULT_COUNTRY, metadata={
        "description": "2-letter country the prices are for, e.g. us, gb, in, de (default us); "
                       "prices come in that country's currency"})


def _optional(field_cls, description):
    return field_cls(required=False, load_default=None, metadata={"description": description})


class BaseSchema(_SharedBaseSchema):
    """The base of every /udemy/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`page=`, `sort=`: a form or an
        automation that sends every field) is the absent param. Left in, it
        lost its default, a number or a flag was refused as not valid, and a
        text with a length check was a 500 (the check got None). A required
        param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class _CourseFilters(BaseSchema):
    """The filters courses/search and courses/list share."""
    price = ChoiceField(refs.PRICES, metadata={"description": "free or paid (default: both)"})
    level = CommaListField(value_map=refs.LEVELS, max_items=len(refs.LEVELS), metadata={
        "description": "one or more of beginner, intermediate, expert, all (courses for all levels), comma-separated"})
    language = LanguageListField(metadata={
        "description": "course language, one or more codes, comma-separated, e.g. en or es,pt (default: every language)"})
    min_rating = ChoiceField(refs.MIN_RATINGS, metadata={
        "description": "lowest average rating: 3.0, 3.5, 4.0 or 4.5"})
    duration = CommaListField(value_map=refs.DURATIONS, max_items=len(refs.DURATIONS), metadata={
        "description": "video length, one or more of extra_short (under 1 hour), short (1-3), medium (3-6), "
                       "long (6-17), extra_long (17+), comma-separated"})
    subtitles = LanguageListField(metadata={
        "description": "only courses with subtitles in these languages, comma-separated codes, e.g. en,de"})
    features = CommaListField(value_map=refs.FEATURES, max_items=len(refs.FEATURES), metadata={
        "description": "only courses that have all of these, comma-separated: quizzes, coding_exercises, "
                       "practice_tests, role_plays, subtitles"})
    certification_prep = TrueOnlyFlag(metadata={
        "description": "true keeps only courses that prepare for a certification exam"})
    practice_tests_only = TrueOnlyFlag(metadata={
        "description": "true keeps only practice-test courses (no lectures)"})
    country = _country()
    page = PageField(max_page=MAX_SEARCH_PAGES, metadata={
        "description": f"page number, {SEARCH_PAGE_SIZE} courses each; Udemy serves at most {MAX_SEARCH_PAGES} pages "
                       "(10,000 courses) per search"})


class CoursesSearchSchema(_CourseFilters):
    query = SearchQueryField(validate=validate.Length(max=QUERY_MAX), metadata={
        "description": "search words, e.g. python for beginners, or a udemy.com search link"})
    sort_by = DefaultedChoice(refs.SEARCH_SORTS, load_default=refs.SEARCH_SORTS[refs.DEFAULT_SEARCH_SORT], metadata={
        "description": "relevance (default), most_reviewed, highest_rated or newest"})
    topic = _optional(TopicRefField, "only courses of this topic: a topic id (7380), slug (python) or link "
                                     "(see topics/search)")


class CoursesListSchema(_CourseFilters):
    category = _optional(CategoryRefField, "category id (288), slug (development) or link; see categories/list. "
                                           "Send exactly one of category, subcategory, topic")
    subcategory = _optional(SubcategoryRefField, "subcategory id (8), slug (web-development) or link; "
                                                 "see categories/list")
    topic = _optional(TopicRefField, "topic id (7380), slug (python) or link; see topics/search")
    sort_by = DefaultedChoice(refs.LIST_SORTS, load_default=refs.LIST_SORTS[refs.DEFAULT_LIST_SORT], metadata={
        "description": "most_reviewed (default), highest_rated or newest"})

    @validates_schema
    def _one_list(self, data, **kwargs):
        given = [name for name in ("category", "subcategory", "topic") if data.get(name)]
        if len(given) != 1:
            raise ValidationError("Send exactly one of category, subcategory, topic.", "category")


def _course():
    return CourseRefField(metadata={
        "description": "course id (1565838), slug (the-complete-web-development-bootcamp) or a udemy.com course link"})


class CourseSchema(BaseSchema):
    course = _course()
    country = _country()


class CoursesBulkSchema(BaseSchema):
    courses = CourseListField(MAX_BULK, metadata={
        "description": f"up to {MAX_BULK} course ids, slugs or links, comma-separated"})
    country = _country()


class CoursesPricesSchema(BaseSchema):
    courses = CourseListField(MAX_PRICED, metadata={
        "description": f"up to {MAX_PRICED} course ids, slugs or links, comma-separated"})
    country = _country()


class CourseReviewsSchema(BaseSchema):
    course = _course()
    rating = PositiveInt(max_value=5, metadata={
        "description": "only reviews with this many stars, 1 to 5 (4 also keeps 4.5-star reviews)"})
    query = StrippedString(load_default=None, validate=max_length(100), metadata={
        "description": "only reviews that mention these words"})
    sort_by = DefaultedChoice(refs.REVIEW_SORTS, load_default=refs.REVIEW_SORTS[refs.DEFAULT_REVIEW_SORT], metadata={
        "description": "most_relevant (default), newest or oldest"})
    page = PageField(max_page=MAX_REVIEW_PAGES, metadata={
        "description": f"page number, {REVIEWS_PAGE_SIZE} reviews each; Udemy serves at most {MAX_REVIEW_PAGES} pages "
                       "(10,000 reviews) per filter"})


class SuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the first letters or words typed, e.g. pyth"})


def _instructor():
    return InstructorRefField(metadata={
        "description": "instructor id (9685726), profile slug (joseportilla) or a udemy.com/user/ link"})


class InstructorSchema(BaseSchema):
    instructor = _instructor()


class InstructorCoursesSchema(BaseSchema):
    instructor = _instructor()
    sort_by = DefaultedChoice(refs.INSTRUCTOR_COURSE_SORTS,
                              load_default=refs.INSTRUCTOR_COURSE_SORTS[refs.DEFAULT_INSTRUCTOR_COURSE_SORT], metadata={
                                  "description": "popular (default, the order of the instructor's page) or newest"})
    country = _country()
    page = PageField(max_page=MAX_INSTRUCTOR_COURSE_PAGES, metadata={
        "description": f"page number, {INSTRUCTOR_COURSES_PAGE_SIZE} courses each"})


class CategoriesListSchema(BaseSchema):
    pass


class TopicsSearchSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "topic name or part of it, e.g. python"})


class TopicsListSchema(BaseSchema):
    subcategory = SubcategoryRefField(metadata={
        "description": "subcategory id (8), slug (web-development) or link; see categories/list"})
