"""Versions to choose from (Studio canvas, content lists).

The AI can save two or three versions of a page, an email or a blog post. These routes
list a draft's versions and keep one. Scope comes from the signed session: another
client's draft is a 404, like every deliverable route. Keeping a version deletes the
others, so it is client-admin only, the same as deleting a draft.
"""

from flask import Blueprint, jsonify

import deliverables as deliverables_service
from web_auth import can_access_org, client_admin_required, login_required

bp = Blueprint("variants", __name__)


def _draft(deliverable_id):
    item = deliverables_service.get_deliverable(deliverable_id)
    if not item or not can_access_org(item.get("org_id")):
        return None
    return item


@bp.route("/api/deliverables/<int:deliverable_id>/variants", methods=["GET"])
@login_required
def list_draft_variants(deliverable_id):
    item = _draft(deliverable_id)
    if not item:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"variants": deliverables_service.variant_siblings(item)})


@bp.route("/api/deliverables/<int:deliverable_id>/keep", methods=["POST"])
@client_admin_required
def keep_draft_variant(deliverable_id):
    if not _draft(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    try:
        item = deliverables_service.keep_variant(deliverable_id)
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"deliverable": item})


def register(app):
    app.register_blueprint(bp)
