"""Private statistics message for the owner in Telegram (TG_ME_TOKEN, TG_ME_CHAT). One-way: the bot only writes, it never reads chats.

Once a day after 02:00 UTC: all channels, Instagram, the site.
Between that: a short note when a channel got many new views since the last run."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).parent
STATE = ROOT / "data" / "report.json"
ICON = {"VS Universe": "🎮", "Mika Wire": "😾", "Waddle and Bop": "🐧", "Don't Be the Raccoon": "🦝"}
JUMP = 300   # new views of one channel between two runs that are worth a note


def n(x):
    return f"{x:,}".replace(",", " ")


def plus(d, i):
    return f" ({d[i]:+,})".replace(",", " ") if d and d[i] else ""


def daily(s, day):
    L = [f"📊 Статистика, {day:%d.%m.%Y}", ""]
    soc = s.get("social") or {}
    for c in soc.get("youtube", []):
        L.append(f"{ICON.get(c['name'], '📺')} {c['name']}\nПодписчики: {n(c['subs'])}{plus(c.get('d1'), 0)}\nПросмотры: {n(c['views'])}{plus(c.get('d1'), 1)}\n")
    i = soc.get("instagram")
    if i:
        L.append(f"📷 Instagram Мики (на {i['date'][8:]}.{i['date'][5:7]})\nПодписчики: {n(i['followers'])}\nПросмотры за {i['period']} дней: {n(i['views'])}\n")
    v = s.get("visits")
    if v:
        L.append(f"🌐 Сайт\nВчера: {n(v['yesterday']['users'])} чел., {n(v['yesterday']['views'])} просмотров\nЗа 7 дней: {n(v['d7']['users'])} чел., {n(v['d7']['views'])} просмотров")
        if v.get("pages"):
            L.append("Самая популярная страница: " + v["pages"][0]["path"])
    L.append("\nВ скобках прирост за день." if any((c.get("d1") or [0, 0]) != [0, 0] for c in soc.get("youtube", [])) else "")
    return "\n".join(L).strip()


def send(text):
    r = requests.post(f"https://api.telegram.org/bot{os.environ['TG_ME_TOKEN']}/sendMessage", timeout=20,
                      json={"chat_id": os.environ["TG_ME_CHAT"], "text": text, "link_preview_options": {"is_disabled": True}})
    if not r.ok:   # never print the address: it holds the token
        raise SystemExit(f"telegram answered {r.status_code}")


def main(now=None, out=send):
    now = now or datetime.now(timezone.utc)
    s = json.loads((ROOT / "site" / "stats.json").read_text("utf-8"))
    st = json.loads(STATE.read_text("utf-8")) if STATE.exists() else {}
    views = {c["name"]: c["views"] for c in (s.get("social") or {}).get("youtube", [])}
    today = f"{now:%Y-%m-%d}"
    if now.hour >= 2 and st.get("day") != today:
        out(daily(s, now))
        st["day"] = today
    else:
        up = [f"{ICON.get(k, '📺')} {k}: +{n(v - st['views'][k])} просмотров" for k, v in views.items() if v - st.get("views", {}).get(k, v) >= JUMP]
        if up:
            out("🚀 Ролики пошли!\n" + "\n".join(up))
    st["views"] = views
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    if not (os.environ.get("TG_ME_TOKEN") and os.environ.get("TG_ME_CHAT")):
        sys.exit(print("private report: not connected"))
    try:
        main()
    except requests.RequestException as ex:
        sys.exit(f"telegram: {type(ex).__name__}")
