"""Alt text and description suggestions for the Media upload form.

Same guard and tenant rule as the upload itself (``POST /api/media``): a client admin,
acting in their own workspace from the signed session. Nothing is stored; the console
fills the two fields and the person saves them with the normal upload.
"""

from flask import Blueprint, jsonify, request

import media_describe
from web_auth import client_admin_required, current_org

bp = Blueprint("media_ai", __name__)


@bp.route("/api/media/suggest-text", methods=["POST"])
@client_admin_required
def media_suggest_text():
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first."}), 400
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "Choose an image first."}), 400
    data = upload.read(media_describe.MAX_INPUT_BYTES + 1)
    import usage as usage_service

    try:
        result = media_describe.suggest(
            data, upload.mimetype or "", upload.filename or "", org_id=org)
    except media_describe.DescribeError as exc:
        return jsonify({"error": str(exc)}), 400
    except usage_service.CreditExhausted:
        return jsonify({
            "error": "Suggestions are paused because this workspace has no credits left.",
            "alt": media_describe.from_filename(upload.filename or ""),
        }), 402
    return jsonify(result)


def register(app):
    app.register_blueprint(bp)
