"""Social posts page (#/app/social): the AI's social calendar and scheduling.

Scope comes from the signed session. Anyone in the workspace can read the calendar;
planning, editing and approving are client-admin only, and scheduling (which publishes
at the chosen time) also needs live actions and is recorded as an approval. Only the
client's own scheduling connection is used; a client never sees the provider name.
"""

from flask import Blueprint, jsonify, request, session

import actions
import social_mockup
import social_planner as sp
from web_auth import client_admin_required, current_org, is_owner, login_required

bp = Blueprint("social", __name__)


def _org():
    org = current_org()
    if org is None:
        return None, (jsonify({"error": "Pick a client in the workspace switcher first."}),
                      400)
    return org, None


def _fail(exc):
    if isinstance(exc, LookupError):
        return jsonify({"error": "That post was not found."}), 404
    return jsonify({"error": sp.public_error(exc, owner=is_owner())}), 400


def _actor():
    return session.get("email") or session.get("name") or "client"


def _out(post):
    post = dict(post)
    if post.get("error"):
        post["error"] = sp.public_error(post["error"], owner=is_owner())
    if not is_owner():
        post.pop("ghl_post_id", None)
        post.pop("ghl_status", None)
    return post


def _ids(data):
    raw = data.get("ids")
    if raw is None and data.get("id") is not None:
        raw = [data.get("id")]
    out = []
    for value in raw or []:
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out


@bp.route("/api/social", methods=["GET"])
@login_required
def social_state():
    org, problem = _org()
    if problem:
        return problem
    connected = sp.ready(org)
    found, account_error = [], ""
    if connected:
        try:
            found = sp.accounts(org)
        except sp.SocialError as exc:
            account_error = sp.public_error(exc, owner=is_owner())
    _zone, zone_name = sp._zone(org)
    posts = [_out(p) for p in sp.calendar(org)]
    cards = sp.preview_cards(org, posts, found)
    for post in posts:
        post["preview"] = cards.get(post["id"], "")
    return jsonify({
        "connected": connected,
        "accounts": found,
        "account_error": account_error,
        "posts": posts,
        "mockup_css": social_mockup.CSS,
        "plans": sp.plans(org),
        "summary": sp.summary(org),
        "timezone": zone_name,
        "networks": [{"id": k, "label": v} for k, v in sp.NETWORKS.items()],
        "live": not actions.is_dry_run(),
    })


@bp.route("/api/social/posts", methods=["POST"])
@client_admin_required
def social_create():
    org, problem = _org()
    if problem:
        return problem
    try:
        post = sp.create_post(org, request.get_json(silent=True) or {},
                              session.get("user_id"))
    except sp.SocialError as exc:
        return _fail(exc)
    return jsonify({"post": _out(post)})


@bp.route("/api/social/posts/<int:post_id>", methods=["PUT"])
@client_admin_required
def social_update(post_id):
    org, problem = _org()
    if problem:
        return problem
    try:
        post = sp.update_post(org, post_id, request.get_json(silent=True) or {})
    except (sp.SocialError, LookupError) as exc:
        return _fail(exc)
    if post.get("plan_id"):
        from tools.social import show_plan

        show_plan(org, post["plan_id"])  # keep Studio's preview of the plan current
    return jsonify({"post": _out(post)})


@bp.route("/api/social/posts/<int:post_id>", methods=["DELETE"])
@client_admin_required
def social_delete(post_id):
    org, problem = _org()
    if problem:
        return problem
    try:
        sp.delete_post(org, post_id)
    except (sp.SocialError, LookupError) as exc:
        return _fail(exc)
    return jsonify({"deleted": post_id})


@bp.route("/api/social/approve", methods=["POST"])
@client_admin_required
def social_approve():
    org, problem = _org()
    if problem:
        return problem
    try:
        done = sp.approve(org, _ids(request.get_json(silent=True) or {}), _actor())
    except (sp.SocialError, LookupError) as exc:
        return _fail(exc)
    return jsonify({"approved": done})


@bp.route("/api/social/posts/<int:post_id>/keep", methods=["POST"])
@client_admin_required
def social_keep_version(post_id):
    """Keep this version of a post; the other unscheduled versions are deleted."""
    org, problem = _org()
    if problem:
        return problem
    try:
        post = sp.keep_variant(org, post_id)
    except (sp.SocialError, LookupError) as exc:
        return _fail(exc)
    if post.get("plan_id"):
        from tools.social import show_plan

        show_plan(org, post["plan_id"])
    return jsonify({"post": _out(post)})


@bp.route("/api/social/schedule", methods=["POST"])
@client_admin_required
def social_schedule():
    """Approve and schedule posts in one click; each post is sent separately."""
    org, problem = _org()
    if problem:
        return problem
    if actions.is_dry_run():
        message = ("Live actions are off, so nothing is scheduled. Turn on "
                   "ALLOW_LIVE_ACTIONS in Platform settings first." if is_owner() else
                   "Scheduling posts is switched off for this workspace right now. An "
                   "Ascend specialist can switch it on.")
        return jsonify({"error": message}), 409
    ids = _ids(request.get_json(silent=True) or {})
    if not ids:
        return jsonify({"error": "Pick at least one post to schedule."}), 400
    for post_id in ids:
        if not sp.get_post(org, post_id):
            return jsonify({"error": "That post was not found."}), 404
    approval_id = actions.request_approval(
        "social_schedule", "Schedule %d social post(s)" % len(ids), {"org_id": org,
                                                                     "post_ids": ids}, None)
    actions.decide_approval(approval_id, "approved", _actor(),
                            "Approved by the person who pressed the button.")
    try:
        sp.approve(org, ids, _actor())
        results = sp.schedule(org, ids, _actor())
    except sp.SocialError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    ok = sum(1 for r in results if r["ok"])
    actions.set_result(approval_id, "scheduled %d of %d" % (ok, len(results)))
    for item in results:
        if item.get("error"):
            item["error"] = sp.public_error(item["error"], owner=is_owner())
    return jsonify({"results": results, "scheduled": ok})


@bp.route("/api/social/posts/<int:post_id>/cancel", methods=["POST"])
@client_admin_required
def social_cancel(post_id):
    org, problem = _org()
    if problem:
        return problem
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are off, so the schedule cannot be changed."
                        if is_owner() else "Scheduling posts is switched off for this "
                        "workspace right now. An Ascend specialist can switch it on."}), 409
    if not sp.get_post(org, post_id):
        return jsonify({"error": "That post was not found."}), 404
    approval_id = actions.request_approval("social_cancel", "Cancel social post #%d"
                                           % post_id, {"org_id": org, "post_id": post_id},
                                           None)
    actions.decide_approval(approval_id, "approved", _actor(),
                            "Approved by the person who pressed the button.")
    try:
        post = sp.cancel(org, post_id)
    except (sp.SocialError, LookupError) as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "cancelled")
    return jsonify({"post": _out(post)})


@bp.route("/api/social/sync", methods=["POST"])
@login_required
def social_sync():
    org, problem = _org()
    if problem:
        return problem
    try:
        result = sp.sync(org)
    except sp.SocialError as exc:
        return _fail(exc)
    return jsonify({"updated": result["updated"],
                    "posts": [_out(p) for p in sp.calendar(org)]})


def register(app):
    app.register_blueprint(bp)
