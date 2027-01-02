"""Public videos of our own YouTube channels, shown on the Roblox pages and the homepage.

Read from the public channel pages, so scheduled videos show up only after they are out.
If YouTube does not answer, the last saved list stays."""
import json
import re

CHANNELS = {
    "vs": dict(handle="VSUniverseHQ", name="VS Universe", title="Roblox stories from our channel",
               text="Funny and scary animated Roblox stories, made by us.", want=r"roblox", skip=r"sprunki|poppy|livetopia"),
    "kids": dict(handle="WaddleAndBop", name="Waddle and Bop", title="Songs for little brothers and sisters",
                 text="Dance and learning songs with Bop the penguin, made by us.", want=r"", skip=r"^$"),
    "raccoon": dict(handle="DontBetheRaccoon", name="Don't Be the Raccoon", title="How to survive, with a raccoon",
                    text="What to do in an emergency, and what Rocky the raccoon does instead. Made by us.", want=r"", skip=r"^$"),
    "mika": dict(handle="MikaWire", name="Mika Wire", title="Videos from Mika Wire",
                 text="Mika is our AI host: anime news, songs and life with a grumpy cat.", want=r"", skip=r"this saturday",
                 topic=r"anime|manga|jjk|jujutsu|clover|one piece|dragon ball|demon slayer|chainsaw|episode|finale|naruto|crunchyroll"),
}
_ID = re.compile(r"^[\w-]{11}$")


def _walk(o, out):
    if isinstance(o, dict):
        for k in ("lockupViewModel", "shortsLockupViewModel"):
            if k in o:
                out.append((k, o[k]))
        for v in o.values():
            _walk(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, out)


def _tab(session, handle, tab):
    h = session.get(f"https://www.youtube.com/@{handle}/{tab}?hl=en&gl=US", timeout=20,
                    headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US"}).text
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", h)
    if not m:
        raise RuntimeError(f"no video list for {handle}/{tab}")
    nodes, out = [], []
    _walk(json.loads(m.group(1)), nodes)
    for kind, v in nodes:
        s = json.dumps(v, ensure_ascii=False)
        if kind == "lockupViewModel":
            vid = v.get("contentId") or ""
            title = v.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")
            if '"Upcoming"' in s or "Premieres" in s:
                continue
        else:
            m = re.search(r'"videoId": "([\w-]{11})"', s)
            vid = m.group(1) if m else ""
            title = re.sub(r", [\d.,]+ ?\w* views? - play Short$|, No views - play Short$", "", v.get("accessibilityText", ""))
        title = re.sub(r"\s*#\w+", "", title).strip()
        if _ID.match(vid) and title:
            out.append(dict(id=vid, title=title, short=kind != "lockupViewModel"))
    return out


def fetch(store, session, log):
    for key, c in CHANNELS.items():
        got, ok = [], False
        for tab in ("videos", "shorts"):
            try:
                rows = _tab(session, c["handle"], tab)
                ok = True
                got += [r for r in rows if re.search(c["want"], r["title"], re.I) and not re.search(c["skip"], r["title"], re.I)]
            except Exception as ex:
                log(f"videos {key}/{tab}: {ex}")
                got += [r for r in store.get(key, []) if r["short"] == (tab == "shorts")]
        if ok and got:
            store[key] = list({r["id"]: r for r in got}.values())[:12]
    log("videos: " + ", ".join(f"{k} {len(v)}" for k, v in store.items()))


def mix(store, keys, n=10):
    """Newest videos of several channels, the channels take turns; long videos go before Shorts."""
    L = [sorted(store.get(k) or [], key=lambda r: r["short"]) for k in keys]
    out = [dict(L[i][j], channel=CHANNELS[keys[i]]["name"]) for j in range(n) for i in range(len(keys)) if j < len(L[i])]
    return out[:n]


def blocks(store, keys, seed="", n=3):
    """Newest video first, the others rotate from page to page, so that every video gets links."""
    out = []
    for key in keys:
        c = CHANNELS[key]
        rows = store.get(key) or []
        if not rows:
            continue
        if c.get("topic") and seed:       # on anime pages the anime videos go first
            hit = [r for r in rows if re.search(c["topic"], r["title"], re.I)]
            if len(hit) >= n:
                rows = hit
            else:
                out.append(dict(c, key=key, rows=(hit + [r for r in rows if r not in hit])[:n]))
                continue
        rest = rows[1:]
        k = sum(map(ord, seed)) % len(rest) if rest else 0
        out.append(dict(c, key=key, rows=rows[:1] + (rest[k:] + rest[:k])[:n - 1]))
    return out
