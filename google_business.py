"""Google Business Profile: the client's listing on Google Search and Maps.

One client links one Google location. The platform mirrors its reviews and performance
numbers, drafts review replies, and can reply, publish posts and change the listing's
hours, description, phone and website. Every change to Google is a public side effect:
routes require a client admin and live actions; agent tools go through ``actions.gate``.

Access. The ``business.manage`` scope is an explicit upgrade of the Google connection
(``analytics_oauth``). A client can only use its own grant; the agency grant (which can
reach every location the agency manages) is offered to the platform owner only, so one
client can never pick another client's listing.

Google APIs used (all need the Business Profile API access that Google approves per
Cloud project; before approval every call answers with a quota of zero):

* Account Management v1  - the accounts a grant can see
* Business Information v1 - locations, and edits to hours/description/phone/website
* My Business v4          - reviews, review replies and posts
* Performance v1          - views, calls, direction requests, website clicks
* Places API (New)        - nearby businesses for comparison (platform API key)

Tests replace ``_transport``; no suite calls Google.
"""

import datetime
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import analytics_oauth
import model_compat
import settings
from db import get_connection, now_str

ACCOUNTS_URL = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
INFO_BASE = "https://mybusinessbusinessinformation.googleapis.com/v1"
V4_BASE = "https://mybusiness.googleapis.com/v4"
PERF_BASE = "https://businessprofileperformance.googleapis.com/v1"
PLACES_SEARCH = "https://places.googleapis.com/v1/places:searchText"

READ_MASK = ("name,title,storefrontAddress,websiteUri,phoneNumbers,regularHours,"
             "categories,profile,metadata,latlng")

# Google's daily metrics, grouped into the four numbers a business owner cares about.
METRICS = {
    "views": ("BUSINESS_IMPRESSIONS_DESKTOP_MAPS", "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
              "BUSINESS_IMPRESSIONS_MOBILE_MAPS", "BUSINESS_IMPRESSIONS_MOBILE_SEARCH"),
    "calls": ("CALL_CLICKS",),
    "directions": ("BUSINESS_DIRECTION_REQUESTS",),
    "website_clicks": ("WEBSITE_CLICKS",),
}

DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
STARS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}
CTA_TYPES = ("BOOK", "ORDER", "SHOP", "LEARN_MORE", "SIGN_UP", "CALL")

REPLY_LIMIT = 4000
POST_LIMIT = 1500
DESCRIPTION_LIMIT = 750


class BusinessError(Exception):
    """A problem phrased for the person who can fix it."""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _transport(url, headers=None, method="GET", payload=None, timeout=20):
    """Return ``(status, body_text)``. Tests replace this."""
    data = None
    headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        raise BusinessError("Google could not be reached (%s). Try again shortly."
                            % getattr(exc, "reason", exc))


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
    return reason or str(error.get("status") or ""), str(error.get("message") or "")


def refusal_message(status, body):
    """One sentence for a Google error that names the real cause and its fix."""
    reason, message = _google_error(body)
    lowered = message.lower()
    if status == 401 or reason == "UNAUTHENTICATED":
        return ("The Google sign-in for this listing has expired or was removed. "
                "Reconnect Google, then try again.")
    if status == 429 or reason in ("RATE_LIMIT_EXCEEDED", "RESOURCE_EXHAUSTED"):
        return ("Google is not accepting Business Profile requests from this platform "
                "yet. Google must approve the platform's Business Profile API access "
                "(new setups start at zero requests); an operator can check the quota "
                "in Google Cloud Console. If it was approved, wait a minute and retry.")
    if reason in ("SERVICE_DISABLED", "API_DISABLED") or "has not been used in project" \
            in lowered or "is disabled" in lowered:
        return ("A Google Business Profile API is switched off for this platform's "
                "Google Cloud project. An operator must enable the Business Profile "
                "APIs (Account Management, Business Information, Performance and "
                "My Business) in Google Cloud Console, then try again.")
    if reason == "ACCESS_TOKEN_SCOPE_INSUFFICIENT" or "insufficient authentication scopes" \
            in lowered:
        return ("This Google connection was approved without permission to manage the "
                "Google listing. Connect Google again and tick the Business Profile box.")
    if status == 403:
        return ("The Google account behind this connection cannot manage this listing. "
                "In Google Business Profile, add that account as an Owner or Manager, "
                "then try again.")
    if status == 404:
        return "Google could not find that listing. It may have been removed or moved."
    if status == 400:
        return "Google refused the change: %s" % (message or "invalid request")[:300]
    return "Google returned an error (%s). Try again shortly." % status


def _call(token, url, method="GET", payload=None, headers=None):
    head = {"Authorization": "Bearer %s" % token, "Accept": "application/json"}
    head.update(headers or {})
    status, body = _transport(url, head, method=method, payload=payload)
    if status >= 400:
        raise BusinessError(refusal_message(status, body))
    if not body:
        return {}
    try:
        return json.loads(body)
    except ValueError:
        raise BusinessError("Google returned an unreadable response.")


# ---------------------------------------------------------------------------
# Google API wrappers (token in, plain dicts out)
# ---------------------------------------------------------------------------
_ACCOUNT_RE = re.compile(r"^accounts/[0-9A-Za-z_-]+$")
_LOCATION_RE = re.compile(r"^locations/[0-9A-Za-z_-]+$")


def _check_account(account):
    if not _ACCOUNT_RE.match(str(account or "")):
        raise BusinessError("That Google account id is not valid.")
    return account


def _check_location(location):
    if not _LOCATION_RE.match(str(location or "")):
        raise BusinessError("That Google listing id is not valid.")
    return location


def list_accounts(token):
    data = _call(token, ACCOUNTS_URL + "?pageSize=20")
    return [{"name": a.get("name", ""), "label": a.get("accountName") or a.get("name", ""),
             "type": a.get("type", "")} for a in data.get("accounts") or []
            if _ACCOUNT_RE.match(str(a.get("name") or ""))]


def list_locations(token, account):
    url = "%s/%s/locations?%s" % (INFO_BASE, _check_account(account), urllib.parse.urlencode(
        {"readMask": READ_MASK, "pageSize": 100}))
    data = _call(token, url)
    return [location_summary(loc) for loc in data.get("locations") or []]


def get_location(token, location):
    url = "%s/%s?%s" % (INFO_BASE, _check_location(location),
                        urllib.parse.urlencode({"readMask": READ_MASK}))
    return _call(token, url)


def _address(loc):
    addr = loc.get("storefrontAddress") or {}
    parts = list(addr.get("addressLines") or []) + [
        addr.get("locality") or "", addr.get("administrativeArea") or "",
        addr.get("postalCode") or ""]
    return ", ".join(part for part in parts if part)


def location_summary(loc):
    meta = loc.get("metadata") or {}
    categories = loc.get("categories") or {}
    primary = (categories.get("primaryCategory") or {}).get("displayName") or ""
    return {
        "location": loc.get("name", ""),
        "title": loc.get("title", ""),
        "address": _address(loc),
        "category": primary,
        "maps_uri": meta.get("mapsUri", ""),
        "place_id": meta.get("placeId", ""),
    }


def _hhmm(value):
    value = value or {}
    return "%02d:%02d" % (int(value.get("hours") or 0), int(value.get("minutes") or 0))


def location_details(loc):
    """The editable facts, in the shape the page and the AI read."""
    hours = {}
    for period in (loc.get("regularHours") or {}).get("periods") or []:
        day = str(period.get("openDay") or "").lower()
        if day:
            hours.setdefault(day, []).append(
                "%s-%s" % (_hhmm(period.get("openTime")), _hhmm(period.get("closeTime"))))
    phones = loc.get("phoneNumbers") or {}
    latlng = loc.get("latlng") or {}
    return {
        "description": (loc.get("profile") or {}).get("description", ""),
        "website": loc.get("websiteUri", ""),
        "phone": phones.get("primaryPhone", ""),
        "hours": {day.lower(): ", ".join(hours.get(day.lower(), [])) or "closed"
                  for day in DAYS} if hours else {},
        "lat": latlng.get("latitude"),
        "lng": latlng.get("longitude"),
    }


def list_reviews(token, account, location, page_size=50):
    url = "%s/%s/%s/reviews?pageSize=%d" % (V4_BASE, _check_account(account),
                                            _check_location(location), page_size)
    return _call(token, url)


def put_reply(token, review_name, comment):
    if not re.match(r"^accounts/[^/]+/locations/[^/]+/reviews/[^/]+$", review_name or ""):
        raise BusinessError("That review id is not valid.")
    return _call(token, "%s/%s/reply" % (V4_BASE, review_name), method="PUT",
                 payload={"comment": comment})


def list_posts(token, account, location):
    url = "%s/%s/%s/localPosts?pageSize=10" % (V4_BASE, _check_account(account),
                                               _check_location(location))
    return _call(token, url).get("localPosts") or []


def post_local(token, account, location, body):
    url = "%s/%s/%s/localPosts" % (V4_BASE, _check_account(account), _check_location(location))
    return _call(token, url, method="POST", payload=body)


def patch_location(token, location, body, mask):
    url = "%s/%s?%s" % (INFO_BASE, _check_location(location),
                        urllib.parse.urlencode({"updateMask": ",".join(mask)}))
    return _call(token, url, method="PATCH", payload=body)


def fetch_metrics(token, location, start, end):
    params = [("dailyMetrics", name) for group in METRICS.values() for name in group]
    params += [
        ("dailyRange.startDate.year", start.year), ("dailyRange.startDate.month", start.month),
        ("dailyRange.startDate.day", start.day), ("dailyRange.endDate.year", end.year),
        ("dailyRange.endDate.month", end.month), ("dailyRange.endDate.day", end.day),
    ]
    url = "%s/%s:fetchMultiDailyMetricsTimeSeries?%s" % (
        PERF_BASE, _check_location(location), urllib.parse.urlencode(params))
    return _call(token, url)


# ---------------------------------------------------------------------------
# Tokens and tenancy
# ---------------------------------------------------------------------------
def _business_ready(connection):
    return bool(connection) and analytics_oauth.has_scope(
        connection, analytics_oauth.SCOPE_BUSINESS_MANAGE)


def connections_for(org_id, owner=False):
    """The grants this person may use for this client's listing: own first, then agency."""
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
    rows = connections_for(org_id, owner)
    ready = [row for row in rows if _business_ready(row)]
    return {
        "connected": bool(rows),
        "ready": bool(ready),
        "agency_ready": any(row.get("connection_scope") == "agency" for row in ready),
        "client_ready": any(row.get("connection_scope") != "agency" for row in ready),
    }


def _token(connection):
    if not _business_ready(connection):
        raise BusinessError("Connect Google with permission to manage your Google listing "
                            "first.")
    try:
        return analytics_oauth.access_token_for_connection(connection)
    except analytics_oauth.OAuthError as exc:
        raise BusinessError(str(exc))


def _listing_connection(listing):
    """The grant that owns this listing, re-checked against the client every time."""
    connection = analytics_oauth.get_connection_by_id(listing.get("connection_id"))
    if not connection:
        raise BusinessError("The Google connection for this listing was removed. "
                            "Connect Google again.")
    if connection.get("connection_scope") != "agency" \
            and connection.get("org_id") != listing.get("org_id"):
        raise BusinessError("The Google connection for this listing was removed. "
                            "Connect Google again.")
    return connection


# ---------------------------------------------------------------------------
# Listing records
# ---------------------------------------------------------------------------
def _row(row):
    if not row:
        return None
    out = {key: row[key] for key in row.keys()}
    for key in ("details_json", "metrics_json"):
        try:
            out[key[:-5]] = json.loads(out.pop(key) or "{}")
        except ValueError:
            out[key[:-5]] = {}
    return out


def get_listing(org_id):
    if org_id is None:
        return None
    with get_connection() as conn:
        return _row(conn.execute("SELECT * FROM google_listings WHERE org_id = ?",
                                 (org_id,)).fetchone())


def require_listing(org_id):
    listing = get_listing(org_id)
    if not listing:
        raise BusinessError("Link your Google listing first.")
    return listing


def available_locations(org_id, owner=False):
    """Every location the usable grants can manage, for the picker."""
    found, problems = [], []
    for connection in connections_for(org_id, owner):
        if not _business_ready(connection):
            continue
        try:
            token = _token(connection)
            for account in list_accounts(token):
                for loc in list_locations(token, account["name"]):
                    loc.update({"account": account["name"],
                                "account_label": account["label"],
                                "connection_id": connection["id"],
                                "via": "agency" if connection.get("connection_scope")
                                == "agency" else "client"})
                    found.append(loc)
        except BusinessError as exc:
            problems.append(str(exc))
    if not found and problems:
        raise BusinessError(problems[0])
    return found


def link_listing(org_id, account, location, connection_id, owner=False):
    """Bind the client to a location the chosen grant can actually manage."""
    _check_account(account)
    _check_location(location)
    allowed = {row["id"]: row for row in connections_for(org_id, owner)}
    connection = allowed.get(int(connection_id or 0))
    if not connection:
        raise BusinessError("That Google connection is not available for this client.")
    token = _token(connection)
    names = {loc["location"] for loc in list_locations(token, account)}
    if location not in names:
        raise BusinessError("That listing is not managed by this Google account.")
    loc = get_location(token, location)
    summary = location_summary(loc)
    now = now_str()
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id, location_name FROM google_listings WHERE org_id = ?",
            (org_id,)).fetchone()
        values = (connection["id"], account, location, summary["title"][:300],
                  summary["address"][:500], summary["maps_uri"][:500],
                  summary["place_id"][:200], summary["category"][:200],
                  json.dumps(location_details(loc)), now)
        if existing:
            if existing["location_name"] != location:
                # Another listing: the old one's reviews are not this one's.
                conn.execute("DELETE FROM google_reviews WHERE org_id = ? AND listing_id = ?",
                             (org_id, existing["id"]))
            conn.execute(
                "UPDATE google_listings SET connection_id = ?, account_name = ?, "
                "location_name = ?, title = ?, address = ?, maps_uri = ?, place_id = ?, "
                "category = ?, details_json = ?, updated_at = ?, metrics_json = '{}', "
                "synced_at = '', last_error = '' WHERE id = ?",
                values + (existing["id"],))
        else:
            conn.execute(
                "INSERT INTO google_listings (connection_id, account_name, location_name, "
                "title, address, maps_uri, place_id, category, details_json, updated_at, "
                "org_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values + (org_id,))
    return get_listing(org_id)


def unlink_listing(org_id):
    listing = get_listing(org_id)
    if not listing:
        return False
    with get_connection() as conn:
        conn.execute("DELETE FROM google_reviews WHERE org_id = ? AND listing_id = ?",
                     (org_id, listing["id"]))
        conn.execute("DELETE FROM google_listings WHERE id = ? AND org_id = ?",
                     (listing["id"], org_id))
    return True


def _set_listing(listing_id, **fields):
    if not fields:
        return
    fields["updated_at"] = now_str()
    cols = ", ".join("%s = ?" % key for key in fields)
    with get_connection() as conn:
        conn.execute("UPDATE google_listings SET %s WHERE id = ?" % cols,
                     tuple(fields.values()) + (listing_id,))


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------
def _stamp(value):
    """Google's RFC 3339 time as the platform's 'YYYY-MM-DD HH:MM:SS' (UTC)."""
    raw = str(value or "")
    match = re.match(r"^(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)", raw)
    return "%s %s" % match.groups() if match else ""


def _metric_totals(data, start, split):
    """``{name: {"current", "previous"}}`` around ``split`` (a date)."""
    totals = {key: {"current": 0, "previous": 0} for key in METRICS}
    reverse = {name: key for key, names in METRICS.items() for name in names}
    for block in data.get("multiDailyMetricTimeSeries") or []:
        for series in block.get("dailyMetricTimeSeries") or []:
            key = reverse.get(series.get("dailyMetric"))
            if not key:
                continue
            for point in (series.get("timeSeries") or {}).get("datedValues") or []:
                date = point.get("date") or {}
                try:
                    day = datetime.date(int(date["year"]), int(date["month"]),
                                        int(date["day"]))
                    value = int(point.get("value") or 0)
                except (KeyError, TypeError, ValueError):
                    continue
                if day < start:
                    continue
                totals[key]["current" if day >= split else "previous"] += value
    return totals


def sync(org_id, today=None):
    """Refresh details, reviews and the last 28 days of numbers. Returns a summary."""
    listing = require_listing(org_id)
    try:
        token = _token(_listing_connection(listing))
        loc = get_location(token, listing["location_name"])
        summary = location_summary(loc)
        data = list_reviews(token, listing["account_name"], listing["location_name"])
        new = _store_reviews(org_id, listing["id"], data.get("reviews") or [])
        end = (today or datetime.date.today()) - datetime.timedelta(days=1)
        start = end - datetime.timedelta(days=55)
        split = end - datetime.timedelta(days=27)
        metrics = {"days": 28, "totals": {}, "error": ""}
        try:
            metrics["totals"] = _metric_totals(
                fetch_metrics(token, listing["location_name"], start, end), start, split)
        except BusinessError as exc:
            # Numbers are a nice-to-have; reviews still matter if they fail.
            metrics["error"] = str(exc)
        metrics["rating"] = data.get("averageRating") or 0
        metrics["review_count"] = data.get("totalReviewCount") or 0
        _set_listing(listing["id"], title=summary["title"][:300],
                     address=summary["address"][:500], maps_uri=summary["maps_uri"][:500],
                     place_id=summary["place_id"][:200], category=summary["category"][:200],
                     details_json=json.dumps(location_details(loc)),
                     metrics_json=json.dumps(metrics), synced_at=now_str(), last_error="")
    except BusinessError as exc:
        _set_listing(listing["id"], last_error=str(exc)[:500])
        raise
    return {"new_reviews": new, "rating": metrics["rating"],
            "review_count": metrics["review_count"]}


def _store_reviews(org_id, listing_id, reviews):
    new = 0
    now = now_str()
    with get_connection() as conn:
        for review in reviews:
            name = str(review.get("name") or "")
            if not name:
                continue
            reply = review.get("reviewReply") or {}
            values = {
                "reviewer": str((review.get("reviewer") or {}).get("displayName")
                                or "A Google user")[:200],
                "rating": STARS.get(str(review.get("starRating") or ""), 0),
                "comment": str(review.get("comment") or "")[:5000],
                "review_time": _stamp(review.get("updateTime") or review.get("createTime")),
                "reply": str(reply.get("comment") or "")[:REPLY_LIMIT],
                "reply_time": _stamp(reply.get("updateTime")),
            }
            row = conn.execute(
                "SELECT id FROM google_reviews WHERE listing_id = ? AND review_name = ?",
                (listing_id, name)).fetchone()
            if row:
                conn.execute(
                    "UPDATE google_reviews SET reviewer = ?, rating = ?, comment = ?, "
                    "review_time = ?, reply = ?, reply_time = ?, updated_at = ? WHERE id = ?",
                    tuple(values.values()) + (now, row["id"]))
            else:
                conn.execute(
                    "INSERT INTO google_reviews (org_id, listing_id, review_name, reviewer, "
                    "rating, comment, review_time, reply, reply_time) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (org_id, listing_id, name) + tuple(values.values()))
                new += 1
    return new


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
def reviews(org_id, unanswered=False, limit=50):
    listing = get_listing(org_id)
    if not listing:
        return []
    query = ("SELECT id, reviewer, rating, comment, review_time, reply, reply_time, "
             "draft_reply FROM google_reviews WHERE org_id = ? AND listing_id = ?")
    if unanswered:
        query += " AND reply = ''"
    query += " ORDER BY review_time DESC, id DESC LIMIT ?"
    with get_connection() as conn:
        rows = conn.execute(query, (org_id, listing["id"], int(limit))).fetchall()
    return [{key: row[key] for key in row.keys()} for row in rows]


def _review(org_id, review_id):
    listing = require_listing(org_id)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM google_reviews WHERE id = ? AND org_id = ? AND listing_id = ?",
            (int(review_id or 0), org_id, listing["id"])).fetchone()
    if not row:
        raise LookupError("review")
    return listing, {key: row[key] for key in row.keys()}


def _clean_text(text, limit, what):
    value = str(text or "").strip()
    if not value:
        raise BusinessError("Write the %s first." % what)
    if len(value) > limit:
        raise BusinessError("Keep the %s under %d characters." % (what, limit))
    return value


def save_draft(org_id, review_id, text):
    _listing, review = _review(org_id, review_id)
    value = str(text or "").strip()[:REPLY_LIMIT]
    with get_connection() as conn:
        conn.execute("UPDATE google_reviews SET draft_reply = ?, updated_at = ? WHERE id = ?",
                     (value, now_str(), review["id"]))
    review["draft_reply"] = value
    return review


def reply(org_id, review_id, text):
    """Publish a reply on Google. The caller has already authorised the side effect."""
    listing, review = _review(org_id, review_id)
    comment = _clean_text(text, REPLY_LIMIT, "reply")
    token = _token(_listing_connection(listing))
    result = put_reply(token, review["review_name"], comment)
    stamp = _stamp(result.get("updateTime")) or now_str()
    with get_connection() as conn:
        conn.execute(
            "UPDATE google_reviews SET reply = ?, reply_time = ?, draft_reply = '', "
            "updated_at = ? WHERE id = ?", (comment, stamp, now_str(), review["id"]))
    review.update({"reply": comment, "reply_time": stamp, "draft_reply": ""})
    return review


REPLY_PROMPT = (
    "You write the owner's public reply to a Google review of a local business. Rules: "
    "thank the reviewer (first name only, if given); stay warm, specific to what they "
    "wrote and under 90 words; never invent facts, offers, refunds or discounts; never "
    "admit legal fault; for a low rating, apologise, show you take it seriously and "
    "invite them to get in touch directly; never repeat personal details. Reply with "
    "the reply text only.\n\nBusiness: {business}\nRating: {rating} of 5\n"
    "Reviewer: {reviewer}\nReview: {comment}"
)

TEXT_PROVIDERS = (
    ("deepseek", "https://api.deepseek.com"),
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    ("anthropic", "https://api.anthropic.com/v1/"),
)


def _text_clients():
    import llm
    from openai import OpenAI

    chain = []
    for provider, default_base in TEXT_PROVIDERS:
        spec = llm.PROVIDERS.get(provider) or {}
        key = llm._env(spec.get("env_key", ""))
        if not key:
            continue
        base = (llm._env(spec["base_url_env"]) if spec.get("base_url_env") else "") \
            or default_base
        chain.append((provider, OpenAI(api_key=key, base_url=base, max_retries=0,
                                       timeout=30), llm._resolve_model(spec)))
    return chain


def draft_reply(org_id, review_id, clients=None):
    """Write a suggested reply with AI and keep it as the review's draft."""
    listing, review = _review(org_id, review_id)
    import usage as usage_service

    usage_service.guard(org_id)
    prompt = REPLY_PROMPT.format(
        business=listing.get("title") or "our business", rating=review["rating"] or "?",
        reviewer=(review["reviewer"] or "a customer").split(" ")[0],
        comment=review["comment"] or "(a star rating with no text)")
    for provider, client, model in (_text_clients() if clients is None else clients):
        try:
            resp = client.chat.completions.create(**model_compat.prepare({
                "model": model, "max_tokens": 300, "temperature": 0.5,
                "messages": [{"role": "user", "content": prompt}]}))
        except Exception:
            continue
        try:
            split = usage_service.normalise_openai(getattr(resp, "usage", None), model)
            usage_service.record_model(
                provider=provider, model_configured=model,
                model_returned=split.get("model") or model, label="google:review_reply",
                split=split, usage_source="raw" if split.get("seen") else "missing",
                org_id=org_id)
        except Exception:
            pass          # a broken meter must not lose the draft
        text = str(resp.choices[0].message.content or "").strip().strip('"')
        if text:
            return save_draft(org_id, review_id, text[:REPLY_LIMIT])
    raise BusinessError("The AI could not write a reply right now. Try again, or write "
                        "one yourself.")


# ---------------------------------------------------------------------------
# Posts
# ---------------------------------------------------------------------------
def posts(org_id):
    listing = require_listing(org_id)
    token = _token(_listing_connection(listing))
    out = []
    for post in list_posts(token, listing["account_name"], listing["location_name"]):
        cta = post.get("callToAction") or {}
        out.append({
            "summary": post.get("summary", ""),
            "topic": post.get("topicType", ""),
            "state": post.get("state", ""),
            "created": _stamp(post.get("createTime")),
            "button": cta.get("actionType", ""),
            "link": cta.get("url", ""),
            "url": post.get("searchUrl", ""),
            "event": (post.get("event") or {}).get("title", ""),
        })
    return out


def _date(value, what):
    try:
        day = datetime.datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise BusinessError("Give the %s as YYYY-MM-DD." % what)
    return {"year": day.year, "month": day.month, "day": day.day}


def build_post(summary, button="", link="", event_title="", start_date="", end_date="",
               offer_code=""):
    """Validate a post and return Google's ``LocalPost`` body."""
    body = {"languageCode": "en", "summary": _clean_text(summary, POST_LIMIT, "post"),
            "topicType": "STANDARD"}
    button = str(button or "").strip().upper().replace(" ", "_")
    link = str(link or "").strip()
    if button:
        if button not in CTA_TYPES:
            raise BusinessError("The button must be one of: %s."
                                % ", ".join(t.replace("_", " ").title() for t in CTA_TYPES))
        cta = {"actionType": button}
        if button != "CALL":
            if not re.match(r"^https?://[^\s]+$", link):
                raise BusinessError("Give the button a full web address (https://...).")
            cta["url"] = link
        body["callToAction"] = cta
    event_title = str(event_title or "").strip()
    if event_title or offer_code:
        body["topicType"] = "OFFER" if offer_code else "EVENT"
        body["event"] = {"title": (event_title or "Offer")[:58], "schedule": {
            "startDate": _date(start_date, "start date"),
            "endDate": _date(end_date or start_date, "end date")}}
        if offer_code:
            body["offer"] = {"couponCode": str(offer_code).strip()[:58]}
    return body


def create_post(org_id, body):
    listing = require_listing(org_id)
    token = _token(_listing_connection(listing))
    post = post_local(token, listing["account_name"], listing["location_name"], body)
    return {"state": post.get("state", ""), "url": post.get("searchUrl", ""),
            "summary": post.get("summary", "")}


# ---------------------------------------------------------------------------
# Listing details
# ---------------------------------------------------------------------------
_HOURS_RE = re.compile(r"^(\d{1,2}):(\d\d)\s*-\s*(\d{1,2}):(\d\d)$")


def _periods(hours):
    """``{"monday": "09:00-17:00", "sunday": "closed"}`` -> Google ``periods``."""
    if not isinstance(hours, dict):
        raise BusinessError("Give hours as a day-by-day list, e.g. monday: 09:00-17:00.")
    periods = []
    for day, value in hours.items():
        name = str(day or "").strip().upper()
        if name not in DAYS:
            raise BusinessError("%s is not a day of the week." % day)
        text = str(value or "").strip().lower()
        if text in ("", "closed"):
            continue
        for chunk in text.split(","):
            match = _HOURS_RE.match(chunk.strip())
            if not match:
                raise BusinessError("Write %s's hours like 09:00-17:00 or 'closed'."
                                    % name.title())
            oh, om, ch, cm = (int(g) for g in match.groups())
            if oh > 24 or ch > 24 or om > 59 or cm > 59:
                raise BusinessError("%s has a time that does not exist." % name.title())
            periods.append({"openDay": name, "openTime": {"hours": oh, "minutes": om},
                            "closeDay": name, "closeTime": {"hours": ch, "minutes": cm}})
    return periods


def build_update(description=None, website=None, phone=None, hours=None):
    """``(body, mask)`` for the fields given; untouched fields are left out."""
    body, mask = {}, []
    if description is not None:
        text = str(description).strip()
        if len(text) > DESCRIPTION_LIMIT:
            raise BusinessError("Google allows %d characters in the description."
                                % DESCRIPTION_LIMIT)
        body["profile"] = {"description": text}
        mask.append("profile.description")
    if website is not None:
        url = str(website).strip()
        if url and not re.match(r"^https?://[^\s]+$", url):
            raise BusinessError("Give the website as a full address (https://...).")
        body["websiteUri"] = url
        mask.append("websiteUri")
    if phone is not None:
        number = str(phone).strip()
        if number and not re.match(r"^[+()0-9 .-]{6,25}$", number):
            raise BusinessError("That phone number does not look right.")
        body["phoneNumbers"] = {"primaryPhone": number}
        mask.append("phoneNumbers.primaryPhone")
    if hours is not None:
        body["regularHours"] = {"periods": _periods(hours)}
        mask.append("regularHours")
    if not mask:
        raise BusinessError("Nothing to change: give a description, website, phone or "
                            "hours.")
    return body, mask


def update_details(org_id, body, mask):
    listing = require_listing(org_id)
    token = _token(_listing_connection(listing))
    loc = patch_location(token, listing["location_name"], body, mask)
    if loc.get("name"):
        details = dict(listing.get("details") or {})
        details.update({key: value for key, value in location_details(loc).items()
                        if key in ("description", "website", "phone", "hours") and
                        (value or key in ("description", "website", "phone"))})
        _set_listing(listing["id"], details_json=json.dumps(details))
    return get_listing(org_id)


# ---------------------------------------------------------------------------
# Nearby businesses (Places API) and the map embed
# ---------------------------------------------------------------------------
def competitors(org_id, query="", limit=8):
    """Nearby businesses like this one, with their rating and review count."""
    key = (settings.get("GOOGLE_PLACES_API_KEY") or "").strip()
    if not key:
        raise BusinessError("Comparing with nearby businesses is not set up yet. An "
                            "Ascend specialist can turn it on.")
    listing = require_listing(org_id)
    details = listing.get("details") or {}
    text = str(query or "").strip()[:120] or listing.get("category") or listing["title"]
    body = {"textQuery": text, "maxResultCount": min(20, max(1, int(limit) + 1))}
    if details.get("lat") is not None and details.get("lng") is not None:
        body["locationBias"] = {"circle": {
            "center": {"latitude": details["lat"], "longitude": details["lng"]},
            "radius": 8000.0}}
    elif listing.get("address"):
        body["textQuery"] = "%s near %s" % (text, listing["address"])
    status, raw = _transport(PLACES_SEARCH, {
        "X-Goog-Api-Key": key, "Accept": "application/json",
        "X-Goog-FieldMask": "places.id,places.displayName,places.rating,"
                            "places.userRatingCount,places.formattedAddress,"
                            "places.googleMapsUri"}, method="POST", payload=body)
    if status >= 400:
        raise BusinessError(refusal_message(status, raw) if status != 403 else
                            "Comparing with nearby businesses is not available right now "
                            "(the platform's Places key was refused).")
    try:
        places = (json.loads(raw) or {}).get("places") or []
    except ValueError:
        raise BusinessError("Google returned an unreadable response.")
    out = []
    for place in places:
        if listing.get("place_id") and place.get("id") == listing["place_id"]:
            continue
        out.append({"name": (place.get("displayName") or {}).get("text", ""),
                    "rating": place.get("rating") or 0,
                    "reviews": place.get("userRatingCount") or 0,
                    "address": place.get("formattedAddress", ""),
                    "maps_uri": place.get("googleMapsUri", "")})
    out.sort(key=lambda p: (p["reviews"], p["rating"]), reverse=True)
    return {"query": text, "you": {
        "name": listing["title"], "rating": (listing.get("metrics") or {}).get("rating", 0),
        "reviews": (listing.get("metrics") or {}).get("review_count", 0)},
        "nearby": out[:int(limit)]}


def map_embed(org_id):
    """An iframe snippet that shows the listing on a map, for a web page."""
    import html as html_mod

    listing = require_listing(org_id)
    key = (settings.get("GOOGLE_MAPS_EMBED_KEY") or "").strip()
    if key and listing.get("place_id"):
        src = "https://www.google.com/maps/embed/v1/place?" + urllib.parse.urlencode(
            {"key": key, "q": "place_id:" + listing["place_id"]})
    else:
        query = ", ".join(part for part in (listing["title"], listing["address"]) if part)
        src = "https://maps.google.com/maps?" + urllib.parse.urlencode(
            {"q": query, "output": "embed"})
    title = "Map: %s" % (listing["title"] or "our location")
    return ('<iframe src="%s" title="%s" width="100%%" height="360" style="border:0" '
            'loading="lazy" referrerpolicy="no-referrer-when-downgrade" '
            'allowfullscreen></iframe>' % (html_mod.escape(src), html_mod.escape(title)))


# ---------------------------------------------------------------------------
# What the page and the AI read
# ---------------------------------------------------------------------------
def overview(org_id):
    listing = get_listing(org_id)
    if not listing:
        return None
    metrics = listing.get("metrics") or {}
    with get_connection() as conn:
        waiting = conn.execute(
            "SELECT COUNT(*) AS n FROM google_reviews WHERE org_id = ? AND listing_id = ? "
            "AND reply = ''", (org_id, listing["id"])).fetchone()["n"]
    return {
        "title": listing["title"], "address": listing["address"],
        "category": listing["category"], "maps_uri": listing["maps_uri"],
        "details": {key: value for key, value in (listing.get("details") or {}).items()
                    if key in ("description", "website", "phone", "hours")},
        "rating": metrics.get("rating", 0), "review_count": metrics.get("review_count", 0),
        "unanswered": waiting, "numbers": metrics.get("totals") or {},
        "numbers_error": metrics.get("error", ""), "days": metrics.get("days", 28),
        "synced_at": listing["synced_at"], "last_error": listing["last_error"],
    }


# ---------------------------------------------------------------------------
# Background sync job
# ---------------------------------------------------------------------------
try:
    import jobs as _jobs

    @_jobs.task("google_listing_sync")
    async def _google_listing_sync_task(job, emit):
        """Scheduler task: refresh one client's Google listing and reviews."""
        import asyncio

        org_id = job.get("org_id")
        if org_id is None:
            return "failed: no client"
        try:
            result = await asyncio.to_thread(sync, org_id)
        except BusinessError as exc:
            emit("google", "error", "Google listing sync failed: %s" % exc)
            return "failed: %s" % exc
        emit("google", "system", "Synced the Google listing: %d new review(s)."
             % result["new_reviews"])
        return "synced, %d new review(s)" % result["new_reviews"]
except Exception:  # pragma: no cover - a bare import without the job system
    pass
