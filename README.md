# 🚀 Udemy Scraper

Udemy Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Udemy data for free.

## ✨ What Can I Get?

- 🎓 **Full details of 290K+ courses** — price & running deal, rating, students, level, length, every lecture of the curriculum, instructors, topics & subtitles
- ⭐ **Reviews of every course — 441K+ ratings on 100 Days of Code alone** — stars, text, date, reviewer, the instructor's reply & the 5-star breakdown
- 👨‍🏫 **Profiles of 90K instructors** — job title, bio, rating, reviews, students, skills, website & socials, plus every course they teach
- 🔎 **13 categories & 131 subcategories, searchable with 10 filters** — price, level, rating, video length, language, subtitles, quizzes & coding exercises, certification prep, with prices in any country's currency

## 🎓 Example: A Full Udemy Course

```json
{
  "id": 2776760,
  "title": "100 Days of Code™: The Complete Python Pro Bootcamp",
  "headline": "Master Python by building 100 projects in 100 days. Learn data science, automation, build websites, games and apps!",
  "link": "https://www.udemy.com/course/100-days-of-code",
  "rating": 4.68,
  "ratings_count": 441351,
  "students_count": 1908541,
  "badges": ["Bestseller"],
  "level": "all",
  "language": "en-US",
  "duration_seconds": 204474,
  "updated_date": "2026-11-13",
  "category": { "id": 288, "name": "Development", "slug": "development" },
  "topic": { "id": 7380, "name": "Python", "slug": "python" },
  "what_you_will_learn": ["You will master the Python programming language by building 100 unique projects over 100 days."],
  "instructors": [{ "id": 31334738, "name": "Dr. Angela Yu, Developer and Lead Instructor", "rating": 4.67, "students_count": 3589501 }],
  "price": 129.99,
  "list_price": 129.99,
  "currency": "USD",
  "content": { "lectures_count": 604, "quizzes_count": 18, "coding_exercises_count": 23, "downloadable_resources_count": 167 },
  "curriculum": [{
    "title": "Day 1 - Beginner - Working with Variables in Python to Manage Data",
    "items_count": 16,
    "items": [{ "type": "video_lecture", "title": "What you're going to get from this course", "is_previewable": true, "duration_seconds": 207 }]
  }]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Udemy Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/udemy-scraper
cd udemy-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No browser and no proxy needed: Udemy sits behind Cloudflare, and Udemy Scraper gets past it with a Safari TLS handshake, so plain HTTP from your own connection is all it takes. Want a proxy anyway? Set `UDEMY_PROXY=http://user:pass@host:port`.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/courses/details?course=100-days-of-code"
```

```json
{
  "id": 2776760,
  "title": "100 Days of Code™: The Complete Python Pro Bootcamp",
  "slug": "100-days-of-code",
  "link": "https://www.udemy.com/course/100-days-of-code",
  "rating": 4.68,
  "ratings_count": 441351,
  "students_count": 1908541,
  "badges": ["Bestseller"],
  "level": "all",
  "duration_seconds": 204474,
  "published_date": "2020-10-30",
  "updated_date": "2026-11-13",
  "subcategory": { "id": 12, "name": "Programming Languages", "slug": "programming-languages" },
  "instructors": [{ "id": 31334738, "name": "Dr. Angela Yu, Developer and Lead Instructor", "courses_count": 8 }],
  "price": 129.99,
  "currency": "USD",
  "content": { "lectures_count": 604, "quizzes_count": 18, "coding_exercises_count": 23, "assignments_count": 19 }
}
```

All 12 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

12 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Course Details | `/courses/details` | A course in full: price, deal, rating, students, every lecture |
| Course Suggestions | `/courses/suggestions` | What Udemy's search box suggests as you type |
| Search Courses | `/courses/search` | 290K+ courses with 10 filters and 4 sorts, 50 per page |
| Category Courses | `/courses/list` | The courses of a category, subcategory or topic, 50 per page |
| Course Reviews | `/courses/reviews` | Reviews with stars, text, instructor reply and the 5-star breakdown |
| Bulk Course Details / Course Prices | `/courses/bulk`, `/courses/prices` | Up to 50 courses in one call, or just their prices |
| Instructor Details / Courses | `/instructors/details`, `/instructors/courses` | A teacher's profile and every course they teach (website contacts: hosted API only) |
| Categories / Topics | `/categories/list`, `/topics/search`, `/topics/list` | Category, subcategory and topic IDs for filtering |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/udemy-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=udemy-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/udemy-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=udemy-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://udemy-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/courses/details",
    params={"course": "100-days-of-code"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Udemy Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/udemy-scraper-github-whatsapp)

[![Ask Us by Email about Udemy Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Udemy%20Scraper%20API&body=I%20need%20help%20using%20the%20Udemy%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/udemy-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/udemy-scraper)
