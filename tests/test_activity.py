"""The activity feed: what the bell, the dashboard trends and the weekly summary show.

Run: .\\venv\\Scripts\\python.exe tests\\test_activity.py

Pins: events come from the client's own rows only, the unread count follows the
person's "seen" mark, week-on-week counts split correctly, and the weekly summary
starts each person's clock before it ever sends, then sends at most once a week.
"""

import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="activity-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"
# Preflight switches client notifications off for every suite; this one tests the
# weekly summary itself (with platform_mail stubbed), so it needs them on.
os.environ["NOTIFICATIONS_ENABLED"] = "1"

import activity  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import orgs as orgs_service  # noqa: E402
import platform_mail  # noqa: E402

db.init_db()
FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def ago(days=0, hours=0):
    moment = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days, hours=hours)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def make_org(tag):
    suffix = os.urandom(3).hex()
    email = "%s-%s@example.com" % (tag, suffix)
    orgs_service.create_org({"name": "%s %s" % (tag.title(), suffix), "email": email,
                             "password": "Activity123!"})
    with db.get_connection() as conn:
        user = conn.execute("SELECT id, org_id FROM users WHERE email = ?", (email,)).fetchone()
    return user["org_id"], user["id"], email


def seed(org_id, tag):
    with db.get_connection() as conn:
        conn.execute("INSERT INTO contacts (org_id, name, email, source, created_at) "
                     "VALUES (?, ?, ?, 'form', ?)", (org_id, tag + " Lead", tag + "@x.test", ago(hours=2)))
        conn.execute("INSERT INTO contacts (org_id, name, email, created_at) VALUES (?, ?, ?, ?)",
                     (org_id, tag + " Old", tag + "old@x.test", ago(days=40)))
        conn.execute("INSERT INTO forms (org_id, name, slug) VALUES (?, ?, ?)",
                     (org_id, tag + " Enquiry", tag + "-enquiry-" + os.urandom(2).hex()))
        form_id = conn.execute("SELECT id FROM forms WHERE org_id = ?", (org_id,)).fetchone()["id"]
        conn.execute("INSERT INTO form_responses (org_id, form_id, answers, created_at) "
                     "VALUES (?, ?, '{}', ?)", (org_id, form_id, ago(hours=3)))
        bot_id = "bot-" + tag + os.urandom(2).hex()
        conn.execute("INSERT INTO bots (id, name, org_id) VALUES (?, ?, ?)",
                     (bot_id, tag + " Helper", org_id))
        for when in (ago(hours=1), ago()):
            conn.execute("INSERT INTO messages (bot_id, conversation_id, role, content, created_at) "
                         "VALUES (?, 'c1', 'user', 'hi', ?)", (bot_id, when))
        conn.execute("INSERT INTO deliverables (org_id, kind, title, status, job_id, created_at, "
                     "updated_at) VALUES (?, 'blog', ?, 'draft', 7, ?, ?)",
                     (org_id, tag + " Draft", ago(hours=4), ago(hours=4)))
        conn.execute("INSERT INTO deliverables (org_id, kind, title, status, created_at, updated_at) "
                     "VALUES (?, 'website', ?, 'published', ?, ?)",
                     (org_id, tag + " Home", ago(days=20), ago(hours=5)))
    return form_id, bot_id


def main():
    org_a, user_a, email_a = make_org("alpha")
    org_b, _user_b, _email_b = make_org("beta")
    form_a, bot_a = seed(org_a, "Alpha")
    seed(org_b, "Beta")

    feed = activity.feed(org_a, user_a)
    titles = [item["title"] for item in feed["items"]]
    check("a new contact is listed", "New contact: Alpha Lead" in titles, True)
    check("a contact older than the feed window is not", "New contact: Alpha Old" in titles, False)
    check("a form answer links to its answers",
          any(i["href"] == "#/app/forms/%s/responses" % form_a for i in feed["items"]), True)
    check("one conversation is one event, not one per message",
          sum(1 for i in feed["items"] if i["kind"] == "chat"), 1)
    check("an AI draft is ready to review", "Blog post ready to review: Alpha Draft" in titles, True)
    check("a published page is listed", "Web page published: Alpha Home" in titles, True)
    check("nothing from another client leaks in",
          any("Beta" in t for t in titles), False)
    check("newest first", [i["at"] for i in feed["items"]] ==
          sorted([i["at"] for i in feed["items"]], reverse=True), True)
    check("everything is unread before the bell is opened", feed["unread"], len(feed["items"]))

    activity.mark_seen(user_a)
    check("opening the bell clears the count", activity.feed(org_a, user_a)["unread"], 0)

    summary = activity.summary(org_a)
    check("this week's leads", summary["this_week"]["leads"], 1)
    check("this week's conversations", summary["this_week"]["conversations"], 1)
    check("last week is counted separately", summary["last_week"]["leads"], 0)

    # HTTP: the session decides the org, and the digest choice is the person's own.
    client = appmod.app.test_client()
    check("signed out is refused", client.get("/api/activity").status_code, 401)
    assert client.post("/api/auth/login", json={"email": email_a,
                                                 "password": "Activity123!"}).status_code == 200
    body = client.get("/api/activity?org_id=%s" % org_b).get_json()
    check("an org_id in the query is ignored",
          any("Beta" in i["title"] for i in body["items"]), False)
    check("turning the summary off is saved",
          client.put("/api/activity/digest", json={"enabled": False}).get_json(),
          {"weekly_digest": False})
    check("and read back", client.get("/api/activity").get_json()["weekly_digest"], False)
    check("a missing choice is refused", client.put("/api/activity/digest", json={}).status_code, 400)
    client.put("/api/activity/digest", json={"enabled": True})

    # Weekly summary: the first pass only starts the clock; a week later it sends once.
    sent = []
    original = (platform_mail.send, platform_mail.is_configured, platform_mail.client_configured)
    platform_mail.send = lambda to, subject, html, **kw: sent.append((to, subject))
    platform_mail.is_configured = lambda org_id=None: True
    platform_mail.client_configured = lambda org_id: False
    try:
        check("the first pass sends nothing", activity.send_digests(), 0)
        check("a second pass the same day sends nothing", activity.send_digests(), 0)
        with db.get_connection() as conn:
            conn.execute("UPDATE users SET digest_sent_at = ?", (ago(days=8),))
        activity.send_digests()
        check("a week later the person with activity gets one",
              sorted(to for to, _s in sent if to == email_a), [email_a])
        before = len(sent)
        activity.send_digests()
        check("and not twice", len(sent), before)
        with db.get_connection() as conn:
            conn.execute("UPDATE users SET digest_sent_at = ?, weekly_digest = 0", (ago(days=8),))
        before = len(sent)
        activity.send_digests()
        check("an opted-out person gets nothing", len(sent), before)
    finally:
        platform_mail.send, platform_mail.is_configured, platform_mail.client_configured = original

    # The console wires the same feed into the bell, the dashboard and the trend cards.
    js = open(os.path.join(ROOT, "admin", "admin.js"), encoding="utf-8").read()
    check("the bell marks the feed as read", "'/api/activity/seen'" in js, True)
    check("the bell carries the weekly summary choice", "'/api/activity/digest'" in js, True)
    check("the dashboard reads week-on-week counts", "'/api/activity/summary'" in js, True)
    check("the dashboard lists recent activity", "'Recent activity'" in js, True)
    html = open(os.path.join(ROOT, "admin", "index.html"), encoding="utf-8").read()
    check("the bell icon exists", 'id="i-bell"' in html, True)

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nACTIVITY OK - feed, unread, tenancy, trends, weekly summary")


if __name__ == "__main__":
    main()
