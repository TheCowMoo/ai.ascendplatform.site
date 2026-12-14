"""Google Drive and Google Photos: connect an account, pick files, save them to Media.

A connection belongs to one person, in one client, for one service. It is separate from
the Analytics grant (``analytics_oauth``): its own table, scopes and callback. Both
scopes are the narrow ones, so the app only ever sees what the person picked:

* Drive uses ``drive.file`` with the Google Picker in the browser.
* Photos uses the Photos Picker API: create a session, the person picks in Google's own
  page, list the picked items, download them, delete the session.

Tokens are Fernet-encrypted at rest and never logged. The single token that leaves the
server is the short-lived Drive one the browser Picker needs, and only after checking
that it carries no other permission.

Every file goes through ``media_library.create_media``, so an import obeys the same
type, size, alt text and description rules as an upload.
"""

import base64
import datetime
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request

import analytics_oauth
import media_describe
import media_library
import settings
from db import PLATFORM_ORG, get_connection, now_str

log = logging.getLogger(__name__)

REVOKE_URL = "https://oauth2.googleapis.com/revoke"
PHOTOS_API = "https://photospicker.googleapis.com/v1"
DRIVE_API = "https://www.googleapis.com/drive/v3"
CALLBACK_PATH = "/api/google/oauth/callback"
STATE_TTL = analytics_oauth.STATE_TTL

DRIVE, PHOTOS = "drive", "photos"
SERVICES = {
    DRIVE: {"label": "Google Drive",
            "scope": "https://www.googleapis.com/auth/drive.file"},
    PHOTOS: {"label": "Google Photos",
             "scope": "https://www.googleapis.com/auth/photospicker.mediaitems.readonly"},
}
IDENTITY_SCOPES = frozenset({
    "openid", "email", "https://www.googleapis.com/auth/userinfo.email"})

# Google-native files have no bytes of their own; they are exported as PDF.
EXPORT_TYPES = {
    "application/vnd.google-apps.document": "Google Doc",
    "application/vnd.google-apps.spreadsheet": "Google Sheet",
    "application/vnd.google-apps.presentation": "Google Slides",
}
MEDIA_TYPES = frozenset({
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "video/mp4", "video/webm", "application/pdf"})

MAX_PICKS = 50           # one Photos session
MAX_BATCH = 20           # one Drive pick or one import request
LINK_MAX_AGE = 50 * 60   # Google expires a Photos download address after 60 minutes
PHOTO_SIDE = 4096
THUMB_MAX = 3_000_000
TIMEOUT = 20
DOWNLOAD_TIMEOUT = 60

# Where a bearer token may be sent, including after a redirect.
_GOOGLE_HOSTS = ("googleapis.com", "googleusercontent.com", "google.com",
                 "googlevideo.com")


class GoogleFilesError(Exception):
    """A problem the person can act on; the message is safe to show."""


class NotFound(GoogleFilesError):
    """Not this person's item, or no such item. Routes answer 404 either way."""


class ReconnectNeeded(GoogleFilesError):
    """Google no longer accepts the stored grant."""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _google_host(url):
    parts = urllib.parse.urlparse(str(url or ""))
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(
        host == name or host.endswith("." + name) for name in _GOOGLE_HOSTS)


class _GoogleRedirects(urllib.request.HTTPRedirectHandler):
    """urllib resends Authorization on a redirect, so never follow one off Google."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _google_host(newurl):
            raise GoogleFilesError("Google sent an unexpected download address.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_GoogleRedirects)


def _open(method, url, data=None, headers=None, timeout=TIMEOUT):
    """One HTTP exchange: a response with ``status``, ``headers`` and ``read``.

    Tests replace this. Error statuses are returned, not raised.
    """
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        return _opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        return exc


def _call(method, url, payload=None, form=False, token="", timeout=TIMEOUT):
    if not _google_host(url):
        raise GoogleFilesError("Google sent an unexpected address.")
    headers, data = {}, None
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        if form:
            data = urllib.parse.urlencode(payload).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
    try:
        return _open(method, url, data=data, headers=headers, timeout=timeout)
    except (OSError, ValueError):
        raise GoogleFilesError("Google could not be reached. Try again in a minute.")


def _close(response):
    try:
        response.close()
    except Exception:
        pass


def _body(response, limit=5_000_000):
    """Parsed JSON, or ``{}``. Never raises: an error page is not JSON."""
    try:
        parsed = json.loads(response.read(limit).decode("utf-8", "replace") or "{}")
    except (OSError, ValueError):
        return {}
    finally:
        _close(response)
    return parsed if isinstance(parsed, dict) else {}


def _reason(body):
    """Google's machine-readable error code. Its prose is never repeated."""
    error = (body or {}).get("error")
    if isinstance(error, str):
        return error[:80]
    if isinstance(error, dict):
        for item in error.get("errors") or error.get("details") or []:
            if isinstance(item, dict) and item.get("reason"):
                return str(item["reason"])[:80]
        return str(error.get("status") or "")[:80]
    return ""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _setting(key):
    return (settings.get(key) or "").strip()


def _credentials():
    """(client id, secret): the separate client when one is set, else Analytics'."""
    own = _setting("GOOGLE_OAUTH_CLIENT_ID")
    if own:
        return own, _setting("GOOGLE_OAUTH_CLIENT_SECRET")
    return _setting("GA4_OAUTH_CLIENT_ID"), _setting("GA4_OAUTH_CLIENT_SECRET")


def redirect_uri():
    """The exact URI to register in Google Cloud. Empty when the base is unknown."""
    explicit = _setting("GOOGLE_OAUTH_REDIRECT_URI")
    if explicit:
        return explicit
    base = media_library.public_base()
    host = urllib.parse.urlparse(base).hostname or ""
    if host in ("", "localhost", "127.0.0.1", "::1") and not _setting("PLATFORM_URL"):
        return ""
    return base + CALLBACK_PATH


def missing_config(service=None):
    client_id, secret = _credentials()
    prefix = "GOOGLE_OAUTH" if _setting("GOOGLE_OAUTH_CLIENT_ID") else "GA4_OAUTH"
    missing = []
    if not client_id:
        missing.append(prefix + "_CLIENT_ID")
    if not secret:
        missing.append(prefix + "_CLIENT_SECRET")
    if not redirect_uri():
        missing.append("PLATFORM_URL")
    if service == DRIVE:
        if not _setting("GOOGLE_PICKER_API_KEY"):
            missing.append("GOOGLE_PICKER_API_KEY")
        if not _setting("GOOGLE_PICKER_APP_ID").isdigit():
            missing.append("GOOGLE_PICKER_APP_ID")
    return missing


def _check_service(service):
    if service not in SERVICES:
        raise GoogleFilesError("Choose Google Drive or Google Photos.")
    return service


# ---------------------------------------------------------------------------
# Connecting
# ---------------------------------------------------------------------------
def authorization_url(service, state):
    _check_service(service)
    if missing_config(service):
        raise GoogleFilesError("%s is not set up on this platform yet."
                               % SERVICES[service]["label"])
    return analytics_oauth.AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": _credentials()[0],
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "%s openid email" % SERVICES[service]["scope"],
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "select_account consent",
        "state": state,
    })


def _token_request(payload):
    client_id, secret = _credentials()
    response = _call("POST", analytics_oauth.TOKEN_URL, dict(
        payload, client_id=client_id, client_secret=secret), form=True)
    body = _body(response)
    if response.status >= 400 or not body.get("access_token"):
        reason = _reason(body)
        log.warning("Google token request failed: %s %s", response.status, reason)
        # unauthorized_client: the token was issued to another OAuth client, which is
        # what happens to old connections after GOOGLE_OAUTH_CLIENT_ID changes.
        if reason in ("invalid_grant", "unauthorized_client"):
            raise ReconnectNeeded("Google access has expired or was removed. "
                                  "Connect the account again.")
        raise GoogleFilesError("Google did not accept the sign-in. Try again.")
    return body


def _email_from_id_token(id_token):
    """The address in Google's ID token.

    It came straight from Google's token endpoint over TLS, so checking the signature
    adds nothing; the audience check still catches a token meant for another client.
    """
    try:
        payload = str(id_token).split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return ""
    if not isinstance(claims, dict) or claims.get("aud") != _credentials()[0]:
        return ""
    return str(claims.get("email") or "").strip().lower()[:320]


def _encrypt(value):
    try:
        return analytics_oauth._encrypt(value)
    except analytics_oauth.OAuthError as exc:
        raise GoogleFilesError(str(exc))


def _decrypt(value):
    try:
        return analytics_oauth._decrypt(value)
    except analytics_oauth.OAuthError as exc:
        raise ReconnectNeeded(str(exc))


def complete(org_id, user_id, service, code):
    """Exchange the code and save the connection. Returns its public status."""
    _check_service(service)
    tokens = _token_request({"grant_type": "authorization_code", "code": code,
                             "redirect_uri": redirect_uri()})
    scopes = str(tokens.get("scope") or "").split()
    if SERVICES[service]["scope"] not in scopes:
        raise GoogleFilesError("The %s box was not ticked on Google's page. Connect "
                               "again and tick it." % SERVICES[service]["label"])
    email = _email_from_id_token(tokens.get("id_token"))
    old = connection(org_id, user_id, service)
    refresh = str(tokens.get("refresh_token") or "")
    if refresh:
        encrypted = _encrypt(refresh)
    elif old and email and old["account_email"] == email and not old["needs_reconnect"]:
        # Google may omit it on a repeat consent. The stored one is only the right one
        # when it belongs to the same account.
        encrypted = old["refresh_token_enc"]
    else:
        raise GoogleFilesError("Google did not grant lasting access. Remove this app at "
                               "myaccount.google.com/permissions, then connect again.")
    if old and old["account_email"] != email:
        # A different account: the old picks and session are not this account's.
        disconnect(org_id, user_id, service)
        old = None
    # The access token from this exchange can carry every scope the account ever gave
    # this app (include_granted_scopes). It is dropped; _access_token() asks for a
    # narrow one when it is first needed.
    values = (email, " ".join(scopes), encrypted, now_str())
    with get_connection() as conn:
        if old:
            conn.execute(
                "UPDATE google_connections SET account_email = ?, scopes = ?, "
                "refresh_token_enc = ?, updated_at = ?, access_token_enc = '', "
                "expires_at = NULL, needs_reconnect = 0 WHERE id = ?",
                values + (old["id"],))
        else:
            conn.execute(
                "INSERT INTO google_connections (account_email, scopes, "
                "refresh_token_enc, updated_at, org_id, user_id, service) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                values + (org_id, user_id, service))
    return service_status(org_id, user_id, service)


def _rows(sql, params=()):
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [{key: row[key] for key in row.keys()} for row in rows]


def connection(org_id, user_id, service):
    """This person's connection row (tokens still encrypted), or None."""
    rows = _rows("SELECT * FROM google_connections WHERE org_id = ? AND user_id = ? "
                 "AND service = ?", (org_id, user_id, service))
    return rows[0] if rows else None


def _require(org_id, user_id, service):
    row = connection(org_id, user_id, _check_service(service))
    if not row:
        raise GoogleFilesError("Connect %s first." % SERVICES[service]["label"])
    if row["needs_reconnect"]:
        raise ReconnectNeeded("Connect %s again: Google access has expired or was "
                              "removed." % SERVICES[service]["label"])
    return row


def service_status(org_id, user_id, service):
    row = connection(org_id, user_id, service)
    return {
        "service": service,
        "label": SERVICES[service]["label"],
        "configured": not missing_config(service),
        "connected": bool(row),
        "account_email": row["account_email"] if row else "",
        "needs_reconnect": bool(row and row["needs_reconnect"]),
        "connected_at": row["created_at"] if row else None,
        "waiting": len(items(org_id, user_id, service)) if row else 0,
        "picking": bool(row and row["picker_session_id"]),
    }


def _set_connection(connection_id, **fields):
    fields["updated_at"] = now_str()
    with get_connection() as conn:
        conn.execute("UPDATE google_connections SET %s WHERE id = ?"
                     % ", ".join("%s = ?" % key for key in fields),
                     tuple(fields.values()) + (connection_id,))


def _age(stamp):
    """Seconds since a stored UTC timestamp; a huge number when it is unreadable."""
    try:
        then = datetime.datetime.strptime(str(stamp)[:19], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return 10 ** 9
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    return (now - then).total_seconds()


def _access_token(row, force=False):
    """A short-lived token, asking Google to limit it to this service's scope."""
    if not force and row["access_token_enc"] and _age(row["expires_at"]) < -300:
        return _decrypt(row["access_token_enc"])
    scope = SERVICES[row["service"]]["scope"]
    try:
        tokens = _token_request({
            "grant_type": "refresh_token", "scope": scope,
            "refresh_token": _decrypt(row["refresh_token_enc"])})
    except ReconnectNeeded:
        _set_connection(row["id"], needs_reconnect=1, access_token_enc="",
                        expires_at=None)
        raise
    granted = set(str(tokens.get("scope") or scope).split())
    row["extra_scopes"] = granted - IDENTITY_SCOPES - {scope}
    row["access_token_enc"] = _encrypt(tokens["access_token"])
    row["expires_at"] = analytics_oauth._expires_at(tokens.get("expires_in"))
    _set_connection(row["id"], access_token_enc=row["access_token_enc"],
                    expires_at=row["expires_at"])
    return tokens["access_token"]


def _api(row, method, url, payload=None, timeout=TIMEOUT):
    """An authorised call. A 401 gets one fresh token before it counts as a failure."""
    response = _call(method, url, payload, token=_access_token(row), timeout=timeout)
    if response.status == 401:
        _close(response)
        response = _call(method, url, payload, token=_access_token(row, force=True),
                         timeout=timeout)
    return response


def _failure(response, body, what):
    reason = _reason(body)
    log.warning("Google %s failed: %s %s", what, response.status, reason)
    if response.status == 429 or "ratelimit" in reason.lower():
        return GoogleFilesError("Google is busy right now. Try again in a minute.")
    if reason in ("SERVICE_DISABLED", "accessNotConfigured"):
        return GoogleFilesError("This Google service is not switched on for this "
                                "platform yet.")
    return GoogleFilesError("Google could not complete that (%s). Try again."
                            % response.status)


# ---------------------------------------------------------------------------
# Disconnecting
# ---------------------------------------------------------------------------
def _grant_is_shared(row):
    """True when revoking at Google could cut off something else.

    Google revokes the whole grant between one account and one Cloud project, not one
    scope. The Analytics grant may be the same account (its address is not recorded),
    so any sign of it keeps the remote grant alive.
    """
    if not row["account_email"] or _rows(
            "SELECT id FROM google_connections WHERE id <> ? AND "
            "(account_email = ? OR account_email = '')",
            (row["id"], row["account_email"])):
        return True
    ours = IDENTITY_SCOPES | {service["scope"] for service in SERVICES.values()}
    if set(row["scopes"].split()) - ours:
        return True
    if _credentials()[0] != _setting("GA4_OAUTH_CLIENT_ID"):
        return False
    import user_service

    user = user_service.get_user(row["user_id"])
    if user and user["is_owner"]:
        # An operator connects Analytics for many clients, perhaps with this account.
        return bool(_rows("SELECT id FROM oauth_connections LIMIT 1"))
    return bool(_rows("SELECT id FROM oauth_connections WHERE org_id IN (?, ?)",
                      (row["org_id"], PLATFORM_ORG)))


def _drop_waiting(org_id, user_id, service):
    with get_connection() as conn:
        conn.execute("DELETE FROM google_picked_files WHERE org_id = ? AND user_id = ? "
                     "AND service = ? AND media_id IS NULL", (org_id, user_id, service))


def disconnect(org_id, user_id, service):
    """Forget the connection; imported media stays. Returns whether Google revoked it."""
    row = connection(org_id, user_id, _check_service(service))
    if not row:
        raise NotFound("That account is not connected.")
    if service == PHOTOS:
        _close_session(row)
    revoked = False
    if not _grant_is_shared(row):
        try:
            response = _call("POST", REVOKE_URL,
                             {"token": _decrypt(row["refresh_token_enc"])}, form=True,
                             timeout=10)
            body = _body(response)
            # invalid_token: the person already removed the app at Google.
            revoked = response.status < 400 or _reason(body) == "invalid_token"
        except GoogleFilesError:
            pass
        if not revoked:
            log.warning("Google access was not revoked for connection %s", row["id"])
    _drop_waiting(org_id, user_id, service)
    with get_connection() as conn:
        conn.execute("DELETE FROM google_connections WHERE id = ?", (row["id"],))
    return revoked


def forget(org_id=None, user_id=None):
    """Drop the connections and picks of a person or a client that is going away."""
    column, value = ("user_id", user_id) if user_id is not None else ("org_id", org_id)
    for row in _rows("SELECT * FROM google_connections WHERE %s = ?" % column, (value,)):
        disconnect(row["org_id"], row["user_id"], row["service"])
    if org_id is not None:
        with get_connection() as conn:
            conn.execute("DELETE FROM google_picked_files WHERE org_id = ?", (org_id,))


# ---------------------------------------------------------------------------
# Picked items
# ---------------------------------------------------------------------------
_ITEM_SQL = ("SELECT p.*, m.id AS saved_id FROM google_picked_files p "
             "LEFT JOIN media m ON m.id = p.media_id AND m.org_id = p.org_id "
             "WHERE p.org_id = ? AND p.user_id = ?")


def items(org_id, user_id, service):
    """This person's picks that are not in Media yet."""
    return _rows(_ITEM_SQL + " AND p.service = ? AND p.media_id IS NULL ORDER BY p.id",
                 (org_id, user_id, _check_service(service)))


def get_item(org_id, user_id, item_id, service=None):
    rows = _rows(_ITEM_SQL + " AND p.id = ?", (org_id, user_id, item_id))
    if not rows or (service and rows[0]["service"] != service):
        raise NotFound("That file is not in your picked files.")
    return rows[0]


def imported(org_id, service):
    """Files from this service in this client's Media, whoever added them."""
    return _rows("SELECT p.*, m.id AS saved_id FROM google_picked_files p "
                 "JOIN media m ON m.id = p.media_id AND m.org_id = p.org_id "
                 "WHERE p.org_id = ? AND p.service = ? ORDER BY p.updated_at DESC, "
                 "p.id DESC", (org_id, _check_service(service)))


def _remember(org_id, user_id, service, external_id, **fields):
    fields["updated_at"] = now_str()
    key = (org_id, user_id, service, external_id)
    with get_connection() as conn:
        found = conn.execute(
            "SELECT id, media_id FROM google_picked_files WHERE org_id = ? AND "
            "user_id = ? AND service = ? AND external_id = ?", key).fetchone()
        if not found:
            return conn.execute(
                "INSERT INTO google_picked_files (%s, org_id, user_id, service, "
                "external_id) VALUES (%s)"
                % (", ".join(fields), ", ".join("?" * (len(fields) + 4))),
                tuple(fields.values()) + key).lastrowid
        if found["media_id"] and not conn.execute(
                "SELECT id FROM media WHERE id = ? AND org_id = ?",
                (found["media_id"], org_id)).fetchone():
            # It was imported once and then deleted from Media: picking it again counts.
            fields["media_id"] = None
        conn.execute("UPDATE google_picked_files SET %s WHERE id = ?"
                     % ", ".join("%s = ?" % name for name in fields),
                     tuple(fields.values()) + (found["id"],))
        return found["id"]


def _number(value, limit=2_000_000_000):
    """A count from Google, which sends 64-bit numbers as strings."""
    try:
        return max(0, min(int(value or 0), limit))
    except (TypeError, ValueError):
        return 0


def _kind(mime):
    if mime in EXPORT_TYPES or mime == "application/pdf":
        return "document"
    return mime.split("/", 1)[0] if mime in MEDIA_TYPES else ""


def blocked_reason(item):
    """Why this file cannot become Media, or ``""``. Checked before downloading."""
    if not _kind(item["mime"]):
        return ("This file type is not supported. Use PNG, JPEG, WebP, GIF, MP4, WebM, "
                "PDF, or a Google Doc, Sheet or Slides file.")
    if item["bytes"] > media_library.max_bytes() and item["mime"] not in EXPORT_TYPES:
        return ("This file is larger than the %.1f MB limit."
                % (media_library.max_bytes() / 1_000_000.0))
    if not item["source_ready"]:
        return "Google is still processing this video. Try again in a few minutes."
    return ""


def _file_name(item):
    name = item["name"] or "Google file"
    if item["mime"] in EXPORT_TYPES and not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name


def draft(item):
    """Suggested alt text and description. The person edits and confirms them."""
    alt = media_describe.from_filename(item["name"])
    what = {"image": "Photo", "video": "Video"}.get(_kind(item["mime"]), "Document")
    line = "%s from %s" % (EXPORT_TYPES.get(item["mime"], what),
                           SERVICES[item["service"]]["label"])
    try:
        when = datetime.datetime.strptime(item["taken_at"][:10], "%Y-%m-%d")
        line += ", %s %d %s" % ("taken" if item["service"] == PHOTOS else "last changed",
                                when.day, when.strftime("%B %Y"))
    except ValueError:
        pass
    return {"alt_text": alt, "description": (alt + ". " if alt else "") + line + "."}


def item_out(item):
    """One picked file for the console: no Google ids, addresses or tokens."""
    out = {"id": item["id"], "service": item["service"], "name": _file_name(item),
           "kind": _kind(item["mime"]), "bytes": item["bytes"],
           "width": item["width"], "height": item["height"],
           "blocked": blocked_reason(item), "media_id": item["saved_id"],
           "thumb": ("/api/google/photos/items/%d/thumb" % item["id"]
                     if item["service"] == PHOTOS and item["source_url"] else "")}
    out.update(draft(item))
    return out


def discard(org_id, user_id, service):
    """Forget what was picked but not saved, and close the Photos session."""
    row = connection(org_id, user_id, _check_service(service))
    if row and service == PHOTOS:
        _close_session(row)
    _drop_waiting(org_id, user_id, service)


# ---------------------------------------------------------------------------
# Google Photos
# ---------------------------------------------------------------------------
def _seconds(value, default, low, high):
    """A protobuf duration such as ``"3.5s"`` as clamped seconds."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(value or ""))
    return max(low, min(float(match.group(1)) if match else default, high))


def _polling(body):
    config = body.get("pollingConfig") or {}
    return {"poll_seconds": _seconds(config.get("pollInterval"), 5, 2, 30),
            "timeout_seconds": _seconds(config.get("timeoutIn"), 1800, 0, 3600)}


def _session_url(session_id):
    return "%s/sessions/%s" % (PHOTOS_API, urllib.parse.quote(session_id, safe=""))


def _close_session(row):
    """Delete the picking session at Google. Best effort: Google expires it anyway."""
    if not row["picker_session_id"]:
        return
    try:
        _close(_api(row, "DELETE", _session_url(row["picker_session_id"])))
    except GoogleFilesError:
        log.warning("Google Photos session was not deleted for connection %s", row["id"])
    row["picker_session_id"] = ""
    _set_connection(row["id"], picker_session_id="")


def start_photos(org_id, user_id):
    """Open a picking session and return the Google page to send the person to."""
    _require(org_id, user_id, PHOTOS)
    discard(org_id, user_id, PHOTOS)
    row = _require(org_id, user_id, PHOTOS)
    response = _api(row, "POST", PHOTOS_API + "/sessions",
                    {"pickingConfig": {"maxItemCount": str(MAX_PICKS)}})
    body = _body(response)
    if response.status >= 400:
        if _reason(body) == "FAILED_PRECONDITION":
            raise GoogleFilesError("This Google account has no Google Photos library.")
        raise _failure(response, body, "Photos session")
    uri = str(body.get("pickerUri") or "")
    if not body.get("id") or not _google_host(uri):
        raise GoogleFilesError("Google did not open a photo picker. Try again.")
    _set_connection(row["id"], picker_session_id=str(body["id"]))
    return dict(_polling(body), picker_uri=uri.rstrip("/") + "/autoclose")


def poll_photos(org_id, user_id):
    """``none``, ``waiting``, ``expired`` or ``ready`` with the picked items."""
    row = _require(org_id, user_id, PHOTOS)
    if not row["picker_session_id"]:
        return {"state": "none"}
    response = _api(row, "GET", _session_url(row["picker_session_id"]))
    body = _body(response)
    if response.status in (400, 404):
        _set_connection(row["id"], picker_session_id="")
        return {"state": "expired"}
    if response.status >= 400:
        raise _failure(response, body, "Photos session check")
    if not body.get("mediaItemsSet"):
        return dict(_polling(body), state="waiting")
    ids = _list_photos(row)
    return {"state": "ready",
            "items": [get_item(org_id, user_id, item_id) for item_id in ids]}


def _list_photos(row):
    """Save what was picked, with fresh download addresses. Returns the item ids."""
    ids, page = [], ""
    while len(ids) < MAX_PICKS:
        query = {"sessionId": row["picker_session_id"], "pageSize": "100"}
        if page:
            query["pageToken"] = page
        response = _api(row, "GET", PHOTOS_API + "/mediaItems?"
                        + urllib.parse.urlencode(query))
        body = _body(response)
        if response.status >= 400:
            raise _failure(response, body, "Photos list")
        for item in body.get("mediaItems") or []:
            media = item.get("mediaFile") or {}
            if not item.get("id") or not _google_host(media.get("baseUrl")):
                continue
            meta = media.get("mediaFileMetadata") or {}
            video = item.get("type") == "VIDEO"
            ready = (not video or (meta.get("videoMetadata") or {}).get(
                "processingStatus") == "READY")
            # Google delivers any video as MP4 (=dv) and any photo in a web format when a
            # size is given, so a phone's MOV or HEIC is fine. Media still sniffs the bytes.
            mime = str(media.get("mimeType") or "").lower()
            if video:
                mime = "video/mp4"
            elif mime not in MEDIA_TYPES:
                mime = "image/jpeg"
            ids.append(_remember(
                row["org_id"], row["user_id"], PHOTOS, str(item["id"]),
                name=str(media.get("filename") or "")[:200],
                mime=mime,
                width=_number(meta.get("width")) or None,
                height=_number(meta.get("height")) or None,
                taken_at=str(item.get("createTime") or "")[:40],
                source_url=media["baseUrl"], source_ready=1 if ready else 0,
                source_at=now_str()))
        page = body.get("nextPageToken") or ""
        if not page:
            break
    return ids


def _photo_source(row, item):
    """The item with a download address young enough to use."""
    if item["source_ready"] and _age(item["source_at"]) < LINK_MAX_AGE:
        return item
    if row["picker_session_id"]:
        _list_photos(row)
        item = get_item(row["org_id"], row["user_id"], item["id"])
    if _age(item["source_at"]) >= LINK_MAX_AGE:
        raise GoogleFilesError("Google's link to this photo has expired. Pick it again.")
    return item


def _photo_url(item):
    """Google requires a size: the original for a GIF, bounded otherwise."""
    if _kind(item["mime"]) == "video":
        return item["source_url"] + "=dv"
    if item["mime"] == "image/gif":
        return item["source_url"] + "=d"
    return "%s=w%d-h%d" % (item["source_url"],
                           min(item["width"] or PHOTO_SIDE, PHOTO_SIDE),
                           min(item["height"] or PHOTO_SIDE, PHOTO_SIDE))


def photo_thumb(org_id, user_id, item_id):
    """``(bytes, mime)`` for the review list. The browser never gets Google's address."""
    item = get_item(org_id, user_id, item_id, PHOTOS)
    row = _require(org_id, user_id, PHOTOS)
    item = _photo_source(row, item)
    response = _api(row, "GET", item["source_url"] + "=w320-h320")
    mime = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    try:
        data = response.read(THUMB_MAX + 1)
    except OSError:
        raise GoogleFilesError("The preview could not be loaded.")
    finally:
        _close(response)
    if (response.status != 200 or len(data) > THUMB_MAX
            or mime not in ("image/jpeg", "image/png", "image/webp", "image/gif")):
        raise GoogleFilesError("The preview could not be loaded.")
    return data, mime


# ---------------------------------------------------------------------------
# Google Drive
# ---------------------------------------------------------------------------
def drive_picker(org_id, user_id):
    """What the browser Picker needs. The only place a token leaves the server."""
    row = _require(org_id, user_id, DRIVE)
    if missing_config(DRIVE):
        raise GoogleFilesError("Google Drive is not set up on this platform yet.")
    token = _access_token(row, force=True)
    if row["extra_scopes"]:
        log.warning("Drive picker refused for connection %s: the token also carries "
                    "other scopes. Set GOOGLE_OAUTH_CLIENT_ID to a separate client.",
                    row["id"])
        raise GoogleFilesError(
            "This Google account has also given the platform other permissions, so the "
            "Drive file picker stays closed to protect them. Use another Google account, "
            "or ask your Ascend specialist to set up a separate Google sign-in for Drive.")
    return {"access_token": token, "developer_key": _setting("GOOGLE_PICKER_API_KEY"),
            "app_id": _setting("GOOGLE_PICKER_APP_ID"), "max_items": MAX_BATCH}


def _drive_metadata(row, file_id):
    response = _api(row, "GET", "%s/files/%s?%s" % (
        DRIVE_API, urllib.parse.quote(file_id, safe=""), urllib.parse.urlencode({
            "fields": "id,name,mimeType,size,modifiedTime,trashed,"
                      "imageMediaMetadata(width,height),capabilities(canDownload)",
            "supportsAllDrives": "true"})))
    body = _body(response)
    if response.status == 404:
        raise GoogleFilesError("Google Drive does not share that file with this app. "
                               "Pick it again.")
    if response.status >= 400:
        raise _failure(response, body, "Drive file lookup")
    if body.get("trashed"):
        raise GoogleFilesError("That file is in the Google Drive bin.")
    if (body.get("capabilities") or {}).get("canDownload") is False:
        raise GoogleFilesError("The owner of that file does not allow downloads.")
    size = body.get("imageMediaMetadata") or {}
    return dict(name=str(body.get("name") or "")[:200],
                mime=str(body.get("mimeType") or "").lower()[:200],
                bytes=_number(body.get("size")),
                width=_number(size.get("width")) or None,
                height=_number(size.get("height")) or None,
                taken_at=str(body.get("modifiedTime") or "")[:40])


def pick_drive(org_id, user_id, file_ids):
    """Record the files chosen in the Picker. Returns ``(items, errors)``."""
    row = _require(org_id, user_id, DRIVE)
    if not isinstance(file_ids, list) or not file_ids:
        raise GoogleFilesError("Choose at least one file.")
    if len(file_ids) > MAX_BATCH:
        raise GoogleFilesError("Choose up to %d files at a time." % MAX_BATCH)
    file_ids = list(dict.fromkeys(str(value) for value in file_ids))
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{5,200}", value) for value in file_ids):
        raise GoogleFilesError("That is not a Google Drive file.")
    found, errors = [], []
    for file_id in file_ids:
        try:
            item_id = _remember(org_id, user_id, DRIVE, file_id,
                                **_drive_metadata(row, file_id))
            found.append(get_item(org_id, user_id, item_id))
        except ReconnectNeeded:
            raise
        except GoogleFilesError as exc:
            errors.append(str(exc))
    return found, errors


def _drive_url(item):
    base = "%s/files/%s" % (DRIVE_API, urllib.parse.quote(item["external_id"], safe=""))
    if item["mime"] in EXPORT_TYPES:
        return base + "/export?mimeType=application%2Fpdf"
    return base + "?alt=media&supportsAllDrives=true"


# ---------------------------------------------------------------------------
# Saving into Media
# ---------------------------------------------------------------------------
class _Download:
    """A Google response shaped like an upload: a filename and a stream.

    A dropped connection reads as a normal end of file, so the length is checked: a
    half-downloaded photo must not be saved as a whole one.
    """

    def __init__(self, response, filename):
        self.stream = self
        self.filename = filename
        self._response = response
        self._expected = response.headers.get("Content-Length")
        self._total = 0

    def read(self, size):
        try:
            chunk = self._response.read(size)
        except Exception:  # OSError, or http.client.IncompleteRead
            raise GoogleFilesError("The download from Google was interrupted. Try again.")
        self._total += len(chunk)
        if not chunk and self._expected and int(self._expected) != self._total:
            raise GoogleFilesError("The download from Google was interrupted. Try again.")
        return chunk


def import_item(org_id, user_id, item_id, alt_text, description, service=None):
    """Download one picked file into this client's Media. Returns the media row.

    Importing the same pick twice returns the media that is already there.
    """
    item = get_item(org_id, user_id, item_id, service)
    if item["saved_id"]:
        return media_library.get_media(item["saved_id"], org_id)
    # Before the download: a missing alt text should not cost a 50 MB transfer.
    media_library._clean_text(alt_text, "Alt text", media_library.MAX_ALT)
    media_library._clean_text(description, "Description", media_library.MAX_DESCRIPTION)
    row = _require(org_id, user_id, item["service"])
    if item["service"] == PHOTOS:
        item = _photo_source(row, item)
        url = _photo_url(item)
    else:
        item.update(_drive_metadata(row, item["external_id"]))
        url = _drive_url(item)
    reason = blocked_reason(item)
    if reason:
        raise GoogleFilesError(reason)
    response = _api(row, "GET", url, timeout=DOWNLOAD_TIMEOUT)
    try:
        if response.status != 200:
            body = _body(response)
            if _reason(body) == "exportSizeLimitExceeded":
                raise GoogleFilesError("This document is larger than 10 MB as a PDF, "
                                       "which is Google's limit. Export it yourself and "
                                       "upload the PDF.")
            raise _failure(response, body, "download")
        media = media_library.create_media(_Download(response, _file_name(item)), org_id,
                                           alt_text, description, created_by=user_id)
    finally:
        _close(response)
    with get_connection() as conn:
        conn.execute(
            "UPDATE google_picked_files SET media_id = ?, source_url = '', "
            "updated_at = ? WHERE id = ? AND (media_id IS NULL OR media_id NOT IN "
            "(SELECT id FROM media WHERE org_id = ?))",
            (media["id"], now_str(), item["id"], org_id))
        saved = conn.execute("SELECT media_id FROM google_picked_files WHERE id = ?",
                             (item["id"],)).fetchone()
    if saved and saved["media_id"] != media["id"]:
        # Two clicks raced; keep the first copy.
        media_library.delete_media(media["id"], org_id)
        media = media_library.get_media(saved["media_id"], org_id)
    if item["service"] == PHOTOS and not items(org_id, user_id, PHOTOS):
        _close_session(row)
    return media
