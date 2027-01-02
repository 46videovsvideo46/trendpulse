"""Steam games and Minecraft mods for the site: public store pages and the open Modrinth API."""
import json, re, sys, time, html
from datetime import date, datetime
from pathlib import Path
import requests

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
                    "genres": [g["description"] for g in d.get("genres", [])][:3], "url": f"{S}/app/{aid}/"})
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


def refresh(folder, only=None):
    """A list that could not be read keeps its old version."""
    p = Path(folder) / "extras.json"
    old = json.loads(p.read_text("utf-8")) if p.exists() else {}
    for key, fn in {"soon": lambda: steam_list("popularcomingsoon"), "out": lambda: steam_list("popularnew", newest=True),
                    "funny": lambda: mods("follows", ["cursed"]), "fresh": lambda: mods("newest", min_dl=3000),
                    "adventure": lambda: mods("follows", ["adventure"])}.items():
        if only and key not in only:
            continue
        try:
            old[key] = fn() or old.get(key, [])
        except (requests.RequestException, ValueError, KeyError) as e:
            print("extras:", key, "kept old:", type(e).__name__, e)
    p.write_text(json.dumps(old, ensure_ascii=False, indent=1), "utf-8")
    return old


if __name__ == "__main__":
    for k, v in refresh(Path(__file__).parent / "data", sys.argv[1:]).items():
        print("\n#", k, len(v))
        for x in v:
            print("-", x["name"], "|", x.get("date") or x.get("created"), "|", x.get("downloads") or x.get("price") or x.get("free"), "|", x["text"][:80])
