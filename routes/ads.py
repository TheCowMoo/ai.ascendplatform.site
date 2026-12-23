"""Home > Ads (#/app/ads): what the client's ads did, read-only.

Scope comes from the signed session; anyone in the workspace can read. A client never
sees the provider's name, only whether their ad accounts are connected.
"""

from flask import Blueprint, jsonify, request

import ad_results
import client_crm
from web_auth import current_org, is_owner, login_required

bp = Blueprint("ads", __name__)


@bp.route("/api/ads", methods=["GET"])
@login_required
def ads_results():
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first."}), 400
    try:
        days = int(request.args.get("days") or 28)
    except (TypeError, ValueError):
        days = 28
    state = {"connected": client_crm.ready(org), "periods": list(ad_results.PERIODS),
             "error": "", "results": None}
    if not state["connected"]:
        return jsonify(state)
    try:
        found = dict(ad_results.results(org, days))
    except client_crm.CrmError as exc:
        state["connected"] = is_owner()
        state["error"] = client_crm.public_error(exc, owner=is_owner())
        return jsonify(state)
    errors = found.pop("errors")
    if found["unavailable"]:
        state["connected"] = is_owner()
        state["error"] = client_crm.public_error(errors[0], owner=is_owner())
    elif is_owner():
        found["notes"] = errors      # which networks did not answer, for the agency only
    state["results"] = found
    return jsonify(state)


def register(app):
    app.register_blueprint(bp)
