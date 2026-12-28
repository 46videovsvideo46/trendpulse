"""Roblox codes taken from the developers' own game descriptions (official Roblox API), not from other sites.

A code is shown as active while the developer lists it; once it disappears from the description it is
kept as "no longer listed". We also read the like goal of the next code ("next code at 350K likes")."""
import re

TOKEN = r"[A-Za-z0-9_!]{3,25}"
STOP = set("""new code codes at in for and the use our are is on all more free next old here below join like likes group
community server discord soon this that your with from redeem reward rewards link social links active current updates
update news every each when get you now shop store settings content releases previous first announcements game will
visits favorites click check follow bonus exclusive special added listed working latest win luck cash coins""".split())
OLD = re.compile(r"\b(old|previous|expired|past)\b[^:]{0,15}codes?\b", re.I)
GOAL = re.compile(r"\bcodes?\b[^.\n]{0,25}?(?:@|\bat\b)\s*([\d.,]+)\s*([km]?)\s*\+?\s*likes", re.I)
GOAL2 = re.compile(r"next\s+(?:one|code|promo code)[^.\n]{0,15}?(?:@|\bat\b)\s*([\d.,]+)\s*([km]?)\s*\+?\s*likes", re.I)


def _ok(tok, quoted=False):
    t = tok.strip("!_")
    if len(t) < 3 or t.lower() in STOP or t.isdigit():
        return False
    # an unquoted code must look like one: capitals, digits or CamelCase
    return quoted or bool(re.search(r"\d", t) and re.search(r"[A-Za-z]", t)) or t.isupper() or bool(re.search(r"[a-z][A-Z]", t))


def _reward(rest):
    m = re.match(r"""^["”’'!\s]*(?:for|to get|to claim|to|[-–—=:])\s+(.{3,90})""", rest, re.I)
    if not m:
        return ""
    r = re.split(r"[!.\n]|\s{2,}|\bif you\b", m.group(1))[0]
    r = re.sub(r"[^\w\s$%+.,:'&()x/-]", "", r)
    return re.sub(r"\s+", " ", r).strip(" -–,:(")[:70]


def parse(desc):
    """-> ({code: reward}, next_goal_in_likes or None)"""
    found, goal = {}, None
    lines = [l.strip() for l in (desc or "").replace("\r", "").split("\n")]
    after = 0
    for l in lines:
        for rx in (GOAL2, GOAL):
            m = rx.search(l)
            if m and goal is None:
                try:
                    goal = int(float(m.group(1).replace(",", "")) * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1))
                except ValueError:
                    pass
        if not re.search(r"\bcodes?\b", l, re.I):
            if after and l:
                m = re.match(rf"^\W*({TOKEN})\W*?(\s*[-–—=:].*)?$", l)
                if m and _ok(m.group(1)):
                    found.setdefault(m.group(1), _reward(m.group(2) or ""))
                    after -= 1
                    continue
                after = 0
            continue
        after = 0
        if OLD.search(l):
            l = l[:OLD.search(l).start()]
            if not re.search(r"\bcodes?\b", l, re.I):
                continue
        # Use code "X" for Y / code X
        for m in re.finditer(rf"""\bcode\s*[:\s]\s*(["“”'‘]?)({TOKEN})(["“”'’]?)""", l, re.I):
            if _ok(m.group(2), quoted=bool(m.group(1) and m.group(3))):
                found.setdefault(m.group(2), _reward(l[m.end():]))
        # Codes: A, B & C
        m = re.search(r"\bcodes?\b[^:]{0,12}:\s*(.+)$", l, re.I)
        if m:
            body = re.split(r"\.\s|next\b|\[", m.group(1), flags=re.I)[0]
            for part in re.split(r"[,;&|/]|\band\b|\bor\b|\+", body, flags=re.I):
                part = re.sub(r"^\W*use\s+", "", part.strip(), flags=re.I)
                w = re.match(rf"""^[^A-Za-z0-9]*({TOKEN})(?=\W|$)(.*)$""", part)
                if w and _ok(w.group(1)) and (not w.group(2).strip(" !\"”'") or _reward(w.group(2)) or not re.search(r"[A-Za-z]{3}", w.group(2))):
                    found.setdefault(w.group(1), _reward(w.group(2)))
        elif re.search(r"\bcodes?\b\W*$", l, re.I) or re.search(r"active codes", l, re.I):
            after = 8
        if re.search(r"codes?\b[^:]*:\W*$", l, re.I):
            after = 8
    # "WORLD2" also caught as a part of a longer code -> keep the longest spelling once
    out = {}
    for c, r in found.items():
        c = c.rstrip("!_") if c.isupper() else c
        if c.lower() not in {x.lower() for x in out}:
            out[c] = r
    return out, goal


def update(e, desc, now):
    """Merge what the description says now into the game's code history."""
    cur, goal = parse(desc)
    hist = e.setdefault("codes", {})
    ts = now.isoformat()
    for c, r in cur.items():
        h = hist.setdefault(c, {"first": ts})
        h.update(last=ts, on=True)
        if r:
            h["reward"] = r
    for c, h in hist.items():
        if c not in cur and h.get("on"):
            h["on"], h["gone"] = False, ts
    e["code_goal"], e["codes_ts"] = goal, ts
    if not hist and not goal:
        e.pop("codes", None)


def view(e):
    rows = [dict(h, code=c) for c, h in (e.get("codes") or {}).items()]
    active = sorted((r for r in rows if r["on"]), key=lambda r: r["first"], reverse=True)
    old = sorted((r for r in rows if not r["on"]), key=lambda r: r.get("gone", ""), reverse=True)
    return active, old
