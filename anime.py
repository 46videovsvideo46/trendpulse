"""Anime data from the AniList API: weekly airing schedule, trending list, per-show pages.

AniList terms: free for commercial use under $150/month revenue; no mass data collection.
We request ~5 small pages per run and keep only shows that air or trend.
"""
import re
import time
from datetime import datetime, timedelta, timezone

API = "https://graphql.anilist.co"
MIN_POP_PAGE = 2000        # shows below this popularity get no page (thin content)
KEEP_PAGE_DAYS = 45
DROP_DAYS = 120

Q_EPISODES = """query($i:[Int]){Page(perPage:50){media(id_in:$i){id airingSchedule(perPage:50){nodes{airingAt episode}}
relations{edges{relationType node{id type format status title{romaji english} startDate{year month day}}}}}}}"""
SEASONS = ["WINTER", "SPRING", "SUMMER", "FALL"]
SEASON_SHOWS = 50          # most followed shows of the running and the next season, known before they start

MEDIA = """id isAdult countryOfOrigin title{romaji english} coverImage{large color} bannerImage format status
episodes duration season seasonYear averageScore popularity favourites trending genres siteUrl
startDate{year month day} studios(isMain:true){nodes{name}} nextAiringEpisode{airingAt episode}"""

Q_SCHEDULE = "query($a:Int,$b:Int,$p:Int){Page(page:$p,perPage:50){pageInfo{hasNextPage} airingSchedules(airingAt_greater:$a,airingAt_lesser:$b,sort:TIME){airingAt episode media{%s}}}}" % MEDIA
Q_SEASON = "query($s:MediaSeason,$y:Int){Page(perPage:%d){media(type:ANIME,season:$s,seasonYear:$y,isAdult:false,sort:POPULARITY_DESC){%s}}}" % (SEASON_SHOWS, MEDIA)
Q_TRENDING = "query{Page(perPage:50){media(type:ANIME,sort:TRENDING_DESC,isAdult:false){%s}}}" % MEDIA


def _slug(text, n=60):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:n].rstrip("-")


def _gql(session, query, variables=None):
    for attempt in range(3):
        r = session.post(API, json={"query": query, "variables": variables or {}}, timeout=30,
                         headers={"Content-Type": "application/json", "Accept": "application/json"})
        if r.status_code == 429:
            time.sleep(int(r.headers.get("Retry-After", "30")) + 1)
            continue
        r.raise_for_status()
        return r.json()["data"]
    raise RuntimeError("AniList rate limited")


def season_of(now, ahead=0):
    """AniList season: winter = Dec-Feb and belongs to the year of January. ahead=1 is the next season."""
    k = now.year * 4 + (now.month % 12) // 3 + (4 if now.month == 12 else 0) + ahead
    return SEASONS[k % 4], k // 4


def season_slug(season, year):
    return f"{season.lower()}-{year}"


def _sequel(m):
    for r in ((m.get("relations") or {}).get("edges") or []):
        n = r["node"]
        if r["relationType"] == "SEQUEL" and n["type"] == "ANIME" and n["format"] in ("TV", "TV_SHORT", "ONA", "MOVIE"):
            sd = n.get("startDate") or {}
            return {"id": str(n["id"]), "title": n["title"].get("english") or n["title"].get("romaji") or "",
                    "status": (n.get("status") or "").replace("_", " ").title(), "format": (n["format"] or "").replace("_", " "),
                    "start": [sd.get("year"), sd.get("month"), sd.get("day")]}
    return None


def _upsert(shows, m, now):
    if m.get("isAdult"):
        return None
    sid = str(m["id"])
    e = shows.setdefault(sid, {"first_seen": now.isoformat(), "daily": {}, "aired": {}})
    t = m.get("title") or {}
    title = t.get("english") or t.get("romaji") or f"Anime {sid}"
    if not e.get("slug"):
        e["slug"] = f"{_slug(title) or 'anime'}-{sid}"
    sd = m.get("startDate") or {}
    nxt = m.get("nextAiringEpisode") or {}
    e.update(title=title, romaji=t.get("romaji") or "", cover=(m.get("coverImage") or {}).get("large") or "",
             color=(m.get("coverImage") or {}).get("color") or "", banner=m.get("bannerImage") or "",
             format=(m.get("format") or "").replace("_", " "), status=(m.get("status") or "").replace("_", " ").title(),
             episodes=m.get("episodes"), duration=m.get("duration"),
             season=(m.get("season") or "").title(), year=m.get("seasonYear"),
             score=m.get("averageScore"), popularity=m.get("popularity") or 0,
             favourites=m.get("favourites") or 0, trending=m.get("trending") or 0,
             genres=m.get("genres") or [], site_url=m.get("siteUrl") or "",
             studio=((m.get("studios") or {}).get("nodes") or [{}])[0].get("name", "") if (m.get("studios") or {}).get("nodes") else "",
             start=f"{sd['year']:04d}-{sd.get('month') or 1:02d}-{sd.get('day') or 1:02d}" if sd.get("year") else "",
             next_ep=nxt.get("episode"), next_at=nxt.get("airingAt"),
             country=m.get("countryOfOrigin") or "", last_seen=now.isoformat())
    e["daily"][now.strftime("%Y-%m-%d")] = [e["popularity"], e["score"]]
    if len(e["daily"]) > 400:
        for k in sorted(e["daily"])[:-400]:
            del e["daily"][k]
    return e


def fetch_anime(store, session, now, log):
    shows = store.setdefault("shows", {})
    ts = int(now.timestamp())
    sched = []
    for p in range(1, 5):
        d = _gql(session, Q_SCHEDULE, {"a": ts - 86400, "b": ts + 7 * 86400, "p": p})["Page"]
        for s in d["airingSchedules"]:
            e = _upsert(shows, s["media"], now)
            if e is None:
                continue
            sched.append({"id": str(s["media"]["id"]), "ep": s["episode"], "at": s["airingAt"]})
            if s["airingAt"] <= ts:
                e["aired"][str(s["episode"])] = s["airingAt"]
        if not d["pageInfo"]["hasNextPage"]:
            break
        time.sleep(2.5)
    time.sleep(2.5)
    trending = []
    for m in _gql(session, Q_TRENDING)["Page"]["media"]:
        if _upsert(shows, m, now) is not None:
            trending.append(str(m["id"]))
    # shows of the running and the next season get their page weeks before the first episode
    for ahead in (0, 1):
        try:
            time.sleep(2.5)
            s, y = season_of(now, ahead)
            for m in _gql(session, Q_SEASON, {"s": s, "y": y})["Page"]["media"]:
                _upsert(shows, m, now)
        except Exception as ex:
            log(f"anime season fail: {ex}")
    # every episode date of the season for shows that have a page, refreshed about once a day
    need = [k for k, e in shows.items() if has_page(e, now) and (e.get("episodes") or 99) <= 50 and
            ("sequel" not in e or
             now - datetime.fromisoformat(e.get("eps_ts", "2000-01-01T00:00:00+00:00")) > timedelta(hours=20))]
    for k in range(0, min(len(need), 250), 50):
        try:
            time.sleep(2.5)
            for m in _gql(session, Q_EPISODES, {"i": [int(x) for x in need[k:k + 50]]})["Page"]["media"]:
                e = shows[str(m["id"])]
                e["eps"] = {str(n["episode"]): n["airingAt"] for n in m["airingSchedule"]["nodes"]}
                e["sequel"] = _sequel(m)
                e["eps_ts"] = now.isoformat()
        except Exception as ex:
            log(f"episode dates fail: {ex}")
    for sid in [k for k, e in shows.items()
                if now - datetime.fromisoformat(e["last_seen"]) > timedelta(days=DROP_DAYS)]:
        del shows[sid]
    store.update(schedule=sched, trending=trending, updated=now.isoformat())
    log(f"anime: {len(sched)} episodes this week, {len(trending)} trending, {len(shows)} shows stored")
    return store


def has_page(e, now):
    return (e["popularity"] >= MIN_POP_PAGE and
            now - datetime.fromisoformat(e["last_seen"]) <= timedelta(days=KEEP_PAGE_DAYS))


def _seq_view(q, pages):
    if not q:
        return None
    y, m, d = q["start"]
    when = datetime(y, m, d).strftime("%B %d, %Y").replace(" 0", " ") if y and m and d else \
        datetime(y, m, 1).strftime("%B %Y") if y and m else str(y) if y else ""
    return dict(q, when=when, slug=pages[q["id"]]["slug"] if q["id"] in pages else "")


def anime_view(store, now):
    shows = store.get("shows", {})
    if not shows:
        return None
    ts = now.timestamp()
    pages = {sid: e for sid, e in shows.items() if has_page(e, now)}

    def row(sid, **extra):
        e = shows[sid]
        return dict(e, id=sid, has_page=sid in pages, **extra)

    sched = [row(s["id"], ep=s["ep"], at=s["at"]) for s in store.get("schedule", [])
             if shows.get(s["id"]) and shows[s["id"]]["popularity"] >= 300]
    days = {}
    for r in sched:
        day = datetime.fromtimestamp(r["at"], tz=timezone.utc).strftime("%A, %b %d")
        days.setdefault(day, []).append(r)
    upcoming = [r for r in sched if r["at"] > ts]
    popular_next = sorted(upcoming[:200], key=lambda r: r["popularity"], reverse=True)[:12]
    popular_next.sort(key=lambda r: r["at"])
    trending = [row(sid) for sid in store.get("trending", []) if sid in shows]
    show_list = []
    for sid, e in pages.items():
        dates = {int(k): v for k, v in {**e.get("eps", {}), **e["aired"]}.items()}
        aired = sorted(((k, v) for k, v in dates.items() if v <= ts), reverse=True)
        later = sorted((k, v) for k, v in dates.items() if v > ts and k != e.get("next_ep"))
        last = aired[0] if aired else None
        pop = [(datetime.fromisoformat(k + "T00:00:00+00:00"), v[0]) for k, v in sorted(e["daily"].items())]
        ep1 = dates.get(1) or (e["next_at"] if e.get("next_ep") == 1 else None)
        # AniList sometimes has two different premiere dates: say so instead of picking one silently
        clash = bool(ep1 and ep1 > ts and re.fullmatch(r"\d{4}-\d\d-\d\d", e.get("start") or "") and
                     abs((datetime.fromisoformat(e["start"] + "T00:00:00+00:00").timestamp() - ep1) / 86400) > 2.5)
        show_list.append(dict(e, id=sid, clash=clash, ep1=ep1, premiere=datetime.fromtimestamp(ep1, tz=timezone.utc).strftime("%Y-%m-%d") if ep1 else e.get("start") or "", has_page=True, aired_list=aired, later=later, last=last,
                              just_ended=bool(last and not (e.get("next_at") and e["next_at"] > ts) and ts - last[1] < 45 * 86400), pop_series=pop,
                              upcoming=bool(e.get("next_at") and e["next_at"] > ts), seq=_seq_view(e.get("sequel"), pages)))
    show_list.sort(key=lambda e: e["popularity"], reverse=True)
    seasons = {}
    for e in show_list:
        if e["season"] and e["year"]:
            seasons.setdefault((e["year"], SEASONS.index(e["season"].upper())), []).append(e)
    cur = season_of(now)
    hubs = []
    for (y, k), rows in sorted(seasons.items(), reverse=True):
        if len(rows) >= 8:
            first = sorted((r for r in rows if r["format"] not in ("MOVIE",)), key=lambda r: (r["premiere"] or "9999", -r["popularity"]))
            hubs.append({"slug": season_slug(SEASONS[k], y), "name": f"{SEASONS[k].title()} {y}", "rows": rows, "by_date": first,
                         "current": (SEASONS[k], y) == cur, "movies": [r for r in rows if r["format"] == "MOVIE"]})
    return {"seasons": hubs, "season_slugs": {h["name"]: h["slug"] for h in hubs}, "days": days, "upcoming": upcoming, "popular_next": popular_next, "trending": trending,
            "shows": show_list, "updated": store.get("updated", now.isoformat())}
