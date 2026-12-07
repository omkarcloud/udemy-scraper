"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from udemy import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # One course in full: price, rating, students, instructors and every lecture of its curriculum.
    save("courses_details.json", run(schemas.CourseSchema, api.course_details, course='100-days-of-code'))

    # What Udemy's search box suggests for "pyth": search phrases, courses and instructors.
    save("courses_suggestions.json", run(schemas.SuggestionsSchema, api.courses_suggestions, query='pyth'))

    # The first 50 courses for "python", each with its price, plus the filters the search offers.
    save("courses_search.json", run(schemas.CoursesSearchSchema, api.courses_search, query='python'))
