"""Scheduled email deliverables are sent once, on time, through the normal send path.

Run: .\\venv\\Scripts\\python.exe tests\\test_email_schedule.py

Pins: validation of send time and recipients, the atomic one-time claim, the job's
tenant check, the outcome mapping (sent / dry-run / failed), rescheduling releasing the
claim, and a vanished job being reported instead of re-sent.
"""

import asyncio
import datetime as dt
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="email-schedule-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ["NOTIFICATIONS_ENABLED"] = "0"

import db  # noqa: E402

db.init_db()

import deliverables  # noqa: E402
import email_schedule  # noqa: E402
import jobs  # noqa: E402
import orgs as orgs_service  # noqa: E402

FAILED = []
SUBMITTED = []
jobs.submit = lambda job_id: SUBMITTED.append(job_id)


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def raises(fn):
    try:
        fn()
    except deliverables.DeliverableError as exc:
        return str(exc)
    return None


ORG = orgs_service.create_org({"name": "Email Schedule Co"})["id"]
OTHER = orgs_service.create_org({"name": "Other Co"})["id"]
PAST = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)).strftime(
    "%Y-%m-%dT%H:%M:%SZ")
FUTURE = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime(
    "%Y-%m-%dT%H:%M:%SZ")


def scheduled(send_at=PAST, recipients="ana@example.com, ben@example.com", org=ORG):
    return deliverables.create_deliverable({
        "kind": "email", "title": "Holiday offer", "content": "<p>Hello</p>",
        "status": "scheduled", "send_at": send_at, "recipients": recipients,
    }, org_id=org)


def run_task(item, org=ORG):
    job_id = jobs.create_job("t", "p", None, "selector", email_schedule.TASK,
                             org_id=org, deliverable_id=item["id"])
    events = []
    result = asyncio.run(email_schedule.scheduled_email_task(
        jobs.get_job(job_id), lambda *a: events.append(a)))
    return result, deliverables.get_deliverable(item["id"])


def test_validation():
    check("a scheduled email needs a time",
          "send time" in (raises(lambda: scheduled(send_at="")) or ""), True)
    check("a scheduled email needs recipients",
          "recipient" in (raises(lambda: scheduled(recipients="")) or ""), True)
    check("a bad address is refused",
          "not an email address" in (raises(lambda: scheduled(recipients="nope")) or ""), True)
    check("more than 50 recipients is refused",
          "at most" in (raises(lambda: scheduled(
              recipients=",".join("u%d@example.com" % i for i in range(51)))) or ""), True)
    check("a bad time is refused",
          "send_at" in (raises(lambda: scheduled(send_at="next tuesday")) or ""), True)
    item = scheduled(send_at="2026-12-24T09:00:00+02:00",
                     recipients="ana@example.com; ANA@example.com\nben@example.com")
    check("an offset time is stored in UTC", item["send_at"], "2026-12-24 07:00:00")
    check("recipients are normalised and de-duplicated",
          item["recipients"], "ana@example.com, ben@example.com")
    check("the claim is not exposed", "send_claimed_at" in item, False)
    blog = deliverables.create_deliverable(
        {"kind": "blog", "title": "Post", "status": "scheduled"}, org_id=ORG)
    check("other kinds keep scheduled as a label", blog["status"], "scheduled")


def test_due_email_is_claimed_once():
    future = scheduled(send_at=FUTURE)
    item = scheduled()
    del SUBMITTED[:]
    first = email_schedule.run_due()
    check("the due email is queued", first >= 1, True)
    due_ids = [row["id"] for row in email_schedule.due()]
    check("it is no longer due after the claim", item["id"] in due_ids, False)
    check("a future email is not queued", future["id"] in due_ids, False)
    check("a second pass queues nothing new", email_schedule.run_due(), 0)
    check("a claim succeeds only once", email_schedule.claim(item["id"]), False)


def test_dry_run_goes_back_to_draft():
    item = scheduled()
    email_schedule.claim(item["id"])
    _result, after = run_task(item)
    check("dry-run returns the email to draft", after["status"], "draft")
    check("the result explains nothing was sent", "dry run" in after["send_result"], True)


def test_a_sent_email_is_published():
    from tools import mail

    item = scheduled()
    email_schedule.claim(item["id"])
    original = mail._build_send_email
    seen = {}

    def fake_builder(emit, job_id=None):
        async def send(to="", subject="", body=""):
            seen.update(to=to, subject=subject, body=body)
            return "Sent to %s" % to
        return send

    mail._build_send_email = fake_builder
    try:
        _result, after = run_task(item)
    finally:
        mail._build_send_email = original
    check("a sent email is published", after["status"], "published")
    check("it went to the stored recipients", seen.get("to"), item["recipients"])
    check("the title is the subject", seen.get("subject"), "Holiday offer")


def test_a_failed_send_is_marked_failed():
    from tools import mail

    item = scheduled()
    email_schedule.claim(item["id"])
    original = mail._build_send_email

    def failing_builder(emit, job_id=None):
        async def send(**kw):
            return "Sending failed (SMTPException: refused)"
        return send

    mail._build_send_email = failing_builder
    try:
        _result, after = run_task(item)
    finally:
        mail._build_send_email = original
    check("a failed send is marked failed", after["status"], "failed")
    check("the reason is kept", "refused" in after["send_result"], True)


def test_another_clients_job_cannot_send_it():
    item = scheduled()
    result, after = run_task(item, org=OTHER)
    check("a job for another client sends nothing", result, "failed: not found")
    check("the email stays scheduled", after["status"], "scheduled")


def test_rescheduling_releases_the_claim():
    item = scheduled()
    email_schedule.claim(item["id"])
    deliverables.update_deliverable(item["id"], {"send_at": FUTURE})
    with db.get_connection() as conn:
        claimed = conn.execute("SELECT send_claimed_at FROM deliverables WHERE id = ?",
                               (item["id"],)).fetchone()["send_claimed_at"]
    check("a new time releases the claim", claimed, None)


def test_a_vanished_send_is_reported_not_resent():
    item = scheduled()
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=7)).replace(tzinfo=None)
    with db.get_connection() as conn:
        conn.execute("UPDATE deliverables SET send_claimed_at = ? WHERE id = ?",
                     (old.strftime("%Y-%m-%d %H:%M:%S"), item["id"]))
    check("one stale send is failed", email_schedule.fail_stale() >= 1, True)
    after = deliverables.get_deliverable(item["id"])
    check("it is marked failed", after["status"], "failed")


if __name__ == "__main__":
    test_validation()
    test_due_email_is_claimed_once()
    test_dry_run_goes_back_to_draft()
    test_a_sent_email_is_published()
    test_a_failed_send_is_marked_failed()
    test_another_clients_job_cannot_send_it()
    test_rescheduling_releases_the_claim()
    test_a_vanished_send_is_reported_not_resent()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nEMAIL SCHEDULE OK - validated, claimed once, sent through the gate")
