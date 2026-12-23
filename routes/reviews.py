"""My customers > Reviews (#/app/reviews): reviews from every connected platform.

Scope comes from the signed session. Anyone in the workspace can read. A reply is public
on the platform, so posting one is client-admin only, needs live actions and is recorded
as an approval, the same as a reply on the client's Google listing.
"""

from flask import Blueprint, jsonify, request, session

import actions
import client_crm
import google_business
import reviews_hub
from web_auth import (CLIENT_ADMIN_ROLE, client_admin_required, current_org, is_owner,
                      login_required)

bp = Blueprint("reviews", __name__)


def _org():
    org = current_org()
    if org is None:
        return None, (jsonify({"error": "Pick a client in the workspace switcher first."}),
                      400)
    return org, None


def _fail(exc):
    if isinstance(exc, LookupError):
        return jsonify({"error": str(exc)}), 404
    return jsonify({"error": client_crm.public_error(exc, owner=is_owner())}), 400


def _google_here(org):
    """True when the client's Google listing is linked here: its reviews have a page."""
    try:
        return bool(google_business.get_listing(org))
    except Exception:
        return False


@bp.route("/api/reviews", methods=["GET"])
@login_required
def reviews_list():
    org, problem = _org()
    if problem:
        return problem
    google_here = _google_here(org)
    state = {"connected": client_crm.ready(org), "reviews": [], "next": "", "total": None,
             "pages": [], "error": "", "google_here": google_here,
             "live": not actions.is_dry_run(),
             "can_reply": bool(is_owner() or session.get("role") == CLIENT_ADMIN_ROLE)}
    if not state["connected"]:
        return jsonify(state)
    cursor = request.args.get("cursor") or ""
    try:
        state.update(reviews_hub.reviews(org, cursor, skip_google=google_here))
        if not cursor:
            state["pages"] = [page for page in reviews_hub.pages(org)
                              if not (google_here and page["platform"] == "GOOGLE")]
    except client_crm.CrmError as exc:
        state["connected"] = is_owner()
        state["error"] = client_crm.public_error(exc, owner=is_owner())
    return jsonify(state)


@bp.route("/api/reviews/<review_id>/reply", methods=["POST"])
@client_admin_required
def reviews_reply(review_id):
    org, problem = _org()
    if problem:
        return problem
    if actions.is_dry_run():
        message = ("Live actions are off, so nothing is posted. Turn on ALLOW_LIVE_ACTIONS "
                   "in Platform settings first." if is_owner() else
                   "Replying to reviews is switched off for this workspace right now. An "
                   "Ascend specialist can switch it on.")
        return jsonify({"error": message}), 409
    data = request.get_json(silent=True) or {}
    actor = session.get("email") or session.get("name") or "client"
    approval_id = actions.request_approval(
        "review_reply", "Reply publicly to a review",
        {"org_id": org, "review_id": str(review_id)[:80]}, None)
    actions.decide_approval(approval_id, "approved", actor,
                            "Approved by the person who pressed the button.")
    try:
        made = reviews_hub.reply(org, review_id, data.get("reply"))
    except (client_crm.CrmError, LookupError) as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "posted")
    return jsonify({"reply": made})


def register(app):
    app.register_blueprint(bp)
