"""Games news, tournament games and Roblox creators' outfits. Lists of games and tournaments: data/gamehubs.json."""
import hashlib, json, re, html, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import feedparser
import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; NextLevelWireBot/1.0)"}
D = "https://www.dexerto.com/%s/feed/"
# feeds about one game: (site, address, game)
ONE = [("Dexerto", D % "counter-strike-2", "counter-strike-2"), ("Dexerto", D % "league-of-legends", "league-of-legends"), ("Dexerto", D % "valorant", "valorant"),
       ("VLR.gg", "https://www.vlr.gg/rss", "valorant"), ("Dexerto", D % "fortnite", "fortnite"), ("Dexerto", D % "call-of-duty", "call-of-duty"),
       ("Dexerto", D % "overwatch", "overwatch"), ("Dexerto", D % "apex-legends", "apex-legends"), ("Dexerto", D % "rocket-league", "rocket-league"),
       ("Dexerto", D % "rainbow-six", "rainbow-six-siege"), ("Dexerto", D % "pubg", "pubg"), ("Dexerto", D % "gta", "gta-6"),
       ("Wowhead", "https://www.wowhead.com/news/rss/all", "warcraft"), ("Blizzard Watch", "https://blizzardwatch.com/feed/", ""),
       ("Dexerto", D % "world-of-warcraft", "warcraft")]
# feeds about everything: the game is found in the title
ALL = [("Esports.gg", "https://esports.gg/feed/"), ("TalkEsport", "https://www.talkesport.com/feed/"), ("Esports Insider", "https://esportsinsider.com/feed"),
       ("ESTNN", "https://estnn.com/feed/"), ("PC Gamer", "https://www.pcgamer.com/rss/"), ("Eurogamer", "https://www.eurogamer.net/feed"),
       ("GamesRadar+", "https://www.gamesradar.com/feeds.xml"), ("IGN", "https://feeds.feedburner.com/ign/games-all"), ("Rock Paper Shotgun", "https://www.rockpapershotgun.com/feed"),
       ("Gematsu", "https://www.gematsu.com/feed"), ("PlayStation Blog", "https://blog.playstation.com/feed/"), ("Xbox Wire", "https://news.xbox.com/en-us/feed/"),
       ("Video Games Chronicle", "https://www.videogameschronicle.com/feed/"), ("GameSpot", "https://www.gamespot.com/feeds/game-news"), ("Dexerto", D % "gaming"), ("Dexerto", D % "minecraft")]
OFFICIAL = {"PlayStation Blog", "Xbox Wire", "Steam"}
DAYS = 14          # a headline stays on a game page this long
JUNK = re.compile(r"\b(deals?|discount|sale|% off|save \$|cheapest|best (gaming )?(mouse|monitor|laptop|chair|headset|keyboard|tv|ssd|phone)s?|connections|wordle|strands|crossword|free (spins?|coins|dice|energy|credits)|"
                  r"dice links|redeem codes|promo codes|codes \(|betting|odds|casino|gambling|crypto|nft|onlyfans|porn|nude|nsfw|sex\w*|suicide|murder\w*|lawsuit|trump|biden|netflix|movie|tv show|actor|podcast|"
                  r"cards and messages|what are we all playing|open thread|the queue|breakfast topic)\b", re.I)
NEWSY = re.compile(r"\b(release date|releases?|launch\w*|trailer|announc\w+|reveal\w*|update|patch|season|dlc|expansion|roadmap|beta|early access|sequel|remake|remaster\w*|tournament|champion\w*|major|finals?|winner|event|new)\b", re.I)
MONTH = re.compile(r"january|february|march|april|august|september|october|november|december|players|champions|according|reportedly|official")
SOFT = re.compile(r"\?|\b(hater|i |my |apologi\w+|points table|christmas cracker|expect to see|why |opinion|drama|backlash|ranked|best |players are)", re.I)
STOP = set("the a an of to in on for and with is are be by at from as its it this that how when what why who you your new all has have will after before out into now first best more game games gaming update release date".split())


def toks(t):
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if len(w) > 2 and w not in STOP}


def find_hub(title, hubs):
    for h in hubs:
        if h.get("match") and re.search(h["match"], title, re.I):
            return h["slug"]
    return ""


def _picture(e):
    for k in ("media_content", "media_thumbnail"):
        for m in e.get(k) or []:
            if m.get("url"):
                return m["url"]
    for l in e.get("links", []):
        if l.get("rel") == "enclosure" and l.get("type", "").startswith("image"):
            return l["href"]
    m = re.search(r'<img[^>]+src="(https://[^"]+)"', (e.get("content") or [{}])[0].get("value", "") or e.get("summary", ""))
    return html.unescape(m[1]) if m else ""


def _clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def _read(job):
    source, url, hub = job
    try:
        r = requests.get(url, headers=UA, timeout=25)
        r.raise_for_status()
        if "ISteamNews" in url:
            return job, [{"title": n["title"], "link": n["url"], "at": datetime.fromtimestamp(n["date"], tz=timezone.utc), "text": "", "image": ""}
                         for n in r.json()["appnews"]["newsitems"]], ""
        out = []
        for e in feedparser.parse(r.content).entries[:20]:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if e.get("link") and t:
                out.append({"title": _clean(e.get("title")), "link": e.link, "at": datetime(*t[:6], tzinfo=timezone.utc), "text": " ".join(_clean(e.get("summary")).split()[:45]), "image": _picture(e)})
        return job, out, ""
    except Exception as ex:
        return job, [], f"{type(ex).__name__}: {str(ex)[:60]}"


def fetch(items, hubs, now, slugify, log):
    """Adds game headlines to the common list of stories (cat = games)."""
    jobs = ONE + [(s, u, "") for s, u in ALL]
    jobs += [("Steam", f"https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid={h['steam']}&count=6&maxlength=300&feeds=steam_community_announcements", h["slug"]) for h in hubs if h.get("steam")]
    known = {i["id"] for i in items}
    n = 0
    with ThreadPoolExecutor(8) as pool:
        for (source, _, hub), rows, err in pool.map(_read, jobs):
            if err:
                log(f"feed fail games/{source} {hub}: {err}")
            for x in rows:
                iid = hashlib.sha1(x["link"].encode()).hexdigest()[:12]
                slug = hub or find_hub(x["title"], hubs)
                if iid in known or not x["title"] or JUNK.search(x["title"]) or not timedelta(0) <= now - x["at"] + timedelta(hours=1) <= timedelta(days=DAYS) or not (slug or NEWSY.search(x["title"])):
                    continue
                if re.search(r"[\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", x["title"]):
                    continue
                known.add(iid)
                n += 1
                items.append({"id": iid, "cat": "games", "hub": slug, "title": x["title"], "link": x["link"], "source": source, "published": x["at"].isoformat(),
                              "image": x["image"], "excerpt": x["text"], "slug": f"{x['at']:%Y-%m-%d}-{slugify(x['title'])}", "summary": None})
    log(f"games news: +{n}")


def trends(log):
    """What people in the US search right now (Google Trends)."""
    try:
        r = requests.get("https://trends.google.com/trending/rss?geo=US", headers=UA, timeout=20)
        r.raise_for_status()
        return [toks(e.title) for e in feedparser.parse(r.content).entries]
    except Exception as ex:
        log(f"trends: not read ({type(ex).__name__})")
        return []


def rank(items, now, log):
    """Which game story to write next: what is searched now, what several sites report, games we follow. One story per game a day."""
    G = [i for i in items if i["cat"] == "games" and now - datetime.fromisoformat(i["published"]) < timedelta(days=5)]
    T = {i["id"]: toks(i["title"]) for i in G}
    done = [i for i in G if i.get("written")]
    today = {i.get("hub") for i in done if now - datetime.fromisoformat(i["written"]) < timedelta(hours=24)} - {"", None}
    hot = [t for t in trends(log) if t]
    # a rare long word that only a few headlines share is the name of a game: "Skyblivion"
    often = {}
    for t in T.values():
        for w in t:
            often[w] = often.get(w, 0) + 1
    rare = {w for w, n in often.items() if len(w) >= 7 and n <= 5 and not MONTH.match(w)}
    same = lambda a, b: bool(a & b & rare) or (len(a & b) >= 3 and len(a & b) / max(1, min(len(a), len(b))) >= .45)
    out = []
    for i in G:
        t = T[i["id"]]
        if i["summary"] or i.get("tries", 0) >= 2 or now - datetime.fromisoformat(i["published"]) > timedelta(hours=30) or i.get("hub") in today or len(t) < 3:
            continue
        if any(same(t, T[d["id"]]) for d in done):
            continue
        buzz = len({o["source"] for o in G if o["id"] != i["id"] and o["source"] != i["source"] and same(t, T[o["id"]])})
        trend = any(h <= t for h in hot)
        i["score"] = 4 * trend + 2 * min(buzz, 3) + 2 * bool(i.get("hub")) + 2 * bool(NEWSY.search(i["title"])) - 2 * bool(SOFT.search(i["title"]))
        out.append(i)
    return sorted(out, key=lambda i: (i["score"], i["published"]), reverse=True)


# ---------------------------------------------------------------- what Roblox creators wear

CREATORS = [("mrflimflam", "Flamingo"), ("KreekCraft", "KreekCraft"), ("Pokediger1", "PokeDiger1"), ("DenisDaily", "Denis"), ("inquisitormaster", "InquisitorMaster"), ("FGTeeV", "FGTeeV"), ("TanqR", "TanqR"),
            ("PrestonPlayz", "PrestonPlayz"), ("Linkmon99", "Linkmon99"), ("DeeterPlays", "DeeterPlays"), ("Temprist", "Temprist"), ("Conor3D", "Conor3D"), ("jayingee", "Jake (jayingee)"), ("Laughability", "Laughability")]
SLOT = {"Shirt": "Shirt", "Pants": "Pants", "TShirt": "T-shirt", "Hat": "Hat", "HairAccessory": "Hair", "FaceAccessory": "Face", "NeckAccessory": "Neck", "ShoulderAccessory": "Shoulder",
        "FrontAccessory": "Front", "BackAccessory": "Back", "WaistAccessory": "Waist", "JacketAccessory": "Jacket", "SweaterAccessory": "Sweater", "ShirtAccessory": "3D shirt", "PantsAccessory": "3D pants", "TShirtAccessory": "3D T-shirt"}
ORDER = ["Shirt", "Pants", "T-shirt", "Hair", "Hat", "Face", "Jacket", "Sweater", "3D shirt", "3D T-shirt", "3D pants", "Neck", "Shoulder", "Front", "Back", "Waist"]


def creators():
    def g(u, body=None):
        for wait in (5, 15, 30, 0):      # Roblox answers 429 to quick questions
            r = requests.post(u, json=body, headers=UA, timeout=20) if body else requests.get(u, headers=UA, timeout=20)
            if r.status_code != 429 or not wait:
                break
            time.sleep(wait)
        time.sleep(1)
        r.raise_for_status()
        return r.json()
    ids = {x["requestedUsername"].lower(): x["id"] for x in g("https://users.roblox.com/v1/usernames/users", {"usernames": [n for n, _ in CREATORS], "excludeBannedUsers": True})["data"]}
    pics = {x["targetId"]: x["imageUrl"] for x in g("https://thumbnails.roblox.com/v1/users/avatar?size=420x420&format=Png&userIds=" + ",".join(map(str, ids.values())))["data"] if x.get("state") == "Completed"}
    out = []
    for name, show in CREATORS:
        i = ids.get(name.lower())
        if not i or i not in pics:
            continue
        wear = [{"id": a["id"], "name": a["name"][:60], "slot": SLOT[a["assetType"]["name"]]} for a in g(f"https://avatar.roblox.com/v1/users/{i}/avatar")["assets"] if a["assetType"]["name"] in SLOT]
        if wear:
            out.append({"uid": i, "user": name, "show": show, "img": pics[i], "fans": g(f"https://friends.roblox.com/v1/users/{i}/followers/count")["count"], "wear": sorted(wear, key=lambda w: ORDER.index(w["slot"]))})
    return out


def most_played(old):
    """Top of Steam by players right now; names are kept, so only new games are looked up."""
    top = requests.get("https://api.steampowered.com/ISteamChartsService/GetGamesByConcurrentPlayers/v1/", headers=UA, timeout=20).json()["response"]["ranks"][:40]
    names, rows = old.get("names", {}), []
    for x in top:
        k = str(x["appid"])
        if k not in names:
            d = (requests.get("https://store.steampowered.com/api/appdetails", params={"appids": k, "cc": "us", "l": "en"}, headers=UA, timeout=20).json() or {}).get(k) or {}
            d = d.get("data") or {}
            bad = d.get("type") != "game" or {3, 4} & set((d.get("content_descriptors") or {}).get("ids") or [])
            names[k] = None if bad else {"name": d["name"], "img": d["header_image"], "free": bool(d.get("is_free"))}
        if names[k]:
            rows.append(dict(names[k], id=x["appid"], now=x["concurrent_in_game"], peak=x["peak_in_game"]))
    return {"names": names, "rows": rows[:25]}


def player_reviews(aid):
    """Share of Steam players who recommend the game; None when there are few reviews or Steam did not answer."""
    try:
        rows = requests.get(f"https://store.steampowered.com/appreviewhistogram/{aid}", params={"l": "english"}, headers=UA, timeout=20).json()["results"]["rollups"]
        up, down = sum(r["recommendations_up"] for r in rows), sum(r["recommendations_down"] for r in rows)
        return {"n": up + down, "good": round(100 * up / (up + down))} if up + down >= 50 else None
    except (requests.RequestException, ValueError, KeyError):
        return None


def front(rows, n):
    """Headlines for the main lists: no opinion pieces, and no more than three in ten from one site."""
    out, used = [], {}
    for i in rows:
        if SOFT.search(i["title"]) or used.get(i["source"], 0) >= max(2, n * .3):
            continue
        used[i["source"]] = used.get(i["source"], 0) + 1
        out.append(i)
        if len(out) >= n:
            break
    return out
