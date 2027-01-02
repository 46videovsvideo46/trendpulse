"""Steam games and Minecraft mods for the site: public store pages and the open Modrinth API."""
import json, re, sys, time, html
from datetime import date, datetime
from pathlib import Path
import requests
import robloxids
import games

UA = {"User-Agent": "game-and-mod-list-reader/1.0"}
S = "https://store.steampowered.com"
# games with nudity or sexual content never get on the site (content descriptor ids of Steam)
ADULT = {1, 3, 4}
CYR_CJK = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")

# no games about real politicians
SKIP = re.compile(r"netanyahu|trump|biden|putin|epstein|hitler|hentai|sex|giantess|drunken|smooth scroll|diagonal windows", re.I)


def get(url, **p):
    r = requests.get(url, params=p, headers=UA, timeout=25)
    r.raise_for_status()
    return r.json()


def day(s):
    try:
        return datetime.strptime(s, "%b %d, %Y").date()
    except ValueError:
        return None


def steam_list(flt, want=12, newest=False):
    rows = get(f"{S}/search/results/", query="", filter=flt, **({"sort_by": "Released_DESC"} if newest else {}), json=1, cc="us", l="en", category1=998)["items"]
    out = []
    for x in rows:
        m = re.search(r"/apps/(\d+)/", x.get("logo", ""))
        if not m or CYR_CJK.search(x["name"]) or SKIP.search(x["name"]):
            continue
        aid = m[1]
        try:
            d = get(f"{S}/api/appdetails", appids=aid, cc="us", l="en").get(aid) or {}
        except (requests.RequestException, ValueError):
            continue
        time.sleep(1.2)     # Steam allows about 200 of these in 5 minutes
        d = d.get("data") or {}
        if d.get("type") != "game" or ADULT & set((d.get("content_descriptors") or {}).get("ids") or []):
            continue
        if int(re.sub(r"\D", "", str(d.get("required_age") or 0)) or 0) >= 18:
            continue
        rel = day((d.get("release_date") or {}).get("date", ""))
        if newest and (not rel or not 0 <= (date.today() - rel).days <= 45):
            continue
        out.append({"id": aid, "name": d["name"], "image": d["header_image"], "shot": next((s["path_full"] for s in d.get("screenshots") or []), ""), "text": html.unescape(d.get("short_description", "")),
                    "date": (d.get("release_date") or {}).get("date", ""), "free": bool(d.get("is_free")),
                    "price": (d.get("price_overview") or {}).get("final_formatted", ""),
                    "rev": games.player_reviews(aid) if newest else None, "genres": [g["description"] for g in d.get("genres", [])][:3], "url": f"{S}/app/{aid}/"})
        if len(out) >= want:
            break
    return out


def mods(index, cats=(), want=12, min_dl=0):
    facets = [["project_type:mod"]] + [[f"categories:{c}"] for c in cats] + ([[f"downloads>{min_dl}"]] if min_dl else [])
    out = []
    for h in get("https://api.modrinth.com/v2/search", limit=60, index=index, facets=json.dumps(facets))["hits"]:
        pic = h.get("featured_gallery") or next(iter(h.get("gallery") or []), None)
        if not pic or {"library", "utility", "optimization"} & set(h["categories"]) or CYR_CJK.search(h["title"]) or SKIP.search(h["title"]):
            continue
        ver = [v for v in h["versions"] if re.fullmatch(r"[\d.]+", v)]
        out.append({"name": h["title"], "text": h["description"], "image": pic, "icon": h.get("icon_url") or "", "author": h["author"],
                    "downloads": h["downloads"], "created": h["date_created"][:10], "version": ver[-1] if ver else "",
                    "loaders": [c for c in h["categories"] if c in ("fabric", "forge", "neoforge", "quilt")],
                    "url": f"https://modrinth.com/mod/{h['slug']}"})
        if len(out) >= want:
            break
    return out


APPS = {"avatar-world": (1635318586, "Avatar World"), "toca-boca-world": (1208138685, "Toca Boca World"), "pubg-mobile": (1330123889, "PUBG Mobile")}
# tournament games that are on Steam: app id -> name
ESPORTS = {730: "Counter-Strike 2", 570: "Dota 2", 578080: "PUBG: Battlegrounds", 1172470: "Apex Legends", 359550: "Rainbow Six Siege", 252950: "Rocket League", 2357570: "Overwatch"}


def online():
    """Players in the game right now, from Steam's open player counter."""
    rows = []
    for i, n in ESPORTS.items():
        r = get("https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/", appid=i)["response"]
        if r.get("player_count"):
            rows.append({"id": i, "name": n, "now": r["player_count"]})
    return sorted(rows, key=lambda x: -x["now"])


def apps(old):
    """App Store data of popular kids' games; every version we see stays in the list of updates."""
    rows = {x["trackId"]: x for x in get("https://itunes.apple.com/lookup", id=",".join(str(i) for i, _ in APPS.values()), country="us")["results"]}
    for key, (aid, short) in APPS.items():
        x = rows.get(aid)
        if not x:
            continue
        log = old.get(key, {}).get("log", [])
        if not log or log[0]["version"] != x["version"]:
            log = [{"version": x["version"], "date": x["currentVersionReleaseDate"], "text": x.get("releaseNotes", "").replace("\u2028", "\n").strip()}] + log
        old[key] = {"short": short, "name": x["trackName"], "maker": x["sellerName"], "version": x["version"], "updated": x["currentVersionReleaseDate"],
                    "rating": round(x["averageUserRating"], 1), "votes": x["userRatingCount"], "price": x["formattedPrice"], "age": x["contentAdvisoryRating"],
                    "size": f"{int(x['fileSizeBytes']) / 1e9:.1f} GB", "ios": x["minimumOsVersion"], "released": x["releaseDate"], "icon": x["artworkUrl512"],
                    "shots": x["screenshotUrls"][:5], "url": x["trackViewUrl"].split("?")[0], "log": log[:30]}
    return old


LICENSE = {"MIT": "MIT", "LGPL-3.0-only": "LGPL 3.0", "GPL-3.0-only": "GPL 3.0", "BSD-3-Clause": "BSD", "Unlicense": "free for any use", "CC-BY-NC-SA-4.0": "CC BY-NC-SA 4.0"}


def minecraft(folder):
    """Newest game versions from Mojang's list and live facts about the mods we describe in data/mc_mods.json."""
    rel = [(v["id"], v["releaseTime"][:10]) for v in get("https://launchermeta.mojang.com/mc/game/version_manifest.json")["versions"] if v["type"] == "release"]
    want = [m["slug"] for m in json.loads((Path(folder) / "mc_mods.json").read_text("utf-8"))]
    facts = {}
    for p in get("https://api.modrinth.com/v2/projects", ids=json.dumps(want)):
        ver = [v for v in p["game_versions"] if re.fullmatch(r"[\d.]+", v)]
        c, s = p["client_side"], p["server_side"]
        facts[p["slug"]] = {"name": re.sub(r"[^\w\s'()-]", "", p["title"]).strip(), "downloads": p["downloads"], "updated": p["updated"][:10], "versions": sorted(ver, key=lambda v: [int(n) for n in v.split(".")]),
                            "loaders": [n for k, n in (("fabric", "Fabric"), ("neoforge", "NeoForge"), ("forge", "Forge"), ("quilt", "Quilt")) if k in p["loaders"]],
                            "license": LICENSE.get(p["license"]["id"], "the author's own rules"), "side": "only you" if s == "unsupported" else "you and the server" if "required" in s else "you, better on the server too",
                            "url": f"https://modrinth.com/mod/{p['slug']}"}
    return {"latest": rel[0][0], "releases": rel[:12], "mods": facts}


def refresh(folder, only=None, log=print):
    """A list that could not be read keeps its old version. Steam is slow to read, so its lists are renewed twice a day."""
    p = Path(folder) / "extras.json"
    old = json.loads(p.read_text("utf-8")) if p.exists() else {}
    looks = json.loads((Path(folder) / "looks.json").read_text("utf-8"))
    look_ids = [l[part]["id"] for l in looks for part in ("shirt", "pants")]
    look_ids += [l[k] for l in json.loads((Path(folder) / "looks_web.json").read_text("utf-8")) for k in ("shirt", "pants", "hair")]
    late = time.time() - old.get("steam_ts", 0) > 11 * 3600 or not old.get("steamtop")
    jobs = {"apps": lambda: apps(dict(old.get("apps", {}))), "online": online, "funny": lambda: mods("follows", ["cursed"]), "fresh": lambda: mods("newest", min_dl=3000),
            "adventure": lambda: mods("follows", ["adventure"]),
            "minecraft": lambda: minecraft(folder)}
    if late or only:
        jobs.update(wear=robloxids.clothes, music=robloxids.music, gone=lambda: {"ids": robloxids.gone(look_ids)})
        jobs.update(creators=games.creators, steamtop=lambda: games.most_played(old.get("steamtop") or {}))
        jobs.update(soon=lambda: steam_list("popularcomingsoon"), out=lambda: steam_list("popularnew", newest=True))
    for key, fn in jobs.items():
        if only and key not in only:
            continue
        try:
            old[key] = fn() or old.get(key, [])
            if key == "out":
                old["steam_ts"] = int(time.time())
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as ex:
            log(f"extras {key}: kept the old list ({type(ex).__name__})")
    p.write_text(json.dumps(old, ensure_ascii=False, indent=1), "utf-8")
    return old


if __name__ == "__main__":
    refresh(Path(__file__).parent / "data", sys.argv[1:])
