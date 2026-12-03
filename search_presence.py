"""Being found on search engines: Google Search Console, PageSpeed and IndexNow.

* **Search Console** (Google grant with the ``webmasters`` scope): which searches show
  the client's site, clicks and position, searches close to page one, searches that lost
  clicks, whether a page is on Google (URL inspection), and sitemap submission. A client
  only uses its own grant; the agency grant is owner-only, like the Google listing.
* **PageSpeed Insights**: Google's Lighthouse scores (speed, SEO, accessibility, best
  practices), the loading numbers Google ranks on, and the top fixes. An optional
  platform key raises the quota.
* **IndexNow**: after a live publish the site gets a ``sitemap.xml`` (and ``robots.txt``
  when it has none), search engines that support IndexNow (Bing, Yandex, Seznam, Naver)
  are told about the page at once, and the sitemap is submitted to Search Console when
  the client linked it. That work is part of the publish the person already approved,
  runs in the background, and never fails the publish.

Tests replace ``_transport``; no suite calls Google or IndexNow.
"""

import datetime
import hashlib
import html as html_mod
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import analytics_oauth
import settings
from db import get_connection, now_str

SC_BASE = "https://www.googleapis.com/webmasters/v3"
INSPECT_URL = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
PSI_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
INDEXNOW_URL = "https://api.indexnow.org/indexnow"

DAYS = 28
LAG_DAYS = 3            # Search Console data is final after about three days
SPEED_COOLDOWN_MIN = 10
RUN_INLINE = False      # tests run the after-publish work in the caller's thread


class SearchError(Exception):
    """A problem phrased for the person who can fix it."""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _transport(url, headers=None, method="GET", payload=None, timeout=30):
    """Return ``(status, body_text)``. Tests replace this."""
    data = None
    headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers.setdefault("Content-Type", "application/json; charset=utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        raise SearchError("The search service could not be reached (%s). Try again "
                          "shortly." % getattr(exc, "reason", exc))


def _google_error(body):
    try:
        error = (json.loads(body) or {}).get("error") or {}
    except (TypeError, ValueError, AttributeError):
        return "", ""
    if not isinstance(error, dict):
        return "", ""
    reason = ""
    for detail in error.get("details") or []:
        if isinstance(detail, dict) and detail.get("reason"):
            reason = str(detail["reason"])
            break
    if not reason:
        for item in error.get("errors") or []:
            if isinstance(item, dict) and item.get("reason"):
                reason = str(item["reason"])
                break
    return reason or str(error.get("status") or ""), str(error.get("message") or "")


def refusal_message(status, body, service="Search Console"):
    reason, message = _google_error(body)
    lowered = message.lower()
    if status == 401 or reason == "UNAUTHENTICATED":
        return ("The Google sign-in for Search Console has expired or was removed. "
                "Reconnect Google, then try again.")
    if reason in ("SERVICE_DISABLED", "API_DISABLED", "accessNotConfigured") or \
            "has not been used in project" in lowered or "is disabled" in lowered:
        return ("The Google %s API is switched off for this platform's Google Cloud "
                "project. An operator must enable it in Google Cloud Console, then try "
                "again." % service)
    if status == 429 or reason in ("RATE_LIMIT_EXCEEDED", "RESOURCE_EXHAUSTED",
                                   "rateLimitExceeded", "quotaExceeded"):
        return "Google's %s limit was reached. Try again in a few minutes." % service
    if reason == "ACCESS_TOKEN_SCOPE_INSUFFICIENT" or "insufficient authentication scopes" \
            in lowered:
        return ("This Google connection was approved without Search Console access. "
                "Connect Google again and tick the Search Console box.")
    if status == 403:
        return ("The Google account behind this connection does not have access to this "
                "website in Search Console. Add it as an Owner or Full user there.")
    if status == 404:
        return "Search Console does not know that website."
    if status == 400:
        return "Google refused the request: %s" % (message or "invalid request")[:300]
    return "Google returned an error (%s). Try again shortly." % status


def _call(token, url, method="GET", payload=None):
    head = {"Authorization": "Bearer %s" % token, "Accept": "application/json"}
    status, body = _transport(url, head, method=method, payload=payload)
    if status >= 400:
        raise SearchError(refusal_message(status, body))
    if not body:
        return {}
    try:
        return json.loads(body)
    except ValueError:
        raise SearchError("Google returned an unreadable response.")


# ---------------------------------------------------------------------------
# Search Console: grants and the property link
# ---------------------------------------------------------------------------
def _ready(connection):
    return bool(connection) and analytics_oauth.has_scope(
        connection, analytics_oauth.SCOPE_SEARCH_CONSOLE)


def connections_for(org_id, owner=False):
    out = []
    client = analytics_oauth.get_connection(org_id, "client")
    if client:
        out.append(client)
    if owner:
        agency = analytics_oauth.get_agency_connection()
        if agency:
            out.append(agency)
    return out


def connection_status(org_id, owner=False):
    ready = [row for row in connections_for(org_id, owner) if _ready(row)]
    return {"ready": bool(ready),
            "client_ready": any(r.get("connection_scope") != "agency" for r in ready),
            "agency_ready": any(r.get("connection_scope") == "agency" for r in ready)}


def _token(connection):
    if not _ready(connection):
        raise SearchError("Connect Google with Search Console access first.")
    try:
        return analytics_oauth.access_token_for_connection(connection)
    except analytics_oauth.OAuthError as exc:
        raise SearchError(str(exc))


def _site_connection(row):
    connection = analytics_oauth.get_connection_by_id(row.get("connection_id"))
    if not connection or (connection.get("connection_scope") != "agency"
                          and connection.get("org_id") != row.get("org_id")):
        raise SearchError("The Google connection for Search Console was removed. "
                          "Connect Google again.")
    return connection


def _quote_site(site_url):
    return urllib.parse.quote(site_url, safe="")


def list_properties(token):
    data = _call(token, SC_BASE + "/sites")
    return [{"site_url": entry.get("siteUrl", ""),
             "permission": entry.get("permissionLevel", "")}
            for entry in data.get("siteEntry") or []
            if entry.get("siteUrl") and entry.get("permissionLevel") != "siteUnverifiedUser"]


def available_properties(org_id, owner=False):
    found, problems = [], []
    for connection in connections_for(org_id, owner):
        if not _ready(connection):
            continue
        try:
            for prop in list_properties(_token(connection)):
                prop.update({"connection_id": connection["id"],
                             "via": "agency" if connection.get("connection_scope")
                             == "agency" else "client"})
                found.append(prop)
        except SearchError as exc:
            problems.append(str(exc))
    if not found and problems:
        raise SearchError(problems[0])
    return found


def _row(row):
    if not row:
        return None
    out = {key: row[key] for key in row.keys()}
    try:
        out["metrics"] = json.loads(out.pop("metrics_json") or "{}")
    except ValueError:
        out["metrics"] = {}
    return out


def get_site(org_id):
    if org_id is None:
        return None
    with get_connection() as conn:
        return _row(conn.execute("SELECT * FROM search_console_sites WHERE org_id = ?",
                                 (org_id,)).fetchone())


def require_site(org_id):
    row = get_site(org_id)
    if not row:
        raise SearchError("Link your website in Search Console first.")
    return row


def link_site(org_id, site_url, connection_id, owner=False):
    allowed = {row["id"]: row for row in connections_for(org_id, owner)}
    try:
        connection = allowed.get(int(connection_id or 0))
    except (TypeError, ValueError):
        connection = None
    if not connection:
        raise SearchError("That Google connection is not available for this client.")
    site_url = str(site_url or "").strip()
    if site_url not in {p["site_url"] for p in list_properties(_token(connection))}:
        raise SearchError("That website is not in this Google account's Search Console.")
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM search_console_sites WHERE org_id = ?",
                                (org_id,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE search_console_sites SET connection_id = ?, site_url = ?, "
                "metrics_json = '{}', synced_at = '', last_error = '', updated_at = ? "
                "WHERE id = ?", (connection["id"], site_url, now_str(), existing["id"]))
        else:
            conn.execute(
                "INSERT INTO search_console_sites (org_id, connection_id, site_url) "
                "VALUES (?, ?, ?)", (org_id, connection["id"], site_url))
    return get_site(org_id)


def unlink_site(org_id):
    with get_connection() as conn:
        found = conn.execute("SELECT id FROM search_console_sites WHERE org_id = ?",
                             (org_id,)).fetchone()
        conn.execute("DELETE FROM search_console_sites WHERE org_id = ?", (org_id,))
    return bool(found)


def _set_site(row_id, **fields):
    fields["updated_at"] = now_str()
    cols = ", ".join("%s = ?" % key for key in fields)
    with get_connection() as conn:
        conn.execute("UPDATE search_console_sites SET %s WHERE id = ?" % cols,
                     tuple(fields.values()) + (row_id,))


def covers_domain(site_url, domain):
    """Does this Search Console property include pages on ``domain``?"""
    domain = str(domain or "").lower().strip().rstrip(".")
    site_url = str(site_url or "").lower()
    if not domain:
        return False
    if site_url.startswith("sc-domain:"):
        root = site_url.split(":", 1)[1]
        return domain == root or domain.endswith("." + root)
    host = urllib.parse.urlparse(site_url).hostname or ""
    return host == domain


# ---------------------------------------------------------------------------
# Search Console: numbers
# ---------------------------------------------------------------------------
def _query(token, site_url, start, end, dimensions=(), limit=25):
    body = {"startDate": start.isoformat(), "endDate": end.isoformat(),
            "rowLimit": int(limit), "dataState": "final"}
    if dimensions:
        body["dimensions"] = list(dimensions)
    url = "%s/sites/%s/searchAnalytics/query" % (SC_BASE, _quote_site(site_url))
    return _call(token, url, method="POST", payload=body).get("rows") or []


def _totals(rows):
    row = rows[0] if rows else {}
    return {"clicks": int(row.get("clicks") or 0),
            "impressions": int(row.get("impressions") or 0),
            "ctr": round(float(row.get("ctr") or 0) * 100, 1),
            "position": round(float(row.get("position") or 0), 1)}


def _rows(rows, key="query"):
    return [{key: (row.get("keys") or [""])[0], "clicks": int(row.get("clicks") or 0),
             "impressions": int(row.get("impressions") or 0),
             "position": round(float(row.get("position") or 0), 1)} for row in rows]


def opportunities(queries, limit=8):
    """Searches on page two or the bottom of page one that people already see often."""
    picks = [row for row in queries if 7.5 <= row["position"] <= 20
             and row["impressions"] >= 20]
    picks.sort(key=lambda row: row["impressions"], reverse=True)
    return picks[:limit]


def slipping(current, previous, limit=5):
    """Searches that brought fewer clicks than in the period before."""
    now = {row["query"]: row for row in current}
    out = []
    for row in previous:
        before = row["clicks"]
        after = (now.get(row["query"]) or {}).get("clicks", 0)
        if before >= 3 and after < before * 0.7:
            out.append({"query": row["query"], "clicks_before": before,
                        "clicks_now": after})
    out.sort(key=lambda row: row["clicks_before"] - row["clicks_now"], reverse=True)
    return out[:limit]


def sync(org_id, today=None):
    row = require_site(org_id)
    try:
        token = _token(_site_connection(row))
        end = (today or datetime.date.today()) - datetime.timedelta(days=LAG_DAYS)
        start = end - datetime.timedelta(days=DAYS - 1)
        prev_end = start - datetime.timedelta(days=1)
        prev_start = prev_end - datetime.timedelta(days=DAYS - 1)
        site = row["site_url"]
        current_q = _rows(_query(token, site, start, end, ["query"], 250))
        previous_q = _rows(_query(token, site, prev_start, prev_end, ["query"], 250))
        metrics = {
            "days": DAYS, "start": start.isoformat(), "end": end.isoformat(),
            "totals": _totals(_query(token, site, start, end)),
            "previous": _totals(_query(token, site, prev_start, prev_end)),
            "top_queries": sorted(current_q, key=lambda r: r["clicks"], reverse=True)[:15],
            "top_pages": _rows(_query(token, site, start, end, ["page"], 10), key="page"),
            "opportunities": opportunities(current_q),
            "slipping": slipping(current_q, previous_q),
        }
        _set_site(row["id"], metrics_json=json.dumps(metrics), synced_at=now_str(),
                  last_error="")
    except SearchError as exc:
        _set_site(row["id"], last_error=str(exc)[:500])
        raise
    return metrics


def inspect_url(org_id, url):
    """Is this page on Google? One plain answer plus the facts behind it."""
    row = require_site(org_id)
    url = str(url or "").strip()
    host = urllib.parse.urlparse(url).hostname or ""
    if not re.match(r"^https?://", url) or not covers_domain(row["site_url"], host):
        raise SearchError("Give a full address on your own website, for example "
                          "https://%s/about." % (_property_domain(row["site_url"])
                                                 or "example.com"))
    data = _call(_token(_site_connection(row)), INSPECT_URL, method="POST",
                 payload={"inspectionUrl": url, "siteUrl": row["site_url"]})
    status = ((data.get("inspectionResult") or {}).get("indexStatusResult") or {})
    verdict = status.get("verdict", "")
    coverage = status.get("coverageState", "")
    on_google = verdict == "PASS"
    return {
        "url": url, "on_google": on_google, "verdict": verdict, "coverage": coverage,
        "last_crawl": status.get("lastCrawlTime", ""),
        "summary": ("This page is on Google." if on_google else
                    "This page is not on Google yet (%s)." % (coverage or "unknown")),
    }


def submit_sitemap(org_id, sitemap_url):
    row = require_site(org_id)
    url = "%s/sites/%s/sitemaps/%s" % (SC_BASE, _quote_site(row["site_url"]),
                                       _quote_site(sitemap_url))
    _call(_token(_site_connection(row)), url, method="PUT")
    return True


def _property_domain(site_url):
    site_url = str(site_url or "")
    if site_url.startswith("sc-domain:"):
        return site_url.split(":", 1)[1]
    return urllib.parse.urlparse(site_url).hostname or ""


# ---------------------------------------------------------------------------
# PageSpeed Insights
# ---------------------------------------------------------------------------
CATEGORIES = (("performance", "performance"), ("seo", "seo"),
              ("accessibility", "accessibility"), ("best-practices", "best_practices"))


def _score(categories, name):
    value = (categories.get(name) or {}).get("score")
    return None if value is None else int(round(float(value) * 100))


def parse_pagespeed(data):
    lighthouse = data.get("lighthouseResult") or {}
    categories = lighthouse.get("categories") or {}
    audits = lighthouse.get("audits") or {}

    def number(name):
        value = (audits.get(name) or {}).get("numericValue")
        return None if value is None else float(value)

    issues = []
    for audit in audits.values():
        score = audit.get("score")
        kind = (audit.get("details") or {}).get("type")
        if score is None or score >= 0.9 or kind not in ("opportunity", "table", "list"):
            continue
        issues.append({"title": audit.get("title", ""),
                       "detail": audit.get("displayValue", ""),
                       "savings_ms": int((audit.get("details") or {}).get(
                           "overallSavingsMs") or 0)})
    issues.sort(key=lambda item: item["savings_ms"], reverse=True)
    lcp, cls, tbt = number("largest-contentful-paint"), \
        number("cumulative-layout-shift"), number("total-blocking-time")
    return {
        "performance": _score(categories, "performance"),
        "seo": _score(categories, "seo"),
        "accessibility": _score(categories, "accessibility"),
        "best_practices": _score(categories, "best-practices"),
        "lcp_ms": None if lcp is None else int(lcp),
        "cls": None if cls is None else round(cls, 3),
        "tbt_ms": None if tbt is None else int(tbt),
        "issues": issues[:6],
    }


def _recent_check(org_id, url, strategy):
    since = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(minutes=SPEED_COOLDOWN_MIN)).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM page_speed_checks WHERE org_id = ? AND url = ? AND strategy = ? "
            "AND created_at >= ? AND error = '' ORDER BY id DESC LIMIT 1",
            (org_id, url, strategy, since)).fetchone()
    return _check_row(row)


def _check_row(row):
    if not row:
        return None
    out = {key: row[key] for key in row.keys()}
    try:
        out["issues"] = json.loads(out.pop("issues_json") or "[]")
    except ValueError:
        out["issues"] = []
    return out


def check_speed(org_id, url, strategy="mobile"):
    """Run (or reuse a check from the last few minutes) and store the result."""
    url = str(url or "").strip()
    if not re.match(r"^https?://[^\s/]+", url):
        raise SearchError("Give a full web address, for example https://example.com.")
    strategy = "desktop" if strategy == "desktop" else "mobile"
    cached = _recent_check(org_id, url, strategy)
    if cached:
        return cached
    params = [("url", url), ("strategy", strategy)] + [
        ("category", name.upper().replace("-", "_")) for name, _ in CATEGORIES]
    key = (settings.get("GOOGLE_PAGESPEED_API_KEY") or "").strip()
    if key:
        params.append(("key", key))
    status, body = _transport(PSI_URL + "?" + urllib.parse.urlencode(params),
                              {"Accept": "application/json"}, timeout=90)
    error = ""
    result = {}
    if status >= 400:
        _reason, message = _google_error(body)
        if status == 429:
            error = ("Google's speed-check limit was reached. Try again later, or an "
                     "operator can add a PageSpeed API key.")
        elif "FAILED_DOCUMENT_REQUEST" in message or "ERRORED_DOCUMENT_REQUEST" in message \
                or "unable to reliably load" in message.lower():
            error = "Google could not open that page. Check that it is live."
        else:
            error = refusal_message(status, body, service="PageSpeed Insights")
    else:
        try:
            result = parse_pagespeed(json.loads(body))
        except ValueError:
            error = "Google returned an unreadable response."
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO page_speed_checks (org_id, url, strategy, performance, seo, "
            "accessibility, best_practices, lcp_ms, cls, tbt_ms, issues_json, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (org_id, url[:500], strategy, result.get("performance"), result.get("seo"),
             result.get("accessibility"), result.get("best_practices"),
             result.get("lcp_ms"), result.get("cls"), result.get("tbt_ms"),
             json.dumps(result.get("issues") or []), error[:500]))
        row = conn.execute("SELECT * FROM page_speed_checks WHERE id = ?",
                           (cur.lastrowid,)).fetchone()
    if error:
        raise SearchError(error)
    return _check_row(row)


def latest_checks(org_id, limit=10):
    """The newest successful check per address, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM page_speed_checks WHERE org_id = ? AND error = '' "
            "ORDER BY id DESC LIMIT 200", (org_id,)).fetchall()
    seen, out = set(), []
    for row in rows:
        item = _check_row(row)
        key = (item["url"], item["strategy"])
        if key in seen:
            continue
        seen.add(key)
        previous = next((_check_row(r) for r in rows
                         if r["url"] == item["url"] and r["strategy"] == item["strategy"]
                         and r["id"] < item["id"]), None)
        item["previous_performance"] = (previous or {}).get("performance")
        out.append(item)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# IndexNow, sitemap.xml and robots.txt after a publish
# ---------------------------------------------------------------------------
def indexnow_key(domain):
    """A stable per-site key. It is public by design (served as /<key>.txt)."""
    secret = os.environ.get("SECRET_KEY") or os.environ.get("OAUTH_TOKEN_KEY") or "ascend"
    return hashlib.sha256(("indexnow:%s:%s" % (secret, str(domain).lower()))
                          .encode("utf-8")).hexdigest()[:32]


def sitemap_xml(site):
    """Every published page of the site, home first."""
    domain = site["domain"]
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT url, updated_at FROM deliverables WHERE site_id = ? AND org_id = ? "
            "AND status = 'published' AND url != '' ORDER BY updated_at DESC",
            (site["id"], site.get("org_id"))).fetchall()
    home = "https://%s/" % domain
    entries, seen = [(home, "")], {home}
    for row in rows:
        url = str(row["url"] or "")
        host = urllib.parse.urlparse(url).hostname or ""
        if host != domain or url in seen:
            continue
        seen.add(url)
        entries.append((url, str(row["updated_at"] or "")[:10]))
    body = "".join(
        "  <url><loc>%s</loc>%s</url>\n" % (html_mod.escape(url),
                                            "<lastmod>%s</lastmod>" % day if day else "")
        for url, day in entries)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s</urlset>\n'
            % body)


def ping_indexnow(domain, urls):
    key = indexnow_key(domain)
    status, body = _transport(INDEXNOW_URL, {"Accept": "application/json"}, method="POST",
                              payload={"host": domain, "key": key,
                                       "keyLocation": "https://%s/%s.txt" % (domain, key),
                                       "urlList": list(urls)[:100]}, timeout=15)
    return status in (200, 202), status


def after_publish(site, url):
    """Sitemap, robots, IndexNow and Search Console for a page that just went live.

    Best effort and quiet: a failure is recorded in the client's action log, never
    raised into the publish that called it.
    """
    import actions
    import provisioner

    if actions.is_dry_run() or not settings.get_bool("INDEXNOW_ENABLED", True):
        return {"skipped": True}
    if (site or {}).get("status") != "live" or not site.get("domain"):
        return {"skipped": True}
    domain = site["domain"]
    done = {"sitemap": False, "robots": False, "indexnow": False, "google": False}
    try:
        target, docroot = provisioner.target_docroot(site)
        key = indexnow_key(domain)
        sitemap_url = "https://%s/sitemap.xml" % domain
        writes = [("sitemap", "sitemap.xml", sitemap_xml(site)),
                  ("key", "%s.txt" % key, key)]
        if not target.read_file(provisioner.join_path(docroot, "robots.txt")).strip():
            writes.append(("robots", "robots.txt",
                           "User-agent: *\nAllow: /\n\nSitemap: %s\n" % sitemap_url))
        for name, relative, content in writes:
            result = target.write_file(provisioner.join_path(docroot, relative), content,
                                       None, None, summary="write %s for %s"
                                       % (relative, domain), preapproved=True)
            if name in done:
                done[name] = bool(result.get("ok"))
        ok, _status = ping_indexnow(domain, [url, sitemap_url] if url else [sitemap_url])
        done["indexnow"] = ok
        row = get_site(site.get("org_id"))
        if row and covers_domain(row["site_url"], domain):
            try:
                done["google"] = submit_sitemap(site["org_id"], sitemap_url)
            except SearchError:
                done["google"] = False
    except Exception as exc:  # never break a publish
        _record(site.get("org_id"), domain, "error", "%s: %s" % (type(exc).__name__, exc))
        return done
    _record(site.get("org_id"), domain, "ok", ", ".join(
        name for name, ok in done.items() if ok) or "nothing sent")
    return done


def _record(org_id, domain, status, result):
    try:
        import analytics

        analytics.record_action(org_id, "search_ping", target=domain, status=status,
                                actor="publish", result=str(result)[:300])
    except Exception:
        pass


def after_publish_async(site, url):
    if RUN_INLINE:
        return after_publish(site, url)
    threading.Thread(target=after_publish, args=(dict(site), url), daemon=True,
                     name="search-ping").start()
    return None


# ---------------------------------------------------------------------------
# What the page and the AI read
# ---------------------------------------------------------------------------
def overview(org_id):
    row = get_site(org_id)
    return {
        "search_console": None if not row else {
            "site_url": row["site_url"], "synced_at": row["synced_at"],
            "last_error": row["last_error"], **(row.get("metrics") or {})},
        "speed": latest_checks(org_id),
    }


def _live_sites(org_id):
    import sites as sites_service

    return [site for site in sites_service.list_sites(org_id, include_content=False)
            if site.get("status") == "live"]


def run_daily(org_id, emit=None):
    """Refresh Search Console, and re-check each live site's home page once a week."""
    notes = []
    if get_site(org_id):
        try:
            metrics = sync(org_id)
            notes.append("search: %d clicks" % metrics["totals"]["clicks"])
        except SearchError as exc:
            notes.append("search failed: %s" % exc)
    week_ago = (datetime.datetime.now(datetime.timezone.utc)
                - datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    for site in _live_sites(org_id)[:5]:
        url = "https://%s/" % site["domain"]
        with get_connection() as conn:
            recent = conn.execute(
                "SELECT id FROM page_speed_checks WHERE org_id = ? AND url = ? "
                "AND created_at >= ?", (org_id, url, week_ago)).fetchone()
        if recent:
            continue
        try:
            check = check_speed(org_id, url)
            notes.append("%s speed %s" % (site["domain"], check.get("performance")))
        except SearchError as exc:
            notes.append("%s speed failed: %s" % (site["domain"], exc))
    if emit:
        emit("search", "system", "; ".join(notes) or "nothing to refresh")
    return notes


try:
    import jobs as _jobs

    @_jobs.task("search_presence_sync")
    async def _search_presence_task(job, emit):
        """Scheduler task: Search Console numbers and the weekly speed check."""
        import asyncio

        org_id = job.get("org_id")
        if org_id is None:
            return "failed: no client"
        notes = await asyncio.to_thread(run_daily, org_id, emit)
        return "; ".join(notes) or "nothing to refresh"
except Exception:  # pragma: no cover - a bare import without the job system
    pass
