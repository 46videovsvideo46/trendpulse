"""Site settings. Edit SITE_* before going live; secrets come from environment variables."""
import os

SITE_NAME = (os.getenv("SITE_NAME") or "NextLevelWire")
SITE_TAGLINE = "Game news and release dates, GTA 6 guides, Roblox codes, esports calendars and anime times"
# Full public URL, no trailing slash. Set to your domain once you have it.
SITE_URL = (os.getenv("SITE_URL") or "https://nextlevelwire.com").rstrip("/")
CONTACT_EMAIL = (os.getenv("CONTACT_EMAIL") or "contact@example.com")

# Google AdSense publisher id, e.g. "ca-pub-1234567890123456". Empty = no ads.
ADSENSE_CLIENT = (os.getenv("ADSENSE_CLIENT") or "")

# Google Search Console HTML-tag verification code (content="..." value).
GSC_VERIFICATION = (os.getenv("GSC_VERIFICATION") or "")

# Bing Webmaster Tools msvalidate.01 code.
BING_VERIFICATION = (os.getenv("BING_VERIFICATION") or "")

# Google Analytics 4 measurement id, e.g. "G-XXXXXXXXXX". Empty = no analytics.
GA_ID = (os.getenv("GA_ID") or "")

# IndexNow key (public by design: it is also served as /<key>.txt).
INDEXNOW_KEY = "3a6b8a13639eb9266f9ddfe026b42fca"

# Any OpenAI-compatible chat API. Default is Google Gemini's free tier.
LLM_API_KEY = (os.getenv("LLM_API_KEY") or "")
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai")
LLM_MODEL = (os.getenv("LLM_MODEL") or "gemini-flash-latest,gemini-flash-lite-latest,gemini-3-flash-preview")
SUMMARIES_PER_RUN = int((os.getenv("SUMMARIES_PER_RUN") or "4"))
# Quality over volume: at most this many new articles per rolling 24 hours (all categories).
DAILY_ARTICLES = int((os.getenv("DAILY_ARTICLES") or "8"))
# News is indexable only if it links to our own data pages or comes from a first-hand source.
OFFICIAL_SOURCES = {"Roblox DevForum", "OpenAI", "Google AI", "Hugging Face"}
# AI model pages below this many likes stay out of search (too little to say about them).
MODEL_INDEX_MIN_LIKES = 5000
# "Games like X" pages exist only for this many of the biggest games.
LIKE_PAGES = 25
# Stories older than this are not worth writing up any more.
MAX_SUMMARY_AGE_HOURS = 24
# A game page goes into the sitemap (and is indexable) only after this many days of tracking.
GAME_INDEX_MIN_DAYS = 3
# ...or at once, if the game is already big (people search for it by name).
GAME_INDEX_MIN_VISITS = 50_000_000
# ...and only if it had at least this many players at once. 30 Dec 2026: Google dropped almost
# every inner page of the young site, so only pages people really search for stay indexable.
GAME_INDEX_MIN_PEAK = 50_000
# Anime pages in search: only shows that are airing or coming and that many people follow (2 Jan 2027).
ANIME_INDEX_MIN_POPULARITY = 40_000

# Public repo of this site (the status app reads its robot runs).
GITHUB_REPO = "46videovsvideo46/trendpulse"

CATEGORIES = {
    "roblox": {
        "title": "Roblox",
        "description": "Roblox updates, events, new games and creator news.",
        "audience": "Roblox players and creators",
        "feeds": [
            ("Roblox DevForum", "https://devforum.roblox.com/c/updates/announcements/36.rss"),
            ("Dexerto", "https://www.dexerto.com/roblox/feed/"),
            ("Pocket Tactics", "https://www.pockettactics.com/roblox/feed"),
            ("PCGamesN", "https://www.pcgamesn.com/roblox/feed"),
            ("Destructoid", "https://www.destructoid.com/tag/roblox/feed/"),
        ],
    },
    "games": {
        "title": "Games",
        "description": "New games, updates, release dates and tournaments, collected from gaming sites and official blogs several times a day.",
        "audience": "people who play video games",
        "feeds": [],      # read by games.py
    },
    "ai": {
        "title": "AI",
        "description": "New AI models, tools and research, explained briefly.",
        "audience": "people who use AI tools",
        "feeds": [
            ("TechCrunch", "https://techcrunch.com/category/artificial-intelligence/feed/"),
            ("The Verge", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
            ("Ars Technica", "https://arstechnica.com/ai/feed/"),
            ("MIT Technology Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
            ("Hugging Face", "https://huggingface.co/blog/feed.xml"),
            ("OpenAI", "https://openai.com/news/rss.xml"),
            ("Google AI", "https://blog.google/technology/ai/rss/"),
            ("Wired", "https://www.wired.com/feed/tag/ai/latest/rss"),
            ("The Decoder", "https://the-decoder.com/feed/"),
            ("MarkTechPost", "https://www.marktechpost.com/feed/"),
            ("ZDNET", "https://www.zdnet.com/topic/artificial-intelligence/rss.xml"),
            ("SiliconANGLE", "https://siliconangle.com/category/ai/feed/"),
        ],
    },
    "anime": {
        "title": "Anime",
        "description": "Anime news, new seasons, trailers and announcements.",
        "audience": "anime fans",
        "feeds": [
            ("Anime News Network", "https://www.animenewsnetwork.com/news/rss.xml?ann-edition=w"),
            ("Crunchyroll News", "https://cr-news-api-service.prd.crunchyrollsvc.com/v1/en-US/rss"),
            ("Anime Corner", "https://animecorner.me/feed/"),
            ("CBR", "https://www.cbr.com/feed/category/anime/"),
            ("Siliconera", "https://www.siliconera.com/category/anime/feed/"),
        ],
    },
}

MAX_ITEM_AGE_DAYS = 3          # skip feed entries older than this on first sight
KEEP_UNSUMMARIZED = 300        # link-only cards kept per category
USER_AGENT = "Mozilla/5.0 (compatible; NextLevelWireBot/1.0)"
# "New Roblox games" page: games created in the last N days that are already on the charts
NEW_GAME_DAYS = 60

# Roblox's own quarterly numbers, read in the shareholder letters on sec.gov. New quarter: add a line on top (Q4 2026 is expected in February 2027).
# (quarter, daily active users in millions, hours in billions, days in the quarter, source)
ROBLOX_DAU = [
    ("Q3 2026", 138, 34, 92, "https://www.sec.gov/Archives/edgar/data/0001315098/000162828026068235/ex991-q32026earningsshar.htm"),
    ("Q2 2026", 123, 29, 91, "https://www.sec.gov/Archives/edgar/data/0001315098/000162828026051059/ex991-robloxq22026earnin.htm"),
    ("Q1 2026", 132, 31, 90, "https://www.sec.gov/Archives/edgar/data/0001315098/000162828026028882/ex991-q12026earningsshar.htm"),
    ("Q4 2025", 144, None, 92, "https://www.sec.gov/Archives/edgar/data/1315098/000131509826000009/ex991-q42025shareholder.htm"),
]

# AdSense block numbers by place: "wide" under sections, "box" beside the codes. Fill in after AdSense approves the site.
AD_SLOTS = {"wide": "", "box": ""}
