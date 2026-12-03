"""The client's Google listing (Business Profile): connect, link, reviews, posts, details.

Scope always comes from the signed session (``current_org()``). Anyone in the workspace
may read; changing anything is client-admin only. A change that reaches Google is public,
so it needs live actions switched on, and the press of the button is recorded as the
approval (the same pattern as the BigQuery link). The agency's Google grant is offered to
the platform owner only: it can see every listing the agency manages.
"""

import time

from flask import Blueprint, jsonify, request, session

import actions
import analytics_oauth
import google_business as gb
from db import PLATFORM_ORG
from web_auth import client_admin_required, current_org, is_owner, login_required

bp = Blueprint("google_listing", __name__)


def _org():
    org = current_org()
    if org is None:
        return None, (jsonify({"error": "Pick a client in the workspace switcher first."}),
                      400)
    return org, None


def _fail(exc):
    if isinstance(exc, LookupError):
        return jsonify({"error": "That review was not found."}), 404
    return jsonify({"error": str(exc)}), 400


def _live_problem():
    if not actions.is_dry_run():
        return None
    if is_owner():
        message = ("Live actions are off, so nothing is sent to Google. Turn on "
                   "ALLOW_LIVE_ACTIONS in Platform settings first.")
    else:
        message = ("Changes to your Google listing are switched off for this workspace "
                   "right now. An Ascend specialist can switch them on.")
    return jsonify({"error": message}), 409


def _approve(tool, summary, args):
    """Record the click as an approved action and return its id."""
    actor = session.get("email") or session.get("name") or "client"
    approval_id = actions.request_approval(tool, summary, args, None)
    actions.decide_approval(approval_id, "approved", actor,
                            "Approved by the person who pressed the button.")
    return approval_id


@bp.route("/api/google-listing", methods=["GET"])
@login_required
def google_listing_state():
    org, problem = _org()
    if problem:
        return problem
    return jsonify({
        "connection": gb.connection_status(org, owner=is_owner()),
        "oauth_ready": analytics_oauth.configured(),
        "listing": gb.overview(org),
        "live": not actions.is_dry_run(),
        "nearby_ready": bool(gb.settings.get("GOOGLE_PLACES_API_KEY")),
    })


@bp.route("/api/google-listing/connect", methods=["POST"])
@client_admin_required
def google_listing_connect():
    """Start Google consent with the Business Profile permission added."""
    data = request.get_json(silent=True) or {}
    scope = "agency" if data.get("agency") else "client"
    if scope == "agency":
        if not is_owner():
            return jsonify({"error": "Only the platform owner can connect the agency "
                                     "Google account."}), 403
        org = PLATFORM_ORG
    else:
        org, problem = _org()
        if problem:
            return problem
    if not analytics_oauth.configured():
        return jsonify({"error": "Google sign-in is not set up for this platform yet. "
                                 "An Ascend specialist can set it up."}), 400
    state = analytics_oauth.new_state()
    session["ga4_oauth"] = {
        "state": state, "org_id": org, "connection_scope": scope, "external_id": "",
        "label": "", "source_id": None, "write": False, "bigquery": False,
        "business": True, "return_to": "google", "auto_setup": False,
        "created_at": time.time(),
    }
    try:
        url = analytics_oauth.authorization_url(state, business=True)
    except analytics_oauth.OAuthError as exc:
        session.pop("ga4_oauth", None)
        return jsonify({"error": str(exc)}), 400
    return jsonify({"auth_url": url})


@bp.route("/api/google-listing/locations", methods=["GET"])
@client_admin_required
def google_listing_locations():
    org, problem = _org()
    if problem:
        return problem
    try:
        found = gb.available_locations(org, owner=is_owner())
    except gb.BusinessError as exc:
        return _fail(exc)
    return jsonify({"locations": found})


@bp.route("/api/google-listing/link", methods=["POST"])
@client_admin_required
def google_listing_link():
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    try:
        gb.link_listing(org, data.get("account"), data.get("location"),
                        data.get("connection_id"), owner=is_owner())
    except (gb.BusinessError, TypeError, ValueError) as exc:
        return _fail(gb.BusinessError(str(exc)) if not isinstance(exc, gb.BusinessError)
                     else exc)
    warning = ""
    try:
        gb.sync(org)
    except gb.BusinessError as exc:
        warning = str(exc)
    return jsonify({"listing": gb.overview(org), "warning": warning})


@bp.route("/api/google-listing", methods=["DELETE"])
@client_admin_required
def google_listing_unlink():
    org, problem = _org()
    if problem:
        return problem
    return jsonify({"removed": gb.unlink_listing(org)})


@bp.route("/api/google-listing/sync", methods=["POST"])
@client_admin_required
def google_listing_sync():
    org, problem = _org()
    if problem:
        return problem
    try:
        result = gb.sync(org)
    except gb.BusinessError as exc:
        return _fail(exc)
    return jsonify({"result": result, "listing": gb.overview(org)})


@bp.route("/api/google-listing/reviews", methods=["GET"])
@login_required
def google_listing_reviews():
    org, problem = _org()
    if problem:
        return problem
    unanswered = request.args.get("unanswered") in ("1", "true")
    return jsonify({"reviews": gb.reviews(org, unanswered=unanswered)})


@bp.route("/api/google-listing/reviews/<int:review_id>/draft", methods=["POST"])
@client_admin_required
def google_listing_review_draft(review_id):
    """Save the person's own draft, or ask the AI for one when no text is given."""
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    import usage as usage_service

    try:
        if "text" in data:
            review = gb.save_draft(org, review_id, data.get("text"))
        else:
            review = gb.draft_reply(org, review_id)
    except usage_service.CreditExhausted:
        return jsonify({"error": "Reply suggestions are paused because this workspace "
                                 "has no credits left."}), 402
    except (gb.BusinessError, LookupError) as exc:
        return _fail(exc)
    return jsonify({"review": review})


@bp.route("/api/google-listing/reviews/<int:review_id>/reply", methods=["POST"])
@client_admin_required
def google_listing_review_reply(review_id):
    org, problem = _org()
    if problem:
        return problem
    live = _live_problem()
    if live:
        return live
    text = str((request.get_json(silent=True) or {}).get("text") or "")
    try:
        gb._review(org, review_id)
        gb._clean_text(text, gb.REPLY_LIMIT, "reply")
    except (gb.BusinessError, LookupError) as exc:
        return _fail(exc)
    approval_id = _approve("google_review_reply", "Reply to Google review #%d" % review_id,
                           {"org_id": org, "review_id": review_id, "text": text[:500]})
    try:
        review = gb.reply(org, review_id, text)
    except (gb.BusinessError, LookupError) as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "replied")
    return jsonify({"review": review})


@bp.route("/api/google-listing/posts", methods=["GET"])
@login_required
def google_listing_posts():
    org, problem = _org()
    if problem:
        return problem
    try:
        return jsonify({"posts": gb.posts(org)})
    except gb.BusinessError as exc:
        return _fail(exc)


@bp.route("/api/google-listing/posts", methods=["POST"])
@client_admin_required
def google_listing_create_post():
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    try:
        gb.require_listing(org)
        body = gb.build_post(data.get("summary"), data.get("button"), data.get("link"),
                             data.get("event_title"), data.get("start_date"),
                             data.get("end_date"), data.get("offer_code"))
    except gb.BusinessError as exc:
        return _fail(exc)
    live = _live_problem()
    if live:
        return live
    approval_id = _approve("google_post", "Publish a Google post",
                           {"org_id": org, "summary": body["summary"][:500]})
    try:
        post = gb.create_post(org, body)
    except gb.BusinessError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "published")
    return jsonify({"post": post})


@bp.route("/api/google-listing/details", methods=["POST"])
@client_admin_required
def google_listing_details():
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    try:
        gb.require_listing(org)
        body, mask = gb.build_update(
            description=data.get("description"), website=data.get("website"),
            phone=data.get("phone"), hours=data.get("hours"))
    except gb.BusinessError as exc:
        return _fail(exc)
    live = _live_problem()
    if live:
        return live
    approval_id = _approve("google_listing_update",
                           "Update the Google listing: %s" % ", ".join(mask),
                           {"org_id": org, "fields": mask})
    try:
        gb.update_details(org, body, mask)
    except gb.BusinessError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "updated")
    return jsonify({"listing": gb.overview(org)})


@bp.route("/api/google-listing/nearby", methods=["GET"])
@login_required
def google_listing_nearby():
    org, problem = _org()
    if problem:
        return problem
    try:
        return jsonify(gb.competitors(org, request.args.get("q") or ""))
    except gb.BusinessError as exc:
        return _fail(exc)


@bp.route("/api/google-listing/embed", methods=["GET"])
@login_required
def google_listing_embed():
    org, problem = _org()
    if problem:
        return problem
    try:
        return jsonify({"html": gb.map_embed(org)})
    except gb.BusinessError as exc:
        return _fail(exc)


def register(app):
    app.register_blueprint(bp)
