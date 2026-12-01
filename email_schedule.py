"""Send scheduled email deliverables when they fall due.

An email deliverable with ``status = 'scheduled'``, a ``send_at`` in the past and a
recipient list is claimed once (an atomic ``UPDATE ... WHERE send_claimed_at IS NULL``),
then sent by a ``scheduled_email`` job through the same ``send_email`` tool an agent
uses. That keeps every existing rule: the client's own SMTP/GoHighLevel identity, the
approval gate, and dry-run unless the operator turned on live actions.

Outcome on the deliverable:

* sent      -> ``published``, ``send_result`` says to whom
* dry-run   -> back to ``draft``, ``send_result`` explains nothing was sent
* refused / failed -> ``failed``, ``send_result`` carries the reason

Rescheduling (a new time, new recipients, or setting ``scheduled`` again) releases the
claim, see ``deliverables._schedule_values``.
"""

import datetime as _dt

import jobs
from db import get_connection, now_str

TASK = "scheduled_email"
BATCH = 20
# A claim older than this whose job never reported back (a worker died mid-send) is
# reported as failed rather than silently re-sent: a duplicate email is worse than a
# visible failure the client can reschedule.
STALE_CLAIM_HOURS = 6


def _utc_now():
    return _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)


def _stamp(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def due(now=None, limit=BATCH):
    """Scheduled email rows whose time has come and that nobody has claimed."""
    cutoff = _stamp(now or _utc_now())
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, org_id, title FROM deliverables "
            "WHERE kind = 'email' AND status = 'scheduled' AND send_at IS NOT NULL "
            "AND send_at <= ? AND send_claimed_at IS NULL AND org_id IS NOT NULL "
            "ORDER BY send_at, id LIMIT ?",
            (cutoff, int(limit)),
        ).fetchall()
    return [{k: row[k] for k in row.keys()} for row in rows]


def claim(deliverable_id, now=None):
    """True for exactly one caller per scheduled send."""
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE deliverables SET send_claimed_at = ? "
            "WHERE id = ? AND status = 'scheduled' AND send_claimed_at IS NULL",
            (_stamp(now or _utc_now()), deliverable_id),
        )
        return (cur.rowcount or 0) == 1


def _finish(deliverable_id, status, result):
    with get_connection() as conn:
        conn.execute(
            "UPDATE deliverables SET status = ?, send_result = ?, updated_at = ? "
            "WHERE id = ?",
            (status, str(result or "")[:500], now_str(), deliverable_id),
        )


def fail_stale(now=None):
    """Mark sends whose job vanished as failed. Returns how many."""
    moment = now or _utc_now()
    cutoff = _stamp(moment - _dt.timedelta(hours=STALE_CLAIM_HOURS))
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id FROM deliverables WHERE kind = 'email' AND status = 'scheduled' "
            "AND send_claimed_at IS NOT NULL AND send_claimed_at <= ?",
            (cutoff,),
        ).fetchall()
    for row in rows:
        _finish(row["id"], "failed",
                "The send did not finish. Check the recipients and schedule it again.")
    return len(rows)


def run_due(now=None):
    """Claim and queue every due scheduled email. Returns how many were queued."""
    queued = 0
    for row in due(now):
        if not claim(row["id"], now):
            continue
        try:
            job_id = jobs.create_job(
                "Scheduled email: %s" % (row.get("title") or "untitled"),
                "Send scheduled email deliverable #%d" % row["id"],
                None, "selector", TASK,
                org_id=row["org_id"], deliverable_id=row["id"],
            )
            jobs.submit(job_id)
        except Exception as exc:
            _finish(row["id"], "failed", "Could not queue the send: %s" % exc)
            continue
        queued += 1
    try:
        fail_stale(now)
    except Exception:
        pass
    return queued


def _outcome(result):
    """(status, note) for what send_email reported."""
    text = str(result or "")
    if text.startswith("Sent"):
        return "published", text
    if text.startswith("[dry-run]"):
        return "draft", ("Not sent: live actions are off, so this was a dry run (%s). "
                         "Schedule it again once sending is enabled." % text)
    return "failed", text or "The email was not sent."


@jobs.task(TASK)
async def scheduled_email_task(job, emit):
    """Send one scheduled email deliverable (queued by ``run_due``)."""
    import deliverables
    from tools import mail

    deliverable_id = job.get("deliverable_id")
    item = deliverables.get_deliverable(deliverable_id) if deliverable_id else None
    # The job's org is the boundary: a deliverable from another client is never sent.
    if not item or item.get("org_id") != job.get("org_id") or item.get("kind") != "email":
        emit("email", "error", "The scheduled email was not found for this client.")
        return "failed: not found"
    if item.get("status") != "scheduled":
        emit("email", "system", "The email is no longer scheduled; nothing was sent.")
        return "skipped: no longer scheduled"

    send = mail._build_send_email(emit, job_id=job.get("id"))
    try:
        result = await send(to=item.get("recipients") or "",
                            subject=item.get("title") or "",
                            body=item.get("content") or "")
    except Exception as exc:
        result = "Sending failed (%s: %s)" % (type(exc).__name__, exc)
    status, note = _outcome(result)
    _finish(item["id"], status, note)
    emit("email", "system" if status != "failed" else "error", note)
    return note
