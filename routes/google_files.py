"""Google Drive and Google Photos for the Media page.

Client-admin only. Both halves of the scope come from the signed session: the client
from ``current_org()`` and the person from ``user_id``. A connection is personal, so a
colleague's connection, picks and previews are a 404 like another client's.

The Drive picker runs on its own small page (``/google/drive-picker``) because it must
load Google's script, which the console's ``script-src 'self'`` policy rightly refuses.
"""

import secrets
import time

from flask import Blueprint, Response, current_app, jsonify, redirect, request, session

import analytics_oauth
import google_files as service
import media_library
from web_auth import _session_account, client_admin_required, current_org, is_owner

bp = Blueprint("google_files", __name__)

PICKER_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://apis.google.com; "
    "connect-src 'self' https://apis.google.com https://www.googleapis.com; "
    "frame-src https://docs.google.com https://drive.google.com "
    "https://accounts.google.com; "
    "img-src 'self' data: https://*.gstatic.com https://*.googleusercontent.com "
    "https://*.google.com; "
    "style-src 'self' 'unsafe-inline' https://www.gstatic.com; "
    "font-src https://fonts.gstatic.com; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

PICKER_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Choose files from Google Drive</title>
  <link rel="stylesheet" href="/admin/admin.css" />
</head>
<body>
  <main class="google-picker-page">
    <p id="status" role="status">Opening Google Drive&hellip;</p>
    <p><a href="/admin/#/app/media">Back to Media</a></p>
  </main>
  <script src="/admin/google-picker.js"></script>
  <script src="https://apis.google.com/js/api.js"></script>
</body>
</html>
"""


def _scope():
    """(org, user) for this request, or an error when no client is chosen."""
    org = current_org()
    if org is None:
        raise service.GoogleFilesError("Pick a client in the workspace switcher first.")
    return org, session.get("user_id")


@bp.errorhandler(service.GoogleFilesError)
def _google_error(exc):
    if isinstance(exc, service.NotFound):
        return jsonify({"error": str(exc)}), 404
    return jsonify({"error": str(exc),
                    "reconnect": isinstance(exc, service.ReconnectNeeded)}), 400


def _notice(kind, message):
    session["google_files_notice"] = {"kind": kind, "message": str(message)[:500]}
    return redirect("/admin/#/app/media")


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------
@bp.route("/api/google/status", methods=["GET"])
@client_admin_required
def google_files_status():
    org, user = _scope()
    out = {"services": [service.service_status(org, user, name)
                        for name in service.SERVICES],
           "notice": session.pop("google_files_notice", None)}
    if is_owner():
        # Setting names help the operator and mean nothing to a client.
        out["missing"] = service.missing_config(service.DRIVE)
    return jsonify(out)


@bp.route("/api/google/oauth/start", methods=["POST"])
@client_admin_required
def google_files_connect():
    org, user = _scope()
    name = (request.get_json(silent=True) or {}).get("service")
    state = analytics_oauth.new_state()
    url = service.authorization_url(name, state)
    session["google_files_oauth"] = {"state": state, "org_id": org, "user_id": user,
                                     "service": name, "created_at": time.time()}
    return jsonify({"auth_url": url})


@bp.route("/api/google/oauth/callback", methods=["GET"])
def google_files_callback():
    """Google's browser redirect. Never returns or logs a token."""
    user, error = _session_account()
    if error:
        return redirect("/admin/#/login")
    pending = session.pop("google_files_oauth", None)
    supplied = request.args.get("state") or ""
    if (not pending or not supplied
            or not secrets.compare_digest(supplied.encode(), pending["state"].encode())):
        return _notice("error", "That Google sign-in could not be matched. Try again.")
    if time.time() - pending["created_at"] > service.STATE_TTL:
        return _notice("error", "The Google sign-in expired. Try again.")
    if (user["id"] != pending["user_id"] or current_org() != pending["org_id"]
            or not (is_owner() or user["role"] == "client_admin")):
        return _notice("error", "That client is not available in this session.")
    if request.args.get("error") or not request.args.get("code"):
        return _notice("error", "Google access was cancelled.")
    try:
        status = service.complete(pending["org_id"], pending["user_id"],
                                  pending["service"], request.args["code"])
    except service.GoogleFilesError as exc:
        return _notice("error", exc)
    except Exception:
        # Only the type: a traceback here could carry the code or a token.
        current_app.logger.error("Google files callback failed for org %s",
                                 pending["org_id"])
        return _notice("error", "Google could not be connected. Try again.")
    return _notice("ok", "%s is connected." % status["label"])


@bp.route("/api/google/<name>/disconnect", methods=["POST"])
@client_admin_required
def google_files_disconnect(name):
    org, user = _scope()
    return jsonify({"ok": True, "revoked": service.disconnect(org, user, name)})


# ---------------------------------------------------------------------------
# Picking
# ---------------------------------------------------------------------------
@bp.route("/api/google/photos/session", methods=["POST"])
@client_admin_required
def google_photos_start():
    return jsonify(service.start_photos(*_scope())), 201


@bp.route("/api/google/photos/session", methods=["GET"])
@client_admin_required
def google_photos_poll():
    result = service.poll_photos(*_scope())
    if "items" in result:
        result["items"] = [service.item_out(item) for item in result["items"]]
    return jsonify(result)


@bp.route("/api/google/photos/items/<int:item_id>/thumb", methods=["GET"])
@client_admin_required
def google_photos_thumb(item_id):
    org, user = _scope()
    data, mime = service.photo_thumb(org, user, item_id)
    return Response(data, mimetype=mime, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@bp.route("/google/drive-picker", methods=["GET"])
@client_admin_required
def google_drive_picker_page():
    return Response(PICKER_PAGE, mimetype="text/html", headers={
        "Content-Security-Policy": PICKER_CSP, "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        # Google checks the browser key against the origin of this page.
        "Referrer-Policy": "strict-origin-when-cross-origin"})


@bp.route("/api/google/drive/picker", methods=["GET"])
@client_admin_required
def google_drive_picker():
    return jsonify(service.drive_picker(*_scope()))


@bp.route("/api/google/drive/files", methods=["POST"])
@client_admin_required
def google_drive_pick():
    org, user = _scope()
    found, errors = service.pick_drive(
        org, user, (request.get_json(silent=True) or {}).get("file_ids"))
    return jsonify({"items": [service.item_out(item) for item in found],
                    "errors": errors})


@bp.route("/api/google/<name>/items", methods=["GET"])
@client_admin_required
def google_files_items(name):
    org, user = _scope()
    return jsonify({"items": [service.item_out(item)
                              for item in service.items(org, user, name)]})


@bp.route("/api/google/<name>/items", methods=["DELETE"])
@client_admin_required
def google_files_discard(name):
    org, user = _scope()
    service.discard(org, user, name)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Saving
# ---------------------------------------------------------------------------
@bp.route("/api/google/<name>/import", methods=["POST"])
@client_admin_required
def google_files_import(name):
    """Save confirmed picks: ``{"items": [{"id", "alt_text", "description"}]}``.

    Each file succeeds or fails on its own, so one bad file does not lose the rest.
    """
    org, user = _scope()
    rows = (request.get_json(silent=True) or {}).get("items")
    if not isinstance(rows, list) or not rows or len(rows) > service.MAX_BATCH:
        return jsonify({"error": "Send between 1 and %d files." % service.MAX_BATCH}), 400
    base = request.host_url.rstrip("/")
    results = []
    for row in rows:
        row = row if isinstance(row, dict) else {}
        try:
            item_id = int(row.get("id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Each file needs its id."}), 400
        try:
            media = service.import_item(org, user, item_id, row.get("alt_text"),
                                        row.get("description"), service=name)
            results.append({"id": item_id, "media": media_library.out(media, base)})
        except service.ReconnectNeeded:
            raise
        except (service.GoogleFilesError, media_library.MediaError) as exc:
            results.append({"id": item_id, "error": str(exc)})
    return jsonify({"results": results})


def register(app):
    app.register_blueprint(bp)
