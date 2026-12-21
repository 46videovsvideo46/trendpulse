"""After the site is deployed: tell search engines about new URLs (IndexNow) and post new articles
to Bluesky / Telegram. Every step is optional and never fails the run.

Run: python promote.py
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import config as C

ROOT = Path(__file__).parent
DATA, SITE = ROOT / "data", ROOT / "site"
NOW = datetime.now(timezone.utc)
POST_PER_RUN = 3


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load(name, default):
    p = DATA / name
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else default
    except ValueError:
        log(f"unreadable {name}, using default")
        return default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")


def live_site():
    return C.SITE_URL.startswith("https://") and "example.com" not in C.SITE_URL


# ------------------------------------------------------------------ IndexNow (Bing, Yandex, Seznam, Naver)

def indexnow():
    sm = SITE / "sitemap.xml"
    if not (live_site() and C.INDEXNOW_KEY and sm.exists()):
        log("indexnow: skipped")
        return
    state = load("indexnow.json", {"sent": {}})
    urls = re.findall(r"<loc>([^<]+)</loc>", sm.read_text("utf-8"))
    # new URLs, plus hub pages that change every run (at most once a day)
    hubs = {f"{C.SITE_URL}/", f"{C.SITE_URL}/roblox/", f"{C.SITE_URL}/ai/", f"{C.SITE_URL}/roblox/trending/",
            f"{C.SITE_URL}/ai/trending-models/", f"{C.SITE_URL}/reports/"}
    todo = [u for u in urls if u not in state["sent"] or
            (u in hubs and NOW - datetime.fromisoformat(state["sent"][u]) > timedelta(hours=23))]
    if not todo:
        log("indexnow: nothing new")
        return
    host = C.SITE_URL.split("//")[1].split("/")[0]
    for k in range(0, len(todo), 9000):
        batch = todo[k:k + 9000]
        try:
            r = requests.post("https://api.indexnow.org/indexnow", timeout=30,
                              json={"host": host, "key": C.INDEXNOW_KEY,
                                    "keyLocation": f"{C.SITE_URL}/{C.INDEXNOW_KEY}.txt", "urlList": batch})
            if r.status_code == 403:  # key file not propagated yet
                time.sleep(90)
                r = requests.post("https://api.indexnow.org/indexnow", timeout=30,
                                  json={"host": host, "key": C.INDEXNOW_KEY,
                                        "keyLocation": f"{C.SITE_URL}/{C.INDEXNOW_KEY}.txt", "urlList": batch})
            log(f"indexnow: {len(batch)} urls -> HTTP {r.status_code}")
            if r.status_code in (200, 202):
                for u in batch:
                    state["sent"][u] = NOW.isoformat()
        except Exception as ex:
            log(f"indexnow fail: {ex}")
    save("indexnow.json", state)


# ------------------------------------------------------------------ social

def new_articles(state):
    items = [i for i in load("items.json", []) if i.get("summary")]
    if "init" not in state:
        # first run: don't flood the channel with the backlog
        state["init"] = NOW.isoformat()
        cutoff = NOW - timedelta(hours=6)
        state["posted"] = [i["id"] for i in items if datetime.fromisoformat(i["published"]) < cutoff]
    posted = set(state["posted"])
    fresh = [i for i in items if i["id"] not in posted
             and NOW - datetime.fromisoformat(i["published"]) < timedelta(days=2)]
    fresh.sort(key=lambda i: i["published"])
    return fresh[:POST_PER_RUN]


def post_text(it, limit):
    url = f"{C.SITE_URL}/news/{it['slug']}/"
    tags = " ".join("#" + re.sub(r"[^A-Za-z0-9]", "", t) for t in (it.get("tags") or [])[:3] if t)
    head = it.get("headline") or it["title"]
    body = it.get("why") or ""
    text = f"{head}\n\n{body}"
    room = limit - len(url) - len(tags) - 4
    if len(text) > room:
        text = text[:room - 1].rstrip() + "…"
    return text, url, tags


def bluesky(articles):
    handle, pw = os.getenv("BSKY_HANDLE"), os.getenv("BSKY_APP_PASSWORD")
    if not (handle and pw):
        return False
    s = requests.Session()
    r = s.post("https://bsky.social/xrpc/com.atproto.server.createSession", timeout=20,
               json={"identifier": handle, "password": pw})
    r.raise_for_status()
    sess = r.json()
    s.headers["Authorization"] = f"Bearer {sess['accessJwt']}"
    for it in articles:
        text, url, tags = post_text(it, 290)
        full = f"{text}\n\n{tags}".strip()
        embed = {"$type": "app.bsky.embed.external",
                 "external": {"uri": url, "title": (it.get("headline") or it["title"])[:200],
                              "description": it["summary"][:280]}}
        if it.get("image"):
            try:
                img = requests.get(it["image"], timeout=20)
                if img.ok and len(img.content) < 950_000:
                    up = s.post("https://bsky.social/xrpc/com.atproto.repo.uploadBlob", timeout=30,
                                data=img.content,
                                headers={"Content-Type": img.headers.get("Content-Type", "image/jpeg")})
                    if up.ok:
                        embed["external"]["thumb"] = up.json()["blob"]
            except Exception:
                pass
        facets = []
        for m in re.finditer(r"#([A-Za-z0-9]+)", full):
            b0 = len(full[:m.start()].encode())
            facets.append({"index": {"byteStart": b0, "byteEnd": b0 + len(m.group(0).encode())},
                           "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}]})
        rec = {"$type": "app.bsky.feed.post", "text": full, "createdAt": NOW.isoformat().replace("+00:00", "Z"),
               "embed": embed, "langs": ["en"]}
        if facets:
            rec["facets"] = facets
        r = s.post("https://bsky.social/xrpc/com.atproto.repo.createRecord", timeout=20,
                   json={"repo": sess["did"], "collection": "app.bsky.feed.post", "record": rec})
        r.raise_for_status()
        time.sleep(2)
    return True


def telegram(articles):
    token, chat = os.getenv("TG_BOT_TOKEN"), os.getenv("TG_CHANNEL")
    if not (token and chat):
        return False
    import html as h
    for it in articles:
        text, url, tags = post_text(it, 900)
        head, _, body = text.partition("\n\n")
        msg = f"<b>{h.escape(head)}</b>\n\n{h.escape(body)}\n\n<a href=\"{h.escape(url)}\">Read more →</a>\n{h.escape(tags)}"
        if it.get("image"):
            r = requests.post(f"https://api.telegram.org/bot{token}/sendPhoto", timeout=30,
                              data={"chat_id": chat, "photo": it["image"], "caption": msg[:1024], "parse_mode": "HTML"})
            if r.ok:
                time.sleep(2)
                continue
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                          data={"chat_id": chat, "text": msg, "parse_mode": "HTML"})
        r.raise_for_status()
        time.sleep(2)
    return True


def social():
    if not live_site():
        log("social: skipped (no live domain)")
        return
    state = load("posted.json", {})
    articles = new_articles(state)
    if not articles:
        log("social: nothing new")
        save("posted.json", state)
        return
    for name, fn in (("bluesky", bluesky), ("telegram", telegram)):
        try:
            log(f"{name}: {'posted ' + str(len(articles)) if fn(articles) else 'not configured'}")
        except Exception as ex:
            log(f"{name} fail: {str(ex)[:200]}")
    state["posted"] = (state["posted"] + [i["id"] for i in articles])[-3000:]
    save("posted.json", state)


if __name__ == "__main__":
    for step in (indexnow, social):
        try:
            step()
        except Exception as ex:
            log(f"{step.__name__} failed: {ex}")
