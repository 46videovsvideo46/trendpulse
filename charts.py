"""Server-side SVG line charts (one series) with a hover layer driven by static/chart.js."""
import html
import json
import math
from datetime import datetime


def nice_max(v):
    if v <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(v))
    for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if m * exp >= v:
            return m * exp
    return 10 * exp


def short(n):
    n = float(n)
    if n >= 1e6:
        return f"{n / 1e6:.1f}M".replace(".0M", "M")
    if n >= 1e3:
        return f"{n / 1e3:.1f}K".replace(".0K", "K")
    return f"{n:.0f}"


def line_chart(points, label, unit="players", w=760, h=260, hourly=False):
    """points: list of (datetime, number), oldest first. Returns '' if fewer than 2 points."""
    pts = [(t, v) for t, v in points if v is not None]
    if len(pts) < 2:
        return ""
    L, R, T, B = 50, 14, 14, 30
    pw, ph = w - L - R, h - T - B
    t0, t1 = pts[0][0].timestamp(), pts[-1][0].timestamp()
    span = max(t1 - t0, 1)
    ymax = nice_max(max(v for _, v in pts) * 1.05)

    def X(t):
        return L + (t.timestamp() - t0) / span * pw

    def Y(v):
        return T + ph - v / ymax * ph

    xy = [(round(X(t), 1), round(Y(v), 1)) for t, v in pts]
    line = "M" + " L".join(f"{x},{y}" for x, y in xy)
    area = f"{line} L{xy[-1][0]},{T + ph} L{xy[0][0]},{T + ph} Z"

    grid = []
    for k in range(5):
        v = ymax * k / 4
        y = round(Y(v), 1)
        grid.append(f'<line class="g" x1="{L}" x2="{w - R}" y1="{y}" y2="{y}"/>'
                    f'<text class="yl" x="{L - 8}" y="{y + 4}">{short(v)}</text>')
    ticks = []
    n = 5
    for k in range(n):
        t = datetime.fromtimestamp(t0 + span * k / (n - 1), tz=pts[0][0].tzinfo)
        x = round(L + pw * k / (n - 1), 1)
        lab = t.strftime("%b %d %H:%M") if hourly else t.strftime("%b %d")
        anchor = "start" if k == 0 else "end" if k == n - 1 else "middle"
        ticks.append(f'<text class="xl" x="{x}" y="{h - 8}" text-anchor="{anchor}">{lab}</text>')

    fmt = "%b %d, %H:%M UTC" if hourly else "%b %d, %Y"
    data = [[x, y, t.strftime(fmt), f"{v:,.0f} {unit}"] for (x, y), (t, v) in zip(xy, pts)]
    return (
        f'<figure class="chart"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(label)}" '
        f"data-pts='{html.escape(json.dumps(data), quote=True)}'>"
        + "".join(grid) + "".join(ticks)
        + f'<path class="area" d="{area}"/><path class="ln" d="{line}"/>'
        f'<line class="cross" x1="0" x2="0" y1="{T}" y2="{T + ph}" visibility="hidden"/>'
        f'<circle class="dot" r="5" cx="0" cy="0" visibility="hidden"/>'
        f'<rect class="hit" x="{L}" y="{T}" width="{pw}" height="{ph}"/></svg>'
        f'<div class="tip" hidden></div><figcaption>{html.escape(label)}</figcaption></figure>'
    )
