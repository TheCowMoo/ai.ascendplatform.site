"""My customers > Messages (#/app/messages) and the chatbot's booked appointments.

Scope comes from the signed session. Anyone in the workspace can read; sending a message
is client-admin only, needs live actions (a text costs money and reaches a member of the
public) and is recorded as an approval. A client never sees the provider's name.
"""

from flask import Blueprint, jsonify, request, session

import actions
import booking
import client_crm
import customer_messages as cm
from web_auth import (CLIENT_ADMIN_ROLE, client_admin_required, current_org, is_owner,
                      login_required)

bp = Blueprint("customers", __name__)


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


def _actor():
    return session.get("email") or session.get("name") or "client"


def _live_problem():
    if not actions.is_dry_run():
        return None
    message = ("Live actions are off, so nothing is sent. Turn on ALLOW_LIVE_ACTIONS in "
               "Platform settings first." if is_owner() else
               "Sending messages is switched off for this workspace right now. An Ascend "
               "specialist can switch it on.")
    return jsonify({"error": message}), 409


def _can_send():
    return bool(is_owner() or session.get("role") == CLIENT_ADMIN_ROLE)


@bp.route("/api/customer-messages", methods=["GET"])
@login_required
def customer_messages_list():
    org, problem = _org()
    if problem:
        return problem
    state = {"connected": cm.enabled(org), "conversations": [], "error": "",
             "live": not actions.is_dry_run(), "can_send": _can_send(),
             "channels": [{"id": key, "label": value[0]}
                          for key, value in cm.CHANNELS.items()]}
    if state["connected"]:
        try:
            state["conversations"] = cm.conversations(org, request.args.get("q") or "")
        except client_crm.CrmError as exc:
            # A token without the scope is "not connected" to a client, and a reason to
            # the agency.
            state["connected"] = is_owner()
            state["error"] = client_crm.public_error(exc, owner=is_owner())
    return jsonify(state)


@bp.route("/api/customer-messages/<conversation_id>", methods=["GET"])
@login_required
def customer_messages_thread(conversation_id):
    org, problem = _org()
    if problem:
        return problem
    try:
        return jsonify(cm.thread(org, conversation_id))
    except (client_crm.CrmError, LookupError) as exc:
        return _fail(exc)


def _send(org, summary, args, send):
    approval_id = actions.request_approval("customer_message", summary, args, None)
    actions.decide_approval(approval_id, "approved", _actor(),
                            "Approved by the person who pressed the button.")
    try:
        sent = send()
    except (client_crm.CrmError, LookupError) as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return _fail(exc)
    actions.set_result(approval_id, "sent")
    return jsonify({"sent": True, "conversation_id": sent["conversation_id"]})


@bp.route("/api/customer-messages/<conversation_id>/reply", methods=["POST"])
@client_admin_required
def customer_messages_reply(conversation_id):
    org, problem = _org()
    if problem:
        return problem
    blocked = _live_problem()
    if blocked:
        return blocked
    data = request.get_json(silent=True) or {}
    return _send(org, "Reply to a customer message",
                 {"org_id": org, "conversation_id": str(conversation_id)[:80],
                  "channel": str(data.get("channel") or "sms")[:20]},
                 lambda: cm.reply(org, conversation_id, data.get("channel"),
                                  data.get("message")))


@bp.route("/api/customer-messages/send", methods=["POST"])
@client_admin_required
def customer_messages_send():
    org, problem = _org()
    if problem:
        return problem
    blocked = _live_problem()
    if blocked:
        return blocked
    data = request.get_json(silent=True) or {}
    try:
        contact_id = int(data.get("contact_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Choose who to message."}), 400
    return _send(org, "Send a message to a customer",
                 {"org_id": org, "contact_id": contact_id,
                  "channel": str(data.get("channel") or "sms")[:20]},
                 lambda: cm.send_to_contact(org, contact_id, data.get("channel"),
                                            data.get("message")))


@bp.route("/api/appointments", methods=["GET"])
@login_required
def appointments_list():
    """What the website chatbot booked for this workspace."""
    org, problem = _org()
    if problem:
        return problem
    return jsonify({"appointments": booking.upcoming(org),
                    "booking_on": booking.ready(org)})


def register(app):
    app.register_blueprint(bp)
