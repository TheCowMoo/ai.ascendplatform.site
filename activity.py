"""What happened in a client's workspace, in plain words.

One feed serves three surfaces: the bell in the console header, the dashboard's
"Recent activity" card and the weekly summary email. It is read from the tables that
already record each event (contacts, form answers, chatbot messages, deliverables,
analytics alerts), so there is no second copy of the truth to keep in step.

Every query is scoped by ``org_id``. The caller passes the org from the signed session
(``current_org()``); nothing here accepts an org from request input.
"""

import datetime as _dt
import html
import logging

from db import get_connection, now_str

LOGGER = logging.getLogger(__name__)

FEED_DAYS = 30          # the bell and dashboard look this far back
DIGEST_DAYS = 7         # one summary email per user per week
MAX_ITEMS = 50

KIND_PAGES = {
    "blog": "#/app/blogs",
    "funnel": "#/app/funnels",
    "email": "#/app/emails",
    "website": "#/app/sites",
}
KIND_NOUNS = {
    "blog": "Blog post",
    "funnel": "Offer page",
    "email": "Email",
    "website": "Web page",
    "proposal": "Proposal",
    "asset": "File",
}


def _utc_now():
    return _dt.datetime.now(_dt.timezone.utc)


def _stamp(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _since(days, now=None):
    return _stamp((now or _utc_now()) - _dt.timedelta(days=days))


def _item(kind, title, detail, href, at):
    return {"kind": kind, "title": str(title or "")[:160], "detail": str(detail or "")[:200],
            "href": href or "", "at": str(at or "")}


def events(org_id, since, until=None, limit=MAX_ITEMS):
    """Newest-first events for one client between ``since`` and ``until`` (UTC stamps)."""
    if org_id is None:
        return []
    until = until or "9999-12-31 23:59:59"
    out = []
    with get_connection() as conn:
        for row in conn.execute(
            "SELECT id, name, email, source, created_at FROM contacts "
            "WHERE org_id = ? AND created_at >= ? AND created_at < ? "
            "ORDER BY created_at DESC LIMIT ?", (org_id, since, until, limit)
        ).fetchall():
            who = row["name"] or row["email"] or "Someone"
            source = (row["source"] or "").strip()
            out.append(_item("lead", "New contact: %s" % who,
                             ("From %s" % source.replace("_", " ")) if source else "",
                             "#/app/contacts", row["created_at"]))

        for row in conn.execute(
            "SELECT r.id, r.form_id, r.created_at, f.name FROM form_responses r "
            "JOIN forms f ON f.id = r.form_id "
            "WHERE r.org_id = ? AND f.org_id = ? AND r.created_at >= ? AND r.created_at < ? "
            "ORDER BY r.created_at DESC LIMIT ?", (org_id, org_id, since, until, limit)
        ).fetchall():
            out.append(_item("form", "New answer to %s" % (row["name"] or "a form"), "",
                             "#/app/forms/%s/responses" % row["form_id"], row["created_at"]))

        for row in conn.execute(
            "SELECT m.bot_id, m.conversation_id, MIN(m.created_at) AS started, "
            "MAX(b.name) AS bot_name FROM messages m JOIN bots b ON b.id = m.bot_id "
            "WHERE b.org_id = ? GROUP BY m.bot_id, m.conversation_id "
            "HAVING MIN(m.created_at) >= ? AND MIN(m.created_at) < ? "
            "ORDER BY started DESC LIMIT ?", (org_id, since, until, limit)
        ).fetchall():
            out.append(_item("chat", "New chatbot conversation",
                             "With %s" % row["bot_name"] if row["bot_name"] else "",
                             "#/app/bot/%s/conversations" % row["bot_id"], row["started"]))

        for row in conn.execute(
            "SELECT id, kind, title, status, job_id, send_claimed_at, send_result, "
            "created_at, updated_at FROM deliverables "
            "WHERE org_id = ? AND (created_at >= ? OR updated_at >= ?) "
            "ORDER BY updated_at DESC LIMIT ?", (org_id, since, since, limit * 2)
        ).fetchall():
            noun = KIND_NOUNS.get(row["kind"], "Draft")
            page = KIND_PAGES.get(row["kind"], "#/app/library")
            title = row["title"] or "Untitled"
            created, updated = row["created_at"] or "", row["updated_at"] or ""
            if row["kind"] == "email" and row["send_claimed_at"] and since <= updated < until:
                if row["status"] == "published":
                    out.append(_item("sent", "Email sent: %s" % title,
                                     row["send_result"] or "", page, updated))
                elif row["status"] == "failed":
                    out.append(_item("problem", "Email did not send: %s" % title,
                                     row["send_result"] or "", page, updated))
                continue
            if row["status"] == "published" and since <= updated < until:
                out.append(_item("published", "%s published: %s" % (noun, title), "",
                                 page, updated))
            elif row["job_id"] and since <= created < until:
                out.append(_item("draft", "%s ready to review: %s" % (noun, title),
                                 "Written by your AI team", page, created))

        for row in conn.execute(
            "SELECT rating, reviewer, created_at FROM google_reviews "
            "WHERE org_id = ? AND created_at >= ? AND created_at < ? "
            "ORDER BY created_at DESC LIMIT ?", (org_id, since, until, limit)
        ).fetchall():
            stars = int(row["rating"] or 0)
            out.append(_item("review", "New %d-star Google review" % stars if stars
                             else "New Google review",
                             "From %s" % (row["reviewer"] or "a customer"),
                             "#/app/google", row["created_at"]))

        for row in conn.execute(
            "SELECT title, detail, created_at FROM analytics_alerts "
            "WHERE org_id = ? AND created_at >= ? AND created_at < ? "
            "ORDER BY created_at DESC LIMIT ?", (org_id, since, until, limit)
        ).fetchall():
            out.append(_item("alert", row["title"] or "Website traffic changed",
                             row["detail"] or "", "#/app/analytics", row["created_at"]))

    out.sort(key=lambda item: item["at"], reverse=True)
    return out[:limit]


def feed(org_id, user_id, limit=20, now=None):
    """The bell's payload: recent events, how many are new to this user, digest choice."""
    items = events(org_id, _since(FEED_DAYS, now), limit=max(1, min(int(limit or 20), MAX_ITEMS)))
    seen_at, digest = None, True
    if user_id is not None:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT notifications_seen_at, weekly_digest FROM users WHERE id = ?",
                (user_id,)).fetchone()
        if row:
            seen_at = row["notifications_seen_at"]
            digest = bool(row["weekly_digest"])
    unread = sum(1 for item in items if not seen_at or item["at"] > seen_at)
    for item in items:
        item["unread"] = bool(not seen_at or item["at"] > seen_at)
    return {"items": items, "unread": unread, "seen_at": seen_at, "weekly_digest": digest}


def mark_seen(user_id):
    stamp = now_str()
    with get_connection() as conn:
        conn.execute("UPDATE users SET notifications_seen_at = ? WHERE id = ?",
                     (stamp, user_id))
    return stamp


def set_digest(user_id, enabled):
    with get_connection() as conn:
        conn.execute("UPDATE users SET weekly_digest = ? WHERE id = ?",
                     (1 if enabled else 0, user_id))
    return bool(enabled)


SUMMARY_KINDS = (("lead", "leads"), ("form", "answers"), ("chat", "conversations"),
                 ("published", "published"))


def _count(items):
    counts = {name: 0 for _kind, name in SUMMARY_KINDS}
    names = dict(SUMMARY_KINDS)
    for item in items:
        if item["kind"] in names:
            counts[names[item["kind"]]] += 1
        elif item["kind"] == "sent":
            counts["published"] += 1
    return counts


def summary(org_id, now=None):
    """This week against the week before, for the dashboard's trend arrows."""
    now = now or _utc_now()
    this_start = _since(7, now)
    last_start = _since(14, now)
    current = _count(events(org_id, this_start, limit=10000))
    previous = _count(events(org_id, last_start, until=this_start, limit=10000))
    return {"this_week": current, "last_week": previous}


# ---------- Weekly summary email ----------

def _digest_html(org_name, counts, items, link):
    parts = []
    labels = (("leads", "new contacts"), ("answers", "form answers"),
              ("conversations", "chatbot conversations"),
              ("published", "things published or sent"))
    for key, label in labels:
        if counts.get(key):
            parts.append("<li><strong>%d</strong> %s</li>" % (counts[key], label))
    recent = "".join("<li>%s</li>" % html.escape(item["title"]) for item in items[:8])
    body = ("<p>Here is what happened for %s this week.</p><ul>%s</ul>"
            % (html.escape(org_name or "your business"), "".join(parts)))
    if recent:
        body += "<p><strong>Latest</strong></p><ul>%s</ul>" % recent
    if link:
        body += '<p><a href="%s">Open your workspace</a></p>' % html.escape(link, quote=True)
    body += ("<p style=\"color:#646b78;font-size:12px\">You get this summary once a week. "
             "Turn it off from the bell in your workspace.</p>")
    return body


def send_digests(now=None):
    """Send each opted-in client user a weekly summary. Safe to call every tick.

    A user's first pass only starts their clock, so a release never mails everybody at
    once. The claim is a conditional UPDATE, so two workers cannot both send.
    """
    import notifications
    import platform_mail
    import settings

    if not notifications.enabled():
        return 0
    now = now or _utc_now()
    cutoff = _since(DIGEST_DAYS, now)
    stamp = _stamp(now)
    sent = 0
    with get_connection() as conn:
        users = conn.execute(
            "SELECT u.id, u.email, u.org_id, u.digest_sent_at, o.name AS org_name "
            "FROM users u JOIN orgs o ON o.id = u.org_id "
            "WHERE u.role IN ('client_admin', 'member') AND u.status = 'active' "
            "AND u.weekly_digest = 1 AND u.email <> '' "
            "AND (u.digest_sent_at IS NULL OR u.digest_sent_at < ?)", (cutoff,)
        ).fetchall()
    base = (settings.get("PLATFORM_URL") or "").strip().rstrip("/")
    link = (base + "/admin/#/app/dashboard") if base else ""
    for user in users:
        with get_connection() as conn:
            claimed = conn.execute(
                "UPDATE users SET digest_sent_at = ? WHERE id = ? AND "
                "(digest_sent_at IS NULL OR digest_sent_at < ?)",
                (stamp, user["id"], cutoff)).rowcount
        if not claimed or user["digest_sent_at"] is None:
            continue            # someone else claimed it, or this only started the clock
        try:
            items = events(user["org_id"], cutoff, until=stamp, limit=200)
            counts = _count(items)
            if not any(counts.values()) and not items:
                continue        # a quiet week is not worth an email
            scope = user["org_id"] if platform_mail.client_configured(user["org_id"]) else None
            if not platform_mail.is_configured(scope):
                continue
            platform_mail.send(user["email"], "Your week at %s" % (user["org_name"] or "a glance"),
                               _digest_html(user["org_name"], counts, items, link),
                               org_id=scope)
            sent += 1
        except Exception as exc:     # one bad address must not stop the others
            LOGGER.warning("weekly summary to user %s failed: %s", user["id"], exc)
    return sent
