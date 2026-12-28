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

Q_EPISODES = "query($i:[Int]){Page(perPage:50){media(id_in:$i){id airingSchedule(perPage:50){nodes{airingAt episode}}}}}"

MEDIA = """id isAdult countryOfOrigin title{romaji english} coverImage{large color} bannerImage format status
episodes duration season seasonYear averageScore popularity favourites trending genres siteUrl
startDate{year month day} studios(isMain:true){nodes{name}} nextAiringEpisode{airingAt episode}"""

Q_SCHEDULE = "query($a:Int,$b:Int,$p:Int){Page(page:$p,perPage:50){pageInfo{hasNextPage} airingSchedules(airingAt_greater:$a,airingAt_lesser:$b,sort:TIME){airingAt episode media{%s}}}}" % MEDIA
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
    # every episode date of the season for shows that have a page, refreshed about once a day
    need = [k for k, e in shows.items() if has_page(e, now) and (e.get("episodes") or 99) <= 50 and
            now - datetime.fromisoformat(e.get("eps_ts", "2000-01-01T00:00:00+00:00")) > timedelta(hours=20)]
    for k in range(0, min(len(need), 250), 50):
        try:
            time.sleep(2.5)
            for m in _gql(session, Q_EPISODES, {"i": [int(x) for x in need[k:k + 50]]})["Page"]["media"]:
                e = shows[str(m["id"])]
                e["eps"] = {str(n["episode"]): n["airingAt"] for n in m["airingSchedule"]["nodes"]}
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
        show_list.append(dict(e, id=sid, has_page=True, aired_list=aired, later=later, last=last,
                              just_ended=bool(last and not (e.get("next_at") and e["next_at"] > ts) and ts - last[1] < 45 * 86400), pop_series=pop,
                              upcoming=bool(e.get("next_at") and e["next_at"] > ts)))
    show_list.sort(key=lambda e: e["popularity"], reverse=True)
    return {"days": days, "upcoming": upcoming, "popular_next": popular_next, "trending": trending,
            "shows": show_list, "updated": store.get("updated", now.isoformat())}
