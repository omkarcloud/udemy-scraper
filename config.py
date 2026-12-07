"""Configuration for the Udemy Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

No proxy needed: Udemy answers your own connection. The scraper speaks to it
with a Safari TLS handshake, which is what gets it past Udemy's Cloudflare
bot check.

    PORT          port the API listens on (default 8000)
    UDEMY_PROXY   optional proxy URL for every request, e.g. http://user:pass@host:port
                  (default: none, requests go out from your own connection)
    CACHE         0 fetches anew on every call (default 1: an answer is kept in memory for
                  a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

UDEMY_PROXY = os.environ.get("UDEMY_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
UDEMY_BLOCK_HOLD_S = 300
UDEMY_EXIT = UDEMY_PROXY      # the exit every session leaves through: your proxy, or direct
UDEMY_FALLBACK_EXIT = None
UDEMY_REVIEWER_IDENTITY = False
