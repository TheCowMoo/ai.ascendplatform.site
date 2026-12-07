"""Social posts: the AI plans drafts, a client admin approves, posts are scheduled.

Run: .\\venv\\Scripts\\python.exe tests\\test_social_planner.py

No network: ``platform_mail._transport`` is a fake scheduling service. Pinned here:
plans are saved as per-network drafts with validated captions and times (local time
read in the client's zone); only the client's own connection is used; members read but
cannot change anything; scheduling needs live actions, is recorded as an approval and
sends one request per post with the right accounts, media and UTC time; a network
without a connected account or a required image fails that post only; cancel deletes
it at the service; sync reads published/failed back; another client sees nothing; the
AI's tools respect roles and stay dry-run by default; the provider name never reaches a
client.
"""

import asyncio
import datetime
import json
import os
import sys
import tempfile
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="social-planner-"), "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ.pop("ALLOW_LIVE_ACTIONS", None)

import actions  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import jobs  # noqa: E402
import orgs as orgs_service  # noqa: E402
import platform_mail  # noqa: E402
import scheduler  # noqa: E402
import settings  # noqa: E402
import social_planner as sp  # noqa: E402
from tools import social as tools_social  # noqa: E402

TAG = uuid.uuid4().hex[:8]
ORG_NAME = "Social Client %s" % TAG
ORG_EMAIL = "social-%s@example.test" % TAG
OTHER_NAME = "Social Other %s" % TAG
OTHER_EMAIL = "social-other-%s@example.test" % TAG
MEMBER_EMAIL = "social-member-%s@example.test" % TAG
PASSWORD = "social-pass-1234"
LOCATION = "loc-%s" % TAG
STATE = {}
FAILED = []
CALLS = []
REMOTE = {}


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


def future(days=2, hour=9):
    when = datetime.datetime.now() + datetime.timedelta(days=days)
    return when.replace(hour=hour, minute=30, second=0, microsecond=0)


# ---------------------------------------------------------------------------
# Fake scheduling service
# ---------------------------------------------------------------------------
def fake(method, url, headers, payload=None, timeout=20):
    CALLS.append({"method": method, "url": url, "payload": payload,
                  "auth": headers.get("Authorization", "")})
    if STATE.get("force"):
        return STATE["force"]
    base = platform_mail.DEFAULT_BASE + "/social-media-posting/" + LOCATION
    if url == base + "/accounts" and method == "GET":
        return 200, json.dumps({"results": {"accounts": [
            {"id": "acc-fb", "name": "Bloom Bakery", "platform": "facebook",
             "isExpired": False, "active": True},
            {"id": "acc-ig", "name": "@bloom", "platform": "instagram",
             "isExpired": False, "active": True},
            {"id": "acc-li-old", "name": "Bloom", "platform": "linkedin",
             "isExpired": True, "active": True},
        ], "groups": []}})
    if url == platform_mail.DEFAULT_BASE + "/users/?locationId=" + LOCATION:
        if STATE.get("no_users"):
            return 401, json.dumps({"message": "The token is not authorized for this scope."})
        return 200, json.dumps({"users": [
            {"id": "u-staff", "name": "Staff", "roles": {"role": "user"}},
            {"id": "u-admin", "name": "Owner", "roles": {"role": "admin"}},
        ]})
    if url == base + "/posts" and method == "POST":
        post_id = "ghl-%d" % (len(REMOTE) + 1)
        REMOTE[post_id] = "scheduled"
        return 201, json.dumps({"success": True, "results": {"post": {
            "_id": post_id, "status": "scheduled"}}})
    if url == base + "/posts/list" and method == "POST":
        return 200, json.dumps({"results": {"posts": [
            {"_id": pid, "status": status, "previewLink": "https://fb.test/%s" % pid,
             "error": "Token expired" if status == "failed" else ""}
            for pid, status in REMOTE.items()], "count": len(REMOTE)}})
    if url.startswith(base + "/posts/") and method == "DELETE":
        REMOTE.pop(url.rsplit("/", 1)[1], None)
        return 200, json.dumps({"success": True})
    return 404, json.dumps({"message": "not found %s %s" % (method, url)})


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def cleanup():
    names = (ORG_NAME, OTHER_NAME)
    with db.get_connection() as conn:
        for table in ("social_posts", "social_plans", "deliverables", "jobs", "media"):
            conn.execute("DELETE FROM %s WHERE org_id IN (SELECT id FROM orgs WHERE name "
                         "IN (?, ?))" % table, names)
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
    org = STATE["org"]["id"]
    with db.get_connection() as conn:
        for key, email in (("admin_id", ORG_EMAIL), ("member_id", MEMBER_EMAIL)):
            STATE[key] = conn.execute("SELECT id FROM users WHERE email = ?",
                                      (email,)).fetchone()["id"]
        cur = conn.execute(
            "INSERT INTO media (org_id, filename, original_name, mime, alt_text) "
            "VALUES (?, ?, 'loaves.jpg', 'image/jpeg', 'Fresh loaves')",
            (org, "loaves-%s.jpg" % TAG))
        STATE["media_id"] = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO media (org_id, filename, original_name, mime) "
            "VALUES (?, ?, 'menu.pdf', 'application/pdf')", (org, "menu-%s.pdf" % TAG))
        STATE["pdf_id"] = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO media (org_id, filename, original_name, mime) "
            "VALUES (?, ?, 'theirs.jpg', 'image/jpeg')",
            (STATE["other"]["id"], "theirs-%s.jpg" % TAG))
        STATE["foreign_media"] = cur.lastrowid
    settings.set_value("PLATFORM_URL", "https://platform.test")
    settings.set_value("SOCIAL_TIMEZONE", "America/New_York", org_id=org)
    platform_mail._transport = fake
    STATE["submitted"] = []
    jobs.submit = lambda job_id: STATE["submitted"].append(job_id)


def connect():
    org = STATE["org"]["id"]
    settings.set_value("GHL_CLIENT_API_TOKEN", "tok-client-ghl", org_id=org)
    settings.set_value("GHL_CLIENT_LOCATION_ID", LOCATION, org_id=org)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_not_connected():
    data = STATE["client"].get("/api/social").get_json()
    check("not connected until the client has its own connection", data["connected"], False)
    check("the page lists networks", "instagram" in [n["id"] for n in data["networks"]],
          True)
    try:
        sp.accounts(STATE["org"]["id"])
        check("accounts refuse without a connection", True, False)
    except sp.SocialError as exc:
        check("accounts refuse without a connection", "not connected" in str(exc), True)
    check("nothing was sent anywhere", CALLS, [])


def test_plan_and_validation():
    org = STATE["org"]["id"]
    when = future()
    stamp = when.strftime("%Y-%m-%d %H:%M")
    plan = sp.create_plan(org, "Holiday push", "More pre-orders", [
        {"network": "facebook", "when": stamp, "caption": "Pre-order your holiday loaves!",
         "topic": "holiday pre-orders"},
        {"network": "IG", "when": stamp, "caption": "Holiday loaves are back #bread",
         "media_ids": [STATE["media_id"]]},
        {"network": "linkedin", "when": (when + datetime.timedelta(days=1))
         .strftime("%Y-%m-%d %H:%M"), "caption": "How we scaled holiday baking."},
    ], "AI team")
    STATE["plan_posts"] = plan["post_ids"]
    posts = {p["id"]: p for p in sp.calendar(org)}
    fb = posts[plan["post_ids"][0]]
    ig = posts[plan["post_ids"][1]]
    check("three drafts saved", [posts[i]["status"] for i in plan["post_ids"]],
          ["draft"] * 3)
    check("an alias picks the network", ig["network"], "instagram")
    local = datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M")
    from zoneinfo import ZoneInfo

    expected = local.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(
        datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    check("a local time is read in the client's zone and stored in UTC",
          fb["scheduled_at"], expected)
    check("the AI reads it back in local time",
          sp.local_time(fb["scheduled_at"], org), stamp + " America/New_York")
    check("a Media image becomes a public https link",
          ig["media"][0]["url"].startswith("https://platform.test/media/"), True)
    check("its type and alt text come along", (ig["media"][0]["type"],
                                               ig["media"][0]["alt"]),
          ("image/jpeg", "Fresh loaves"))

    def refused(item, words):
        try:
            sp.create_plan(org, "x", "", [item])
        except sp.SocialError as exc:
            return words in str(exc)
        return False

    check("an unknown network is refused", refused(
        {"network": "myspace", "when": stamp, "caption": "hi"}, "not a network"), True)
    check("a too-long caption is refused", refused(
        {"network": "bluesky", "when": stamp, "caption": "x" * 301}, "300 characters"),
        True)
    check("too many Instagram hashtags are refused", refused(
        {"network": "instagram", "when": stamp, "caption": "#a " * 31}, "30 hashtags"),
        True)
    check("a past time is refused", refused(
        {"network": "facebook", "when": "2020-01-01 09:00", "caption": "hi"}, "past"), True)
    check("a PDF is not a social image", refused(
        {"network": "facebook", "when": stamp, "caption": "hi",
         "media_ids": [STATE["pdf_id"]]}, "not an image"), True)
    check("another client's image cannot be used", refused(
        {"network": "facebook", "when": stamp, "caption": "hi",
         "media_ids": [STATE["foreign_media"]]}, "no image"), True)
    check("plain http image links are refused", refused(
        {"network": "facebook", "when": stamp, "caption": "hi",
         "image_urls": ["http://x.test/a.jpg"]}, "https"), True)
    with db.get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM social_posts WHERE org_id = ?",
                             (org,)).fetchone()["n"]
    check("a refused plan saves nothing", count, 3)


def test_roles_and_tenancy():
    org = STATE["org"]["id"]
    fb_id = STATE["plan_posts"][0]
    data = STATE["member"].get("/api/social").get_json()
    check("members can read the calendar", len(data["posts"]), 3)
    check("members cannot add posts", STATE["member"].post("/api/social/posts", json={
        "network": "facebook", "when": future().isoformat(), "caption": "x"}).status_code,
          403)
    check("members cannot edit", STATE["member"].put(
        "/api/social/posts/%d" % fb_id, json={"caption": "x"}).status_code, 403)
    check("members cannot schedule", STATE["member"].post(
        "/api/social/schedule", json={"ids": [fb_id]}).status_code, 403)
    check("another client sees none of it",
          STATE["rival"].get("/api/social").get_json()["posts"], [])
    check("another client's edit looks like not found", STATE["rival"].put(
        "/api/social/posts/%d" % fb_id, json={"caption": "hacked"}).status_code, 404)
    check("another client's delete looks like not found", STATE["rival"].delete(
        "/api/social/posts/%d" % fb_id).status_code, 404)
    check("the post is unchanged", sp.get_post(org, fb_id)["caption"],
          "Pre-order your holiday loaves!")
    edited = STATE["client"].put("/api/social/posts/%d" % fb_id, json={
        "caption": "Pre-order your holiday loaves today!"})
    check("a client admin can edit", edited.status_code, 200)
    added = STATE["client"].post("/api/social/posts", json={
        "network": "facebook", "caption": "Added by hand",
        "when": (datetime.datetime.now(datetime.timezone.utc)
                 + datetime.timedelta(days=3)).isoformat()})
    check("a client admin can add a post", added.status_code, 200)
    STATE["manual_id"] = added.get_json()["post"]["id"]
    # created_by is an INTEGER column: PostgreSQL refuses an email or a name there,
    # even though SQLite stores it. It must be the user id.
    check("a hand-made post stores the user id, not the email",
          sp.get_post(org, STATE["manual_id"])["created_by"], STATE["admin_id"])
    check("a name is never written into the user id column",
          sp._user_id("AI team"), None)


def _try_schedule(org, post_id):
    STATE["no_users"] = True
    try:
        return sp.schedule(org, [post_id], "test")
    except sp.SocialError as exc:
        return exc
    finally:
        STATE.pop("no_users", None)


def test_schedule():
    org = STATE["org"]["id"]
    connect()
    data = STATE["client"].get("/api/social").get_json()
    check("connected with the client's own connection", data["connected"], True)
    check("accounts are listed", [a["network"] for a in data["accounts"]],
          ["facebook", "instagram", "linkedin"])
    check("an expired account is not usable", data["accounts"][2]["usable"], False)
    check("the provider token never reaches the page",
          "tok-client-ghl" in json.dumps(data), False)
    fb_id, ig_id, li_id = STATE["plan_posts"]
    dry = STATE["client"].post("/api/social/schedule", json={"ids": [fb_id]})
    check("scheduling needs live actions", dry.status_code, 409)
    check("the client is told in plain words", "Ascend specialist" in
          dry.get_json()["error"], True)

    os.environ["ALLOW_LIVE_ACTIONS"] = "1"
    try:
        CALLS.clear()
        STATE["no_users"] = True
        try:
            blocked = STATE["client"].post("/api/social/schedule", json={"ids": [fb_id]})
        finally:
            STATE.pop("no_users", None)
        check("without a user to post as, nothing is sent", blocked.status_code, 400)
        check("no post request went out", [c for c in CALLS if c["url"].endswith("/posts")],
              [])
        check("the client is not shown the setting name",
              "GHL" in blocked.get_data(as_text=True), False)
        check("the owner is told which setting or scope fixes it",
              "GHL_CLIENT_SOCIAL_USER_ID" in str(_try_schedule(org, fb_id)), True)
        sp.approve(org, [fb_id], "test")

        CALLS.clear()
        response = STATE["client"].post("/api/social/schedule",
                                        json={"ids": [fb_id, ig_id, li_id]})
        check("scheduling works", response.status_code, 200)
        results = {r["id"]: r for r in response.get_json()["results"]}
        check("facebook and instagram are scheduled, linkedin is not",
              (results[fb_id]["ok"], results[ig_id]["ok"], results[li_id]["ok"]),
              (True, True, False))
        check("the failed post says what to connect", "No LinkedIn account" in
              results[li_id]["error"], True)
        sent = [c for c in CALLS if c["url"].endswith("/posts") and c["method"] == "POST"]
        check("one request per post that can go", len(sent), 2)
        fb_body = sent[0]["payload"]
        fb = sp.get_post(org, fb_id)
        check("the facebook post targets the facebook account", fb_body["accountIds"],
              ["acc-fb"])
        check("it carries the caption and is scheduled",
              (fb_body["summary"], fb_body["status"]),
              ("Pre-order your holiday loaves today!", "scheduled"))
        check("the time is sent in UTC", fb_body["scheduleDate"],
              fb["scheduled_at"].replace(" ", "T") + "Z")
        check("it uses the client's own token", sent[0]["auth"], "Bearer tok-client-ghl")
        check("it posts as the sub-account's admin",
              (fb_body.get("userId"), fb_body.get("createdBy")), ("u-admin", "u-admin"))
        check("the looked-up user is remembered",
              settings.get("GHL_CLIENT_SOCIAL_USER_ID", org_id=org), "u-admin")
        check("the instagram post carries its image",
              sent[1]["payload"]["media"][0]["url"].startswith("https://platform.test/"),
              True)
        check("statuses are stored", (fb["status"], sp.get_post(org, li_id)["status"]),
              ("scheduled", "failed"))
        check("the remote id is stored", fb["ghl_post_id"], "ghl-1")
        with db.get_connection() as conn:
            row = conn.execute("SELECT * FROM action_approvals WHERE tool = "
                               "'social_schedule' ORDER BY id DESC LIMIT 1").fetchone()
        check("the click is recorded as an approval", (row["status"], row["result"]),
              ("approved", "scheduled 2 of 3"))
        check("a scheduled post cannot be edited", STATE["client"].put(
            "/api/social/posts/%d" % fb_id, json={"caption": "x"}).status_code, 400)
        check("a scheduled post cannot be deleted", STATE["client"].delete(
            "/api/social/posts/%d" % fb_id).status_code, 400)
        page = STATE["client"].get("/api/social").get_json()
        fb_page = [p for p in page["posts"] if p["id"] == fb_id][0]
        check("the Social page gets each post drawn for its network",
              ("smock-fb" in fb_page["preview"], "Bloom Bakery" in fb_page["preview"],
               ".smock-fb" in page["mockup_css"]), (True, True, True))
        check("a client does not see the remote id",
              "ghl_post_id" in [p for p in page["posts"] if p["id"] == fb_id][0], False)

        STATE["force"] = (401, json.dumps({"message": "Invalid JWT"}))
        try:
            again = STATE["client"].post("/api/social/schedule",
                                         json={"ids": [STATE["manual_id"]]})
        finally:
            STATE.pop("force", None)
        text = again.get_data(as_text=True)
        check("a refusal is reported", again.status_code, 400)
        check("the provider is never named to a client",
              any(word in text.lower() for word in ("gohighlevel", "ghl", "leadconnector")),
              False)

        cancelled = STATE["client"].post("/api/social/posts/%d/cancel" % ig_id)
        check("a scheduled post can be cancelled", cancelled.get_json()["post"]["status"],
              "cancelled")
        check("cancel deletes it at the service", "ghl-2" in REMOTE, False)
        check("cancelled posts can be edited again", STATE["client"].put(
            "/api/social/posts/%d" % ig_id, json={"caption": "Back soon"}).get_json()
            ["post"]["status"], "draft")
    finally:
        os.environ.pop("ALLOW_LIVE_ACTIONS", None)


def test_sync_and_scheduler():
    org = STATE["org"]["id"]
    fb_id = STATE["plan_posts"][0]
    REMOTE["ghl-1"] = "published"
    result = STATE["member"].post("/api/social/sync").get_json()
    check("sync reads back published posts", result["updated"], 1)
    fb = sp.get_post(org, fb_id)
    check("the post is marked posted with a link", (fb["status"], fb["preview_link"]),
          ("published", "https://fb.test/ghl-1"))
    check("nothing left to sync", sp.sync(org)["updated"], 0)
    with db.get_connection() as conn:
        conn.execute("UPDATE social_posts SET status = 'scheduled', ghl_post_id = 'ghl-9', "
                     "scheduled_at = '2020-01-01 00:00:00' WHERE id = ?",
                     (STATE["manual_id"],))
    REMOTE["ghl-9"] = "failed"
    STATE["submitted"].clear()
    first = scheduler.queue_social_sync()
    second = scheduler.queue_social_sync()
    check("one status sync per client with due posts", (first, second), (1, 0))
    sp.sync(org)
    failed = sp.get_post(org, STATE["manual_id"])
    check("a failed post shows its reason to the owner", (failed["status"],
                                                           failed["error"]),
          ("failed", "Token expired"))
    check("the summary counts both failed posts", sp.summary(org)["failed"], 2)


def test_tools():
    org = STATE["org"]["id"]
    admin_job = jobs.create_job("t", "p", STATE["admin_id"], "selector", "chat", org_id=org)
    member_job = jobs.create_job("t", "p", STATE["member_id"], "selector", "chat",
                                 org_id=org)
    other_job = jobs.create_job("t", "p", None, "selector", "chat",
                                org_id=STATE["other"]["id"])
    emitted = []

    def emit(*args):
        emitted.append(args)

    accounts = json.loads(asyncio.run(tools_social._build_accounts(emit, member_job)()))
    check("the AI sees which accounts are usable",
          [(a["network"], a["usable"]) for a in accounts],
          [("facebook", True), ("instagram", True), ("linkedin", False)])
    calendar = json.loads(asyncio.run(tools_social._build_calendar(emit, member_job)()))
    check("the AI reads the calendar in the client's zone", calendar["timezone"],
          "America/New_York")
    other = json.loads(asyncio.run(tools_social._build_calendar(emit, other_job)()))
    check("another client's AI sees an empty calendar", other["posts"], [])
    stamp = future(days=4).strftime("%Y-%m-%d %H:%M")
    plan = [{"network": "facebook", "when": stamp, "caption": "Tip: store bread in paper."}]
    said = asyncio.run(tools_social._build_plan(emit, member_job)("Tips", "", plan))
    check("a member's AI cannot save a plan", said.startswith("Only a client admin"), True)
    said = asyncio.run(tools_social._build_plan(emit, admin_job)("Tips", "",
                                                                 json.dumps(plan)))
    check("an admin's AI saves drafts", said.startswith("Saved 1 draft"), True)
    new_id = max(p["id"] for p in sp.calendar(org))
    plan_id = sp.get_post(org, new_id)["plan_id"]
    import deliverables as library
    shown = [d for d in library.list_deliverables("asset", org)
             if d.get("slug") == "social-plan-%d" % plan_id]
    check("saving a plan puts a preview on the canvas", len(shown), 1)
    check("the AI is told not to hand-write the post as a page",
          "do not also save the posts with save_deliverable" in said, True)
    canvas = library.get_deliverable(shown[0]["id"])
    check("the preview is bound to the chat's job", canvas["job_id"], admin_job)
    check("Studio is told to redraw its canvas",
          ("tool", "tool_result", "save_social_plan: preview draft #%d" % canvas["id"])
          in emitted, True)
    console = open(os.path.join(ROOT, "admin", "admin.js"), encoding="utf-8").read()
    check("Studio redraws on a social plan save",
          "indexOf('save_social_plan') === 0" in console, True)
    check("a late reload of the old page cannot replace the new preview",
          "activeArtifact.id !== wanted" in console, True)
    import agents
    check("the team is told social posts never go through save_deliverable",
          "save_social_plan" in agents.CONTENT_RULE, True)
    check("the preview draws a Facebook post from the connected page",
          ("smock-fb" in canvas["content"], "Bloom Bakery" in canvas["content"]),
          (True, True))
    asyncio.run(tools_social._build_update(emit, admin_job)(
        new_id, caption="Tip: keep bread in a paper bag."))
    canvas = library.get_deliverable(shown[0]["id"])
    check("an edit redraws the preview", "paper bag" in canvas["content"], True)
    check("one preview per plan, not a new draft per edit",
          len([d for d in library.list_deliverables("asset", org)
               if d.get("slug") == "social-plan-%d" % plan_id]), 1)
    check("the AI's draft records who asked (a user id)",
          sp.get_post(org, new_id)["created_by"], STATE["admin_id"])
    said = asyncio.run(tools_social._build_update(emit, admin_job)(
        new_id, caption="Tip: keep bread in a paper bag."))
    check("the AI can edit a draft", sp.get_post(org, new_id)["caption"],
          "Tip: keep bread in a paper bag.")
    said = asyncio.run(tools_social._build_update(emit, admin_job)(
        STATE["plan_posts"][0], caption="x"))
    check("the AI cannot edit a posted post", said.startswith("Not changed"), True)
    said = asyncio.run(tools_social._build_schedule(emit, member_job)([new_id]))
    check("a member's AI cannot schedule", said.startswith("Only a client admin"), True)
    CALLS.clear()
    said = asyncio.run(tools_social._build_schedule(emit, admin_job)([new_id]))
    check("scheduling from the AI is dry-run by default", said.startswith("[dry-run]"), True)
    check("dry-run sends nothing", [c for c in CALLS if c["method"] == "POST"], [])
    check("the draft stays a draft", sp.get_post(org, new_id)["status"], "draft")
    said = asyncio.run(tools_social._build_schedule(emit, other_job)([new_id]))
    check("another client's AI cannot touch the post", "Unknown post" in said
          or said.startswith("Only a client admin"), True)
    said = asyncio.run(tools_social._build_cancel(emit, admin_job)(new_id))
    check("cancel is dry-run by default", said.startswith("[dry-run]"), True)
    import tools
    check("reading the calendar is a read tool",
          {"social_calendar", "list_social_accounts"} <= set(tools.READ_ONLY_TOOLS), True)
    check("scheduling is not a read tool",
          "schedule_social_posts" in tools.READ_ONLY_TOOLS, False)
    import manager
    check("the Manager can plan and schedule",
          {"save_social_plan", "schedule_social_posts"} <= set(manager.GRANTED), True)


def test_mockups():
    import social_mockup as mock

    when = datetime.datetime(2026, 12, 9, 14, 0)
    post = {"id": 1, "network": "facebook", "post_type": "post", "status": "draft",
            "caption": "Kape tayo! <script>alert(1)</script>\n#KapeTayo @friend",
            "media": [{"url": "https://platform.test/media/cup.jpg", "type": "image/jpeg",
                       "alt": 'Cup "of" coffee'}]}
    fb = mock.card(post, "Partrick Coffee", when)
    check("a Facebook post looks like a Facebook post",
          ("smock-fb" in fb, "Partrick Coffee" in fb, "Like" in fb, "Share" in fb),
          (True, True, True, True))
    check("the caption is escaped", ("<script>" in fb, "&lt;script&gt;" in fb), (False, True))
    check("hashtags and mentions are highlighted",
          ('<span class="smock-tag">#KapeTayo</span>' in fb,
           '<span class="smock-tag">@friend</span>' in fb), (True, True))
    check("line breaks are kept", "<br>" in fb, True)
    check("the image is shown with its alt text escaped",
          ('src="https://platform.test/media/cup.jpg"' in fb, 'alt="Cup &quot;of&quot; coffee"'
           in fb), (True, True))
    check("the time reads like the feed", "Wed 9 December at 2:00 PM" in fb, True)
    ig = mock.card(dict(post, network="instagram"), "Partrick Coffee", when)
    check("Instagram shows the handle and a square image",
          ("smock-ig" in ig, "partrickcoffee" in ig, "smock-square" in ig), (True, True, True))
    bare = mock.card(dict(post, network="instagram", media=[]), "Partrick Coffee", when)
    check("an Instagram post without an image says it needs one",
          "Instagram needs an image" in bare, True)
    x = mock.card(dict(post, network="twitter", caption="y" * 300), "Partrick", when)
    check("X shows when a caption is over its limit", "smock-over" in x, True)
    for network in ("linkedin", "tiktok", "google", "pinterest", "youtube", "threads",
                    "bluesky", "community"):
        check("%s renders" % network,
              'class="smock' in mock.card(dict(post, network=network), "Biz", when), True)
    bad = mock.card(dict(post, media=[{"url": "javascript:alert(1)", "type": "image/png"}]),
                    "Biz", when)
    check("a non-web image address is never rendered", "javascript:" in bad, False)
    page = mock.document("Social posts: Week 1", [post], {"": "Partrick Coffee"},
                         "America/New_York", {1: when})
    check("the canvas page is a full document with its styles and no script",
          (page.startswith("<!DOCTYPE html>"), ".smock-fb" in page, "<script" in page),
          (True, True, False))


def test_public_error():
    check("provider failures are rewritten for clients", "Ascend specialist" in
          sp.public_error("GoHighLevel refused (401): Invalid JWT"), True)
    check("the owner sees the detail", sp.public_error("GHL refused (401)", owner=True),
          "GHL refused (401)")
    check("plain sentences pass through", sp.public_error("Every post needs a caption."),
          "Every post needs a caption.")


def main():
    setup()
    try:
        test_not_connected()
        test_plan_and_validation()
        test_roles_and_tenancy()
        test_schedule()
        test_sync_and_scheduler()
        test_tools()
        test_mockups()
        test_public_error()
    finally:
        cleanup()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nSOCIAL PLANNER OK - plans, approval, scheduling, sync, roles, tools")


if __name__ == "__main__":
    main()
