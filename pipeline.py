"""TrendPulse: collect news + live Roblox/AI data, write summaries, build a static site.

Run:  python pipeline.py            (fetch + summarize + build)
      python pipeline.py --build    (build only, from saved data)
"""
import hashlib
import html
import json
import re
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape

import charts
import config as C
import entities
import ga
import anime
import videos
import social
import games as gamenews
import extras

ROOT = Path(__file__).parent
DATA = ROOT / "data"
SITE = ROOT / "site"
NOW = datetime.now(timezone.utc)
S = requests.Session()
S.headers["User-Agent"] = C.USER_AGENT


WARNINGS = []


def log(*a):
    msg = " ".join(str(x) for x in a)
    print(time.strftime("%H:%M:%S"), msg, flush=True)
    if "fail" in msg.lower():
        WARNINGS.append(msg[:200])


def load(name, default):
    p = DATA / name
    return json.loads(p.read_text("utf-8")) if p.exists() else default


def save(name, obj):
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")


def slugify(text, n=70):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:n].rstrip("-") or "item"


def strip_html(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def words(s, n):
    w = s.split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


# ---------------------------------------------------------------- news

def entry_image(e):
    for key in ("media_content", "media_thumbnail"):
        for m in e.get(key) or []:
            if m.get("url"):
                return m["url"]
    for l in e.get("links") or []:
        if l.get("type", "").startswith("image") and l.get("href"):
            return l["href"]
    body = (e.get("content") or [{}])[0].get("value", "") + e.get("summary", "")
    m = re.search(r'<img[^>]+src="([^"]+)"', body)
    return m.group(1) if m else ""


def og_image(url):
    try:
        r = S.get(url, timeout=15)
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text)
        return html.unescape(m.group(1)) if m else ""
    except Exception:
        return ""


def fetch_news(items):
    known = {i["id"] for i in items}
    added = 0
    for cat, spec in C.CATEGORIES.items():
        for source, url in spec["feeds"]:
            try:
                r = S.get(url, timeout=20)
                r.raise_for_status()
                feed = feedparser.parse(r.content)
            except Exception as ex:
                log(f"feed fail {source}: {ex}")
                continue
            for e in feed.entries[:12]:
                link = e.get("link", "")
                if not link:
                    continue
                iid = hashlib.sha1(link.encode()).hexdigest()[:12]
                if iid in known:
                    continue
                t = e.get("published_parsed") or e.get("updated_parsed")
                pub = datetime(*t[:6], tzinfo=timezone.utc) if t else NOW
                if NOW - pub > timedelta(days=C.MAX_ITEM_AGE_DAYS):
                    continue
                title = strip_html(e.get("title", ""))
                raw = (e.get("content") or [{}])[0].get("value", "") or e.get("summary", "")
                items.append({
                    "id": iid, "cat": cat, "title": title, "link": link, "source": source,
                    "published": pub.isoformat(), "image": entry_image(e) or og_image(link),
                    "excerpt": words(strip_html(raw), 45),
                    "slug": f"{pub:%Y-%m-%d}-{slugify(title)}",
                    "summary": None,
                })
                known.add(iid)
                added += 1
    log(f"news: +{added} new, {len(items)} total")
    return items


class _Paras(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth, self.out, self.buf = 0, [], []

    def handle_starttag(self, tag, a):
        if tag == "p":
            self.depth += 1

    def handle_endtag(self, tag):
        if tag == "p" and self.depth:
            self.depth -= 1
            t = " ".join("".join(self.buf).split())
            if len(t) > 60:
                self.out.append(t)
            self.buf = []

    def handle_data(self, d):
        if self.depth:
            self.buf.append(d)


def article_text(url):
    try:
        r = S.get(url, timeout=20)
        p = _Paras()
        p.feed(r.text)
        return "\n".join(p.out)[:6000]
    except Exception:
        return ""


PROMPT = """You are a staff writer for {site}, an English news site about video games, Roblox, AI and anime.
Write an original article about the story below for {audience}. Use your own words and structure; never copy
sentences. Use only facts from the text; no speculation, no invented numbers or quotes. Plain, clear English.
Return ONLY JSON:
{{"headline": "clear, specific headline (max 90 chars, not clickbait)",
 "summary": "2-sentence lede that states the news",
 "body": ["3-4 paragraphs, 220-320 words in total: what happened, the key details, and the context or background"],
 "key_points": ["3 short bullet facts"],
 "why": "2 sentences: why this matters to {audience}",
 "tags": ["2-4 short tags"]}}

Source: {source}
Title: {title}
Text:
{text}"""


def llm(prompt):
    """Try each model in LLM_MODEL (comma-separated); move on when one is overloaded."""
    err = None
    for model in [m.strip() for m in C.LLM_MODEL.split(",") if m.strip()]:
        for attempt in range(2):
            r = S.post(f"{C.LLM_BASE_URL}/chat/completions", timeout=90,
                       headers={"Authorization": f"Bearer {C.LLM_API_KEY}"},
                       json={"model": model, "temperature": 0.4,
                             "messages": [{"role": "user", "content": prompt}]})
            if r.status_code in (500, 502, 503, 504):
                err = f"{r.status_code} on {model}"
                time.sleep(10)
                continue
            if r.status_code == 429:
                err = f"429 on {model}"
                break
            r.raise_for_status()
            return _parse(r.json()["choices"][0]["message"]["content"])
    raise RuntimeError(err or "no model configured")


def _parse(txt):
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0))


def pick_stories(items, n):
    """Best candidates first: fresh, balanced across categories, preferring stories about
    things we have data pages for (games, anime) so articles can link to them."""
    fresh = NOW - timedelta(hours=C.MAX_SUMMARY_AGE_HOURS)
    names = _entity_names()
    def score(i):
        t = i["title"].lower()
        hit = any(nm in t for nm in names)
        return (hit, i["published"])
    # "X codes" stories are skipped: our own codes pages list the real codes from the developers
    pools = {c: sorted((i for i in items if i["summary"] is None and not is_codes_story(i) and i.get("tries", 0) < 2 and i["cat"] == c
                        and datetime.fromisoformat(i["published"]) > fresh), key=score, reverse=True)
             for c in C.CATEGORIES}
    pools["games"] = gamenews.rank(items, NOW, log)      # by what is searched and reported now
    out = []
    day_ago = NOW - timedelta(hours=24)
    wrote = {c: sum(1 for i in items if i["cat"] == c and i.get("written") and
                    datetime.fromisoformat(i["written"]) > day_ago) for c in C.CATEGORIES}
    order = sorted(C.CATEGORIES, key=lambda c: wrote[c] / (3 if c == "games" else 1))      # the category with the fewest new articles goes first
    while len(out) < n and any(pools.values()):
        for c in order:
            if pools[c] and len(out) < n:
                out.append(pools[c].pop(0))
    return out


def is_codes_story(i):
    return i["cat"] == "roblox" and bool(re.search(r"\bcodes?\b|song ids", i["title"], re.I))


def _entity_names():
    names = set()
    for e in load("games.json", {}).get("games", {}).values():
        nm = (e.get("clean") or "").lower()
        if len(nm) >= 6:
            names.add(nm)
    for s in load("anime.json", {}).get("shows", {}).values():
        for nm in (s.get("title"), s.get("romaji")):
            if nm and len(nm) >= 6:
                names.add(nm.lower())
    return names


def summarize(items):
    if not C.LLM_API_KEY:
        log("summaries: skipped (no LLM_API_KEY)")
        return
    day_ago = NOW - timedelta(hours=24)
    recent = sum(1 for i in items if i.get("written") and datetime.fromisoformat(i["written"]) > day_ago)
    budget = min(C.SUMMARIES_PER_RUN, 1, C.DAILY_ARTICLES - recent)
    if budget <= 0:
        log(f"summaries: daily limit reached ({recent}/{C.DAILY_ARTICLES} in 24h)")
        return
    done = 0
    for it in pick_stories(items, budget * 3):
        if done >= budget:
            break
        text = article_text(it["link"]) or it["excerpt"]
        if not it["image"]:
            it["image"] = og_image(it["link"])
        audience = C.CATEGORIES.get(it["cat"], {}).get("audience", "general readers")
        try:
            out = llm(PROMPT.format(site=C.SITE_NAME, audience=audience, source=it["source"],
                                    title=it["title"], text=text))
            body = [p.strip() for p in (out.get("body") or []) if isinstance(p, str) and p.strip()]
            if sum(len(p.split()) for p in body) < 120:
                raise ValueError("article too short")
            it.update(headline=out.get("headline") or it["title"], summary=out["summary"], body=body[:5],
                      points=[p for p in (out.get("key_points") or []) if isinstance(p, str)][:4],
                      why=out.get("why", ""), tags=out.get("tags", [])[:4], written=NOW.isoformat())
            done += 1
        except Exception as ex:
            it["tries"] = it.get("tries", 0) + 1
            log(f"summary fail {it['title'][:50]}: {ex}")
            if "429" in str(ex):
                break
        time.sleep(4)
    log(f"summaries: {done} written")


def prune(items):
    keep = [i for i in items if i["summary"]]
    for cat in C.CATEGORIES:
        rest = sorted((i for i in items if not i["summary"] and i["cat"] == cat),
                      key=lambda i: i["published"], reverse=True)
        if cat == "games":
            rest = [i for i in rest if NOW - datetime.fromisoformat(i["published"]) < timedelta(days=gamenews.DAYS)]
        keep += rest[:C.KEEP_UNSUMMARIZED * (2 if cat == "games" else 1)]
    return sorted(keep, key=lambda i: i["published"], reverse=True)


# ---------------------------------------------------------------- roblox data

SORTS = {"top-playing-now": "Most Played Right Now", "top-trending": "Trending",
         "up-and-coming": "Up and Coming", "top-revisited": "Most Revisited"}


def fetch_roblox(hist):
    r = S.get("https://apis.roblox.com/explore-api/v1/get-sorts", params={"sessionId": "trendpulse"}, timeout=30)
    r.raise_for_status()
    snap = {"ts": NOW.isoformat(), "games": {}, "sorts": {}}
    for s in r.json().get("sorts", []):
        if s.get("sortId") not in SORTS:
            continue
        ids = []
        for g in s.get("games") or []:
            if g.get("isSponsored"):
                continue
            uid = str(g["universeId"])
            up, down = g.get("totalUpVotes") or 0, g.get("totalDownVotes") or 0
            snap["games"][uid] = {"name": g.get("name", ""), "players": g.get("playerCount") or 0,
                                  "place": g.get("rootPlaceId"), "genre": g.get("genreL1") or "",
                                  "rating": round(100 * up / (up + down)) if up + down else None,
                                  "up": up, "votes": up + down}
            ids.append(uid)
        snap["sorts"][s["sortId"]] = ids[:50]
    # icons
    icons = hist.get("icons", {})
    need = [u for u in snap["games"] if u not in icons]
    for k in range(0, len(need), 50):
        try:
            q = S.get("https://thumbnails.roblox.com/v1/games/icons", timeout=20,
                      params={"universeIds": ",".join(need[k:k + 50]), "size": "150x150", "format": "Webp"}).json()
            for d in q.get("data", []):
                if d.get("imageUrl"):
                    icons[str(d["targetId"])] = d["imageUrl"]
        except Exception as ex:
            log(f"icons fail: {ex}")
    hist["icons"] = icons
    snaps = [x for x in hist.get("snaps", []) if NOW - datetime.fromisoformat(x["ts"]) < timedelta(days=8)]
    snaps.append({"ts": snap["ts"], "p": {u: g["players"] for u, g in snap["games"].items()}})
    hist["snaps"], hist["latest"] = snaps, snap
    log(f"roblox: {len(snap['games'])} games, {len(snaps)} snapshots")
    return hist


def roblox_view(hist):
    snap = hist.get("latest")
    if not snap:
        return None
    games, icons = snap["games"], hist.get("icons", {})
    # snapshot closest to 24h ago, at least 6h old
    base = None
    for x in hist["snaps"]:
        age = NOW - datetime.fromisoformat(x["ts"])
        if age >= timedelta(hours=6) and (base is None or abs(age - timedelta(hours=24)) <
                                          abs(NOW - datetime.fromisoformat(base["ts"]) - timedelta(hours=24))):
            base = x

    def row(uid):
        g = dict(games[uid], uid=uid, icon=icons.get(uid, ""), change=None)
        if base and uid in base["p"] and base["p"][uid] >= 200:
            g["change"] = round(100 * (g["players"] - base["p"][uid]) / base["p"][uid])
        return g

    lists = {sid: [row(u) for u in ids] for sid, ids in snap["sorts"].items()}
    rising = []
    if base:
        rows = [row(u) for u in games]
        rising = sorted((g for g in rows if g["change"] is not None and g["players"] >= 1000),
                        key=lambda g: g["change"], reverse=True)[:20]
    total = sum(g["players"] for g in games.values())
    base_hours = round((NOW - datetime.fromisoformat(base["ts"])).total_seconds() / 3600) if base else None
    return {"lists": lists, "titles": SORTS, "rising": rising, "total": total,
            "updated": snap["ts"], "base_hours": base_hours}


def chart_story(hist, rv):
    """Facts for the top of the most played page, counted from our own snapshots: leader, week winners, losers, genres."""
    snap = (hist or {}).get("latest")
    if not snap or not rv:
        return None
    games, snaps = snap["games"], hist["snaps"]
    link = lambda u, **k: dict(uid=u, name=entities.clean_name(games[u]["name"]), players=games[u]["players"],
                               place=games[u]["place"], genre=games[u]["genre"], **k)
    order = sorted(games, key=lambda u: games[u]["players"], reverse=True)
    if len(order) < 20:
        return None
    age = lambda x: NOW - datetime.fromisoformat(x["ts"])
    old = [x for x in snaps if timedelta(days=6) <= age(x) <= timedelta(days=8)]
    week = min(old, key=lambda x: abs(age(x) - timedelta(days=7))) if old else None
    out = {"first": link(order[0]), "second": link(order[1]), "n": len(order), "total": rv["total"],
           "top10": round(100 * sum(games[u]["players"] for u in order[:10]) / max(1, rv["total"])),
           "gain": [], "loss": [], "fresh": [], "genres": [], "week_days": None}
    if week:
        both = [u for u in order if week["p"].get(u, 0) >= 5000 or (u in week["p"] and games[u]["players"] >= 5000)]
        diff = lambda u: games[u]["players"] - week["p"][u]
        row = lambda u: link(u, before=week["p"][u], diff=abs(diff(u)))
        out["gain"] = [row(u) for u in sorted(both, key=diff, reverse=True)[:8] if diff(u) > 0]
        out["loss"] = [row(u) for u in sorted(both, key=diff)[:8] if diff(u) < 0]
        out["fresh"] = [link(u) for u in order if u not in week["p"]][:8]
        out["week_days"] = round(age(week).total_seconds() / 86400)
    gen = {}
    for u in order:
        k = games[u]["genre"] or "Other"
        n, t, best = gen.get(k, (0, 0, u))
        gen[k] = (n + 1, t + games[u]["players"], best)
    out["genres"] = [{"name": k, "n": n, "players": t, "share": round(100 * t / max(1, rv["total"])), "best": link(b)}
                     for k, (n, t, b) in sorted(gen.items(), key=lambda x: -x[1][1]) if n >= 3][:8]
    return out


# ---------------------------------------------------------------- ai models

def fetch_models(store):
    r = S.get("https://huggingface.co/api/models", params={"sort": "trendingScore", "limit": 40}, timeout=30)
    r.raise_for_status()
    seen = store.get("first_seen", {})
    rows = []
    for m in r.json():
        mid = m["id"]
        seen.setdefault(mid, NOW.isoformat())
        tags = m.get("tags") or []
        lic = next((x.split(":", 1)[1] for x in tags if x.startswith("license:")), "")
        rows.append({"id": mid, "org": mid.split("/")[0], "name": mid.split("/")[-1],
                     "task": (m.get("pipeline_tag") or "").replace("-", " "),
                     "likes": m.get("likes", 0), "downloads": m.get("downloads", 0),
                     "created": (m.get("createdAt") or "")[:10],
                     "license": lic, "library": m.get("library_name") or "",
                     "tags": [x for x in tags if ":" not in x][:12],
                     "new": NOW - datetime.fromisoformat(seen[mid]) < timedelta(days=2)})
    store.update(rows=rows, first_seen=seen, updated=NOW.isoformat())
    entities.update_models(store, rows, NOW)
    log(f"models: {len(rows)}")
    return store


# ---------------------------------------------------------------- daily reports

def make_report(reports, rv, models):
    if not rv:
        return reports
    day = NOW.strftime("%Y-%m-%d")
    top = rv["lists"].get("top-playing-now", [])[:10]
    rising = rv["rising"][:5]
    new_models = [m for m in models.get("rows", []) if m["new"]][:5]
    reports[day] = {"date": day, "total": rv["total"], "top": top, "rising": rising,
                    "models": models.get("rows", [])[:10], "new_models": new_models,
                    "updated": NOW.isoformat()}
    return dict(sorted(reports.items(), reverse=True)[:120])


# ---------------------------------------------------------------- build

def fmt_num(n):
    n = n or 0
    return f"{n / 1e9:.1f}B" if n >= 1e9 else f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e4 else f"{n:,}"


ET, PT = ZoneInfo("America/New_York"), ZoneInfo("America/Los_Angeles")


def us_time(ts, zone="ET", f="%A, %B %d, %Y at %I:%M %p"):
    s = datetime.fromtimestamp(ts, tz=ET if zone == "ET" else PT).strftime(f)
    return re.sub(r"(?<![\d:])0(\d)", r"\1", s)      # "06:05 PM" -> "6:05 PM"


def fmt_date(iso):
    return datetime.fromisoformat(iso).strftime("%b %d, %Y")


def ago(iso):
    m = int((NOW - datetime.fromisoformat(iso)).total_seconds() // 60)
    return "just now" if m < 2 else f"{m} min ago" if m < 60 else f"{m // 60}h ago" if m < 1440 else f"{m // 1440}d ago"


BASE = re.sub(r"^https?://[^/]+", "", C.SITE_URL)  # "/trendpulse" on github.io, "" on own domain


def rebase(text):
    """Prefix root-relative links with the site's sub-path (GitHub project pages)."""
    return re.sub(r'((?:href|src)=")/(?!/)', rf"\1{BASE}/", text) if BASE else text


# every other section gets a block with our own videos, a new section too
NO_VIDEOS = ("", "about", "contact", "privacy", "status", "404.html")


def build(items, rv, models, reports, gstore, astore):
    if SITE.exists():
        shutil.rmtree(SITE)
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape())
    env.filters.update(season_items=lambda L, u: [{"@type": "ListItem", "position": i, "url": f"{u}/anime/shows/{s}/"} for i, s in enumerate(L, 1)], us=us_time, num=fmt_num, date=fmt_date, ago=ago,
                       utc=lambda ts, f="%a, %b %d, %H:%M UTC": datetime.fromtimestamp(ts, tz=timezone.utc).strftime(f))
    games = entities.game_pages(gstore, load("roblox.json", {}), NOW)
    mods = entities.model_pages(models, NOW)
    av = anime.anime_view(astore, NOW)
    g = dict(site=C, now=NOW, cats=C.CATEGORIES, av=av, gslug={x["uid"]: x["slug"] for x in games},
             mslug={m["id"]: m["slug"] for m in mods}, chart=charts.line_chart)
    urls, hidden, seen_urls = [], [], set()
    vstore = load("videos.json", {})
    code_games = [x for x in games if x["codes_on"]]
    alike = entities.games_like(games, C.LIKE_PAGES)
    g.update(codeslug={x["uid"]: x["slug"] for x in code_games}, likeslug={a["uid"]: a["slug"] for a, _ in alike})

    def page(path, tpl, priority="0.6", index=True, **ctx):
        """index=False: page is published for visitors but kept out of search (noindex, not in sitemap)."""
        out = SITE / path / "index.html" if not path.endswith(".html") else SITE / path
        out.parent.mkdir(parents=True, exist_ok=True)
        # our own YouTube videos: Roblox channels on Roblox pages, Mika on anime pages, everything on the homepage
        topic = ctx["it"]["cat"] if path.startswith("news/") and "it" in ctx else path.split("/")[0]
        vb = videos.blocks(vstore, {"avatar-world": ("kids", "raccoon"), "toca-boca-world": ("kids", "raccoon"), "pubg-mobile": ("vs", "raccoon"), "esports": ("vs", "raccoon"), "minecraft": ("vs",), "games": ("vs", "raccoon"), "ai": ("mika",), "roblox": ("vs", "kids"),
                                    "anime": ("mika",), "gta-6": ("vs", "raccoon"), "reports": ("vs", "mika")}.get(topic, () if topic in NO_VIDEOS else ("vs", "raccoon")), path)
        canon = f"{C.SITE_URL}/{path}" + ("/" if path and not path.endswith(".html") else "")
        out.write_text(rebase(env.get_template(tpl).render(**g, canonical=canon, path=path, noindex=not index,
                                                      vblocks=vb, **ctx)), "utf-8")
        if canon not in seen_urls:      # two feeds can produce the same address
            seen_urls.add(canon)
            (urls if index else hidden).append((canon, priority))

    for it in items:
        it["url"] = f"/news/{it['slug']}/" if it["summary"] else it["link"]
        it["external"] = not it["summary"]
    # visitors see our own write-ups only; link-only cards and empty "codes" stories are not listed
    own = [i for i in items if i["summary"] and i.get("body") and not is_codes_story(i)]
    by_cat = {c: [i for i in own if i["cat"] == c] for c in C.CATEGORIES}

    latest_report = next(iter(reports.values()), None)
    # homepage cover: fresh stories with a picture, sections take turns so one topic does not fill it
    pics = {c: [i for i in by_cat[c] if i.get("image")] for c in C.CATEGORIES}
    cover = [L[n] for n in range(3) for L in pics.values() if len(L) > n]
    cover = sorted(cover[:3], key=lambda i: i["published"], reverse=True) + cover[3:]
    rest = [i for i in own if i.get("image") and i not in cover[:5]]
    find = [[x["clean"], f"/roblox/games/{x['slug']}/", "Roblox game"] for x in sorted(games, key=lambda x: -(x["players"] or 0))]
    find += [[x["clean"] + " codes", f"/roblox/codes/{x['slug']}/", "Codes"] for x in code_games]
    find += [[s["title"], f"/anime/shows/{s['slug']}/", "Anime"] for s in (av["shows"] if av else [])]
    find += [[a["short"] + " codes", f"/{k}/codes/", "Codes"] for k, a in load("extras.json", {}).get("apps", {}).items()]
    find += [["Brookhaven outfit codes with pictures", "/roblox/codes/brookhaven-outfits/", "Codes"], ["Brookhaven codes: hair, clothes and music IDs", "/roblox/codes/brookhaven/", "Codes"]]
    GH = load("gamehubs.json", {"hubs": [], "events": []})
    hubs = {h["slug"]: h for h in GH["hubs"]}
    find = [["Minecraft: latest version and mods", "/minecraft/", "Guide"], ["Best Minecraft mods", "/minecraft/best-mods/", "Guide"], ["How to install Minecraft mods", "/minecraft/how-to-install-mods/", "Guide"], ["GTA 6: guides, cheats and news", "/gta-6/", "Guide"], ["GTA 6 cheats and money cheat", "/gta-6/cheats/", "Guide"], ["GTA 6 money, bank vaults and key cloner guide", "/gta-6/guide/", "Guide"], ["GTA 6 secrets, Easter eggs and endings", "/gta-6/secrets/", "Guide"],
            ["Roblox YouTubers outfits and codes", "/roblox/youtuber-outfits/", "Codes"]] + [[h["name"] + " news", f"/games/{s}/", "Game"] for s, h in hubs.items() if s != "gta-6"] + find
    find += [[c["show"] + " outfit codes", "/roblox/youtuber-outfits/#" + c["user"].lower(), "Codes"] for c in load("extras.json", {}).get("creators") or load("creators.json", [])]
    find += [["New games and release dates", "/games/", "Games"], ["Esports calendar 2027", "/esports/", "Esports"]]
    find += [["Robux calculator", "/roblox/robux-calculator/", "Tool"], ["Anime schedule", "/anime/schedule/", "Anime"]]
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "find.json").write_text(json.dumps([[n, BASE + u, k] for n, u, k in find], ensure_ascii=False), "utf-8")
    ex = load("extras.json", {})
    apps = ex.get("apps", {})
    cal = {}
    today = NOW.astimezone(ET).date()
    for x in ex.get("out", []) + ex.get("soon", []):
        try:
            d = datetime.strptime(x["date"], "%b %d, %Y").date()
        except ValueError:
            continue
        cal.setdefault(d, []).append({"kind": "steam", "name": x["name"], "image": x["image"], "url": x["url"], "note": "Steam" + (", free" if x["free"] else ""), "out": True})
    for a_ in (av or {}).get("popular_next", [])[:14]:
        d = datetime.fromtimestamp(a_["at"], tz=ET).date()
        cal.setdefault(d, []).append({"kind": "anime", "name": a_["title"], "image": a_["cover"], "url": f"/anime/shows/{a_['slug']}/" if a_.get("has_page") else "/anime/schedule/",
                                      "note": f"Episode {a_['ep']}", "out": False})
    cal = [(d, L[:4]) for d, L in sorted(cal.items()) if today <= d][:8]
    # headlines about games: our own story if we have one, else a link to the site that reported it
    wire = [i for i in items if i["cat"] == "games" and not (i["summary"] and not i.get("body"))]
    for i in wire:
        i["hub"] = i.get("hub") or gamenews.find_hub(i["title"], GH["hubs"])
    events = [dict(e, month=e["start"][:7], a=datetime.fromisoformat(e["start"]).date(), b=datetime.fromisoformat(e["end"]).date()) for e in GH["events"]]
    events = [e for e in events if e["b"] >= today]
    live = {x["id"]: x["now"] for x in ex.get("online") or []}
    page("", "index.html", "1.0", cover=cover[:5], rest=rest[:8], ex=ex, cal=cal, apps=apps, items=own[:30], code_games=code_games[:8], hubs=GH["hubs"], gnews=gamenews.front(wire, 8),
         ours=videos.mix(vstore, ["vs", "raccoon", "mika"]), kids=videos.mix(vstore, ["kids"]), rv=rv, models=models, report=latest_report)
    if ex.get("wear") and ex.get("music"):
        page("roblox/codes/brookhaven", "brookhaven.html", "1.0", wear=ex["wear"], music=ex["music"], gm=next((g for g in games if g["uid"] == "1686885941"), None))
        dead = set((ex.get("gone") or {}).get("ids", []))
        looks = [l for l in load("looks.json", []) if not {l["shirt"]["id"], l["pants"]["id"]} & dead]
        web = [l for l in load("looks_web.json", []) if not {l["shirt"], l["pants"], l["hair"]} & dead]
        groups = list(dict.fromkeys(l["group"] for l in looks))
        looks = [dict(l, order=groups.index(l["group"])) for l in looks]
        page("roblox/codes/brookhaven-outfits", "brookhaven_outfits.html", "1.0", looks=looks, n=len(looks) + len(web), web=web, hair=(ex["wear"].get("Hair", []) + ex["wear"].get("Hats", []))[:10])
    if ex.get("online"):
        page("esports", "esports.html", "0.9", online=ex["online"], events=events, hubs=hubs, idhub={h["steam"]: h["slug"] for h in GH["hubs"] if h["steam"]})
    # creators.json is the first list; fresh ones come from Roblox twice a day
    page("roblox/youtuber-outfits", "creators.html", "1.0", people=ex.get("creators") or load("creators.json", []))
    for s, h in hubs.items():
        if s == "gta-6":
            continue
        news = [i for i in wire if i["hub"] == s][:40]
        ev = [e for e in events if e["game"] == s]
        page(f"games/{s}", "gamehub.html", "0.8", index=len(news) + len(ev) >= 4, h=h, news=news, events=ev, now_playing=live.get(h["steam"]), hubs=hubs)
    cheats = load("gta6_cheats.json", [])
    gta = [i for i in wire if i["hub"] == "gta-6"]
    page("gta-6", "gta6.html", "1.0", news=gta[:14], n=len(cheats))
    page("gta-6/cheats", "gta6_cheats.html", "1.0", cheats=cheats, n=len(cheats))
    page("gta-6/guide", "gta6_guide.html", "1.0")
    page("gta-6/secrets", "gta6_secrets.html", "1.0")
    mc = ex.get("minecraft")
    if mc and mc["mods"]:
        ml = [{**mc["mods"][m["slug"]], **m} for m in load("mc_mods.json", []) if mc["mods"].get(m["slug"], {}).get("versions")]
        mc = {**mc, "ready": {v: sum(v in m["versions"] for m in ml) for v, _ in mc["releases"]}}
        groups = {}
        for m in ml:
            groups.setdefault(m["group"], []).append(m)
        page("minecraft", "minecraft.html", "1.0", mc=mc, mods=ml, ex=ex)
        page("minecraft/best-mods", "minecraft_mods.html", "1.0", mc=mc, mods=ml, groups=groups)
        page("minecraft/how-to-install-mods", "minecraft_install.html", "1.0", mc=mc, mods=ml)
    for k, a in apps.items():
        page(f"{k}/codes", "app_codes.html", "1.0", k=k, a=a, other=[(x, y) for x, y in apps.items() if x != k])
    for c, spec in C.CATEGORIES.items():
        page(c, "games_home.html" if c == "games" else "list.html", "1.0" if c == "games" else "0.9", cat=c, spec=spec, items=by_cat[c][:40], **(dict(wire_rows=gamenews.front(wire, 40), hubs=hubs, ex=ex, live=live) if c == "games" else {}))
    if rv:
        page("roblox/trending", "roblox_trending.html", "1.0", rv=rv, st=chart_story(load("roblox.json", {}), rv))
    if models.get("rows"):
        page("ai/trending-models", "ai_models.html", "0.9", models=models)
    ents = [(x["clean"].lower(), x["clean"], f"/roblox/games/{x['slug']}/", "🎮 Live player stats")
            for x in games if len(x["clean"]) >= 6]
    if av:
        for s in av["shows"]:
            for nm in {s["title"], s.get("romaji") or ""}:
                if len(nm) >= 6:
                    ents.append((nm.lower(), s["title"], f"/anime/shows/{s['slug']}/", "📺 Next episode & stats"))
    ents += [(h["name"].lower(), h["name"], f"/games/{s}/", "News and tournaments") for s, h in hubs.items() if s != "gta-6"]
    ents += [(k, "GTA 6", "/gta-6/", "Guides, cheats and news") for k in ("gta 6", "gta vi", "grand theft auto vi", "grand theft auto 6")]
    for it in items:
        if it["summary"]:
            related = sorted((i for i in by_cat[it["cat"]] if i["id"] != it["id"]), key=lambda i: bool(it.get("hub")) and i.get("hub") == it.get("hub"), reverse=True)[:6]
            text = " ".join([it.get("headline") or "", it["title"], it["summary"], *it.get("body", [])]).lower()
            links, seen = [], set()
            for key, label, url, kind in ents:
                if url not in seen and re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", text):
                    links.append({"label": label, "url": url, "kind": kind})
                    seen.add(url)
            # short legacy write-ups stay readable but are kept out of search
            useful = it["source"] in C.OFFICIAL_SOURCES | gamenews.OFFICIAL
            page(f"news/{it['slug']}", "article.html", "0.5",
                 index=bool(it.get("body")) and useful and not is_codes_story(it),
                 it=it, related=related, links=links[:4])
    for gm in games:
        similar = [x for x in games if x["uid"] != gm["uid"] and x["genre"] == gm["genre"] and x["active"]][:6]
        page(f"roblox/games/{gm['slug']}", "game.html", "0.8", 
             index=(gm.get("peak") or 0) >= C.GAME_INDEX_MIN_PEAK and
                   (len(gm.get("daily", {})) >= C.GAME_INDEX_MIN_DAYS or (gm.get("visits") or 0) >= C.GAME_INDEX_MIN_VISITS),
             gm=gm, similar=similar)
    page("roblox/robux-calculator", "robux_calc.html", "0.9")
    fresh = sorted((x for x in games if x["active"] and x.get("created") and x["created"] >= f"{NOW - timedelta(days=C.NEW_GAME_DAYS):%Y-%m-%d}"),
                   key=lambda x: x["players"], reverse=True)[:60]
    if len(fresh) >= 5:
        page("roblox/new-games", "new_games.html", "1.0", fresh=fresh)
    if games:
        page("roblox/games", "games_index.html", "0.8", games=games)
        goals = sorted((x for x in games if x.get("code_goal") and x.get("up") and x["up"] < x["code_goal"] and x["active"]),
                       key=lambda x: x["up"] / x["code_goal"], reverse=True)
        page("roblox/codes", "codes_index.html", "1.0", code_games=code_games, goals=goals[:15])
        for gm in code_games:
            page(f"roblox/codes/{gm['slug']}", "codes_game.html", "0.9", index=gm["peak"] >= 1000, gm=gm,
                 others=[x for x in code_games if x["uid"] != gm["uid"]][:8])
        for gm, rows in alike:
            page(f"roblox/games-like/{gm['slug']}", "games_like.html", "0.8", gm=gm, rows=rows,
                 others=[a for a, _ in alike if a["uid"] != gm["uid"]][:12])
        if alike:
            page("roblox/games-like", "games_like_index.html", "0.7", alike=alike)
    snaps = load("roblox.json", {}).get("snaps", [])
    if rv and len(snaps) > 3:
        series = [(datetime.fromisoformat(s["ts"]), sum(s["p"].values())) for s in snaps]
        hours = {}
        for t, v in series:
            hours.setdefault(t.astimezone(ET).hour // 3 * 3, []).append(v)
        hours = [(h, round(sum(v) / len(v))) for h, v in sorted(hours.items())]
        days = {}
        for t, v in series:
            days.setdefault(t.astimezone(ET).date(), []).append(v)
        # only days with counts spread over the day, otherwise the average would be unfair
        days = [(d, round(sum(v) / len(v)), max(v), min(v)) for d, v in sorted(days.items(), reverse=True) if len(v) >= 5]
        q = C.ROBLOX_DAU[0]
        official = {"q": q[0], "dau": q[1], "hours": q[2], "src": q[4], "per_user": round(q[2] * 1000 / q[1] / q[3], 1),
                    "online": round(q[2] * 1000 / q[3] / 24)}
        charted = load("roblox.json", {})["latest"]["games"]
        top = sorted((x for x in games if x["uid"] in charted), key=lambda x: x["players"], reverse=True)
        page("roblox/player-count", "player_count.html", "0.9", rv=rv, series=series, hours=hours, top=top[:20],
             days=days, official=official, quarters=C.ROBLOX_DAU,
             hi=max(series, key=lambda x: x[1]), lo=min(series, key=lambda x: x[1]),
             share=round(100 * sum(x["players"] for x in top[:10]) / max(1, rv["total"])), n_games=len(top))
    for m in mods:
        similar = [x for x in mods if x["id"] != m["id"] and x["task"] == m["task"]][:6]
        page(f"ai/models/{m['slug']}", "model.html", "0.5", index=(m.get("likes") or 0) >= C.MODEL_INDEX_MIN_LIKES, m=m, similar=similar)
    if mods:
        page("ai/models", "models_index.html", "0.7", mods=mods)
    if av:
        page("anime/schedule", "anime_schedule.html", "0.9")
        page("anime/trending", "anime_trending.html", "0.9")
        for h in av["seasons"]:
            page(f"anime/{h['slug']}", "anime_season.html", "1.0" if h["current"] else "0.9", h=h)
        for s in av["shows"]:
            similar = [x for x in av["shows"] if x["id"] != s["id"] and set(x["genres"][:2]) & set(s["genres"][:2])][:6]
            page(f"anime/shows/{s['slug']}", "anime_show.html", "0.8", s=s, similar=similar,
                 index=(s.get("popularity") or 0) >= C.ANIME_INDEX_MIN_POPULARITY and s.get("status") != "Finished")
    for day, rep in reports.items():
        page(f"reports/{day}", "report.html", "0.8", rep=rep)
    page("reports", "reports.html", "0.7", reports=list(reports.values()))
    for p in ("about", "privacy", "contact"):
        page(p, f"{p}.html", "0.3")

    shutil.copytree(ROOT / "static", SITE / "static")
    (SITE / "404.html").write_text(rebase(env.get_template("404.html").render(**g, canonical=C.SITE_URL, path="404")), "utf-8")
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /status/\nSitemap: {C.SITE_URL}/sitemap.xml\n")
    if C.ADSENSE_CLIENT:
        pub = C.ADSENSE_CLIENT.replace("ca-", "")
        (SITE / "ads.txt").write_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")
    sm = "".join(f"<url><loc>{u}</loc>" + ("" if "/news/" in u or "/reports/2" in u else f"<lastmod>{NOW:%Y-%m-%d}</lastmod>") +
                 f"<priority>{p}</priority></url>" for u, p in urls)
    (SITE / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>', "utf-8")
    rss = "".join(
        f"<item><title>{html.escape(i.get('headline') or i['title'])}</title><link>{C.SITE_URL}{i['url'].removeprefix(BASE)}</link>"
        f"<guid>{C.SITE_URL}{i['url']}</guid><pubDate>{datetime.fromisoformat(i['published']):%a, %d %b %Y %H:%M:%S +0000}</pubDate>"
        f"<description>{html.escape(i['summary'])}</description></item>"
        for i in own)
    (SITE / "feed.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{html.escape(C.SITE_NAME)}</title>'
        f"<link>{C.SITE_URL}</link><description>{html.escape(C.SITE_TAGLINE)}</description>{rss}</channel></rss>", "utf-8")
    if C.SITE_URL.startswith("https://") and "example.com" not in C.SITE_URL:
        (SITE / "CNAME").write_text(C.SITE_URL.split("//")[1])
    if C.INDEXNOW_KEY:
        (SITE / f"{C.INDEXNOW_KEY}.txt").write_text(C.INDEXNOW_KEY)
    write_status(env, g, items, rv, games, mods, av, len(urls), len(hidden))
    log(f"built {len(urls)} indexed + {len(hidden)} hidden pages ({len(games)} games, {len(mods)} models, "
        f"{len(av['shows']) if av else 0} anime) -> {SITE}")
    verify(len(urls), games, mods, av)


def write_status(env, g, items, rv, games, mods, av, n_pages, n_hidden=0):
    """Private status app: /status/ (not in sitemap, disallowed in robots) + /stats.json."""
    day_ago = NOW - timedelta(hours=24)
    summ = [i for i in items if i["summary"]]
    by_cat = {c: {"title": s["title"], "total": sum(1 for i in summ if i["cat"] == c),
                  "today": sum(1 for i in summ if i["cat"] == c and datetime.fromisoformat(i["published"]) > day_ago)}
              for c, s in C.CATEGORIES.items()}
    stats = {
        "updated": NOW.isoformat(), "pages": n_pages, "hidden": n_hidden, "daily_limit": C.DAILY_ARTICLES, "articles": len(summ),
        "articles_24h": sum(v["today"] for v in by_cat.values()), "waiting": len(items) - len(summ),
        "categories": by_cat, "games": len(games), "models": len(mods),
        "anime": len(av["shows"]) if av else 0,
        "roblox_players": rv["total"] if rv else 0,
        "top_games": [{"name": x["clean"], "players": x["players"], "url": f"/roblox/games/{x['slug']}/"}
                      for x in games if x["active"]][:5],
        "rising": [{"name": x["name"], "change": x["change"], "players": x["players"]} for x in (rv or {}).get("rising", [])[:3]],
        "next_anime": [{"title": a["title"], "ep": a["ep"], "at": a["at"]} for a in (av or {}).get("popular_next", [])[:4]],
        "latest": [{"title": i.get("headline") or i["title"], "cat": i["cat"], "published": i["published"],
                    "url": f"/news/{i['slug']}/"} for i in summ[:6]],
        "visits": ga.fetch(S, log),
        "social": social.view(load("social.json", {}), load("instagram.json", {})),
        "warnings": WARNINGS[-10:],
        "settings": {"adsense": bool(C.ADSENSE_CLIENT), "analytics": bool(C.GA_ID),
                     "search_console": bool(C.GSC_VERIFICATION), "bing": bool(C.BING_VERIFICATION),
                     "llm": bool(C.LLM_API_KEY)},
    }
    (SITE / "stats.json").write_text(json.dumps(stats, ensure_ascii=False), "utf-8")
    out = SITE / "status" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(rebase(env.get_template("status.html").render(**g, path="status", canonical=f"{C.SITE_URL}/status/")), "utf-8")


def verify(n_pages, games, mods, av=None):
    """Refuse to publish a broken build: the deploy step never runs if this raises."""
    problems = []
    for f in ("index.html", "roblox/index.html", "ai/index.html", "privacy/index.html", "about/index.html",
              "contact/index.html", "sitemap.xml", "robots.txt", "feed.xml", "static/style.css", "static/chart.js",
              "static/time.js", "anime/index.html", "stats.json", "status/index.html"):
        p = SITE / f
        if not p.exists() or p.stat().st_size < 50:
            problems.append(f"missing or empty: {f}")
    if n_pages < 20:
        problems.append(f"only {n_pages} pages")
    home = (SITE / "index.html").read_text("utf-8") if (SITE / "index.html").exists() else ""
    if "</html>" not in home or 'class="blocks' not in home:
        problems.append("home page incomplete")
    if C.ADSENSE_CLIENT and C.ADSENSE_CLIENT not in home:
        problems.append("AdSense tag missing")
    for x in games[:3]:
        if not (SITE / "roblox/games" / x["slug"] / "index.html").exists():
            problems.append(f"game page missing: {x['slug']}")
    for x in mods[:3]:
        if not (SITE / "ai/models" / x["slug"] / "index.html").exists():
            problems.append(f"model page missing: {x['slug']}")
    if av:
        for f in ("anime/schedule/index.html", "anime/trending/index.html"):
            if not (SITE / f).exists():
                problems.append(f"missing: {f}")
        for x in av["shows"][:3]:
            if not (SITE / "anime/shows" / x["slug"] / "index.html").exists():
                problems.append(f"anime page missing: {x['slug']}")
    bare = [u for u in SITE.glob("*/**/index.html") if u.relative_to(SITE).parts[0] not in NO_VIDEOS and "i.ytimg.com" not in u.read_text("utf-8")]
    log(f"pages without our videos: {len(bare)} {[str(u.parent.relative_to(SITE)) for u in bare[:5]]}")
    for p in SITE.rglob("*.html"):
        if "{{" in p.read_text("utf-8")[:200000]:
            problems.append(f"unrendered template in {p.relative_to(SITE)}")
            break
    if problems:
        raise SystemExit("BUILD CHECK FAILED:\n  " + "\n  ".join(problems))
    log("build check: OK")


def main():
    items = load("items.json", [])
    hist = load("roblox.json", {})
    models = load("models.json", {})
    reports = load("reports.json", {})
    gstore = load("games.json", {})
    astore = load("anime.json", {})
    if "--build" not in sys.argv:
        for name, fn in (("news", lambda: fetch_news(items)), ("games news", lambda: gamenews.fetch(items, load("gamehubs.json", {})["hubs"], NOW, slugify, log)), ("roblox", lambda: fetch_roblox(hist)),
                         ("models", lambda: fetch_models(models))):
            try:
                fn()
            except Exception as ex:
                log(f"{name} step failed: {ex}")
        try:
            entities.update_games(gstore, hist, NOW, S, log)
        except Exception as ex:
            log(f"games step failed: {ex}")
        try:
            anime.fetch_anime(astore, S, NOW, log)
        except Exception as ex:
            log(f"anime step failed: {ex}")
        try:
            vstore = load("videos.json", {})
            videos.fetch(vstore, S, log)
            save("videos.json", vstore)
            sstore = load("social.json", {})
            social.fetch(sstore, S, log, f"{NOW:%Y-%m-%d}")
            save("social.json", sstore)
        except Exception as ex:
            log(f"videos step failed: {ex}")
        try:
            extras.refresh(DATA, log=log)
        except Exception as ex:
            log(f"extras step failed: {ex}")
        summarize(items)
        items = prune(items)
        rv = roblox_view(hist)
        reports = make_report(reports, rv, models)
        save("items.json", items)
        save("roblox.json", hist)
        save("models.json", models)
        save("reports.json", reports)
        save("games.json", gstore)
        save("anime.json", astore)
    else:
        rv = roblox_view(hist)
    build(items, rv, models, reports, gstore, astore)


if __name__ == "__main__":
    main()
