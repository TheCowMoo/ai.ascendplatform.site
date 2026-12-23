"""Follow-up workflows, chatbot booking, customer messages, reviews and ad results.

Run: .\\venv\\Scripts\\python.exe tests\\test_ghl_extras.py

No network: ``platform_mail._transport`` is a fake sub-account. Pinned here: only the
client's own connection is used; a captured lead starts the chosen workflow once and a
failure is recorded for the agency; the chatbot only books a time the calendar still
offers, once per conversation, and the server words the confirmation; messages and
reviews are read live, another client's conversation is not found, and sending or
replying is client-admin only, needs live actions and is recorded as an approval; ad
results put three networks on one scale without counting a campaign twice; the
provider's name never reaches a client; the agency's page lists the workflows and
calendars and a client cannot open it.
"""

import datetime
import json
import os
import sys
import tempfile
import urllib.parse
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="ghl-extras-"), "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ.pop("ALLOW_LIVE_ACTIONS", None)

import actions  # noqa: E402
import ad_results  # noqa: E402
import app as appmod  # noqa: E402
import booking  # noqa: E402
import client_crm  # noqa: E402
import contacts as contacts_service  # noqa: E402
import customer_messages  # noqa: E402
import db  # noqa: E402
import lead_followup  # noqa: E402
import orgs as orgs_service  # noqa: E402
import platform_mail  # noqa: E402
import reviews_hub  # noqa: E402
import settings  # noqa: E402

TAG = uuid.uuid4().hex[:8]
ORG_EMAIL = "extras-%s@example.test" % TAG
OTHER_EMAIL = "extras-other-%s@example.test" % TAG
MEMBER_EMAIL = "extras-member-%s@example.test" % TAG
PASSWORD = "extras-pass-1234"
LOCATION = "loc-%s" % TAG
TOKEN = "tok-extras-%s" % TAG
STATE = {}
FAILED = []
CALLS = []
# What the fake sub-account refuses: a path prefix -> status.
REFUSE = {}
PROVIDER_WORDS = ("gohighlevel", "highlevel", "leadconnector", "ghl", "scope")


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def _slot(days, hour):
    day = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=days)
    return "%sT%02d:00:00-05:00" % (day.isoformat(), hour)


SLOTS = [_slot(1, 10), _slot(1, 11), _slot(2, 14)]
TAKEN = set()


def transport(method, url, headers, payload=None, timeout=20):
    parsed = urllib.parse.urlparse(url)
    path = parsed.path
    query = dict(urllib.parse.parse_qsl(parsed.query))
    CALLS.append({"method": method, "path": path, "query": query, "payload": payload,
                  "headers": headers})
    if headers.get("Authorization") != "Bearer " + TOKEN:
        return 401, json.dumps({"message": "Invalid token"})
    for prefix, status in REFUSE.items():
        if path.startswith(prefix):
            return status, json.dumps({"message": "The token is not authorized for this scope."})
    if path == "/locations/%s" % LOCATION:
        return 200, json.dumps({"location": {"name": "Extras Sub-account"}})
    if path.endswith("/customFields"):
        return 200, json.dumps({"customFields": []})
    if path == "/social-media-posting/%s/accounts" % LOCATION:
        return 200, json.dumps({"results": {"accounts": [
            {"id": "acc-fb", "name": "Extras Page", "platform": "facebook",
             "isExpired": False, "active": True}], "groups": []}})
    if path == "/users/":
        return 200, json.dumps({"users": [
            {"id": "u-admin", "name": "Owner", "roles": {"role": "admin"}}]})
    if path == "/contacts/upsert":
        who = (payload.get("email") or payload.get("phone") or "x").split("@")[0]
        return 200, json.dumps({"contact": {"id": "rc-" + "".join(
            ch for ch in who if ch.isalnum())}})
    if path == "/workflows/":
        return 200, json.dumps({"workflows": [
            {"id": "wf-draft", "name": "Old flow", "status": "draft"},
            {"id": "wf-welcome", "name": "Welcome text", "status": "published"}]})
    if "/workflow/" in path and method == "POST":
        return 200, json.dumps({"succeeded": True})
    if path == "/calendars/":
        return 200, json.dumps({"calendars": [
            {"id": "cal-main", "name": "Consultations", "isActive": True}]})
    if path == "/calendars/cal-main/free-slots":
        days = {}
        for slot in SLOTS:
            if slot not in TAKEN:
                days.setdefault(slot[:10], {"slots": []})["slots"].append(slot)
        return 200, json.dumps(days)
    if path == "/calendars/events/appointments":
        TAKEN.add(payload["startTime"])
        return 201, json.dumps({"id": "appt-1", "calendarId": payload["calendarId"]})
    if path == "/conversations/search":
        return 200, json.dumps({"total": 2, "conversations": [
            {"id": "conv-0001", "contactId": "rc-ada", "locationId": LOCATION,
             "fullName": "Ada Lovelace", "phone": "+15550001",
             "lastMessageBody": "Is Friday <b>fine</b>?", "lastMessageType": "TYPE_WHATSAPP",
             "lastMessageDirection": "inbound", "unreadCount": 2,
             "lastMessageDate": 1798000000000},
            {"id": "conv-0002", "contactId": "rc-kj", "locationId": LOCATION,
             "phone": "+15550002", "lastMessageBody": "Thanks", "lastMessageType": "TYPE_SMS",
             "lastMessageDirection": "outbound", "unreadCount": 0,
             "lastMessageDate": 1797000000000}]})
    if path == "/conversations/conv-0001":
        return 200, json.dumps({"id": "conv-0001", "contactId": "rc-ada",
                                "locationId": LOCATION, "fullName": "Ada Lovelace",
                                "phone": "+15550001"})
    if path == "/conversations/conv-else":
        return 200, json.dumps({"id": "conv-else", "contactId": "rc-x",
                                "locationId": "someone-elses-location"})
    if path == "/conversations/conv-0001/messages":
        return 200, json.dumps({"messages": {"lastMessageId": "m3", "nextPage": False,
                                             "messages": [
            {"id": "m3", "messageType": "TYPE_WHATSAPP", "direction": "inbound",
             "body": "Is Friday fine?", "dateAdded": "2026-12-23T09:00:00.000Z"},
            {"id": "m2", "messageType": "TYPE_ACTIVITY_CONTACT", "direction": "outbound",
             "body": "Contact created", "dateAdded": "2026-12-22T09:30:00.000Z"},
            {"id": "m1", "messageType": "TYPE_SMS", "direction": "outbound",
             "body": "Hello Ada", "dateAdded": "2026-12-22T09:00:00.000Z"}]}})
    if path == "/conversations/messages" and method == "POST":
        return 201, json.dumps({"conversationId": "conv-0001", "messageId": "m-new"})
    if path.startswith("/conversations/"):
        return 404, json.dumps({"message": "Conversation not found"})
    if path == "/reputation/reviews":
        return 200, json.dumps({"traceId": "t", "total": 3, "reviews": [
            {"id": "rev-fb-1", "platform": "FACEBOOK", "rating": 5, "comment": "Lovely",
             "reviewer": {"name": "Grace"}, "createdAt": "2026-12-20T10:00:00Z",
             "replies": []},
            {"id": "rev-yelp-1", "platform": "YELP", "rating": 2, "comment": "Slow",
             "reviewer": {"name": None}, "createdAt": "2026-12-19T10:00:00Z",
             "replies": [{"comment": "Sorry!", "createdAt": "2026-12-19T12:00:00Z",
                          "replier": {"name": "Owner"}}]},
            {"id": "rev-g-1", "platform": "GOOGLE", "rating": 4, "comment": None,
             "reviewer": {"name": "Linus"}, "createdAt": "2026-12-18T10:00:00Z",
             "replies": []}]})
    if path == "/reputation/integrations":
        return 200, json.dumps({"traceId": "t", "integrations": [
            {"pageId": "p1", "platform": "FACEBOOK", "name": "Extras Page",
             "status": "connected"},
            {"pageId": "p2", "platform": "YELP", "name": "Extras on Yelp",
             "status": "connected"}]})
    if path == "/reputation/reviews/rev-fb-1/replies":
        return 201, json.dumps({"traceId": "t", "reply": {
            "comment": payload["comment"], "createdAt": "2026-12-23T10:00:00Z",
            "replier": {"name": "Extras"}}})
    if path == "/ad-publishing/facebook/reporting":
        if query["type"] == "INTEGRATION":
            return 200, json.dumps({"grouped": [], "totals": {
                "impressions": "12000", "clicks": "300", "spend": "150.50",
                "conversions": 12}})
        return 200, json.dumps({"grouped": [], "totals": {
            "impressions": "4000", "clicks": "90", "spend": "40.00", "conversions": 3}})
    if path == "/ad-publishing/google/reporting":
        if query["type"] == "AD_MANAGER":
            return 422, json.dumps({"message": "No Google integration"})
        return 200, json.dumps({"grouped": [], "totals": {
            "impressions": 8000, "clicks": 200, "costMicros": "99500000",
            "conversions": 4.6}})
    if path == "/ad-publishing/linkedin/reporting":
        return 422, json.dumps({"message": "No LinkedIn integration"})
    return 404, json.dumps({"message": "not found %s %s" % (method, path)})


class live:
    """Live actions on, as the operator would switch them."""

    def __enter__(self):
        self.original = actions.is_dry_run
        actions.is_dry_run = lambda: False

    def __exit__(self, *exc):
        actions.is_dry_run = self.original


def login(email, password):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


def calls(method, fragment):
    return [c for c in CALLS if c["method"] == method and fragment in c["path"]]


def clean(text):
    low = json.dumps(text).lower()
    return not any(word in low for word in PROVIDER_WORDS)


def setup():
    db.init_db()
    STATE["org"] = orgs_service.create_org({"name": "Extras Client %s" % TAG,
                                            "email": ORG_EMAIL, "password": PASSWORD})["id"]
    STATE["other"] = orgs_service.create_org({"name": "Extras Other %s" % TAG,
                                              "email": OTHER_EMAIL,
                                              "password": PASSWORD})["id"]
    orgs_service.add_org_user(STATE["org"], {
        "email": MEMBER_EMAIL, "name": "Member", "password": PASSWORD, "role": "member"})
    org = STATE["org"]
    settings.set_value("GHL_CLIENT_API_TOKEN", TOKEN, "test", org)
    settings.set_value("GHL_CLIENT_LOCATION_ID", LOCATION, "test", org)
    settings.forget()
    STATE["client"] = login(ORG_EMAIL, PASSWORD)
    STATE["member"] = login(MEMBER_EMAIL, PASSWORD)
    STATE["rival"] = login(OTHER_EMAIL, PASSWORD)
    STATE["owner"] = login("admin@example.com", "admin123")
    platform_mail._transport = transport
    # Follow-ups run on a thread in the app; here they run in line so they can be read.
    lead_followup.enroll_async = lambda org_id, contact_id: lead_followup.enroll(
        org_id, contact_id)


# ---------------------------------------------------------------------------
# 1. Automatic follow-up
# ---------------------------------------------------------------------------
def test_a_new_lead_starts_the_workflow():
    org = STATE["org"]
    check("workflows are listed, published first",
          [w["id"] for w in lead_followup.workflows(org)], ["wf-welcome", "wf-draft"])
    with live():
        check("nothing is chosen, so nothing starts", lead_followup.ready(org), False)
    settings.set_value("GHL_CLIENT_LEAD_WORKFLOW_ID", "wf-welcome", "test", org)
    settings.forget()

    del CALLS[:]
    quiet = contacts_service.create_contact(
        {"name": "Dry Run", "email": "dry@example.test"}, org, source="form")
    check("with live actions off no lead is sent", len(CALLS), 0)
    check("and nothing is recorded for it", lead_followup.recent(org), [])

    with live():
        lead = contacts_service.create_contact(
            {"name": "Ada Lovelace", "email": "ada@example.test", "phone": "+15550001"},
            org, source="form")
        upsert = calls("POST", "/contacts/upsert")
        check("the lead is created in the client's sub-account",
              (len(upsert), upsert[0]["payload"]["locationId"],
               upsert[0]["payload"]["email"]), (1, LOCATION, "ada@example.test"))
        started = calls("POST", "/workflow/")
        check("and added to the chosen workflow",
              [c["path"] for c in started], ["/contacts/rc-ada/workflow/wf-welcome"])
        check("with the client's own token",
              started[0]["headers"]["Authorization"], "Bearer " + TOKEN)
        check("the contact remembers its remote id",
              contacts_service.get_contact(lead["id"], org)["ghl_contact_id"], "rc-ada")

        del CALLS[:]
        again = lead_followup.enroll(org, lead["id"])
        check("a lead is never added twice", (again["skipped"], len(CALLS)),
              ("already started", 0))

        contacts_service.create_contact({"name": "Typed In", "email": "typed@example.test"},
                                        org, source="manual")
        check("a person typed in by hand is not a new lead", len(CALLS), 0)
        contacts_service.create_contact({"name": "Imported", "email": "imp@example.test"},
                                        org, source="ghl", fire_event=False)
        check("nor is one imported by the mirror", len(CALLS), 0)

        contacts_service.create_contact({"name": "Other Lead", "email": "o@example.test"},
                                        STATE["other"], source="form")
        check("a client without a connection sends nothing", len(CALLS), 0)

        REFUSE["/contacts/rc-"] = 401
        try:
            failed = contacts_service.create_contact(
                {"name": "Katherine Johnson", "email": "kj@example.test"}, org,
                source="webhook")
        finally:
            REFUSE.clear()
        check("a failed follow-up never loses the lead",
              contacts_service.get_contact(failed["id"], org)["email"], "kj@example.test")
        latest = lead_followup.recent(org)[0]
        check("and the agency sees why, with the scope to add",
              (latest["who"], "contacts.write" in latest["error"]),
              ("Katherine Johnson", True))
        retry = lead_followup.enroll(org, failed["id"])
        check("a failed one can be started again", retry["ok"], True)
    check("the dry-run lead was left alone", quiet["id"] not in
          [row["contact_id"] for row in lead_followup.recent(org, 20)], True)


# ---------------------------------------------------------------------------
# 2. Booking through the chatbot
# ---------------------------------------------------------------------------
def test_the_chatbot_books_only_what_the_calendar_offers():
    org = STATE["org"]
    check("calendars are listed", [c["id"] for c in booking.calendars(org)], ["cal-main"])
    with live():
        check("no calendar chosen means no booking", booking.prompt_block(org), "")
    settings.set_value("GHL_CLIENT_BOOKING_CALENDAR_ID", "cal-main", "test", org)
    settings.forget()
    booking.forget()
    check("with live actions off the chatbot offers nothing", booking.prompt_block(org), "")

    with live():
        block = booking.prompt_block(org)
        check("the chatbot is shown every open time",
              all(slot in block for slot in SLOTS), True)
        check("and how to ask for one", booking.MARKER in block, True)

        wanted, text = booking.extract(
            "One moment.\n%s: {\"start\": \"%s\", \"name\": \"Grace Hopper\", "
            "\"email\": \"grace@example.test\", \"phone\": \"\"}" % (booking.MARKER, SLOTS[0]))
        check("the request is read out of the reply", (wanted["name"], text),
              ("Grace Hopper", "One moment."))

        bad, sentence = booking.book(org, {"id": "bot-1"}, "conv-a", dict(wanted, email="nope"))
        check("a bad email is asked for again", (bad, "email" in sentence), (False, True))

        del CALLS[:]
        invented = dict(wanted, start=_slot(3, 3))
        ok, sentence = booking.book(org, {"id": "bot-1"}, "conv-a", invented)
        check("a time the calendar does not offer is refused",
              (ok, len(calls("POST", "/calendars/events/appointments"))), (False, 0))
        check("and real times are offered instead",
              booking.describe(SLOTS[0]) in sentence, True)

        ok, sentence = booking.book(org, {"id": "bot-1"}, "conv-a", wanted)
        made = calls("POST", "/calendars/events/appointments")
        check("an open time is booked", (ok, len(made)), (True, 1))
        check("on the chosen calendar, at the exact time, in the client's location",
              (made[0]["payload"]["calendarId"], made[0]["payload"]["startTime"],
               made[0]["payload"]["locationId"]), ("cal-main", SLOTS[0], LOCATION))
        check("the server words the confirmation",
              sentence.startswith("You're booked for " + booking.describe(SLOTS[0])), True)
        rows = booking.upcoming(org)
        check("the appointment is kept for the client",
              [(r["name"], r["email"], r["status"]) for r in rows],
              [("Grace Hopper", "grace@example.test", "booked")])
        with db.get_connection() as conn:
            contact = conn.execute("SELECT * FROM contacts WHERE org_id = ? AND email = ?",
                                   (org, "grace@example.test")).fetchone()
        check("and the visitor becomes a chatbot lead", contact["source"], "widget")
        check("who also starts the follow-up workflow",
              len([c for c in CALLS if "/workflow/wf-welcome" in c["path"]]), 1)

        ok, sentence = booking.book(org, {"id": "bot-1"}, "conv-a",
                                    dict(wanted, start=SLOTS[1]))
        check("one conversation books once", (ok, "already" in sentence), (False, True))
        ok, sentence = booking.book(org, {"id": "bot-1"}, "conv-b", wanted)
        check("a time someone just took is no longer bookable",
              (ok, "no longer open" in sentence), (False, True))

        REFUSE["/calendars/events"] = 401
        try:
            ok, sentence = booking.book(org, {"id": "bot-1"}, "conv-c",
                                        dict(wanted, start=SLOTS[1],
                                             email="linus@example.test"))
        finally:
            REFUSE.clear()
        check("a refused booking tells the visitor plainly",
              (ok, clean(sentence), len(booking.upcoming(org))), (False, True, 1))
        check("another client has no appointments", booking.upcoming(STATE["other"]), [])


def test_the_widget_reply_carries_the_booking():
    org = STATE["org"]
    with db.get_connection() as conn:
        conn.execute("INSERT INTO bots (id, name, assistant_name, org_id) VALUES "
                     "(?, 'Extras Bot', 'Bea', ?)", ("bot-%s" % TAG, org))
    seen = {}

    class Message:
        content = ("Booking that now.\n%s: {\"start\": \"%s\", \"name\": \"Linus T\", "
                   "\"email\": \"linus@example.test\"}" % (booking.MARKER, SLOTS[2]))

    class Response:
        choices = [type("Choice", (), {"message": Message})]
        usage = None
        model = "fake"

    def completion(messages, label="widget"):
        seen["system"] = messages[0]["content"]
        return Response, "fake", "fake"

    original = (appmod.widget_completion, appmod.widget_providers)
    appmod.widget_completion = completion
    appmod.widget_providers = lambda: [("fake", None, "fake")]
    booking.forget()
    try:
        with live():
            response = appmod.app.test_client().post("/api/chat", json={
                "bot_id": "bot-%s" % TAG, "message": "Friday at 2 please",
                "conversation_id": "widget-%s" % TAG})
    finally:
        appmod.widget_completion, appmod.widget_providers = original
    body = response.get_json()
    check("the chatbot was shown the open times", SLOTS[2] in seen.get("system", ""), True)
    check("the visitor reads the server's confirmation, not the marker",
          (body["reply"].startswith("You're booked for"), booking.MARKER in body["reply"]),
          (True, False))
    check("and the appointment exists",
          [r["email"] for r in booking.upcoming(org)][-1:] != [], True)
    check("the client's page lists it",
          "linus@example.test" in [a["email"] for a in STATE["client"].get(
              "/api/appointments").get_json()["appointments"]], True)
    check("another client sees none of it",
          STATE["rival"].get("/api/appointments").get_json()["appointments"], [])


# ---------------------------------------------------------------------------
# 3. Customer messages
# ---------------------------------------------------------------------------
def test_messages_are_read_and_answered():
    org = STATE["org"]
    data = STATE["member"].get("/api/customer-messages").get_json()
    check("anyone in the workspace reads the conversations",
          [(c["name"], c["channel"], c["unread"]) for c in data["conversations"]],
          [("Ada Lovelace", "WhatsApp", 2), ("+15550002", "Text message", 0)])
    check("the preview has no tags", "<b>" in data["conversations"][0]["last"], False)
    check("a member is told they cannot send", data["can_send"], False)

    thread = STATE["member"].get("/api/customer-messages/conv-0001").get_json()
    check("a thread is oldest first, without bookkeeping rows",
          [m["body"] for m in thread["messages"]], ["Hello Ada", "Is Friday fine?"])
    check("a reply goes back on the channel the customer used",
          thread["conversation"]["reply_channel"], "whatsapp")
    check("a conversation in another location is not found",
          STATE["client"].get("/api/customer-messages/conv-else").status_code, 404)
    check("nor is an id that is not one",
          STATE["client"].get("/api/customer-messages/..%2Fusers").status_code, 404)
    rival = STATE["rival"].get("/api/customer-messages").get_json()
    check("a client without a connection sees an empty, unconnected page",
          (rival["connected"], rival["conversations"]), (False, []))

    payload = {"channel": "whatsapp", "message": "Friday works."}
    check("a member cannot send", STATE["member"].post(
        "/api/customer-messages/conv-0001/reply", json=payload).status_code, 403)
    blocked = STATE["client"].post("/api/customer-messages/conv-0001/reply", json=payload)
    check("nothing is sent while live actions are off", blocked.status_code, 409)
    with live():
        del CALLS[:]
        sent = STATE["client"].post("/api/customer-messages/conv-0001/reply", json=payload)
        made = calls("POST", "/conversations/messages")
        check("a client admin's reply is sent", (sent.status_code, len(made)), (200, 1))
        check("to that conversation's contact, on that channel",
              made[0]["payload"], {"type": "WhatsApp", "contactId": "rc-ada",
                                   "message": "Friday works."})
        approval = actions.list_approvals(limit=1)[0]
        check("and the click is recorded as an approval",
              (approval["tool"], approval["status"]), ("customer_message", "approved"))
        check("an empty message is refused", STATE["client"].post(
            "/api/customer-messages/conv-0001/reply", json={"message": " "}).status_code, 400)

        contact = contacts_service.create_contact(
            {"name": "New Person", "email": "new@example.test", "phone": "+15550009"},
            org, source="manual")
        del CALLS[:]
        started = STATE["client"].post("/api/customer-messages/send", json={
            "contact_id": contact["id"], "channel": "sms", "message": "Hello!"})
        check("a new conversation can be started with a contact",
              (started.status_code, calls("POST", "/conversations/messages")[0]["payload"]["type"]),
              (200, "SMS"))
        other = contacts_service.create_contact({"name": "Theirs", "phone": "+1555"},
                                                STATE["other"], source="manual")
        check("but not with another client's contact", STATE["client"].post(
            "/api/customer-messages/send", json={"contact_id": other["id"],
                                                 "message": "Hi"}).status_code, 404)

    REFUSE["/conversations/search"] = 401
    try:
        hidden = STATE["client"].get("/api/customer-messages").get_json()
        shown = STATE["owner_ws"].get("/api/customer-messages").get_json()
    finally:
        REFUSE.clear()
    check("a token without the scope looks unconnected to the client",
          (hidden["connected"], clean(hidden)), (False, True))
    check("and tells the agency which scope to add",
          "conversations.readonly" in shown["error"], True)

    settings.set_value("GHL_CLIENT_MESSAGES_ENABLED", "0", "test", org)
    settings.forget()
    check("the switch turns the page off for one client",
          STATE["client"].get("/api/customer-messages").get_json()["connected"], False)
    settings.set_value("GHL_CLIENT_MESSAGES_ENABLED", "1", "test", org)
    settings.forget()


# ---------------------------------------------------------------------------
# 4. Reviews
# ---------------------------------------------------------------------------
def test_reviews_from_every_platform():
    org = STATE["org"]
    del CALLS[:]
    data = STATE["member"].get("/api/reviews").get_json()
    check("reviews from every platform are listed",
          [(r["platform_name"], r["rating"], r["reviewer"]) for r in data["reviews"]],
          [("Facebook", 5, "Grace"), ("Yelp", 2, "A customer"), ("Google", 4, "Linus")])
    check("with the replies already there", data["reviews"][1]["replies"][0]["comment"],
          "Sorry!")
    check("only platforms that take replies offer one",
          [r["can_reply"] for r in data["reviews"]], [True, False, True])
    check("and the connected pages", [p["platform_name"] for p in data["pages"]],
          ["Facebook", "Yelp"])
    read = calls("GET", "/reputation/reviews")[0]
    check("read on the v3 surface, which needs no location id",
          (read["headers"]["Version"], "locationId" in read["query"]), ("v3", False))

    with db.get_connection() as conn:
        conn.execute("INSERT INTO google_listings (org_id, account_name, location_name, "
                     "title) VALUES (?, 'accounts/1', 'locations/1', 'Extras')", (org,))
    data = STATE["client"].get("/api/reviews").get_json()
    check("Google is left to its own page once the listing is linked here",
          ([r["platform"] for r in data["reviews"]], data["google_here"]),
          (["FACEBOOK", "YELP"], True))

    payload = {"reply": "Thank you, Grace!"}
    check("a member cannot reply", STATE["member"].post(
        "/api/reviews/rev-fb-1/reply", json=payload).status_code, 403)
    check("nothing is posted while live actions are off", STATE["client"].post(
        "/api/reviews/rev-fb-1/reply", json=payload).status_code, 409)
    with live():
        del CALLS[:]
        made = STATE["client"].post("/api/reviews/rev-fb-1/reply", json=payload)
        sent = calls("POST", "/reputation/reviews/rev-fb-1/replies")
        check("a client admin's reply is posted",
              (made.status_code, sent[0]["payload"]), (200, {"comment": "Thank you, Grace!"}))
        approval = actions.list_approvals(limit=1)[0]
        check("and recorded as an approval", (approval["tool"], approval["status"]),
              ("review_reply", "approved"))
        check("an empty reply is refused", STATE["client"].post(
            "/api/reviews/rev-fb-1/reply", json={"reply": ""}).status_code, 400)
    rival = STATE["rival"].get("/api/reviews").get_json()
    check("a client without a connection sees no reviews",
          (rival["connected"], rival["reviews"]), (False, []))
    REFUSE["/reputation"] = 403
    try:
        hidden = STATE["client"].get("/api/reviews").get_json()
    finally:
        REFUSE.clear()
    check("a refused read never names the provider to a client",
          (hidden["connected"], clean(hidden)), (False, True))


# ---------------------------------------------------------------------------
# 5. Ad results
# ---------------------------------------------------------------------------
def test_ad_results_on_one_scale():
    ad_results.forget()
    del CALLS[:]
    data = STATE["member"].get("/api/ads?days=28").get_json()
    found = {n["id"]: n for n in data["results"]["networks"]}
    check("each network that ran ads is listed", sorted(found), ["facebook", "google"])
    check("Facebook uses its fuller source, not both added up",
          (found["facebook"]["spend"], found["facebook"]["shown"],
           found["facebook"]["clicks"], found["facebook"]["leads"]),
          (150.5, 12000, 300, 12))
    check("Google's micros become money",
          (found["google"]["spend"], found["google"]["leads"]), (99.5, 5))
    check("the costs are worked out the same way for each",
          (found["facebook"]["cost_per_click"], found["facebook"]["cost_per_lead"],
           found["facebook"]["click_rate"]), (0.5, 12.54, 2.5))
    total = data["results"]["total"]
    check("and the total adds them", (total["spend"], total["clicks"], total["leads"]),
          (250.0, 500, 17))
    check("a client is not shown which networks did not answer",
          "notes" in data["results"] or "errors" in data["results"], False)
    asked = calls("GET", "/ad-publishing/facebook/reporting")[0]["query"]
    span = (datetime.date.fromisoformat(asked["endDate"])
            - datetime.date.fromisoformat(asked["startDate"])).days
    check("the period is the last 28 full days, in the client's location",
          (span, asked["locationId"]), (27, LOCATION))

    del CALLS[:]
    STATE["client"].get("/api/ads?days=28")
    check("a second look within minutes asks nothing new", len(CALLS), 0)
    check("an unknown period falls back to 28 days",
          STATE["client"].get("/api/ads?days=5").get_json()["results"]["days"], 28)
    check("the agency sees which networks did not answer",
          any("LinkedIn" in note for note in STATE["owner_ws"].get(
              "/api/ads").get_json()["results"]["notes"]), True)

    ad_results.forget()
    REFUSE["/ad-publishing"] = 401
    try:
        hidden = STATE["client"].get("/api/ads").get_json()
        shown = STATE["owner_ws"].get("/api/ads").get_json()
    finally:
        REFUSE.clear()
        ad_results.forget()
    check("when nothing answers the client sees an unconnected page",
          (hidden["connected"], clean(hidden)), (False, True))
    check("and the agency sees the scope to add", "adPublishing.readonly" in shown["error"],
          True)
    rival = STATE["rival"].get("/api/ads").get_json()
    check("a client without a connection sees no results",
          (rival["connected"], rival["results"]), (False, None))


# ---------------------------------------------------------------------------
# The agency's side
# ---------------------------------------------------------------------------
def test_the_agency_page_and_test_button():
    org = STATE["org"]
    state = STATE["owner"].get("/api/orgs/%d/connection" % org).get_json()
    check("the agency's card can list the workflows and calendars",
          ([w["name"] for w in state["workflows"]], [c["name"] for c in state["calendars"]]),
          (["Welcome text", "Old flow"], ["Consultations"]))
    check("and shows the latest follow-ups", len(state["followups"]) >= 2, True)
    for who in ("client", "member", "rival"):
        check("a %s cannot open the agency's page" % who,
              STATE[who].get("/api/orgs/%d/connection" % org).status_code, 403)
    check("an unknown client is not found",
          STATE["owner"].get("/api/orgs/999999/connection").status_code, 404)
    empty = STATE["owner"].get("/api/orgs/%d/connection" % STATE["other"]).get_json()
    check("a client without a connection lists nothing",
          (empty["connected"], empty["workflows"]), (False, []))

    with live():
        result = settings.test("client_email_ghl", org)
    for words in ("new leads start \u201cWelcome text\u201d",
                  "the chatbot offers \u201cConsultations\u201d", "Messages: the client can read",
                  "Reviews: reading Facebook, Yelp", "Ad results: reading"):
        check("the test reports: %s" % words[:28], words in result["output"], True)
    check("and passes", result["ok"], True)

    settings.set_value("GHL_CLIENT_LEAD_WORKFLOW_ID", "wf-draft", "test", org)
    settings.forget()
    with live():
        draft = settings.test("client_email_ghl", org)
    check("a draft workflow fails the test, because it would not run",
          (draft["ok"], "is a draft" in draft["output"]), (False, True))
    settings.set_value("GHL_CLIENT_LEAD_WORKFLOW_ID", "wf-welcome", "test", org)
    settings.forget()

    panel = STATE["client"].get("/api/settings").get_json()
    keys = [f["key"] for g in panel["groups"] for f in g["fields"]]
    check("none of the new settings reach a client's panel",
          [k for k in keys if k.startswith("GHL_CLIENT_")], [])
    for key in ("GHL_CLIENT_LEAD_WORKFLOW_ID", "GHL_CLIENT_BOOKING_CALENDAR_ID",
                "GHL_CLIENT_MESSAGES_ENABLED"):
        check("a client cannot write %s" % key, STATE["client"].put(
            "/api/settings", json={"values": {key: "x"}}).status_code, 400)


def main():
    setup()
    # The operator, working inside the client's workspace.
    STATE["owner_ws"] = login("admin@example.com", "admin123")
    STATE["owner_ws"].post("/api/session/org", json={"org_id": STATE["org"]})
    test_a_new_lead_starts_the_workflow()
    test_the_chatbot_books_only_what_the_calendar_offers()
    test_the_widget_reply_carries_the_booking()
    test_messages_are_read_and_answered()
    test_reviews_from_every_platform()
    test_ad_results_on_one_scale()
    test_the_agency_page_and_test_button()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nGHL EXTRAS OK - follow-up, booking, messages, reviews and ad results")


if __name__ == "__main__":
    main()
