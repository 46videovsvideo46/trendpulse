"""Visitor numbers from Google Analytics 4 (Data API) for the private status app.

Needs repo secret GA_OAUTH_JSON (owner's OAuth grant: client_id, client_secret,
refresh_token; read-only scope) or GA_SA_JSON (service-account key with Viewer
access to the property) and repo variable GA_PROPERTY (numeric property id). Any failure
returns None so the site build never breaks because of analytics.
"""
import json
import os

API = "https://analyticsdata.googleapis.com/v1beta/properties/{}:{}"


SCOPE = "https://www.googleapis.com/auth/analytics.readonly"


def _token():
    """Prefer the owner's OAuth grant (GA_OAUTH_JSON); fall back to the service account."""
    from google.auth.transport.requests import Request
    oauth = os.getenv("GA_OAUTH_JSON")
    if oauth:
        from google.oauth2.credentials import Credentials
        o = json.loads(oauth)
        cr = Credentials(None, refresh_token=o["refresh_token"], client_id=o["client_id"],
                         client_secret=o["client_secret"], token_uri="https://oauth2.googleapis.com/token",
                         scopes=[SCOPE])
    else:
        from google.oauth2 import service_account
        cr = service_account.Credentials.from_service_account_info(json.loads(os.getenv("GA_SA_JSON")), scopes=[SCOPE])
    cr.refresh(Request())
    return cr.token


def _rows(rep):
    out = []
    for r in rep.get("rows", []):
        out.append([d["value"] for d in r.get("dimensionValues", [])] +
                   [float(m["value"]) for m in r.get("metricValues", [])])
    return out


def fetch(session, log):
    prop = (os.getenv("GA_PROPERTY") or "").strip()
    if not (os.getenv("GA_OAUTH_JSON") or os.getenv("GA_SA_JSON")) or not prop:
        log("analytics: skipped (no GA credentials / GA_PROPERTY)")
        return None
    try:
        h = {"Authorization": f"Bearer {_token()}"}
        rt = session.post(API.format(prop, "runRealtimeReport"), headers=h, timeout=30,
                          json={"metrics": [{"name": "activeUsers"}]})
        rt.raise_for_status()
        now = _rows(rt.json())
        live = []
        try:
            rd = session.post(API.format(prop, "runRealtimeReport"), headers=h, timeout=30, json={
                "dimensions": [{"name": "country"}, {"name": "city"}, {"name": "deviceCategory"},
                               {"name": "unifiedScreenName"}],
                "metrics": [{"name": "activeUsers"}, {"name": "screenPageViews"}], "limit": 15})
            rd.raise_for_status()
            live = [{"country": c, "city": ci, "device": d, "page": pg, "users": int(u), "views": int(v)}
                    for c, ci, d, pg, u, v in _rows(rd.json())]
        except Exception as ex:
            log(f"analytics live detail fail: {ex}")
        last7 = {"startDate": "7daysAgo", "endDate": "today"}
        reqs = [
            {"dateRanges": [{"startDate": "today", "endDate": "today", "name": "today"},
                            {"startDate": "yesterday", "endDate": "yesterday", "name": "yesterday"},
                            {"startDate": "6daysAgo", "endDate": "today", "name": "d7"},
                            {"startDate": "27daysAgo", "endDate": "today", "name": "d28"}],
             "metrics": [{"name": "activeUsers"}, {"name": "screenPageViews"}]},
            {"dateRanges": [{"startDate": "13daysAgo", "endDate": "today"}],
             "dimensions": [{"name": "date"}],
             "metrics": [{"name": "activeUsers"}, {"name": "screenPageViews"}],
             "orderBys": [{"dimension": {"dimensionName": "date"}}]},
            {"dateRanges": [last7], "dimensions": [{"name": "pagePath"}],
             "metrics": [{"name": "screenPageViews"}], "limit": 8,
             "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]},
            {"dateRanges": [last7], "dimensions": [{"name": "sessionDefaultChannelGroup"}],
             "metrics": [{"name": "activeUsers"}], "limit": 6,
             "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}]},
            {"dateRanges": [last7], "dimensions": [{"name": "country"}],
             "metrics": [{"name": "activeUsers"}], "limit": 6,
             "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}]},
        ]
        r = session.post(API.format(prop, "batchRunReports"), headers=h, timeout=30, json={"requests": reqs})
        r.raise_for_status()
        rep = r.json()["reports"]
        totals = {k: {"users": 0, "views": 0} for k in ("today", "yesterday", "d7", "d28")}
        for row in _rows(rep[0]):
            # with several date ranges GA adds a dateRange dimension holding the range name
            if row[0] in totals:
                totals[row[0]] = {"users": int(row[1]), "views": int(row[2])}
        daily = {d: (int(u), int(v)) for d, u, v in _rows(rep[1])}
        res = {
            "now": int(now[0][0]) if now else 0,
            "live": live,
            **totals,
            "daily": [{"date": d, "users": u, "views": v} for d, (u, v) in sorted(daily.items())],
            "pages": [{"path": p, "views": int(v)} for p, v in _rows(rep[2])],
            "sources": [{"name": s, "users": int(u)} for s, u in _rows(rep[3])],
            "countries": [{"name": c, "users": int(u)} for c, u in _rows(rep[4])],
        }
        log(f"analytics: now={res['now']} today={res['today']['users']} 7d={res['d7']['users']}")
        return res
    except Exception as ex:
        msg = str(ex)
        if hasattr(ex, "response") and ex.response is not None:
            msg += " " + ex.response.text[:200]
        log(f"analytics fail: {msg[:300]}")
        return None
