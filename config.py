"""Application configuration for ieee-survey-dashboard."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "papers.db"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

# gemini-1.5-flash is retired for new API keys (404). Override via GEMINI_MODEL.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_MODEL_FALLBACKS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
)

# IEEE Xplore TOC RSS feeds (punumber-based).
# Early Access papers are often included in recent TOC updates.
JOURNALS = [
    {
        "name": "IEEE Transactions on Industry Applications",
        "short": "TIA",
        "punumber": 28,
        "rss_url": "https://ieeexplore.ieee.org/rss/TOC28.XML",
    },
    {
        "name": "IEEE Transactions on Industrial Electronics",
        "short": "TIE",
        "punumber": 41,
        "rss_url": "https://ieeexplore.ieee.org/rss/TOC41.XML",
    },
    {
        "name": "IEEE Transactions on Power Electronics",
        "short": "TPEL",
        "punumber": 63,
        "rss_url": "https://ieeexplore.ieee.org/rss/TOC63.XML",
    },
    {
        "name": "IEEE Transactions on Energy Conversion",
        "short": "TEC",
        "punumber": 60,
        "rss_url": "https://ieeexplore.ieee.org/rss/TOC60.XML",
    },
]

JOURNAL_NAMES = [journal["name"] for journal in JOURNALS]
JOURNAL_BY_NAME = {journal["name"]: journal for journal in JOURNALS}

# Non-research entries frequently present in IEEE TOC RSS feeds.
SKIP_TITLE_KEYWORDS = (
    "table of contents",
    "publication information",
    "information for authors",
    "handling editors",
    "front cover",
    "inside back cover",
    "inside front cover",
    "editorial",
    "guest editorial",
    "corrections",
    "corrigendum",
    "erratum",
    "list of reviewers",
    "call for papers",
    "ieee society",
)

STATUS_UNREAD = "unread"
STATUS_READ = "read"
STATUS_FLAG = "flag"
VALID_STATUSES = (STATUS_UNREAD, STATUS_READ, STATUS_FLAG)
