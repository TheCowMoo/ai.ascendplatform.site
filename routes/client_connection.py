"""Platform > Clients > one client > Settings: what the GoHighLevel card can choose from.

Owner only. The card's two pickers (the follow-up workflow and the booking calendar) are
filled from the client's own sub-account, and the card shows the latest follow-ups so a
failure is seen by the agency rather than by a lead who never got a text.
"""

from flask import Blueprint, jsonify

import actions
import booking
import client_crm
import lead_followup
import orgs as orgs_service
from web_auth import owner_required

bp = Blueprint("client_connection", __name__)


@bp.route("/api/orgs/<int:org_id>/connection", methods=["GET"])
@owner_required
def client_connection(org_id):
    if not orgs_service.get_org(org_id):
        return jsonify({"error": "Not found"}), 404
    state = {"connected": client_crm.ready(org_id), "live": not actions.is_dry_run(),
             "workflows": [], "workflows_error": "", "calendars": [],
             "calendars_error": "", "followups": lead_followup.recent(org_id),
             "appointments": booking.upcoming(org_id, limit=5)}
    if not state["connected"]:
        return jsonify(state)
    try:
        state["workflows"] = lead_followup.workflows(org_id)
    except client_crm.CrmError as exc:
        state["workflows_error"] = str(exc)
    try:
        state["calendars"] = booking.calendars(org_id)
    except client_crm.CrmError as exc:
        state["calendars_error"] = str(exc)
    return jsonify(state)


def register(app):
    app.register_blueprint(bp)
