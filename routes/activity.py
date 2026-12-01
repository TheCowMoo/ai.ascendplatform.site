"""The activity feed behind the console bell and the dashboard's trends.

Scope comes from the signed session (``current_org()``); the operator sees the feed of
whichever client they are acting as and an empty one otherwise. The read/unread mark and
the weekly-summary choice belong to the signed-in person, never to a request field.
"""

from flask import Blueprint, jsonify, request, session

import activity
from web_auth import current_org, login_required

bp = Blueprint("activity", __name__)


@bp.route("/api/activity", methods=["GET"])
@login_required
def activity_feed():
    org = current_org()
    try:
        limit = int(request.args.get("limit") or 20)
    except ValueError:
        limit = 20
    if org is None:
        return jsonify({"items": [], "unread": 0, "seen_at": None, "weekly_digest": False})
    return jsonify(activity.feed(org, session.get("user_id"), limit=limit))


@bp.route("/api/activity/seen", methods=["POST"])
@login_required
def activity_seen():
    return jsonify({"seen_at": activity.mark_seen(session.get("user_id"))})


@bp.route("/api/activity/digest", methods=["PUT"])
@login_required
def activity_digest():
    data = request.get_json(silent=True) or {}
    if "enabled" not in data:
        return jsonify({"error": "Say whether the weekly summary should be on or off."}), 400
    enabled = activity.set_digest(session.get("user_id"), bool(data.get("enabled")))
    return jsonify({"weekly_digest": enabled})


@bp.route("/api/activity/summary", methods=["GET"])
@login_required
def activity_summary():
    org = current_org()
    if org is None:
        return jsonify({"this_week": {}, "last_week": {}})
    return jsonify(activity.summary(org))


def register(app):
    app.register_blueprint(bp)
