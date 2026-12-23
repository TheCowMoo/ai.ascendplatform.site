"""Reviews from every platform the client connected, not only Google.

The client's sub-account collects reviews from Facebook, Yelp, Tripadvisor and about
fifty other platforms. This reads them live for the Reviews page and can post a reply
where the platform allows one (Google and Facebook). Nothing is stored here.

* Reading needs the scope ``reputation/reviews.readonly``; replying needs
  ``reputation/reviews.write``. Both use the API's ``v3`` surface, which takes the
  sub-account from the token, so there is no location id in the request.
* A reply is public, so the route that posts one also needs live actions and records the
  click as an approval, like a reply on the client's Google listing.
"""

import client_crm

VERSION = "v3"
READ_SCOPE = "reputation/reviews.readonly"
WRITE_SCOPE = "reputation/reviews.write"
MAX_REPLY = 4096
CAN_REPLY = ("GOOGLE", "FACEBOOK")
_NAMES = {
    "GOOGLE": "Google", "FACEBOOK": "Facebook", "YELP": "Yelp",
    "TRIPADVISOR": "Tripadvisor", "TRUSTPILOT": "Trustpilot",
    "BBB": "Better Business Bureau", "ANGIES_LIST": "Angi", "BOOKING_COM": "Booking.com",
    "HOTELS_COM": "Hotels.com", "CARS_COM": "Cars.com", "CARING_COM": "Caring.com",
    "LAWYERS_COM": "Lawyers.com", "OPENTABLE": "OpenTable", "UBEREATS": "Uber Eats",
    "DOORDASH": "DoorDash", "HOMEADVISOR": "HomeAdvisor", "WEBMD": "WebMD",
    "RATE_MD": "RateMDs", "APP_STORE": "App Store", "GOOGLE_PLAY": "Google Play",
    "GOOGLE_SHOPPING": "Google Shopping", "YELLOW_PAGES": "Yellow Pages",
    "WEDDINGWIRE": "WeddingWire", "THE_KNOT": "The Knot", "CUSTOM": "Other",
}


def platform_name(code):
    code = str(code or "").upper()
    return _NAMES.get(code) or code.replace("_", " ").title() or "Other"


def _review(row):
    reviewer = row.get("reviewer") if isinstance(row.get("reviewer"), dict) else {}
    replies = []
    for item in row.get("replies") or []:
        if not isinstance(item, dict) or not str(item.get("comment") or "").strip():
            continue
        replier = item.get("replier") if isinstance(item.get("replier"), dict) else {}
        replies.append({"comment": str(item["comment"])[:MAX_REPLY],
                        "when": str(item.get("createdAt") or ""),
                        "by": str(replier.get("name") or "")})
    code = str(row.get("platform") or "").upper()
    rating = row.get("rating")
    return {
        "id": str(row.get("id") or ""), "platform": code,
        "platform_name": platform_name(code),
        "rating": int(rating) if isinstance(rating, (int, float)) else 0,
        "comment": str(row.get("comment") or "")[:5000],
        "reviewer": str(reviewer.get("name") or "A customer"),
        "when": str(row.get("createdAt") or ""), "replies": replies,
        "can_reply": code in CAN_REPLY,
    }


def reviews(org_id, cursor="", skip_google=False, limit=50):
    """One page of reviews, newest first: ``{reviews, next, total}``.

    ``skip_google`` leaves Google out for a client whose Google listing is linked here
    already: those reviews have their own page, with drafted replies.
    """
    body = client_crm.api("GET", "/reputation/reviews", org_id, query={
        "limit": max(1, min(int(limit), 100)), "nextCursor": str(cursor or "")[:400],
    }, version=VERSION, needs=READ_SCOPE)
    rows = [_review(row) for row in body.get("reviews") or []
            if isinstance(row, dict) and row.get("id")]
    if skip_google:
        rows = [row for row in rows if row["platform"] != "GOOGLE"]
    total = body.get("total")
    return {"reviews": rows, "next": str(body.get("nextCursor") or ""),
            "total": int(total) if isinstance(total, (int, float)) else None}


def pages(org_id):
    """The review pages the client connected: ``[{platform, platform_name, name, ok}]``."""
    body = client_crm.api("GET", "/reputation/integrations", org_id, version=VERSION,
                          needs=READ_SCOPE)
    out = []
    for row in body.get("integrations") or []:
        if not isinstance(row, dict):
            continue
        code = str(row.get("platform") or "").upper()
        status = str(row.get("status") or "").lower()
        out.append({"platform": code, "platform_name": platform_name(code),
                    "name": str(row.get("name") or ""),
                    "link": str(row.get("reviewLink") or ""),
                    "ok": status in ("", "connected", "active")})
    return out


def reply(org_id, review_id, text):
    """Post a public reply on the platform, as the business."""
    text = str(text or "").strip()
    if not text:
        raise client_crm.CrmError("Write a reply first.")
    if len(text) > MAX_REPLY:
        raise client_crm.CrmError("That reply is too long. Keep it under %d characters."
                                  % MAX_REPLY)
    body = client_crm.api(
        "POST", "/reputation/reviews/%s/replies" % client_crm.safe_id(review_id, "review"),
        org_id, {"comment": text}, version=VERSION, needs=WRITE_SCOPE)
    made = body.get("reply") if isinstance(body.get("reply"), dict) else {}
    return {"comment": str(made.get("comment") or text),
            "when": str(made.get("createdAt") or "")}


def check(org_id):
    """One line for the agency's Test connection button."""
    try:
        found = pages(org_id)
    except client_crm.CrmError as exc:
        return {"ok": False, "output": "Reviews will not show yet. %s" % exc}
    if not found:
        return {"ok": True, "output": "Reviews: no review pages are connected in this "
                "sub-account yet."}
    names = sorted({page["platform_name"] for page in found})
    return {"ok": True, "output": "Reviews: reading %s." % ", ".join(names)}
