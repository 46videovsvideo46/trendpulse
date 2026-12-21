"""Per-game (Roblox) and per-model (Hugging Face) stores: history, details, page views."""
import re
import unicodedata
from datetime import datetime, timedelta

KEEP_PAGE_DAYS = 45      # a game/model keeps its page this long after it was last seen on a chart
DROP_DAYS = 120          # forget entirely after this
DAILY_DAYS = 400


def clean_name(name):
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】|\{[^}]*\}", " ", name or "")
    out = []
    for ch in s:
        cat = unicodedata.category(ch)
        if ch.isalnum() or ch in " '&!?:.-+#,/" or cat.startswith("L"):
            out.append(ch)
        else:
            out.append(" ")
    s = re.sub(r"\s+", " ", "".join(out)).strip(" -|:,.")
    return s or re.sub(r"\s+", " ", name or "").strip()


def _slug(text, n=60):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:n].rstrip("-")


def _trim_daily(d):
    if len(d) > DAILY_DAYS:
        for k in sorted(d)[:-DAILY_DAYS]:
            del d[k]


# ------------------------------------------------------------------ Roblox games

def update_games(store, hist, now, session, log):
    games = store.setdefault("games", {})
    latest = (hist or {}).get("latest")
    if not latest:
        return store
    today = now.strftime("%Y-%m-%d")
    icons = hist.get("icons", {})
    top = latest["sorts"].get("top-playing-now", [])
    for uid, g in latest["games"].items():
        e = games.setdefault(uid, {"first_seen": now.isoformat(), "daily": {}})
        clean = clean_name(g["name"])
        if not e.get("slug"):
            e["slug"] = f"{_slug(clean) or 'game'}-{uid}"
        p = g["players"] or 0
        e.update(name=g["name"], clean=clean, place=g["place"], genre=g.get("genre", ""),
                 rating=g.get("rating"), players=p, last_seen=now.isoformat(),
                 icon=icons.get(uid, e.get("icon", "")),
                 rank=(top.index(uid) + 1) if uid in top else None)
        if p > e.get("peak", 0):
            e["peak"], e["peak_ts"] = p, now.isoformat()
        d = e["daily"].setdefault(today, [0, 0, 0])
        d[0] = max(d[0], p)
        d[1] += p
        d[2] += 1
        _trim_daily(e["daily"])
    # details (creator, visits, favourites...) refreshed about once a day
    stale = [u for u in latest["games"]
             if now - datetime.fromisoformat(games[u].get("details_ts", "2000-01-01T00:00:00+00:00")) > timedelta(hours=20)]
    got = 0
    for k in range(0, min(len(stale), 400), 50):
        try:
            r = session.get("https://games.roblox.com/v1/games", timeout=20,
                            params={"universeIds": ",".join(stale[k:k + 50])})
            r.raise_for_status()
            for d in r.json().get("data", []):
                e = games.get(str(d["id"]))
                if not e:
                    continue
                cr = d.get("creator") or {}
                desc = re.sub(r"\s+", " ", d.get("description") or "").strip()
                e.update(creator=cr.get("name", ""), creator_type=cr.get("type", ""),
                         visits=d.get("visits") or 0, favorites=d.get("favoritedCount") or 0,
                         max_players=d.get("maxPlayers"), created=(d.get("created") or "")[:10],
                         updated=(d.get("updated") or "")[:10], genre2=d.get("genre_l2") or "",
                         desc=desc[:500], details_ts=now.isoformat())
                got += 1
        except Exception as ex:
            log(f"game details fail: {ex}")
    for uid in [u for u, e in games.items()
                if now - datetime.fromisoformat(e["last_seen"]) > timedelta(days=DROP_DAYS)]:
        del games[uid]
    log(f"games: {len(games)} tracked, details refreshed {got}")
    return store


def game_pages(store, hist, now):
    """Games that get a page, with chart series attached."""
    snaps = (hist or {}).get("snaps", [])
    out = []
    for uid, e in store.get("games", {}).items():
        if now - datetime.fromisoformat(e["last_seen"]) > timedelta(days=KEEP_PAGE_DAYS):
            continue
        week = [(datetime.fromisoformat(s["ts"]), s["p"][uid]) for s in snaps if uid in s["p"]]
        daily = [(datetime.fromisoformat(k + "T00:00:00+00:00"), v[0]) for k, v in sorted(e["daily"].items())]
        avg_today = None
        td = e["daily"].get(now.strftime("%Y-%m-%d"))
        if td and td[2]:
            avg_today = round(td[1] / td[2])
        lo = min((v for _, v in week), default=None)
        hi = max((v for _, v in week), default=None)
        # change vs ~24h ago
        change = None
        base = [v for t, v in week if timedelta(hours=18) <= now - t <= timedelta(hours=30)]
        if base and base[0] >= 200:
            change = round(100 * (e["players"] - base[0]) / base[0])
        active = now - datetime.fromisoformat(e["last_seen"]) < timedelta(hours=6)
        out.append(dict(e, uid=uid, week=week, days=daily, week_lo=lo, week_hi=hi,
                        avg_today=avg_today, change=change, active=active))
    out.sort(key=lambda g: (g["active"], g["players"]), reverse=True)
    return out


# ------------------------------------------------------------------ AI models

def update_models(store, rows, now):
    info = store.setdefault("info", {})
    today = now.strftime("%Y-%m-%d")
    used = {e["slug"] for e in info.values() if e.get("slug")}
    for r in rows:
        mid = r["id"]
        e = info.setdefault(mid, {"first_seen": now.isoformat(), "daily": {}})
        if not e.get("slug"):
            s = _slug(mid.replace("/", "-"), 80) or "model"
            while s in used:
                s += "-x"
            used.add(s)
            e["slug"] = s
        e.update({k: r[k] for k in ("org", "name", "task", "likes", "downloads", "created", "tags",
                                    "license", "library")}, last_seen=now.isoformat())
        e["daily"][today] = [r["likes"], r["downloads"]]
        _trim_daily(e["daily"])
    for mid in [m for m, e in info.items()
                if now - datetime.fromisoformat(e["last_seen"]) > timedelta(days=DROP_DAYS)]:
        del info[mid]
    return store


def model_pages(store, now):
    out = []
    for mid, e in store.get("info", {}).items():
        if now - datetime.fromisoformat(e["last_seen"]) > timedelta(days=KEEP_PAGE_DAYS):
            continue
        days = sorted(e["daily"].items())
        likes = [(datetime.fromisoformat(k + "T00:00:00+00:00"), v[0]) for k, v in days]
        out.append(dict(e, id=mid, likes_series=likes,
                        on_chart=now - datetime.fromisoformat(e["last_seen"]) < timedelta(hours=6)))
    out.sort(key=lambda m: (m["on_chart"], m["likes"]), reverse=True)
    return out
