"""Per-game (Roblox) and per-model (Hugging Face) stores: history, details, page views."""
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

import codes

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
                 rating=g.get("rating"), up=g.get("up"), votes=g.get("votes"), players=p, last_seen=now.isoformat(),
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
    # (games with codes: on every run, so a new or removed code shows up quickly)
    def due(e):
        hours = 1 if e.get("codes") or e.get("code_goal") or "codes_ts" not in e else 20
        return now - datetime.fromisoformat(e.get("details_ts", "2000-01-01T00:00:00+00:00")) > timedelta(hours=hours)
    stale = [u for u, e in games.items() if due(e) and (u in latest["games"] or
             now - datetime.fromisoformat(e["last_seen"]) < timedelta(days=10))]
    got = 0
    for k in range(0, min(len(stale), 800), 50):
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
                codes.update(e, d.get("description"), now)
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
        c_on, c_off = codes.view(e)
        out.append(dict(e, uid=uid, codes_on=c_on, codes_off=c_off, code_where=codes.place(uid, e), week=week, days=daily, week_lo=lo, week_hi=hi,
                        avg_today=avg_today, change=change, active=active))
    out.sort(key=lambda g: (g["active"], g["players"]), reverse=True)
    return out


_WORD = re.compile(r"[a-z]{4,}")
_COMMON = set("""this that with your from have will more game games play roblox update updates join group like likes
favorite community server free code codes and the for you our are can new get each every when they them their into over
best most only just make made also then than here there what discord social links follow welcome please support""".split())


def _terms(g):
    text = f"{g['clean']} {g['clean']} {g.get('desc') or ''}".lower()
    return Counter(w for w in _WORD.findall(text) if w not in _COMMON)


def games_like(games, n_pages, n_similar=10):
    """For the biggest games: other games ranked by shared genre and shared words in the official descriptions."""
    docs = {g["uid"]: _terms(g) for g in games}
    df = Counter(w for d in docs.values() for w in d)
    idf = {w: math.log(len(docs) / c) for w, c in df.items() if 1 < c < len(docs) * 0.2}
    out = []
    tops = sorted((g for g in games if g["active"]), key=lambda g: g["players"], reverse=True)[:n_pages]
    for g in tops:
        mine = {w for w in docs[g["uid"]] if w in idf}
        rows = []
        for x in games:
            if x["uid"] == g["uid"] or not x["active"] or x["players"] < 500 or (x.get("rating") or 0) < 60:
                continue
            shared = sorted((w for w in docs[x["uid"]] if w in mine), key=lambda w: -idf[w])
            sub = bool(g.get("genre2") and g.get("genre2") == x.get("genre2"))
            gen = bool(g.get("genre") and g.get("genre") == x.get("genre"))
            s = sum(idf[w] for w in shared[:6]) / 4 + 4 * sub + 2 * gen
            if (sub or gen) and s >= 3:
                rows.append((s + math.log10(x["players"] + 1) / 2, dict(x, shared=shared[:4], same_sub=sub)))
        rows.sort(key=lambda r: -r[0])
        if len(rows) >= 5:
            out.append((g, [r for _, r in rows[:n_similar]]))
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
