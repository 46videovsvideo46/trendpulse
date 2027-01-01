"""Roblox codes taken from the developers' own game descriptions (official Roblox API), not from other sites.

A code is shown as active while the developer lists it; once it disappears from the description it is
kept as "no longer listed". We also read the like goal of the next code ("next code at 350K likes")."""
import re

TOKEN = r"[A-Za-z0-9_!]{3,40}"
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


# Where the code box is. Only games where published guides agree; everything else comes from the developer's text
# or is honestly marked as unknown. Key = Roblox universe id.
WHERE = {
    "1494262959": "Walk up to an ATM inside the game, open it (E on a keyboard) and choose the option for redeeming codes. There is no code button in the lobby.",
    "6765805766": "Open the menu icon with small squares on the right side of the screen and press Codes. It is a referral code, so each account can redeem only one.",
    "7089588429": "Press the shopping cart button at the bottom of the screen, then choose the Redeem tab in the store window.",
    "1312971993": "Press the X (Twitter) icon on the right side of the screen. It opens the box for codes.",
    "985731078": "Open the side menu on the right (Tab on a keyboard) and look for the rewards or promo code page. You may have to finish the tutorial first.",
    "3825332406": "Press the Codes button on the first menu screen, before you press Play.",
    "7178032757": "Finish the tutorial, press Shop on the left side of the screen and open the tab with the gift icon.",
    "3359505957": "Press the blue tag icon at the top of the screen.",
    "10791474046": "Press the orange Code button on the left side of the main screen, under the gift icon.",
    "245662005": "Walk up to an ATM inside the game and use it (E on a keyboard). You find ATMs in the banks, the police stations, the gas stations and the train station. There is no code button in the menu.",
    "10777341527": "Open the Shop and scroll down to the code box. Some guides name the Settings window instead, so look there if your version of the Shop has no box.",
    "10780711325": "Press the Codes button in the bottom right corner of the main menu.",
    "10778517716": "Choose a plot first, then open Settings (the blue gear). The code box is at the bottom of that window.",
    "10770618194": "Press Shop on the left side of the screen and scroll to the very bottom. The code box is the last thing in the Shop.",
    "9926275858": "Join the Roblox group of the developer first, with the account you play on. Then open the Shop inside the game and choose the Rewards tab.",
    "10779094138": "Press M to open the Store and choose the Codes tab. If the mouse is locked to the camera, press Alt first.",
    "10774945867": "Open the Store inside the game and choose the Codes tab.",
    "10502841145": "Press the Codes button in the top right corner of the screen. Its icon looks like a flower with a check mark.",
    "7738524573": "Open the Inventory and press the blue gift box icon.",
    "807930589": "Press Menu on the left side of the screen and choose the Codes tab.",
    "3164075108": "Press M to open the menu, then press Codes.",
}
PLACE = r"(?:the\s+)?(?:in-game\s+)?(shop|store|settings|menu|lobby)"


def where(desc):
    """The place of the code box if the developer names it next to the code."""
    for l in (desc or "").split("\n"):
        if not re.search(r"\bcodes?\b", l, re.I):
            continue
        m = re.search(r"\bpress\s+([A-Z])\b(?:\s+in[ -]game)?", l, re.I)
        if m:
            return f"Press {m.group(1).upper()} on your keyboard inside the game. The developer says so on the game page."
        m = re.search(rf"\bin\s+{PLACE}\b|\((settings|shop|store|menu)\)", l, re.I)
        if m:
            return f"Open the {(m.group(1) or m.group(2)).lower()} inside the game and look for the code box there. The developer says so on the game page."
    return ""


def _reward(rest):
    m = re.match(r"^[\"”’'!\s]*\((?!settings|shop|store|menu)([^()]{3,60})\)", rest, re.I)
    if m:
        return re.sub(r"[^\w\s$%+.,:'&/-]", "", m.group(1)).strip()
    # "in the store for 500 XP": the reward comes after the place
    rest = re.sub(rf"^([\"”’'!\s]*)in\s+{PLACE}\b", r"\1", rest, flags=re.I)
    m = re.match(r"""^["”’'!\s]*(?:for|to get|to claim|to|[-–—=:])\s+(.{3,90})""", rest, re.I)
    if not m:
        return ""
    r = re.split(r"[!.\n]|\s{2,}|\bif you\b", m.group(1))[0]
    r = re.sub(r"\((?:settings|shop|store|menu)\)", "", r, flags=re.I)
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
                rest = l[m.end():]
                more = re.match(rf"^\s*\+\s*({TOKEN})(?=\W|$)", rest)   # "code XMAS + NUKE for ..."
                if more and _ok(more.group(1)):
                    rest = rest[more.end():]
                    found.setdefault(more.group(1), _reward(rest))
                found.setdefault(m.group(2), _reward(rest))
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
    for c in [c for c in hist if any(c != x and len(c) >= 25 and x.startswith(c) for x in cur)]:
        del hist[c]   # an old cut-off spelling of a long code
    e["code_goal"], e["codes_ts"] = goal, ts
    e["code_where"] = where(desc)
    if not hist and not goal:
        e.pop("codes", None)


def place(uid, e):
    return e.get("code_where") or WHERE.get(str(uid), "")


def view(e):
    rows = [dict(h, code=c) for c, h in (e.get("codes") or {}).items()]
    active = sorted((r for r in rows if r["on"]), key=lambda r: r["first"], reverse=True)
    old = sorted((r for r in rows if not r["on"]), key=lambda r: r.get("gone", ""), reverse=True)
    return active, old
