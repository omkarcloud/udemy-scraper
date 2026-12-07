"""Cache TTL per /udemy/* endpoint (cache.py, keyed on the validated params).
The lookups several endpoints share (the category menu, a slug's id) are
cached once and reused.
"""
from datetime import timedelta

# A result page with its prices. Rankings move slowly; a deal starts or
# ends a few times a month, and the site's own pages cache prices for longer.
SEARCH_CACHE = timedelta(hours=1)
# A full course. Its trailer link is signed for about 4 hours from the
# moment it is read, so a cached answer must be younger than that with
# time left to play it.
DETAILS_CACHE = timedelta(hours=2)
# Prices alone: the endpoint a price tracker polls.
PRICES_CACHE = timedelta(minutes=30)
# A busy course gets new reviews every hour, most get a few a week.
REVIEWS_CACHE = timedelta(hours=3)
# Typing suggestions follow what people search: steady within a day.
SUGGESTIONS_CACHE = timedelta(hours=12)
# A profile's text and links change rarely; its student and review totals grow daily.
INSTRUCTOR_CACHE = timedelta(hours=12)
# An instructor publishes a course now and then; the rows carry prices, like a search page.
INSTRUCTOR_COURSES_CACHE = timedelta(hours=1)
# The category menu (13 categories, 131 subcategories on 2026-12-05) and a
# subcategory's topics: the site's own structure, changed a few times a year.
MENU_CACHE = timedelta(hours=24)
TOPICS_CACHE = timedelta(hours=24)
# What id a course, instructor or topic slug stands for: fixed for its life.
ID_CACHE = timedelta(days=7)
