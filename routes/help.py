"""The "Ask an Ascend specialist" button: a client hands a task to the people who run the platform.

The request becomes an item in the agency's private bug tracker, tagged with the client,
so it is not lost in an inbox, and the agency owners get a best-effort email. Scope comes
from the signed session (``current_org()``); the topic is picked from a fixed list, so a
client can never write the tracker title. Five requests per client per day is plenty for
a person and stops a stuck button from flooding the tracker.
"""

import html
import logging
import datetime as _dt

from flask import Blueprint, jsonify, request, session

import bugs as bugs_service
from db import get_connection
from web_auth import current_org, is_owner_role, login_required

LOGGER = logging.getLogger(__name__)
bp = Blueprint("help", __name__)

TOPICS = {
    "domain": "Connect my domain",
    "email": "Set up email from my address",
    "website": "Help with my website",
    "chatbot": "Help with my chatbot",
    "social": "Connect my social accounts",
    "messages": "Set up my customer messages",
    "reviews": "Show my reviews",
    "ads": "Show my ad results",
    "other": "Something else",
}
DAILY_LIMIT = 5
TITLE_PREFIX = "Help request: "


def _requests_today(org_id):
    since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).strftime(
        "%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM bugs WHERE org_id = ? AND title LIKE ? "
            "AND created_at >= ?", (org_id, TITLE_PREFIX + "%", since)).fetchone()
    return int(row["n"] or 0)


def _notify_owners(org_name, topic_label, message, who):
    """Email every active agency owner. Never raises: the tracker item is the record."""
    try:
        import platform_mail

        if not platform_mail.is_configured(None):
            return
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT email, role FROM users WHERE email <> '' "
                "AND COALESCE(status, 'active') = 'active'").fetchall()
        body = ("<p><strong>%s</strong> asked for help: %s</p><p>%s</p>"
                "<p>From %s. It is in your bug tracker.</p>"
                % (html.escape(org_name or "A client"), html.escape(topic_label),
                   html.escape(message).replace("\n", "<br>") or "(no message)",
                   html.escape(who or "a team member")))
        for row in rows:
            if is_owner_role(row["role"]):
                platform_mail.send(row["email"], "Help request from %s" % (org_name or "a client"),
                                   body)
    except Exception as exc:          # mail is a courtesy, not the record
        LOGGER.warning("help request email failed: %s", exc)


@bp.route("/api/help/request", methods=["POST"])
@login_required
def help_request():
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first."}), 400
    data = request.get_json(silent=True) or {}
    topic = str(data.get("topic") or "other")
    if topic not in TOPICS:
        topic = "other"
    message = str(data.get("message") or "").strip()[:2000]
    if _requests_today(org) >= DAILY_LIMIT:
        return jsonify({"error": "You have sent a few requests today. An Ascend specialist will "
                                 "get back to you; you can send more tomorrow."}), 429
    with get_connection() as conn:
        org_row = conn.execute("SELECT name FROM orgs WHERE id = ?", (org,)).fetchone()
    org_name = org_row["name"] if org_row else ""
    who = "%s (%s)" % (session.get("name") or "", session.get("email") or "")
    try:
        bug = bugs_service.create_bug({
            "title": TITLE_PREFIX + TOPICS[topic],
            "description": (message or "No details given.") + "\n\nFrom: " + who.strip(),
            "org_id": org,
            "page": str(data.get("page") or "")[:300],
            "priority": "normal",
        }, session.get("user_id"))
    except bugs_service.BugError as exc:
        return jsonify({"error": str(exc)}), 400
    _notify_owners(org_name, TOPICS[topic], message, who.strip())
    return jsonify({"ok": True, "id": bug["id"] if bug else None}), 201


def register(app):
    app.register_blueprint(bp)
