"""Subscribers and views of our own channels for the private status app.

YouTube: read from the public channel pages. Instagram has no open numbers for robots,
so data/instagram.json is filled in by hand once a day."""
import re

CHANNELS = [("vs", "VS Universe", "VSUniverseHQ"), ("mika", "Mika Wire", "MikaWire"),
            ("kids", "Waddle and Bop", "WaddleAndBop"), ("raccoon", "Don't Be the Raccoon", "DontBetheRaccoon")]
KEEP_DAYS = 60


def number(s):
    """'1.2K subscribers' -> 1200, 'No views' -> 0"""
    m = re.match(r"([\d.,]+)\s*([KMB]?)", s.strip())
    if not m:
        return 0
    return round(float(m[1].replace(",", "")) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m[2]])


def read(session, handle):
    h = session.get(f"https://www.youtube.com/@{handle}/about?hl=en&gl=US", timeout=20,
                    headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US"}).text
    got = {k: re.search(rf'"{k}CountText":(?:\{{"simpleText":)?"([^"]+)"', h) for k in ("subscriber", "view", "video")}
    if not got["view"] and not got["video"]:
        raise RuntimeError("no numbers on the page")
    # a channel without subscribers has no subscriber text at all
    return {"subs": number(got["subscriber"][1]) if got["subscriber"] else 0,
            "views": number(got["view"][1]) if got["view"] else 0,
            "videos": number(got["video"][1]) if got["video"] else 0}


def fetch(store, session, log, day):
    for key, name, handle in CHANNELS:
        try:
            now = read(session, handle)
        except Exception as ex:
            log(f"social {key}: kept old numbers ({ex})")
            continue
        old = store.get(key, {})
        days = dict(old.get("days", {}), **{day: [now["subs"], now["views"]]})
        store[key] = dict(now, name=name, url=f"https://www.youtube.com/@{handle}", days=dict(sorted(days.items())[-KEEP_DAYS:]))


def growth(days, back):
    """Change against the last saved day that is at least `back` days older than the newest one; None = no such day yet."""
    from datetime import date, timedelta
    if not days:
        return None
    last = max(days)
    edge = (date.fromisoformat(last) - timedelta(days=back)).isoformat()
    base = max((d for d in days if d <= edge), default=None)
    return None if base is None else [days[last][0] - days[base][0], days[last][1] - days[base][1]]


def view(store, insta):
    rows = [dict({k: v for k, v in store[key].items() if k != "days"}, d1=growth(store[key]["days"], 1), d7=growth(store[key]["days"], 7))
            for key, _, _ in CHANNELS if key in store]
    return {"youtube": rows, "instagram": insta or None}
