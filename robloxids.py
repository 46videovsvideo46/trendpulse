"""Item and music ids for Brookhaven RP, read from Roblox itself: an id that Roblox removes disappears from our page."""
import re, time
import requests

UA = {"User-Agent": "game-and-mod-list-reader/1.0"}
KINDS = {"Shirts and jackets": {11, 2, 64, 65, 67, 68}, "Pants": {12, 66, 69, 72}, "Hair": {41}, "Hats": {8}}
MOODS = {"Lo-fi and chill": "lofi", "Phonk for your car": "phonk", "Party and dance": "party dance", "Scary": "spooky", "Piano": "piano", "Christmas": "christmas"}
BAD = re.compile(r"sex|drug|weed|kill|suicid|fuck|shit|bitch|gun|nazi|hitler|drunk|alcohol|trump|[\u0400-\u04ff]", re.I)


def get(url, **p):
    for wait in (3, 8, 0):
        r = requests.get(url, params=p, headers=UA, timeout=25)
        if r.status_code != 429 or not wait:
            break
        time.sleep(wait)
    r.raise_for_status()
    return r.json()


def thumbs(ids):
    d = get("https://thumbnails.roblox.com/v1/assets", assetIds=",".join(map(str, ids)), size="150x150", format="Webp")
    return {x["targetId"]: x["imageUrl"] for x in d["data"] if x.get("state") == "Completed"}


def clothes():
    """Free things made by Roblox, most popular first."""
    out = {k: [] for k in KINDS}
    for word in ("", "hair", "shirt", "jacket", "pants", "jeans", "hat"):
        p = dict(maxPrice=0, creatorTargetId=1, creatorType="User", limit=30, sortType=2)
        if word:
            p["keyword"] = word
        for x in get("https://catalog.roblox.com/v2/search/items/details", **p).get("data", []):
            for kind, types in KINDS.items():
                row = {"id": x["id"], "name": x["name"].strip(), "fav": x.get("favoriteCount") or 0}
                if x.get("itemType") == "Asset" and x.get("price") == 0 and x.get("assetType") in types and row["id"] not in [r["id"] for r in out[kind]]:
                    out[kind].append(row)
        time.sleep(1)
    for kind in out:
        out[kind] = sorted(out[kind], key=lambda r: -r["fav"])[:12]
    pics = thumbs([r["id"] for v in out.values() for r in v])
    for v in out.values():
        for r in v:
            r["img"] = pics.get(r["id"], "")
    return {k: v for k, v in out.items() if v}


def music():
    """Songs that verified music companies put on Roblox for everybody."""
    out = {}
    for mood, word in MOODS.items():
        ids = [x["id"] for x in get("https://apis.roblox.com/toolbox-service/v1/marketplace/3", limit=20, keyword=word, includeOnlyVerifiedCreators="true").get("data", [])]
        rows, seen = [], set()
        for x in get("https://apis.roblox.com/toolbox-service/v1/items/details", assetIds=",".join(map(str, ids))).get("data", []) if ids else []:
            a, d = x["asset"], x["asset"].get("audioDetails") or {}
            name = a["name"].strip()
            if d.get("audioType") != "Music" or BAD.search(name) or a.get("duration", 0) < 45 or name.lower() in seen or not x["creator"].get("isVerifiedCreator"):
                continue
            seen.add(name.lower())
            rows.append({"id": a["id"], "name": name[:60], "artist": (d.get("artist") or "")[:40], "sec": a["duration"]})
        out[mood] = rows[:8]
        time.sleep(1)
    return {k: v for k, v in out.items() if v}


def gone(ids):
    """Ids from our list of looks that Roblox has removed: their name becomes "[ Content Deleted ]" or the picture is blocked."""
    bad = []
    for i in range(0, len(ids), 50):
        d = get("https://thumbnails.roblox.com/v1/assets", assetIds=",".join(map(str, ids[i:i + 50])), size="150x150", format="Webp")
        bad += [x["targetId"] for x in d["data"] if x.get("state") in ("Blocked", "Error")]
    return bad
