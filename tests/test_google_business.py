"""Google listing (Business Profile): connect, link, sync, reviews, posts, details, tools.

Run: .\\venv\\Scripts\\python.exe tests\\test_google_business.py

No Google network call is made: ``google_business._transport`` and the OAuth token
transport are fakes. The suite pins the boundaries that matter: a client only ever sees
listings its own Google grant manages (never the agency's), members can read but not
change, another client's review is a 404, nothing reaches Google while live actions are
off, and the AI tools need a client admin and the approval gate.
"""

import asyncio
import json
import os
import sys
import tempfile
import urllib.parse
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="google-listing-"), "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ["GA4_OAUTH_CLIENT_ID"] = "test-google-client"
os.environ["GA4_OAUTH_CLIENT_SECRET"] = "test-google-secret"
os.environ["GA4_OAUTH_REDIRECT_URI"] = "https://platform.test/api/analytics/oauth/google/callback"
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ.pop("GOOGLE_PLACES_API_KEY", None)
os.environ.pop("GOOGLE_MAPS_EMBED_KEY", None)

import activity  # noqa: E402
import analytics_oauth  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import google_business as gb  # noqa: E402
import jobs  # noqa: E402
import orgs as orgs_service  # noqa: E402
import scheduler  # noqa: E402
from tools import google_listing as tools_gl  # noqa: E402

TAG = uuid.uuid4().hex[:8]
ORG_NAME = "Listing Client %s" % TAG
ORG_EMAIL = "listing-%s@example.test" % TAG
OTHER_NAME = "Listing Other %s" % TAG
OTHER_EMAIL = "listing-other-%s@example.test" % TAG
MEMBER_EMAIL = "listing-member-%s@example.test" % TAG
PASSWORD = "listing-pass-1234"
STATE = {}
FAILED = []
CALLS = []

ACCOUNT, LOCATION = "accounts/111", "locations/222"
AGENCY_ACCOUNT, AGENCY_LOCATION = "accounts/888", "locations/999"
BUSINESS = analytics_oauth.SCOPE_BUSINESS_MANAGE


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def login(email, password):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


# ---------------------------------------------------------------------------
# A fake Google
# ---------------------------------------------------------------------------
LOC_BODY = {
    "name": LOCATION, "title": "Bloom Bakery",
    "storefrontAddress": {"addressLines": ["1 Main St"], "locality": "Austin",
                          "administrativeArea": "TX", "postalCode": "78701"},
    "websiteUri": "https://bloom.test", "phoneNumbers": {"primaryPhone": "+1 512 555 0100"},
    "categories": {"primaryCategory": {"displayName": "Bakery"}},
    "profile": {"description": "Fresh bread daily."},
    "regularHours": {"periods": [
        {"openDay": "MONDAY", "openTime": {"hours": 8}, "closeDay": "MONDAY",
         "closeTime": {"hours": 17}}]},
    "metadata": {"mapsUri": "https://maps.google.com/?cid=1", "placeId": "PLACE_ME"},
    "latlng": {"latitude": 30.27, "longitude": -97.74},
}
REVIEWS = {"averageRating": 4.5, "totalReviewCount": 2, "reviews": [
    {"name": "%s/%s/reviews/r1" % (ACCOUNT, LOCATION), "starRating": "FIVE",
     "reviewer": {"displayName": "Ana Lopez"}, "comment": "Best croissants!",
     "createTime": "2026-11-30T09:00:00Z", "updateTime": "2026-11-30T09:00:00Z"},
    {"name": "%s/%s/reviews/r2" % (ACCOUNT, LOCATION), "starRating": "TWO",
     "reviewer": {"displayName": "Ben"}, "comment": "Slow service.",
     "createTime": "2026-11-29T09:00:00Z",
     "reviewReply": {"comment": "Sorry Ben!", "updateTime": "2026-11-29T12:00:00Z"}},
]}


def _series(metric, value):
    # Relative to today: the sync compares the last 28 days with the 28 before. Fixed
    # calendar dates fell out of that window as time passed and the suite began to fail.
    import datetime as _dt
    today = _dt.date.today()
    recent = today - _dt.timedelta(days=10)
    earlier = today - _dt.timedelta(days=40)
    return {"dailyMetric": metric, "timeSeries": {"datedValues": [
        {"date": {"year": recent.year, "month": recent.month, "day": recent.day},
         "value": str(value)},
        {"date": {"year": earlier.year, "month": earlier.month, "day": earlier.day},
         "value": str(value // 2)}]}}


def fake_google(url, headers=None, method="GET", payload=None, timeout=20):
    headers = headers or {}
    CALLS.append({"url": url, "method": method, "payload": payload,
                  "auth": headers.get("Authorization", "")})
    agency = headers.get("Authorization") == "Bearer tok-agency"
    if STATE.get("force_status"):
        return STATE["force_status"]
    if url.startswith(gb.ACCOUNTS_URL):
        name = AGENCY_ACCOUNT if agency else ACCOUNT
        return 200, json.dumps({"accounts": [{"name": name, "accountName": "Acct"}]})
    if "/locations?" in url and url.startswith(gb.INFO_BASE):
        if AGENCY_ACCOUNT in url:
            return 200, json.dumps({"locations": [dict(LOC_BODY, name=AGENCY_LOCATION,
                                                       title="Someone Else's Shop")]})
        return 200, json.dumps({"locations": [LOC_BODY]})
    if url.startswith(gb.INFO_BASE + "/" + LOCATION):
        if method == "PATCH":
            body = dict(LOC_BODY)
            body.update(payload or {})
            return 200, json.dumps(body)
        return 200, json.dumps(LOC_BODY)
    if url.endswith("/reviews?pageSize=50"):
        return 200, json.dumps(REVIEWS)
    if url.endswith("/reply") and method == "PUT":
        return 200, json.dumps({"comment": payload["comment"],
                                "updateTime": "2026-12-01T10:00:00Z"})
    if "/localPosts" in url:
        if method == "POST":
            return 200, json.dumps({"state": "LIVE", "summary": payload["summary"],
                                    "searchUrl": "https://g.test/post"})
        return 200, json.dumps({"localPosts": [{"summary": "Holiday hours", "state": "LIVE",
                                                "createTime": "2026-11-01T00:00:00Z"}]})
    if url.startswith(gb.PERF_BASE):
        return 200, json.dumps({"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": [
            _series("BUSINESS_IMPRESSIONS_MOBILE_MAPS", 100), _series("CALL_CLICKS", 8),
            _series("BUSINESS_DIRECTION_REQUESTS", 6), _series("WEBSITE_CLICKS", 4)]}]})
    if url == gb.PLACES_SEARCH:
        return 200, json.dumps({"places": [
            {"id": "PLACE_ME", "displayName": {"text": "Bloom Bakery"}, "rating": 4.5,
             "userRatingCount": 2},
            {"id": "P2", "displayName": {"text": "Rival Bread"}, "rating": 4.8,
             "userRatingCount": 300}]})
    return 404, "{}"


def token(access, scopes):
    return {"access_token": access, "refresh_token": "refresh-" + access,
            "expires_in": 3600, "scope": " ".join(scopes)}


class FakeReply:
    def __init__(self, text):
        message = type("M", (), {"content": text})
        self.choices = [type("C", (), {"message": message})]
        self.usage = None


class FakeClient:
    def __init__(self, text):
        self.chat = type("Chat", (), {})()
        self.chat.completions = type("Comp", (), {})()
        self.chat.completions.create = lambda **kw: FakeReply(text)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def cleanup():
    names = (ORG_NAME, OTHER_NAME)
    with db.get_connection() as conn:
        for table in ("google_reviews", "google_listings", "oauth_connections", "jobs"):
            conn.execute("DELETE FROM %s WHERE org_id IN (SELECT id FROM orgs WHERE name "
                         "IN (?, ?))" % table, names)
        conn.execute("DELETE FROM oauth_connections WHERE org_id = 0")
        conn.execute("DELETE FROM users WHERE org_id IN (SELECT id FROM orgs WHERE name "
                     "IN (?, ?))", names)
        conn.execute("DELETE FROM orgs WHERE name IN (?, ?)", names)


def setup():
    cleanup()
    db.init_db()
    STATE["org"] = orgs_service.create_org({"name": ORG_NAME, "email": ORG_EMAIL,
                                            "password": PASSWORD})
    STATE["other"] = orgs_service.create_org({"name": OTHER_NAME, "email": OTHER_EMAIL,
                                              "password": PASSWORD})
    orgs_service.add_org_user(STATE["org"]["id"], {
        "email": MEMBER_EMAIL, "name": "Member", "password": PASSWORD, "role": "member"})
    STATE["client"] = login(ORG_EMAIL, PASSWORD)
    STATE["member"] = login(MEMBER_EMAIL, PASSWORD)
    STATE["rival"] = login(OTHER_EMAIL, PASSWORD)
    with db.get_connection() as conn:
        for key, email in (("admin_id", ORG_EMAIL), ("member_id", MEMBER_EMAIL)):
            STATE[key] = conn.execute("SELECT id FROM users WHERE email = ?",
                                      (email,)).fetchone()["id"]
    gb._transport = fake_google
    jobs_submitted = []
    jobs.submit = lambda job_id: jobs_submitted.append(job_id)
    STATE["submitted"] = jobs_submitted


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_connect_asks_for_the_business_permission():
    member = STATE["member"].post("/api/google-listing/connect", json={})
    check("a member cannot connect Google", member.status_code, 403)
    agency = STATE["client"].post("/api/google-listing/connect", json={"agency": True})
    check("a client cannot connect the agency account", agency.status_code, 403)
    response = STATE["client"].post("/api/google-listing/connect", json={})
    check("a client admin can start", response.status_code, 200)
    query = urllib.parse.parse_qs(urllib.parse.urlparse(response.get_json()["auth_url"]).query)
    check("consent asks to manage the Business Profile", BUSINESS in query["scope"][0], True)
    check("consent does not ask for Analytics edit",
          analytics_oauth.SCOPE_ANALYTICS_EDIT in query["scope"][0], False)

    # The callback comes back to the Google listing page, and says so when the box
    # was left unticked.
    original = analytics_oauth._transport
    try:
        analytics_oauth._transport = lambda *a, **k: (200, json.dumps(
            token("tok-unticked", analytics_oauth.READ_SCOPES)))
        state = query["state"][0]
        back = STATE["client"].get("/api/analytics/oauth/google/callback?state=%s&code=x"
                                   % state)
        check("an unticked box returns to the Google page with an error",
              back.headers.get("Location", "").endswith("#/app/google/oauth-error"), True)

        response = STATE["client"].post("/api/google-listing/connect", json={})
        state = urllib.parse.parse_qs(urllib.parse.urlparse(
            response.get_json()["auth_url"]).query)["state"][0]
        analytics_oauth._transport = lambda *a, **k: (200, json.dumps(
            token("tok-client", analytics_oauth.READ_SCOPES + (BUSINESS,))))
        back = STATE["client"].get("/api/analytics/oauth/google/callback?state=%s&code=x"
                                   % state)
        check("consent returns to the Google page",
              back.headers.get("Location", "").endswith("#/app/google/oauth-ok"), True)
    finally:
        analytics_oauth._transport = original
    status = STATE["client"].get("/api/google-listing").get_json()["connection"]
    check("the client grant can now manage the listing", status["client_ready"], True)


def test_locations_never_include_the_agency_grant():
    analytics_oauth.save_connection(0, token("tok-agency", (BUSINESS,)),
                                    connection_scope="agency")
    found = STATE["client"].get("/api/google-listing/locations").get_json()["locations"]
    check("the client sees its own listing", [loc["location"] for loc in found], [LOCATION])
    check("the agency's other listings stay hidden",
          any(loc["location"] == AGENCY_LOCATION for loc in found), False)
    owner_view = gb.available_locations(STATE["org"]["id"], owner=True)
    check("the owner may also pick through the agency account",
          sorted(loc["location"] for loc in owner_view), [LOCATION, AGENCY_LOCATION])
    member = STATE["member"].get("/api/google-listing/locations")
    check("members cannot list Google accounts", member.status_code, 403)


def test_link_checks_the_grant_and_syncs():
    conn_id = analytics_oauth.get_connection(STATE["org"]["id"], "client")["id"]
    agency_id = analytics_oauth.get_agency_connection()["id"]
    sneaky = STATE["client"].post("/api/google-listing/link", json={
        "account": AGENCY_ACCOUNT, "location": AGENCY_LOCATION, "connection_id": agency_id})
    check("a client cannot link through the agency grant", sneaky.status_code, 400)
    wrong = STATE["client"].post("/api/google-listing/link", json={
        "account": ACCOUNT, "location": "locations/555", "connection_id": conn_id})
    check("a listing the grant does not manage is refused", wrong.status_code, 400)
    bad = STATE["client"].post("/api/google-listing/link", json={
        "account": "accounts/../x", "location": LOCATION, "connection_id": conn_id})
    check("a malformed id is refused", bad.status_code, 400)
    member = STATE["member"].post("/api/google-listing/link", json={
        "account": ACCOUNT, "location": LOCATION, "connection_id": conn_id})
    check("members cannot link", member.status_code, 403)
    response = STATE["client"].post("/api/google-listing/link", json={
        "account": ACCOUNT, "location": LOCATION, "connection_id": conn_id})
    check("linking works", response.status_code, 200)
    listing = response.get_json()["listing"]
    check("the title came from Google", listing["title"], "Bloom Bakery")
    check("the rating synced", listing["rating"], 4.5)
    check("one review is waiting for a reply", listing["unanswered"], 1)
    check("hours are readable", listing["details"]["hours"]["monday"], "08:00-17:00")
    check("calls this period", listing["numbers"]["calls"]["current"], 8)
    check("calls the period before", listing["numbers"]["calls"]["previous"], 4)
    check("views add up every surface", listing["numbers"]["views"]["current"], 100)
    check("no tokens in the page payload", "tok-client" in response.get_data(as_text=True),
          False)
    again = gb.sync(STATE["org"]["id"])
    check("a second sync finds no new reviews", again["new_reviews"], 0)
    items = activity.events(STATE["org"]["id"], "2000-01-01 00:00:00")
    check("new reviews reach the activity feed",
          any(item["kind"] == "review" for item in items), True)


def _review_id(name_suffix):
    with db.get_connection() as conn:
        return conn.execute("SELECT id FROM google_reviews WHERE review_name LIKE ?",
                            ("%" + name_suffix,)).fetchone()["id"]


def test_reviews_and_replies():
    rid = _review_id("/r1")
    reads = STATE["member"].get("/api/google-listing/reviews?unanswered=1").get_json()
    check("members can read reviews", [r["id"] for r in reads["reviews"]], [rid])
    rival = STATE["rival"].get("/api/google-listing/reviews").get_json()
    check("another client sees none of them", rival["reviews"], [])
    check("another client cannot draft on them", STATE["rival"].post(
        "/api/google-listing/reviews/%d/draft" % rid, json={"text": "x"}).status_code, 400)
    check("members cannot reply", STATE["member"].post(
        "/api/google-listing/reviews/%d/reply" % rid, json={"text": "Thanks"}).status_code, 403)

    original = gb._text_clients
    gb._text_clients = lambda: [("deepseek", FakeClient('"Thank you, Ana!"'), "m")]
    try:
        drafted = STATE["client"].post("/api/google-listing/reviews/%d/draft" % rid, json={})
    finally:
        gb._text_clients = original
    check("the AI suggestion is kept as a draft",
          drafted.get_json()["review"]["draft_reply"], "Thank you, Ana!")

    CALLS.clear()
    off = STATE["client"].post("/api/google-listing/reviews/%d/reply" % rid,
                               json={"text": "Thank you, Ana!"})
    check("nothing is posted while live actions are off", off.status_code, 409)
    check("Google was not called", [c for c in CALLS if c["method"] == "PUT"], [])

    os.environ["ALLOW_LIVE_ACTIONS"] = "1"
    try:
        empty = STATE["client"].post("/api/google-listing/reviews/%d/reply" % rid,
                                     json={"text": "  "})
        check("an empty reply is refused", empty.status_code, 400)
        posted = STATE["client"].post("/api/google-listing/reviews/%d/reply" % rid,
                                      json={"text": "Thank you, Ana!"})
        check("a client admin can reply when live", posted.status_code, 200)
        put = [c for c in CALLS if c["method"] == "PUT"]
        check("the reply went to that review", put[-1]["url"].endswith("/reviews/r1/reply"),
              True)
        check("the reply text was sent", put[-1]["payload"], {"comment": "Thank you, Ana!"})
        row = posted.get_json()["review"]
        check("the review now shows the reply", (row["reply"], row["draft_reply"]),
              ("Thank you, Ana!", ""))
        with db.get_connection() as conn:
            approval = conn.execute(
                "SELECT status, result FROM action_approvals WHERE tool = ? "
                "ORDER BY id DESC LIMIT 1", ("google_review_reply",)).fetchone()
        check("the press is recorded as an approval", (approval["status"], approval["result"]),
              ("approved", "replied"))
    finally:
        os.environ.pop("ALLOW_LIVE_ACTIONS", None)


def test_posts_and_details():
    lists = STATE["member"].get("/api/google-listing/posts").get_json()
    check("members can read posts", lists["posts"][0]["summary"], "Holiday hours")
    missing_link = STATE["client"].post("/api/google-listing/posts", json={
        "summary": "Come in!", "button": "LEARN_MORE"})
    check("a button without a link is refused", missing_link.status_code, 400)
    off = STATE["client"].post("/api/google-listing/posts", json={"summary": "Come in!"})
    check("a post waits for live actions", off.status_code, 409)
    bad_hours = STATE["client"].post("/api/google-listing/details", json={
        "hours": {"monday": "9am till late"}})
    check("unreadable hours are refused", bad_hours.status_code, 400)
    long_text = STATE["client"].post("/api/google-listing/details", json={
        "description": "x" * 800})
    check("an over-long description is refused", long_text.status_code, 400)
    os.environ["ALLOW_LIVE_ACTIONS"] = "1"
    try:
        CALLS.clear()
        post = STATE["client"].post("/api/google-listing/posts", json={
            "summary": "Pumpkin bread is back", "button": "ORDER",
            "link": "https://bloom.test/order", "event_title": "Pumpkin week",
            "start_date": "2026-12-05", "end_date": "2026-12-12", "offer_code": "PUMPKIN"})
        check("a post is published when live", post.status_code, 200)
        body = [c for c in CALLS if c["method"] == "POST"][-1]["payload"]
        check("the post is an offer with dates", (body["topicType"],
              body["event"]["schedule"]["endDate"]["day"], body["offer"]["couponCode"]),
              ("OFFER", 12, "PUMPKIN"))
        check("the button goes to the link", body["callToAction"],
              {"actionType": "ORDER", "url": "https://bloom.test/order"})
        CALLS.clear()
        details = STATE["client"].post("/api/google-listing/details", json={
            "hours": {"monday": "09:00-12:00, 13:00-17:00", "sunday": "closed"},
            "phone": "+1 512 555 0199"})
        check("details change when live", details.status_code, 200)
        patch = [c for c in CALLS if c["method"] == "PATCH"][-1]
        mask = urllib.parse.parse_qs(urllib.parse.urlparse(patch["url"]).query)["updateMask"]
        check("only the changed fields are sent",
              mask, ["phoneNumbers.primaryPhone,regularHours"])
        check("a split day becomes two periods",
              len(patch["payload"]["regularHours"]["periods"]), 2)
    finally:
        os.environ.pop("ALLOW_LIVE_ACTIONS", None)


def test_refusals_name_the_fix():
    STATE["force_status"] = (429, json.dumps({"error": {
        "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}}))
    try:
        response = STATE["client"].post("/api/google-listing/sync")
        check("an unapproved project says Google must approve access",
              "must approve" in response.get_json()["error"], True)
        STATE["force_status"] = (403, json.dumps({"error": {
            "status": "PERMISSION_DENIED", "message": "x", "details": [
                {"reason": "SERVICE_DISABLED"}]}}))
        response = STATE["client"].post("/api/google-listing/sync")
        check("a disabled API says which APIs to enable",
              "Business Profile APIs" in response.get_json()["error"], True)
        STATE["force_status"] = (403, json.dumps({"error": {"status": "PERMISSION_DENIED"}}))
        response = STATE["client"].post("/api/google-listing/sync")
        check("a view-only Google user is told to become a Manager",
              "Owner or Manager" in response.get_json()["error"], True)
    finally:
        STATE.pop("force_status", None)
    listing = gb.get_listing(STATE["org"]["id"])
    check("the last error is kept for the page", "Owner or Manager" in listing["last_error"],
          True)
    gb.sync(STATE["org"]["id"])
    check("a good sync clears it", gb.get_listing(STATE["org"]["id"])["last_error"], "")


def test_nearby_and_map():
    off = STATE["member"].get("/api/google-listing/nearby")
    check("nearby needs the platform key", off.status_code, 400)
    os.environ["GOOGLE_PLACES_API_KEY"] = "places-key"
    try:
        CALLS.clear()
        result = STATE["member"].get("/api/google-listing/nearby").get_json()
        check("the business itself is left out of the nearby list",
              [p["name"] for p in result["nearby"]], ["Rival Bread"])
        check("the search is centred on the business",
              CALLS[-1]["payload"]["locationBias"]["circle"]["center"]["latitude"], 30.27)
        check("the key is never in the response", "places-key" in json.dumps(result), False)
    finally:
        os.environ.pop("GOOGLE_PLACES_API_KEY", None)
    html = STATE["member"].get("/api/google-listing/embed").get_json()["html"]
    check("the keyless map embed is used without a key",
          html.startswith('<iframe src="https://maps.google.com/maps?'), True)
    check("the map has a title for screen readers", 'title="Map: Bloom Bakery"' in html, True)


def _job(requester):
    return jobs.create_job("t", "p", requester, "selector", "chat",
                           org_id=STATE["org"]["id"])


def test_agent_tools():
    rid = _review_id("/r1")
    with db.get_connection() as conn:
        conn.execute("UPDATE google_reviews SET reply = '', draft_reply = '' WHERE id = ?",
                     (rid,))
    member_job = _job(STATE["member_id"])
    said = asyncio.run(tools_gl._build_reply(None, member_job)(rid, "Thanks!"))
    check("a member cannot post a reply through the AI", said.startswith("Only a client admin"),
          True)
    admin_job = _job(STATE["admin_id"])
    CALLS.clear()
    said = asyncio.run(tools_gl._build_reply(None, admin_job)(rid, "Thanks so much!"))
    check("in dry-run the AI saves a draft instead of posting", said.startswith("[dry-run]"),
          True)
    check("dry-run never called Google", [c for c in CALLS if c["method"] == "PUT"], [])
    check("the draft is waiting for the client",
          gb.reviews(STATE["org"]["id"], unanswered=True)[0]["draft_reply"], "Thanks so much!")
    overview = json.loads(asyncio.run(tools_gl._build_overview(None, member_job)()))
    check("anyone's AI can read the overview", overview["title"], "Bloom Bakery")
    other_job = jobs.create_job("t", "p", None, "selector", "chat",
                                org_id=STATE["other"]["id"])
    said = asyncio.run(tools_gl._build_list_reviews(None, other_job)())
    check("another client's AI sees no listing", "not linked a Google listing" in said, True)
    said = asyncio.run(tools_gl._build_update(None, admin_job)(hours="not json"))
    check("bad hours from the AI are refused", said.startswith("Not changed"), True)
    said = asyncio.run(tools_gl._build_create_post(None, admin_job)("Open late Friday"))
    check("a post from the AI is dry-run by default", said.startswith("[dry-run]"), True)
    import tools
    for name in ("reply_to_google_review", "create_google_post", "update_google_listing",
                 "draft_google_review_reply"):
        check(name + " is not a read-only tool", name in tools.READ_ONLY_TOOLS, False)
    import manager
    check("the Manager can look after the listing",
          {"list_google_reviews", "draft_google_review_reply"} <= set(manager.GRANTED), True)


def test_scheduler_and_unlink():
    STATE["submitted"].clear()
    first = scheduler.queue_google_listings()
    second = scheduler.queue_google_listings()
    check("each linked listing is queued once per window", (first >= 1, second), (True, 0))
    check("the queued job was submitted", len(STATE["submitted"]) >= 1, True)
    check("members cannot unlink", STATE["member"].delete("/api/google-listing").status_code,
          403)
    gone = STATE["client"].delete("/api/google-listing")
    check("a client admin can unlink", gone.get_json()["removed"], True)
    check("unlinking removes the mirrored reviews", gb.reviews(STATE["org"]["id"]), [])


def main():
    setup()
    try:
        test_connect_asks_for_the_business_permission()
        test_locations_never_include_the_agency_grant()
        test_link_checks_the_grant_and_syncs()
        test_reviews_and_replies()
        test_posts_and_details()
        test_refusals_name_the_fix()
        test_nearby_and_map()
        test_agent_tools()
        test_scheduler_and_unlink()
    finally:
        cleanup()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nGOOGLE LISTING OK - grant, tenancy, live gate, replies, posts, hours, tools")


if __name__ == "__main__":
    main()
