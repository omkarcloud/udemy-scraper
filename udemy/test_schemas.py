"""Offline tests for the /udemy/* request schemas.

    python -m pytest udemy/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from udemy import schemas  # noqa: E402


def test_search_defaults():
    assert schemas.CoursesSearchSchema().load({"query": "  python   for beginners "}) == {
        "query": "python for beginners", "sort_by": "RELEVANCE", "topic": None, "price": None, "level": None,
        "language": None, "min_rating": None, "duration": None, "subtitles": None, "features": None,
        "certification_prep": None, "practice_tests_only": None, "country": "US", "page": 1}


def test_search_takes_a_search_link():
    loaded = schemas.CoursesSearchSchema().load(
        {"query": "https://www.udemy.com/courses/search/?q=machine+learning&src=ukw"})
    assert loaded["query"] == "machine learning"
    with pytest.raises(ValidationError, match="filters"):
        schemas.CoursesSearchSchema().load({"query": "https://www.udemy.com/courses/search/?q=x&lang=es"})


def test_search_filters_map_to_the_sites_values():
    loaded = schemas.CoursesSearchSchema().load({
        "query": "python", "sort_by": "Highest_Rated", "price": "FREE", "level": "beginner, expert,beginner",
        "language": "en, pt-BR", "min_rating": "4.5", "duration": "short,extra_long", "subtitles": "de",
        "features": "quizzes,subtitles", "certification_prep": "true", "practice_tests_only": "1",
        "topic": "https://www.udemy.com/topic/python/", "country": "gb", "page": "200"})
    assert loaded == {
        "query": "python", "sort_by": "RATING", "price": "FREE", "level": ["BEGINNER", "EXPERT"],
        "language": ["EN", "PT_BR"], "min_rating": 4.5, "duration": ["SHORT", "EXTRA_LONG"], "subtitles": ["DE"],
        "features": ["mustHaveQuiz", "mustHaveClosedCaption"], "certification_prep": True,
        "practice_tests_only": True, "topic": "python", "country": "GB", "page": 200}


@pytest.mark.parametrize("params", [
    {},                                                 # query is required
    {"query": ""},
    {"query": "x" * 201},
    {"query": "python", "sort_by": "cheapest"},
    {"query": "python", "price": "cheap"},
    {"query": "python", "level": "beginner,guru"},
    {"query": "python", "language": "english"},
    {"query": "python", "min_rating": "4.2"},           # the site offers 3.0, 3.5, 4.0, 4.5
    {"query": "python", "duration": "tiny"},
    {"query": "python", "features": "labs"},
    {"query": "python", "certification_prep": "false"},  # a switch: true or absent
    {"query": "python", "country": "zz"},
    {"query": "python", "page": "0"},
    {"query": "python", "page": "201"},
    {"query": "python", "category": "development"},     # not a search param: never silently ignored
    {"query": "python", "limit": "10"},
])
def test_search_rejects(params):
    with pytest.raises(ValidationError):
        schemas.CoursesSearchSchema().load(params)


def test_empty_values_mean_the_default():
    loaded = schemas.CoursesSearchSchema().load({"query": "python", "sort_by": "", "country": "", "price": ""})
    assert (loaded["sort_by"], loaded["country"], loaded["price"]) == ("RELEVANCE", "US", None)
    assert schemas.CoursesListSchema().load({"topic": "python", "sort_by": ""})["sort_by"] == "REVIEWS"
    assert schemas.InstructorCoursesSchema().load({"instructor": "x", "sort_by": ""})["sort_by"] == \
        "lang,-course_performance__revenue_30days"


def test_list_takes_exactly_one_of_category_subcategory_topic():
    schema = schemas.CoursesListSchema()
    assert schema.load({"category": "https://www.udemy.com/courses/development/"})["category"] == "development"
    assert schema.load({"subcategory": "Development/Web-Development"})["subcategory"] == "development/web-development"
    assert schema.load({"topic": "7380", "sort_by": "newest"})["sort_by"] == "TIME"
    for params in ({}, {"category": "288", "topic": "python"}, {"category": "", "page": "2"}):
        with pytest.raises(ValidationError, match="exactly one"):
            schema.load(params)
    with pytest.raises(ValidationError):
        schema.load({"category": "288", "sort_by": "relevance"})          # a list has no relevance order
    with pytest.raises(ValidationError, match="subcategory"):
        schema.load({"category": "https://www.udemy.com/courses/development/web-development/"})


def test_course_schema():
    assert schemas.CourseSchema().load({"course": "1565838"}) == {"course": "1565838", "country": "US"}
    loaded = schemas.CourseSchema().load({"course": "https://www.udemy.com/course/100-days-of-code/?couponCode=X",
                                          "country": "in"})
    assert loaded == {"course": "100-days-of-code", "country": "IN"}
    for params in ({}, {"course": ""}, {"course": "https://example.com/course/x/"},
                   {"course": "1565838", "id": "1565838"}, {"course": "1565838", "url": "x"}):
        with pytest.raises(ValidationError):
            schemas.CourseSchema().load(params)


def test_course_lists():
    loaded = schemas.CoursesBulkSchema().load(
        {"courses": "1565838, 100-days-of-code,https://www.udemy.com/course/100-days-of-code/, ,1565838"})
    assert loaded == {"courses": ["1565838", "100-days-of-code"], "country": "US"}
    fifty = ",".join(str(n) for n in range(1, 51))
    assert len(schemas.CoursesPricesSchema().load({"courses": fifty})["courses"]) == 50
    for params in ({}, {"courses": ""}, {"courses": " , "}, {"courses": fifty + ",51"},
                   {"courses": "1565838,https://example.com/course/x/"}):
        with pytest.raises(ValidationError):
            schemas.CoursesBulkSchema().load(params)
        with pytest.raises(ValidationError):
            schemas.CoursesPricesSchema().load(params)


def test_reviews_schema():
    assert schemas.CourseReviewsSchema().load({"course": "1565838"}) == {
        "course": "1565838", "rating": None, "query": None, "sort_by": "course_review_score__rank,-created", "page": 1}
    loaded = schemas.CourseReviewsSchema().load(
        {"course": "1565838", "rating": "4", "query": " great  course ", "sort_by": "newest", "page": "100"})
    assert loaded == {"course": "1565838", "rating": 4, "query": "great course", "sort_by": "-created", "page": 100}
    for params in ({"course": "1", "rating": "6"}, {"course": "1", "rating": "0"}, {"course": "1", "page": "101"},
                   {"course": "1", "sort_by": "best"}, {"course": "1", "query": "x" * 101}):
        with pytest.raises(ValidationError):
            schemas.CourseReviewsSchema().load(params)
    assert schemas.CourseReviewsSchema().load({"course": "1", "query": ""})["query"] is None


def test_instructor_schemas():
    assert schemas.InstructorSchema().load({"instructor": "https://www.udemy.com/user/joseportilla/"}) == \
        {"instructor": "joseportilla"}
    loaded = schemas.InstructorCoursesSchema().load({"instructor": "9685726", "sort_by": "newest", "page": "3"})
    assert loaded == {"instructor": "9685726", "sort_by": "", "country": "US", "page": 3}
    for params in ({}, {"instructor": "https://www.udemy.com/course/x/"}, {"instructor": "a b"}):
        with pytest.raises(ValidationError):
            schemas.InstructorSchema().load(params)


def test_small_schemas():
    assert schemas.CategoriesListSchema().load({}) == {}
    with pytest.raises(ValidationError):
        schemas.CategoriesListSchema().load({"page": "2"})
    assert schemas.SuggestionsSchema().load({"query": " pyth "}) == {"query": "pyth"}
    assert schemas.TopicsSearchSchema().load({"query": "python"}) == {"query": "python"}
    assert schemas.TopicsListSchema().load({"subcategory": "8"}) == {"subcategory": "8"}
    for schema in (schemas.SuggestionsSchema, schemas.TopicsSearchSchema, schemas.TopicsListSchema):
        with pytest.raises(ValidationError):
            schema().load({})


def test_every_field_says_what_it_takes():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and name.endswith("Schema"):
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"


# ---- empty params (a form or an automation that sends every field) -------------------

from marshmallow import Schema as _Schema  # noqa: E402
from schema_fields import load_query as _load_query  # noqa: E402

_REQUIRED = {"course": "1565838",
             "courses": "1565838,567828",
             "query": "python",
             "instructor": "joseportilla",
             "subcategory": "web-development"}
# what a schema needs besides the values above before it loads at all
_ALSO = {"CoursesListSchema": {"category": "development"}}
_EVERY_SCHEMA = [value for value in vars(schemas).values()
                 if isinstance(value, type) and issubclass(value, _Schema) and value.__module__ == schemas.__name__
                 and value is not schemas.BaseSchema and not value.__name__.startswith("_")]


@pytest.mark.parametrize("schema", _EVERY_SCHEMA, ids=lambda s: s.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema):
    # `page=` was refused as not a valid integer, `sort=` lost its default, a text with a length check was a 500
    fields = {field.data_key or name: field for name, field in schema().fields.items()}
    also = _ALSO.get(schema.__name__, {})
    base = {**{key: _REQUIRED[key] for key, field in fields.items() if field.required}, **also}
    expected, error = _load_query(schema, base)
    assert error is None, error
    for key, field in fields.items():
        for empty in ("", "  "):
            data, error = _load_query(schema, dict(base, **{key: empty}))
            if field.required:
                assert data is None and key in error["errors"], key
            elif key not in also:
                assert error is None and data == expected, key
    everything = {key: "" for key in fields if key not in base}
    assert _load_query(schema, dict(base, **everything)) == (expected, None)
