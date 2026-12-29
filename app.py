"""
AscendPlatform — Flask backend (business AI platform).

A multi-bot AI chatbot platform:
  * Admin panel (served from /admin) to create and manage multiple chatbots.
  * Per-bot knowledge base + personality (system prompt).
  * Per-bot analytics (messages, conversations, top questions).
  * Multi-user accounts (admin / member roles).
  * Public embed widget (widget.js) that loads a bot by id.
  * Chat endpoint that queries DeepSeek using the selected bot's knowledge base.

Storage: SQLite (data/app.db). Auth: Flask signed sessions + Werkzeug password hashing.
"""

import os
import json
import re
import secrets
import threading
import datetime
import time
import urllib.request
from functools import wraps

from flask import Flask, jsonify, request, session, redirect, send_from_directory
from flask_cors import CORS
from openai import OpenAI
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Error tracking starts before the app is built so Flask's integration hooks in; it
# is a no-op unless SENTRY_DSN is set (see observability.py for what is scrubbed).
import observability

observability.init("app")

from db import (get_connection, init_db, new_bot_id, IntegrityError, now_str,
                days_ago, seed_lock, PLATFORM_ORG)
import meta as meta_api
import model_compat
import llm
import jobs
import profile as profile_mod
import agents as agent_roster
import settings
import orgs as orgs_service
import deliverables as deliverables_service
import studio as studio_service
import rates as rates_service
import usage as usage_service
import analytics as analytics_service
import analytics_consent
import analytics_oauth
import invites as invites_service
import password_resets
import bugs as bugs_service
import user_service
import tools as tool_registry
import actions
import provisioner
import servers as servers_service
import sites as sites_service
import contacts as contacts_service
import booking
import contact_sync
import media_library as media_service
import assistant_sessions as assistant_service
import recommendations as recommendations_service
from tools import policy as tool_policy
from tools import ssh as ssh_tool

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder=None)
# When this process started: /api/version exposes it, because a container that was never
# recreated after a deploy is otherwise invisible - the code looks new, the process is old.
app.booted_at = __import__("time").time()
# Cross-origin access only where a page we do not host has to call in: the chat
# widget, its public bot profile, public forms/lead capture and the widget script.
# The console API is same-origin and gets no CORS headers at all.
# flask-cors keys are regular expressions matched from the start of the path.
CORS(app, resources={
    r"/api/chat$": {},
    r"/api/bots/[^/]+/public$": {},
    r"/api/public/.*": {},
    r"/widget\.js$": {},
})

# These are read per call rather than captured at import, so a change made in the
# Settings tab applies to the next request without restarting the app.
def deepseek_config():
    """``(api_key, base_url, model)`` for the plain-SDK chat path."""
    return (
        settings.get("DEEPSEEK_API_KEY"),
        settings.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
        model_compat.current(settings.get("MODEL") or model_compat.DEEPSEEK_MODEL),
    )


def max_kb_chars():
    return settings.get_int("MAX_KB_CHARS", 30000)


# Product name (shown in the admin UI and used in outbound copy).
def brand():
    return settings.get("BRAND_NAME") or "AscendPlatform"

# Meta (Messenger / Instagram / WhatsApp) webhook integration.
# A per-channel app secret / verify token (set in the admin panel) overrides
# these globals; set them here if all your channels share one Meta app.
def meta_app_secret():
    return settings.get("META_APP_SECRET")


def meta_verify_token():
    return settings.get("META_VERIFY_TOKEN")


def _load_or_create_secret():
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    return key


app.secret_key = _load_or_create_secret()


def _env_flag(name, default=False):
    raw = str(os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


# Session hardening. Secure cookies are on for the Compose stack (HTTPS through Caddy)
# and can stay off for a plain-HTTP local checkout. The signed cookie still carries the
# tenant, so HttpOnly/SameSite are not optional.
try:
    session_hours = max(1, int(os.environ.get("SESSION_HOURS", "12")))
except (TypeError, ValueError):
    session_hours = 12
try:
    _max_request_bytes = int(os.environ.get("MAX_REQUEST_BYTES") or 64 * 1024 * 1024)
except (TypeError, ValueError):
    _max_request_bytes = 64 * 1024 * 1024
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=_env_flag("SESSION_COOKIE_SECURE", False),
    PERMANENT_SESSION_LIFETIME=datetime.timedelta(hours=session_hours),
    # A global ceiling for media uploads; the public JSON routes have a much lower
    # per-request cap in ``_limit_public_request_body`` below.
    MAX_CONTENT_LENGTH=max(1024 * 1024, _max_request_bytes),
)


@app.after_request
def _security_headers(response):
    """Baseline headers for the console and API.

    The public forms page already sets its own CSP. Do not set X-Frame-Options here:
    a form or page may legitimately be embedded on a client's site, and blocking that
    would break the product. The console itself is protected below in admin_slash.
    """
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy",
                                "camera=(), microphone=(self), geolocation=()")
    if request.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# Public JSON bodies are tiny (a chat turn, a form answer, a sign-in). The media
# routes are not in this list and use the global MAX_CONTENT_LENGTH. Without this,
# an anonymous POST could make the process buffer hundreds of megabytes before a
# single field is validated.
PUBLIC_JSON_LIMIT = 256 * 1024


@app.before_request
def _limit_public_request_body():
    if request.method not in ("POST", "PUT", "PATCH"):
        return None
    if not (request.path == "/api/chat"
            or request.path == "/api/invites/accept"
            or request.path.startswith("/api/public/")
            or request.path.startswith("/api/auth/")):
        return None
    length = request.content_length or 0
    if length > PUBLIC_JSON_LIMIT:
        return jsonify({"error": "That request is too large."}), 413
    return None


# The DeepSeek client is built on demand and then re-used, so rotating the key in
# the Settings tab takes effect on the next message. Only one client is kept.
_client_cache = {}


def get_client():
    """The DeepSeek client for the widget/Meta chat path, or None when unset."""
    api_key, base_url, _model = deepseek_config()
    if not api_key:
        return None
    cached = _client_cache.get((api_key, base_url))
    if cached is None:
        cached = OpenAI(api_key=api_key, base_url=base_url)
        _client_cache.clear()
        _client_cache[(api_key, base_url)] = cached
    return cached


# Fallback order for the widget/Meta chat path. DeepSeek stays first (it is the
# configured default); the others are reached through their OpenAI-compatible
# endpoints, so one code path serves all three and a single provider outage no longer
# takes every client's chatbot down.
WIDGET_FALLBACKS = (
    ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    ("anthropic", "https://api.anthropic.com/v1/"),
)
_fallback_cache = {}


def widget_providers():
    """``[(provider, client, model), ...]`` in the order the widget should try them."""
    import llm

    chain = []
    primary = get_client()
    if primary is not None:
        chain.append(("deepseek", primary, deepseek_config()[2]))
    for provider, default_base in WIDGET_FALLBACKS:
        spec = llm.PROVIDERS.get(provider) or {}
        api_key = llm._env(spec.get("env_key", "")) if spec else ""
        if not api_key:
            continue
        base_url = (llm._env(spec["base_url_env"]) if spec.get("base_url_env") else "") \
            or default_base
        model = llm._resolve_model(spec)
        key = (provider, api_key, base_url)
        client = _fallback_cache.get(key)
        if client is None:
            client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=30)
            _fallback_cache[key] = client
        chain.append((provider, client, model))
    return chain


def widget_completion(messages, label="widget"):
    """``(response, provider, model)`` from the first provider that answers.

    Raises the last provider's error when every one fails, or RuntimeError when none
    is configured.
    """
    chain = widget_providers()
    if not chain:
        raise RuntimeError("No chat provider is configured")
    last_error = None
    for provider, client, model in chain:
        try:
            resp = client.chat.completions.create(**model_compat.prepare({
                "model": model, "messages": messages, "temperature": 0.2,
                "max_tokens": 800}))
            if last_error is not None:
                app.logger.warning("%s answered after a fallback: %s", label, last_error)
            return resp, provider, model
        except Exception as exc:
            last_error = exc
            app.logger.warning("%s provider %s failed: %s", label, provider, exc)
    raise last_error

DEFAULT_SYSTEM_PROMPT = (
    "You are {assistant_name}, a helpful support assistant for {name}. "
    "Answer the user's questions accurately using ONLY the provided knowledge base context. "
    "If the answer cannot be found in the knowledge base, politely say that you do not know "
    "and suggest the user contact support. Do not invent information.\n\n"
    "Knowledge Base:\n{context}"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def as_dict(row):
    return {k: row[k] for k in row.keys()}


def bot_to_dict(row, message_count=None):
    d = {
        "id": row["id"],
        "name": row["name"],
        "assistant_name": row["assistant_name"],
        "brand_color": row["brand_color"],
        "logo_url": row["logo_url"] or "",
        "welcome_message": row["welcome_message"] or "",
        "quick_replies": json.loads(row["quick_replies"] or "[]"),
        "system_prompt": row["system_prompt"] or "",
        "knowledge_base": row["knowledge_base"] or "",
        "webhook_url": row["webhook_url"] or "",
        "profile_id": row["profile_id"],
        "use_profile_kb": bool(row["use_profile_kb"]),
        "owner_id": row["owner_id"],
        "org_id": row["org_id"] if "org_id" in row.keys() else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if message_count is not None:
        d["message_count"] = message_count
    return d


def profile_out(row):
    """Serialise a Business Profile row, parsing its JSON columns for the client."""
    if not row:
        return None
    out = as_dict(row)
    for key in ("services", "faq"):
        try:
            out[key] = json.loads(row[key] or "[]")
        except Exception:
            out[key] = []
    try:
        out["social"] = json.loads(row["social"] or "{}")
    except Exception:
        out["social"] = {}
    return out


def load_legacy_knowledge_base():
    path = os.path.join(BASE_DIR, "knowledge", "cheryl_ai_knowledgebase.txt")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
    except Exception:
        pass
    return ""


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
NAME_PATTERNS = [
    r"(?:my name is|name is|i am|i'm|im|this is)\s+([A-Za-z][A-Za-z' -]{1,40})",
]


def _extract_email(text):
    m = EMAIL_RE.search(text or "")
    return m.group(0).lower() if m else None


def _extract_name(text):
    for pat in NAME_PATTERNS:
        m = re.search(pat, text or "", re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def _send_webhook_sync(url, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def _send_webhook_async(url, payload):
    def _run():
        try:
            _send_webhook_sync(url, payload)
        except Exception as exc:
            app.logger.error("Webhook send failed: %s", exc)

    threading.Thread(target=_run, daemon=True).start()


WEBHOOK_HINT = (
    "\n\nYou may send data to an external system by including a line in your reply that starts "
    "with 'WEBHOOK_PAYLOAD:' followed by a single-line JSON object. "
    "Example: WEBHOOK_PAYLOAD: {\"name\": \"John\", \"email\": \"john@example.com\"}. "
    "Only do this when the knowledge base instructs you to collect and send specific information."
)


def _parse_json_object(text):
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    obj = json.loads(text[start:i + 1])
                    return obj if isinstance(obj, dict) else None
                except Exception:
                    return None
    return None


def _extract_webhook_payload(reply):
    lines = (reply or "").split("\n")
    payload = None
    cleaned = []
    for line in lines:
        if "WEBHOOK_PAYLOAD" in line:
            idx = line.find("WEBHOOK_PAYLOAD")
            rest = line[idx + len("WEBHOOK_PAYLOAD"):].lstrip(": ")
            obj = _parse_json_object(rest)
            if obj is not None:
                payload = obj
            continue
        cleaned.append(line)
    return payload, "\n".join(cleaned).strip()


# Session identity, roles and tenant scope live in web_auth.py so route modules
# can share them; re-exported here so app.<name> keeps working everywhere.
from web_auth import (  # noqa: E402,F401
    _refresh_session,
    _session_account,
    login_required,
    OWNER_ROLE,
    CLIENT_ADMIN_ROLE,
    MEMBER_ROLE,
    ROLES,
    MIN_PASSWORD_LEN,
    STUDIO_TOUR_VERSION,
    LEGACY_OWNER_ROLE,
    current_org,
    is_owner_role,
    is_owner,
    account_is_active,
    _inactive_account,
    owner_required,
    client_admin_required,
    can_access_org,
    list_scope,
)

# Route modules split out of this file (one Blueprint per area, paths unchanged).
import routes  # noqa: E402

routes.register_all(app)




def org_filter(column="org_id"):
    """``(sql_fragment, params)`` restricting a query to the caller's client.

    Empty for the platform owner, who sees across every client. Uses the same
    0-matches-nothing rule as ``list_scope``.
    """
    if is_owner():
        return "", []
    return " AND %s = ?" % column, [current_org() or 0]


def _check_new_password(password):
    """None when a new password is acceptable, otherwise why it is not.

    Length is the only rule, deliberately: composition rules push people towards
    predictable substitutions, and there is no breach list to check against here.
    """
    if len(password or "") < MIN_PASSWORD_LEN:
        return "The new password must be at least %d characters" % MIN_PASSWORD_LEN
    return None


def profile_org():
    """The Business Profile this request reads or writes.

    The platform owns org 0, but an operator who has picked a client must edit
    **that client's** profile - otherwise the owner shortcut would silently write
    the platform's brand. With no client picked, the operator still gets the
    platform profile, which is what the existing console expects.
    """
    org = current_org()
    if is_owner() and org is None:
        return profile_mod.PLATFORM_ORG
    return org


def bot_profile_org(bot):
    """Whose Business Profile a bot inherits: its client's, or the platform's.

    Bots created before tenancy have no org, and those belong to the platform.
    """
    org_id = bot.get("org_id") if hasattr(bot, "get") else None
    return profile_mod.PLATFORM_ORG if org_id is None else org_id


def seed_initial_data():
    try:
        with get_connection() as conn:
            # Two uvicorn workers import this module at once, so without the lock the
            # "count, then insert" below runs twice on a fresh database: two admin
            # users (one fails on the unique email and is swallowed) and two "Cheryl"
            # bots, exactly as the agent roster was duplicated.
            seed_lock(conn)
            n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if n == 0:
                email = os.environ.get("ADMIN_EMAIL", "admin@example.com").strip().lower()
                password = os.environ.get("ADMIN_PASSWORD", "admin123")
                name = os.environ.get("ADMIN_NAME", "Admin")
                conn.execute(
                    "INSERT INTO users (email, name, password_hash, role) VALUES (?, ?, ?, 'owner')",
                    (email, name, generate_password_hash(password)),
                )
                app.logger.warning("Seeded admin account %r — change the default password!", email)
            b = conn.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
            if b == 0:
                bot_id = new_bot_id()
                conn.execute(
                    "INSERT INTO bots (id, name, assistant_name, welcome_message, quick_replies, knowledge_base) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        bot_id,
                        "Cheryl",
                        "Cheryl",
                        "Hi! I'm Cheryl, your virtual assistant. How can I help you today?",
                        json.dumps(["What services do you offer?", "What are your prices?", "How do I contact support?"]),
                        load_legacy_knowledge_base(),
                    ),
                )
                app.logger.info("Seeded initial bot %r", bot_id)
    except Exception as exc:  # pragma: no cover - defensive only
        app.logger.error("Seed error (ignored): %s", exc)

    # Seed the platform's own Business Profile (org 0) for the first account.
    try:
        with get_connection() as conn:
            admin = conn.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
        if admin and not profile_mod.get_profile(profile_mod.PLATFORM_ORG):
            profile_mod.seed_sample_profile(profile_mod.PLATFORM_ORG, admin["id"])
            app.logger.info("Seeded the platform Business Profile (org %s)", profile_mod.PLATFORM_ORG)
    except Exception as exc:  # pragma: no cover - defensive only
        app.logger.error("Profile seed error (ignored): %s", exc)


# ---------------------------------------------------------------------------
# Sign-in throttle
#
# The two uvicorn workers keep their own buckets; this is a first line against
# credential stuffing, not a distributed rate limiter. A success clears the
# (IP, email) pair so a person who mistyped twice is not locked out, while the
# per-IP bucket keeps counting failures so one valid account cannot reset it.
# ---------------------------------------------------------------------------
LOGIN_FAILURE_LIMIT = 8
LOGIN_IP_LIMIT = 30
LOGIN_WINDOW = 300
_LOGIN_FAILURES = {}
_DUMMY_PASSWORD_HASH = None


def _dummy_password_hash():
    """A real hash to compare against when the email is unknown.

    Without it a missing account answers immediately and an existing one pays the
    scrypt cost, which turns response time into an account-enumeration oracle.
    """
    global _DUMMY_PASSWORD_HASH
    if not _DUMMY_PASSWORD_HASH:
        _DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(16))
    return _DUMMY_PASSWORD_HASH


def _login_blocked(ip, email):
    now = time.time()
    if len(_LOGIN_FAILURES) > 5000:
        _LOGIN_FAILURES.clear()
    for key, limit in ((("ip", ip), LOGIN_IP_LIMIT),
                       (("pair", ip, email), LOGIN_FAILURE_LIMIT)):
        hits = [stamp for stamp in _LOGIN_FAILURES.get(key, [])
                if now - stamp < LOGIN_WINDOW]
        if hits:
            _LOGIN_FAILURES[key] = hits
        else:
            _LOGIN_FAILURES.pop(key, None)
        if len(hits) >= limit:
            return True
    return False


def _note_login_failure(ip, email):
    now = time.time()
    for key in (("ip", ip), ("pair", ip, email)):
        _LOGIN_FAILURES.setdefault(key, []).append(now)


def _clear_login_failures(ip, email):
    _LOGIN_FAILURES.pop(("pair", ip, email), None)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    ip = _client_ip()
    if _login_blocked(ip, email):
        return jsonify({
            "error": "Too many sign-in attempts. Try again in a few minutes."
        }), 429
    row = user_service.login_user(email)
    stored_hash = row["password_hash"] if row else _dummy_password_hash()
    password_ok = check_password_hash(stored_hash, password)
    if not (row and password_ok):
        _note_login_failure(ip, email)
        return jsonify({"error": "Invalid email or password"}), 401
    _clear_login_failures(ip, email)
    if row.get("status") != "active":
        return jsonify({
            "error": "This account has been paused. Contact an Ascend specialist."
        }), 403
    if not account_is_active(row["role"], row["org_id"]):
        return _inactive_account()
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
            (now_str(), now_str(), row["id"]),
        )
    # A fresh identity must not inherit keys from whatever session came before.
    session.clear()
    session.permanent = True
    _refresh_session(row)
    return jsonify({"user": {
        "id": row["id"], "email": row["email"], "name": row["name"],
        "role": row["role"], "org_id": row["org_id"],
        "onboarded_at": row.get("onboarded_at"),
        "studio_tour_at": row.get("studio_tour_at"),
        "studio_tour_version": row.get("studio_tour_version") or "",
        "status": row.get("status") or "active",
        "last_login_at": row.get("last_login_at"),
        # Sent with the login too, so the nav is correct without a reload.
        "is_owner": user_service.is_owner_role(row["role"]),
        # The same workspace /api/auth/me returns. Without it a client who has just
        # signed in was told "No workspace is attached" on Website visitors until a reload.
        "org": orgs_service.get_org(row["org_id"]) if row["org_id"] else None,
    }})


@app.route("/api/auth/onboarded", methods=["POST"])
@login_required
def mark_onboarded():
    """Record that this account has seen the first-run introduction.

    Idempotent: the first timestamp wins, so a double call (or a replay) cannot move it.
    """
    uid = session.get("user_id")
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET onboarded_at = COALESCE(onboarded_at, ?) WHERE id = ?",
            (now_str(), uid),
        )
        row = conn.execute("SELECT onboarded_at FROM users WHERE id = ?", (uid,)).fetchone()
    return jsonify({"onboarded_at": row["onboarded_at"] if row else None})


@app.route("/api/auth/studio-tour", methods=["POST"])
@login_required
def mark_studio_tour():
    """Record that this account has seen the current Studio walkthrough.

    A version bump deliberately re-arms the walkthrough. The first completion timestamp
    is preserved while the version remains current; skipping still counts as seen, because
    the Studio header keeps a replay action.
    """
    uid = session.get("user_id")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT studio_tour_at, studio_tour_version FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
        if not row:
            return jsonify({"error": "That account was not found."}), 404
        if (not (row["studio_tour_at"] or "").strip()
                or (row["studio_tour_version"] or "") != STUDIO_TOUR_VERSION):
            conn.execute(
                "UPDATE users SET studio_tour_at = ?, studio_tour_version = ?, "
                "updated_at = ? WHERE id = ?",
                (now_str(), STUDIO_TOUR_VERSION, now_str(), uid),
            )
        row = conn.execute(
            "SELECT studio_tour_at, studio_tour_version FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
    return jsonify({
        "studio_tour_at": row["studio_tour_at"],
        "studio_tour_version": row["studio_tour_version"] or "",
        "current_version": STUDIO_TOUR_VERSION,
    })


@app.route("/api/auth/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


@app.route("/api/auth/password", methods=["POST"])
@login_required
def change_password():
    """Change your own password. The current one is required, so a stolen session
    alone cannot lock the owner out of their own account."""
    data = request.get_json(silent=True) or {}
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""
    problem = _check_new_password(new)
    if problem:
        return jsonify({"error": problem}), 400

    with get_connection() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not row or not check_password_hash(row["password_hash"], current):
            return jsonify({"error": "That is not your current password"}), 403
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (generate_password_hash(new), now_str(), session["user_id"]),
        )
    password_resets.revoke_all(session["user_id"])
    app.logger.info("Password changed by %s", session.get("email"))
    return jsonify({"ok": True})


@app.route("/api/auth/forgot-password", methods=["POST"])
def forgot_password():
    """Start a reset without revealing whether the email belongs to an account."""
    import platform_mail

    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    ip = _client_ip()
    if not _forgot_rate_ok(ip):
        return jsonify({
            "error": "Too many reset requests. Try again in a few minutes."
        }), 429
    result = password_resets.request((data.get("email") or "").strip())
    if result:
        token, user = result
        subject, html = password_resets.render(user, token, base_url=request.url_root)
        try:
            platform_mail.send(
                user["email"], subject, html,
                custom_fields={"name": user.get("name") or ""},
            )
        except platform_mail.MailError as exc:
            # The link exists and works; only delivery failed. Never put the token in
            # the response - that would let an anonymous caller reset any account.
            app.logger.warning("Password reset email was not sent: %s", exc)
    return jsonify({
        "ok": True,
        "message": "If that email is registered, a reset link is on its way.",
    })


@app.route("/api/auth/reset/<token>", methods=["GET"])
def preview_password_reset(token):
    reset = password_resets.get(token)
    if not reset:
        return jsonify({"error": "That reset link is not valid."}), 404
    return jsonify({"reset": {
        "name": reset.get("name") or "",
        "email": reset.get("email") or "",
        "expires_at": reset.get("expires_at"),
        "status": reset["status"],
    }})


@app.route("/api/auth/reset", methods=["POST"])
def reset_password():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    password = data.get("password") or ""
    confirm = data.get("confirm_password")
    if confirm is not None and confirm != password:
        return jsonify({"error": "The two passwords do not match"}), 400
    problem = _check_new_password(password)
    if problem:
        return jsonify({"error": problem}), 400
    try:
        user = password_resets.consume(data.get("token"), password)
    except password_resets.ResetError as exc:
        return jsonify({"error": str(exc)}), 400
    app.logger.info("Password reset completed by %s", user["email"])
    return jsonify({"ok": True, "message": "Your password has been updated. You can sign in now."})


@app.route("/api/users/<int:user_id>/password", methods=["POST"])
@client_admin_required
def reset_user_password(user_id):
    """Set someone else's password - a client admin for their own team."""
    actor_id, actor_owner, actor_org = _user_actor()
    data = request.get_json(silent=True) or {}
    new = data.get("new_password") or data.get("password") or ""
    problem = _check_new_password(new)
    if problem:
        return jsonify({"error": problem}), 400
    try:
        user_service.reset_password(user_id, new, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    app.logger.info("Password reset for user %s by %s", user_id, session.get("email"))
    return jsonify({"ok": True})


@app.route("/api/platform/users/<int:user_id>/password", methods=["POST"])
@owner_required
def platform_reset_user_password(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    data = request.get_json(silent=True) or {}
    new = data.get("new_password") or data.get("password") or ""
    problem = _check_new_password(new)
    if problem:
        return jsonify({"error": problem}), 400
    try:
        user_service.reset_password(user_id, new, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    app.logger.info("Password reset for user %s by %s", user_id, session.get("email"))
    return jsonify({"ok": True})


@app.route("/api/auth/me", methods=["GET"])
def me():
    row, error = _session_account()
    if error:
        return jsonify({"user": None})
    payload = dict(row)
    payload["is_owner"] = user_service.is_owner_role(row["role"])
    payload["org"] = orgs_service.get_org(row["org_id"]) if row["org_id"] else None
    # The client the operator is acting as. The Studio keys its remembered chat and draft
    # by this, not by the operator's own login: one login works across every client, and a
    # single shared slot made switching workspaces look like the Studio forgot everything.
    payload["acting_org"] = session.get("acting_org_id")
    return jsonify({"user": payload})


# ---------------------------------------------------------------------------
# Users - a client's own team, plus the platform owner's People directory.
# ---------------------------------------------------------------------------
def _user_actor():
    return session.get("user_id"), is_owner(), session.get("org_id")


def _user_error(exc):
    if isinstance(exc, user_service.UserPermissionError):
        return jsonify({"error": str(exc)}), 403
    return jsonify({"error": str(exc)}), 400


def _user_scope(owner_wide=False):
    """The org filter for this request, never taken from a client-supplied value."""
    actor_owner = is_owner()
    if owner_wide:
        if not actor_owner:
            return None, (jsonify({"error": "Forbidden"}), 403)
        org_id = request.args.get("org_id")
        if org_id in (None, ""):
            return None, None
        try:
            return int(org_id), None
        except (TypeError, ValueError):
            return None, (jsonify({"error": "org_id must be a number"}), 400)
    if actor_owner:
        return current_org(), None
    return session.get("org_id"), None


def _list_people(owner_wide=False):
    org_id, error = _user_scope(owner_wide=owner_wide)
    if error:
        return error
    if not is_owner() and not org_id:
        return jsonify({"error": "Pick a client before managing its team"}), 400
    people = user_service.list_users(
        org_id=org_id,
        q=request.args.get("q") or "",
        role=request.args.get("role") or "",
        status=request.args.get("status") or "",
    )
    payload = {"users": people, "roles": list(user_service.ROLES)}
    if is_owner():
        payload["events"] = user_service.events(org_id=org_id, limit=30)
    return jsonify(payload)


@app.route("/api/users", methods=["GET"])
@client_admin_required
def list_users():
    return _list_people(owner_wide=False)


@app.route("/api/users", methods=["POST"])
@client_admin_required
def create_user():
    actor_id, actor_owner, actor_org = _user_actor()
    data = request.get_json(silent=True) or {}
    # The account endpoint belongs to the acting workspace. An owner who uses it while
    # acting as a client should add that client's person, not a no-org legacy account.
    if actor_owner and "org_id" not in data and current_org() is not None:
        data["org_id"] = current_org()
    try:
        person = user_service.create_user(data, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person}), 201


@app.route("/api/users/<int:user_id>", methods=["PUT"])
@client_admin_required
def update_user(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    try:
        person = user_service.update_user(
            user_id, request.get_json(silent=True) or {}, actor_id, actor_owner, actor_org
        )
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person})


@app.route("/api/users/<int:user_id>/status", methods=["POST"])
@client_admin_required
def set_user_status(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    status = (request.get_json(silent=True) or {}).get("status")
    try:
        person = user_service.set_status(user_id, status, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person})


@app.route("/api/users/<int:user_id>", methods=["DELETE"])
@client_admin_required
def delete_user(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    try:
        user_service.delete_user(user_id, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"ok": True})


@app.route("/api/platform/users", methods=["GET"])
@owner_required
def platform_list_users():
    return _list_people(owner_wide=True)


@app.route("/api/platform/users", methods=["POST"])
@owner_required
def platform_create_user():
    actor_id, actor_owner, actor_org = _user_actor()
    try:
        person = user_service.create_user(
            request.get_json(silent=True) or {}, actor_id, actor_owner, actor_org
        )
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person}), 201


@app.route("/api/platform/users/<int:user_id>", methods=["PUT"])
@owner_required
def platform_update_user(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    try:
        person = user_service.update_user(
            user_id, request.get_json(silent=True) or {}, actor_id, actor_owner, actor_org
        )
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person})


@app.route("/api/platform/users/<int:user_id>/status", methods=["POST"])
@owner_required
def platform_set_user_status(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    status = (request.get_json(silent=True) or {}).get("status")
    try:
        person = user_service.set_status(user_id, status, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"user": person})


@app.route("/api/platform/users/<int:user_id>", methods=["DELETE"])
@owner_required
def platform_delete_user(user_id):
    actor_id, actor_owner, actor_org = _user_actor()
    try:
        user_service.delete_user(user_id, actor_id, actor_owner, actor_org)
    except user_service.UserError as exc:
        return _user_error(exc)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Bots
# ---------------------------------------------------------------------------
def _bot_for_request(bot_id):
    """Load a bot the caller may act on. 404 for another client's bot, never 403."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
    if not row:
        return None
    bot = bot_to_dict(row)
    if not can_access_org(bot.get("org_id")):
        return None
    return bot


@app.route("/api/bots", methods=["GET"])
@login_required
def list_bots():
    clause, params = org_filter("b.org_id")
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT b.*, COUNT(m.id) AS message_count FROM bots b "
            "LEFT JOIN messages m ON m.bot_id = b.id WHERE 1 = 1" + clause +
            " GROUP BY b.id ORDER BY b.created_at DESC",
            params,
        ).fetchall()
    return jsonify({"bots": [bot_to_dict(r, r["message_count"]) for r in rows]})


@app.route("/api/bots", methods=["POST"])
@client_admin_required
def create_bot():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
    bot_id = new_bot_id()
    # The bot inherits its client's profile, not one specific user's.
    owner_profile = profile_mod.ensure_profile(profile_org(), session.get("user_id")) or {}
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO bots (id, name, assistant_name, brand_color, logo_url, welcome_message, quick_replies, system_prompt, knowledge_base, webhook_url, profile_id, use_profile_kb, owner_id, org_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bot_id,
                name,
                (data.get("assistant_name") or "").strip() or "Assistant",
                # Blank brand colour means "inherit from the Business Profile".
                (data.get("brand_color") or "").strip(),
                (data.get("logo_url") or "").strip(),
                (data.get("welcome_message") or "").strip(),
                json.dumps(data.get("quick_replies") or []),
                (data.get("system_prompt") or "").strip(),
                data.get("knowledge_base") or "",
                (data.get("webhook_url") or "").strip(),
                owner_profile.get("id"),
                1 if data.get("use_profile_kb", True) else 0,
                session.get("user_id"),
                current_org(),
            ),
        )
        row = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
    return jsonify({"bot": bot_to_dict(row)}), 201


@app.route("/api/bots/<bot_id>", methods=["GET"])
@login_required
def get_bot(bot_id):
    bot = _bot_for_request(bot_id)
    if not bot:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"bot": bot})


@app.route("/api/bots/<bot_id>", methods=["PUT"])
@client_admin_required
def update_bot(bot_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
        if not existing:
            return jsonify({"error": "Not found"}), 404
        # An explicit empty colour means "inherit the business brand colour" (the public
        # widget's fallback); only an absent key keeps the stored one.
        brand_color = str((data["brand_color"] if "brand_color" in data
                           else existing["brand_color"]) or "").strip()
        if brand_color and not re.match(r"^#[0-9a-fA-F]{6}$", brand_color):
            return jsonify({"error": "Brand colour must be a hex colour such as #4f46e5."}), 400
        conn.execute(
            "UPDATE bots SET name=?, assistant_name=?, brand_color=?, logo_url=?, welcome_message=?, quick_replies=?, system_prompt=?, knowledge_base=?, webhook_url=?, updated_at=? WHERE id=?",
            (
                (data.get("name") or existing["name"]).strip(),
                (data.get("assistant_name") or existing["assistant_name"]).strip(),
                brand_color,
                (data.get("logo_url") or existing["logo_url"]).strip(),
                (data.get("welcome_message") or existing["welcome_message"]).strip(),
                json.dumps(data.get("quick_replies", json.loads(existing["quick_replies"] or "[]"))),
                (data.get("system_prompt") or existing["system_prompt"]).strip(),
                data.get("knowledge_base", existing["knowledge_base"]),
                (data.get("webhook_url") or existing["webhook_url"] or "").strip(),
                now_str(),
                bot_id,
            ),
        )
        row = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
    return jsonify({"bot": bot_to_dict(row)})


@app.route("/api/bots/<bot_id>", methods=["DELETE"])
@client_admin_required
def delete_bot(bot_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE bot_id = ?", (bot_id,))
        conn.execute("DELETE FROM channels WHERE bot_id = ?", (bot_id,))
        conn.execute("DELETE FROM bots WHERE id = ?", (bot_id,))
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Channels (Meta: Messenger / Instagram / WhatsApp)
# ---------------------------------------------------------------------------
CHANNEL_PLATFORMS = ("messenger", "instagram", "whatsapp")


def channel_to_dict(row, mask=True):
    """Serialise a channel row. Tokens/secrets are hidden unless mask=False."""
    d = {
        "id": row["id"],
        "bot_id": row["bot_id"],
        "platform": row["platform"],
        "external_id": row["external_id"],
        "enabled": bool(row["enabled"]),
        "verify_token": row["verify_token"] or "",
        "has_token": bool(row["access_token"]),
        "has_app_secret": bool(row["app_secret"]),
        "created_at": row["created_at"],
    }
    if not mask:
        d["access_token"] = row["access_token"] or ""
        d["app_secret"] = row["app_secret"] or ""
    return d


@app.route("/api/bots/<bot_id>/channels", methods=["GET"])
@login_required
def list_channels(bot_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM channels WHERE bot_id = ? ORDER BY created_at", (bot_id,)).fetchall()
    return jsonify({"channels": [channel_to_dict(r) for r in rows]})


@app.route("/api/bots/<bot_id>/channels", methods=["POST"])
@login_required
def create_channel(bot_id):
    data = request.get_json(silent=True) or {}
    platform = (data.get("platform") or "").strip().lower()
    external_id = (data.get("external_id") or "").strip()
    if platform not in CHANNEL_PLATFORMS:
        return jsonify({"error": "Invalid platform"}), 400
    if not external_id:
        return jsonify({"error": "Page/Instagram/Phone ID is required"}), 400
    verify_token = (data.get("verify_token") or "").strip() or secrets.token_urlsafe(16)
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO channels (bot_id, platform, external_id, access_token, app_secret, verify_token) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    bot_id,
                    platform,
                    external_id,
                    (data.get("access_token") or "").strip(),
                    (data.get("app_secret") or "").strip(),
                    verify_token,
                ),
            )
        except IntegrityError:
            return jsonify({"error": "That platform + ID is already linked"}), 409
        row = conn.execute("SELECT * FROM channels WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify({"channel": channel_to_dict(row)}), 201


@app.route("/api/bots/<bot_id>/channels/<int:channel_id>", methods=["PUT"])
@client_admin_required
def update_channel(bot_id, channel_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM channels WHERE id = ? AND bot_id = ?", (channel_id, bot_id)
        ).fetchone()
        if not existing:
            return jsonify({"error": "Not found"}), 404
        platform = (data.get("platform") or existing["platform"]).strip().lower()
        if platform not in CHANNEL_PLATFORMS:
            return jsonify({"error": "Invalid platform"}), 400
        # Blank token/secret fields keep their stored value (so the UI can mask them).
        access_token = (data.get("access_token") or "").strip() or existing["access_token"]
        app_secret = (data.get("app_secret") or "").strip() or existing["app_secret"]
        try:
            conn.execute(
                "UPDATE channels SET platform=?, external_id=?, access_token=?, app_secret=?, verify_token=?, enabled=? "
                "WHERE id=?",
                (
                    platform,
                    (data.get("external_id") or existing["external_id"]).strip(),
                    access_token,
                    app_secret,
                    (data.get("verify_token") or existing["verify_token"]).strip(),
                    1 if data.get("enabled", bool(existing["enabled"])) else 0,
                    channel_id,
                ),
            )
        except IntegrityError:
            return jsonify({"error": "That platform + ID is already linked"}), 409
        row = conn.execute("SELECT * FROM channels WHERE id = ?", (channel_id,)).fetchone()
    return jsonify({"channel": channel_to_dict(row)})


@app.route("/api/bots/<bot_id>/channels/<int:channel_id>", methods=["DELETE"])
@client_admin_required
def delete_channel(bot_id, channel_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        conn.execute("DELETE FROM channels WHERE id = ? AND bot_id = ?", (channel_id, bot_id))
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------
@app.route("/api/bots/<bot_id>/stats", methods=["GET"])
@login_required
def bot_stats(bot_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        total_messages = conn.execute("SELECT COUNT(*) FROM messages WHERE bot_id = ?", (bot_id,)).fetchone()[0]
        total_conversations = conn.execute("SELECT COUNT(DISTINCT conversation_id) FROM messages WHERE bot_id = ?", (bot_id,)).fetchone()[0]
        # Portable (SQLite + PostgreSQL): timestamps are TEXT in 'YYYY-MM-DD HH:MM:SS',
        # compared lexicographically and grouped by their date prefix.
        per_day = conn.execute(
            "SELECT substr(created_at, 1, 10) AS d, COUNT(*) AS c FROM messages "
            "WHERE bot_id = ? AND created_at >= ? GROUP BY substr(created_at, 1, 10) ORDER BY d",
            (bot_id, days_ago(14)),
        ).fetchall()
        top = conn.execute(
            "SELECT MIN(content) AS content, COUNT(*) AS c FROM messages "
            "WHERE bot_id = ? AND role = 'user' GROUP BY lower(trim(content)) ORDER BY c DESC LIMIT 10",
            (bot_id,),
        ).fetchall()
    return jsonify({
        "total_messages": total_messages,
        "total_conversations": total_conversations,
        "messages_per_day": [{"date": r["d"], "count": r["c"]} for r in per_day],
        "top_questions": [{"question": r["content"], "count": r["c"]} for r in top],
    })


# ---------------------------------------------------------------------------
# Conversations (for follow-up)
# ---------------------------------------------------------------------------
@app.route("/api/bots/<bot_id>/conversations", methods=["GET"])
@login_required
def list_conversations(bot_id):
    bot = _bot_for_request(bot_id)
    if not bot:
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        msgs = conn.execute(
            "SELECT conversation_id, role, content, created_at FROM messages WHERE bot_id = ? ORDER BY created_at ASC",
            (bot_id,),
        ).fetchall()

    convs = {}
    for m in msgs:
        cid = m["conversation_id"]
        c = convs.get(cid)
        if c is None:
            c = {"conversation_id": cid, "first_at": m["created_at"], "last_at": m["created_at"], "message_count": 0, "user_msgs": []}
            convs[cid] = c
        c["last_at"] = m["created_at"]
        c["message_count"] += 1
        if m["role"] == "user":
            c["user_msgs"].append(m["content"])

    result = []
    for cid, c in convs.items():
        email = name = None
        for content in c["user_msgs"]:
            if not email:
                email = _extract_email(content)
            if not name:
                name = _extract_name(content)
            if email and name:
                break
        preview = c["user_msgs"][-1] if c["user_msgs"] else ""
        result.append({
            "conversation_id": cid,
            "first_at": c["first_at"],
            "last_at": c["last_at"],
            "message_count": c["message_count"],
            "preview": preview[:160],
            "lead": {"email": email, "name": name} if email else None,
        })

    result.sort(key=lambda x: x["last_at"], reverse=True)
    return jsonify({"conversations": result, "bot": {"id": bot["id"], "name": bot["name"]}})


@app.route("/api/bots/<bot_id>/conversations/<conv_id>", methods=["GET"])
@login_required
def get_conversation(bot_id, conv_id):
    if not _bot_for_request(bot_id):
        return jsonify({"error": "Not found"}), 404
    with get_connection() as conn:
        msgs = conn.execute(
            "SELECT role, content, created_at FROM messages WHERE bot_id = ? AND conversation_id = ? ORDER BY created_at ASC",
            (bot_id, conv_id),
        ).fetchall()
    if not msgs:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"messages": [as_dict(m) for m in msgs]})


# ---------------------------------------------------------------------------
# Public endpoints (used by the widget)
# ---------------------------------------------------------------------------
@app.route("/api/bots/<bot_id>/public", methods=["GET"])
def bot_public(bot_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404
    if not orgs_service.is_active(row["org_id"]):
        return jsonify({"error": "Not found"}), 404
    # Branding falls back to the client's Business Profile, so the widget inherits
    # the business identity without per-bot configuration.
    prof = profile_mod.get_profile(bot_profile_org(row))
    fallback_color = (prof or {}).get("brand_color") or "#4f46e5"
    logo_url = (row["logo_url"] or "") or ((prof or {}).get("logo_url") or "")
    # Uploaded logos are stored as a host-independent /media path. The widget is
    # embedded on the client's own domain, so make it absolute before it reaches
    # the browser.
    if logo_url.startswith("/"):
        logo_url = request.host_url.rstrip("/") + logo_url
    return jsonify({
        "id": row["id"],
        "name": row["name"],
        "assistant_name": row["assistant_name"],
        "brand_color": (row["brand_color"] or "").strip() or fallback_color,
        "logo_url": logo_url,
        "welcome_message": row["welcome_message"] or "",
        "quick_replies": json.loads(row["quick_replies"] or "[]"),
    })


def load_history(bot_id, conversation_id, limit=10):
    """Rebuild recent turns from the messages table.

    Meta channels don't send client-side history with each message, so we
    reconstruct it from what we've already stored for the conversation.
    """
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE bot_id = ? AND conversation_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (bot_id, conversation_id, limit),
        ).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def generate_reply(bot, user_message, history, conversation_id):
    """Run the RAG chat pipeline for one user turn (shared by all channels).

    Persists the exchange, fires the optional outbound webhook, and returns
    ``(reply, conversation_id, webhook_payload)``. Raises on model errors.
    """
    context = (bot["knowledge_base"] or "").strip()

    # Business Profile knowledge base — inherited by default (bots can opt out).
    business = None
    if bot.get("use_profile_kb", True):
        business = profile_mod.get_profile(bot_profile_org(bot))
        profile_kb = profile_mod.build_knowledge(business)
        if profile_kb:
            context = (profile_kb + "\n\n" + context).strip()

    limit = max_kb_chars()
    if len(context) > limit:
        context = context[:limit]

    if bot["system_prompt"]:
        system_content = bot["system_prompt"] + "\n\nKnowledge Base:\n" + context
    else:
        system_content = DEFAULT_SYSTEM_PROMPT.format(
            assistant_name=bot["assistant_name"] or "Assistant",
            name=bot["name"],
            context=context or "No additional context provided.",
        )
        tone = ((business or {}).get("tone_of_voice") or "").strip()
        if tone:
            system_content += "\n\nBrand voice: " + tone

    if bot.get("webhook_url"):
        system_content += WEBHOOK_HINT

    # Appointment booking: only when the agency chose a calendar for this client. The
    # model sees the open times and asks; booking.book() does it and words the answer.
    booking_block = ""
    try:
        booking_block = booking.prompt_block(bot.get("org_id"))
    except Exception as exc:
        app.logger.warning("Booking times unavailable: %s", exc)
    system_content += booking_block

    messages = [{"role": "system", "content": system_content}]
    for msg in (history or [])[-10:]:
        role = msg.get("role")
        content = msg.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": user_message})

    resp, provider_used, model_name = widget_completion(
        messages, label="widget:%s" % (bot.get("id") or ""))
    # The widget reply is billable too, and this path does not go through AutoGen, so it
    # records its own usage. Recorded before parsing: the tokens were spent either way.
    try:
        import usage as usage_service

        split = usage_service.normalise_openai(
            getattr(resp, "usage", None), getattr(resp, "model", "") or model_name)
        usage_service.record_model(
            provider=provider_used, model_configured=model_name,
            model_returned=split.get("model") or model_name,
            label="widget:%s" % (bot.get("name") or bot.get("id")),
            split=split,
            usage_source="raw" if split.get("seen") else "missing",
            org_id=bot.get("org_id"),
        )
    except Exception:
        pass          # a broken meter must not break the visitor's reply
    webhook_payload, reply = _extract_webhook_payload(resp.choices[0].message.content)
    if booking_block:
        wanted, reply = booking.extract(reply)
        if wanted is not None:
            _booked, reply = booking.book(bot.get("org_id"), bot, conversation_id, wanted)
    if not reply:
        reply = "Got it — thanks!"

    with get_connection() as conn:
        conn.execute("INSERT INTO messages (bot_id, conversation_id, role, content) VALUES (?, ?, ?, ?)", (bot["id"], conversation_id, "user", user_message))
        conn.execute("INSERT INTO messages (bot_id, conversation_id, role, content) VALUES (?, ?, ?, ?)", (bot["id"], conversation_id, "assistant", reply))

    # Webhook: forward the AI-constructed payload (emitted as WEBHOOK_PAYLOAD in its reply).
    if webhook_payload is not None and bot.get("webhook_url"):
        _send_webhook_async(bot["webhook_url"], webhook_payload)

    return reply, conversation_id, webhook_payload


MAX_CHAT_MESSAGE = 4000
MAX_CHAT_HISTORY = 10


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    bot_id = data.get("bot_id")
    if not isinstance(bot_id, str) or not bot_id.strip():
        return jsonify({"reply": "Chatbot not found."}), 404
    bot_id = bot_id.strip()
    user_message = str(data.get("message") or "").strip()
    conversation_id = (str(data.get("conversation_id") or "").strip()[:128]
                       or secrets.token_urlsafe(8))
    history = data.get("history") or []

    if not user_message:
        return jsonify({"reply": "Please send a message."}), 400
    if len(user_message) > MAX_CHAT_MESSAGE:
        return jsonify({
            "reply": "That message is too long. Keep it under %d characters."
                     % MAX_CHAT_MESSAGE,
        }), 400
    if not isinstance(history, list):
        return jsonify({"reply": "That conversation history is not usable."}), 400
    for item in history[-MAX_CHAT_HISTORY:]:
        if (not isinstance(item, dict)
                or item.get("role") not in ("user", "assistant")
                or not isinstance(item.get("content"), str)
                or len(item["content"]) > MAX_CHAT_MESSAGE):
            return jsonify({
                "reply": "That conversation history is not usable. Start a new chat.",
            }), 400

    # The widget is public and spends the agency's model credits; one bucket per
    # caller keeps a single visitor from turning it into a free completion API.
    if not _chat_rate_ok(_client_ip()):
        return jsonify({"reply": "Too many messages - please wait a moment."}), 429
    if not widget_providers():
        # Public widget surface: say it is unavailable, not what the agency runs on.
        return jsonify({"reply": "The assistant is not available right now."}), 500

    with get_connection() as conn:
        row = conn.execute("SELECT * FROM bots WHERE id = ?", (bot_id,)).fetchone()
    if not row:
        return jsonify({"reply": "Chatbot not found."}), 404

    bot = bot_to_dict(row)
    if not orgs_service.is_active(bot.get("org_id")):
        return jsonify({"reply": "This assistant is unavailable right now."}), 503
    # The widget spends the client's credits like any agent run, so it obeys the same
    # USAGE_ENFORCE=hard refusal instead of billing past zero.
    try:
        import usage as usage_service

        usage_service.guard(bot.get("org_id"))
    except usage_service.CreditExhausted:
        return jsonify({"reply": "This assistant is unavailable right now."}), 503
    # The model sees only turns this server stored for the conversation. A history
    # posted by the browser is still validated for older widgets, but never trusted:
    # a visitor could otherwise forge "assistant" turns to steer the bot.
    history = load_history(bot["id"], conversation_id, limit=MAX_CHAT_HISTORY)
    try:
        reply, conversation_id, _payload = generate_reply(
            bot, user_message, history, conversation_id)
    except Exception as exc:
        # This is a public widget surface. Log the provider detail; the visitor gets a
        # sentence they can act on, not the agency's model stack.
        app.logger.error("Widget reply failed: %s", exc)
        return jsonify({"reply": "The assistant is unavailable right now. Please try again."}), 500

    return jsonify({"reply": reply, "conversation_id": conversation_id})


# ---------------------------------------------------------------------------
# Meta webhooks (Messenger / Instagram / WhatsApp)
# ---------------------------------------------------------------------------
def _find_channel(platform, external_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM channels WHERE platform = ? AND external_id = ? AND enabled = 1",
            (platform, external_id),
        ).fetchone()
    return as_dict(row) if row else None


def _find_channel_by_verify_token(token):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM channels WHERE verify_token = ? LIMIT 1", (token,)).fetchone()
    return as_dict(row) if row else None


def _process_meta_event(channel, event):
    """Background worker: build a reply for one inbound message and send it back."""
    with get_connection() as conn:
        bot_row = conn.execute("SELECT * FROM bots WHERE id = ?", (channel["bot_id"],)).fetchone()
    if not bot_row:
        app.logger.warning("Meta event for unknown bot %s", channel["bot_id"])
        return
    if not widget_providers():
        app.logger.error("Meta event dropped: no chat provider is configured")
        return

    bot = bot_to_dict(bot_row)
    if not orgs_service.is_active(bot.get("org_id")):
        app.logger.info("Meta event dropped for a paused client")
        return
    conversation_id = "meta:%s:%s:%s" % (event["platform"], event["external_id"], event["sender_id"])
    history = load_history(bot["id"], conversation_id, limit=10)
    try:
        reply, _cid, _payload = generate_reply(bot, event["text"], history, conversation_id)
    except Exception as exc:
        app.logger.error("Meta reply generation failed: %s", exc)
        return
    try:
        status, body = meta_api.send_reply(channel, event["sender_id"], reply)
        if status >= 400:
            app.logger.error("Meta send failed (%s): %s", status, body)
    except Exception as exc:
        app.logger.error("Meta send error: %s", exc)


@app.route("/webhooks/meta", methods=["GET"])
def meta_verify():
    """Meta webhook verification handshake (returns hub.challenge on success)."""
    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token") or ""
    challenge = request.args.get("hub.challenge", "")
    channel = _find_channel_by_verify_token(token) if token else None
    if mode == "subscribe" and token and (token == meta_verify_token() or channel is not None):
        return app.response_class(challenge, mimetype="text/plain")
    return jsonify({"error": "Verification failed"}), 403


@app.route("/webhooks/meta", methods=["POST"])
def meta_webhook():
    raw = request.get_data()
    payload = request.get_json(silent=True) or {}
    events = meta_api.parse_events(payload)

    # Nothing actionable (e.g. delivery/read receipts) — acknowledge quietly.
    if not events:
        return app.response_class("EVENT_RECEIVED", mimetype="text/plain")

    # Prefer the global app secret; otherwise fall back to the linked channel's.
    secret = meta_app_secret()
    if not secret:
        first = _find_channel(events[0]["platform"], events[0]["external_id"])
        if first:
            secret = first.get("app_secret") or ""
    if not secret:
        app.logger.error("Meta webhook rejected: no app secret configured")
        return jsonify({"error": "App secret not configured"}), 403
    if not meta_api.verify_signature(raw, request.headers.get("X-Hub-Signature-256", ""), secret):
        app.logger.warning("Meta webhook signature verification failed")
        return jsonify({"error": "Invalid signature"}), 403

    for event in events:
        channel = _find_channel(event["platform"], event["external_id"])
        if not channel:
            app.logger.info("Meta event for unlinked channel %s/%s", event["platform"], event["external_id"])
            continue
        mid = event.get("mid")
        if mid:
            with get_connection() as conn:
                cur = conn.execute("INSERT OR IGNORE INTO meta_events (mid) VALUES (?)", (mid,))
            if cur.rowcount == 0:
                continue  # already handled (Meta redelivery)
        threading.Thread(target=_process_meta_event, args=(channel, event), daemon=True).start()

    return app.response_class("EVENT_RECEIVED", mimetype="text/plain")


# ---------------------------------------------------------------------------
# Business Profile (the AI's knowledge base + brand identity)
#
# One profile per client: the brand belongs to the business, so every login at a
# client shares it. The platform's own profile is org 0.
# ---------------------------------------------------------------------------
def _profile_scope_or_403():
    """The org to act on, or a 403 response for a login attached to no client."""
    org = profile_org()
    if org is None:
        return None, (jsonify({
            "error": "This login is not attached to a client, so it has no profile",
        }), 403)
    return org, None


@app.route("/api/profile", methods=["GET"])
@login_required
def get_business_profile():
    org, error = _profile_scope_or_403()
    if error:
        return error
    prof = profile_mod.ensure_profile(org, session.get("user_id"))
    return jsonify({"profile": profile_out(prof)})


@app.route("/api/profile", methods=["PUT"])
@client_admin_required
def update_business_profile():
    org, error = _profile_scope_or_403()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        prof = profile_mod.update_profile(org, data, session.get("user_id"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"profile": profile_out(prof)})


@app.route("/api/profile/knowledge", methods=["GET"])
@login_required
def business_profile_knowledge():
    """The exact text the AI receives as its knowledge base (for preview)."""
    org, error = _profile_scope_or_403()
    if error:
        return error
    prof = profile_mod.get_profile(org)
    text = profile_mod.build_knowledge(prof)
    return jsonify({"knowledge": text, "chars": len(text)})


@app.route("/api/profile/suggestions", methods=["GET"])
@login_required
def business_profile_suggestions():
    """Business facts the AI proposed, scoped to the profile being edited.

    The general approvals list is platform-wide for an owner. Business details is
    always one profile, so this endpoint keeps another client's suggestions out of
    it even when an operator is signed in.
    """
    org, error = _profile_scope_or_403()
    if error:
        return error
    rows = actions.list_approvals("pending", org_id=org)
    return jsonify({"suggestions": [row for row in rows
                                    if row.get("tool") == "profile_fact"]})


@app.route("/api/profile/seed-sample", methods=["POST"])
@client_admin_required
def business_profile_seed():
    org, error = _profile_scope_or_403()
    if error:
        return error
    prof = profile_mod.seed_sample_profile(org, session.get("user_id"))
    return jsonify({"profile": profile_out(prof)})


# ---------------------------------------------------------------------------
# Guided setup (client onboarding)
#
# The spoken welcome is per account. Setup is per client: a new client admin
# fills the Business Profile once, and a second admin at the same client resumes
# or reviews the same state. The client is taken from the signed session only.
# ---------------------------------------------------------------------------
def _setup_scope_or_403():
    """The selected client, or a 403 when the caller has no client context.

    Deliberately uses ``current_org`` rather than ``profile_org``: the owner
    without an acting client owns the platform profile but must not be offered a
    client's setup wizard.
    """
    org = current_org()
    if org is None:
        return None, (jsonify({
            "error": "Pick a client in the workspace switcher before setting up a "
                     "workspace.",
        }), 403)
    record = orgs_service.get_org(org)
    if not record:
        return None, (jsonify({"error": "That client could not be found."}), 404)
    return record, None


def _can_edit_setup():
    return (user_service.is_owner_role(session.get("role"))
            or session.get("role") == CLIENT_ADMIN_ROLE)


def _onboarding_payload(record, prof):
    missing = profile_mod.setup_missing(prof)
    completed_at = (record.get("setup_completed_at") or "").strip()
    dismissed_at = (record.get("setup_dismissed_at") or "").strip()
    can_edit = _can_edit_setup()
    return {
        "org_id": record.get("id"),
        # The name the agency gave this client: the wizard's starting value for the
        # business name, so the first field is not blank for a business we already know.
        "org_name": record.get("name") or "",
        "profile": profile_out(prof),
        "setup": {
            "completed_at": completed_at,
            "dismissed_at": dismissed_at,
            "needs_setup": not completed_at,
            "auto_open": bool(can_edit and not completed_at and not dismissed_at
                              and missing["missing_required"]),
            "can_edit": can_edit,
            **missing,
        },
    }


@app.route("/api/onboarding", methods=["GET"])
@login_required
def get_onboarding():
    record, error = _setup_scope_or_403()
    if error:
        return error
    org = record["id"]
    prof = profile_mod.ensure_profile(org, session.get("user_id"))
    return jsonify(_onboarding_payload(record, prof))


@app.route("/api/onboarding/complete", methods=["POST"])
@client_admin_required
def complete_onboarding():
    record, error = _setup_scope_or_403()
    if error:
        return error
    org = record["id"]
    prof = profile_mod.ensure_profile(org, session.get("user_id"))
    missing = profile_mod.setup_missing(prof)
    if missing["missing_required"]:
        return jsonify({
            "error": "Add your business name and description before finishing setup.",
            "missing_required": missing["missing_required"],
        }), 400
    saved = orgs_service.mark_setup_complete(org)
    return jsonify(_onboarding_payload(saved or record, prof))


@app.route("/api/onboarding/dismiss", methods=["POST"])
@client_admin_required
def dismiss_onboarding():
    record, error = _setup_scope_or_403()
    if error:
        return error
    org = record["id"]
    prof = profile_mod.ensure_profile(org, session.get("user_id"))
    saved = orgs_service.mark_setup_dismissed(org)
    return jsonify(_onboarding_payload(saved or record, prof))


# ---------------------------------------------------------------------------
# Clients (the platform console's onboarding surface)
#
# Operator only, and the HTTP shape of ``orgs.py``: this is where a client is
# created, given its first login, moved between plans and suspended. `create_org`
# seeds the first client_admin in the same call, so a client is never created
# unreachable - which is the failure an onboarding screen invites.
# ---------------------------------------------------------------------------
@app.route("/api/orgs", methods=["GET"])
@owner_required
def list_orgs():
    return jsonify({"orgs": orgs_service.list_orgs()})


@app.route("/api/orgs", methods=["POST"])
@owner_required
def create_org():
    try:
        org = orgs_service.create_org(request.get_json(silent=True) or {})
    except orgs_service.OrgError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"org": org}), 201


@app.route("/api/orgs/<int:org_id>", methods=["GET"])
@owner_required
def get_org(org_id):
    org = orgs_service.get_org(org_id)
    if not org:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"org": org, "users": orgs_service.list_org_users(org_id)})


@app.route("/api/orgs/<int:org_id>", methods=["PUT"])
@owner_required
def update_org(org_id):
    try:
        org = orgs_service.update_org(org_id, request.get_json(silent=True) or {})
    except orgs_service.OrgError as exc:
        return jsonify({"error": str(exc)}), 400
    if not org:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"org": org})


@app.route("/api/orgs/<int:org_id>", methods=["DELETE"])
@owner_required
def delete_org(org_id):
    try:
        removed = orgs_service.delete_org(org_id)
    except orgs_service.OrgError as exc:
        # 409, not 400: the request is valid, the client just is not empty yet.
        return jsonify({"error": str(exc)}), 409
    if not removed:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/orgs/<int:org_id>/users", methods=["POST"])
@owner_required
def add_org_user(org_id):
    try:
        users = orgs_service.add_org_user(org_id, request.get_json(silent=True) or {})
    except orgs_service.OrgError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"users": users}), 201


# ---------------------------------------------------------------------------
# Usage and credits
#
# The client sees its own balance and spend; the operator sees every client, can grant
# or correct credits, and owns the rate card. The numbers themselves are written by
# ``usage.py`` from the raw provider response, not recomputed here.
# ---------------------------------------------------------------------------
def _usage_days(default=30):
    try:
        return max(1, min(365, int(request.args.get("days") or default)))
    except (TypeError, ValueError):
        return default


def _hide_provider_names(payload):
    """White-label: a client sees kinds, agents and credits, never a provider or model.

    Stripped from the payload (not just the template) so the browser cannot read it
    either; the operator keeps every name on the platform screens.
    """
    for row in payload.get("rows") or []:
        row.pop("provider", None)
        row.pop("model", None)
    for item in payload.get("recent") or []:
        item.pop("model_returned", None)
        item.pop("model_configured", None)
    return payload


def _org_usage(org, days=30, pricing=False):
    org_id = org["id"] if org else None
    data = usage_service.summary(org_id, days=days)
    plan = (org or {}).get("plan") or "standard"
    balance = usage_service.balance_credits(org_id)
    allowance = usage_service.plan_allowance(plan)
    low_water = usage_service.low_water(allowance)
    data.update({
        "org_id": org_id,
        "org_name": (org or {}).get("name") or "",
        "plan": plan,
        "allowance": allowance,
        "low_water": low_water,
        "enforce": usage_service.enforcement_mode(),
        "balance": balance,
        # The sidebar gauge: credits used this month against the plan's credits (or what
        # was added when there is no plan).
        "spent": usage_service.spent_this_month(org_id),
        "added": usage_service.added_this_month(org_id),
        "low": balance is not None and balance <= low_water,
        "ledger": usage_service.ledger(org_id, limit=25) if org_id else [],
        "reconcile": usage_service.reconcile(org_id) if org_id else None,
    })
    if pricing:
        # Operator-only: what a credit sells for and the margin it carries. A client's
        # payload never contains these - their console shows credits and nothing else.
        data.update({
            "credit_usd": usage_service.credit_price(),
            "markup_percent": usage_service.credit_markup_percent(),
            "margin_percent": usage_service.credit_margin_percent(),
        })
    return data


@app.route("/api/usage", methods=["GET"])
@login_required
def usage_overview():
    """A client's own meter; the operator's cross-client overview when none is picked."""
    org = current_org()
    days = _usage_days()
    if org is None:
        if not is_owner():
            return jsonify({"error": "Pick a client first"}), 400
        rows = [{
            "id": item["id"], "name": item["name"], "plan": item["plan"],
            "status": item["status"],
            "balance": usage_service.balance_credits(item["id"]),
            "allowance": usage_service.plan_allowance(item["plan"]),
        } for item in orgs_service.list_orgs(limit=1000)]
        data = usage_service.summary(None, days=days)
        data.update({"org_id": None, "orgs": rows, "balance": None, "low": False,
                     "enforce": usage_service.enforcement_mode(),
                     "low_water": usage_service.low_water(),
                     "credit_usd": usage_service.credit_price(),
                     "markup_percent": usage_service.credit_markup_percent(),
                     "margin_percent": usage_service.credit_margin_percent(),
                     "missing_rates": rates_service.missing_rates()})
        return jsonify(data)

    data = _org_usage(orgs_service.get_org(org), days, pricing=is_owner())
    data["recent"] = usage_service.recent(org, limit=25)
    if not is_owner():
        _hide_provider_names(data)
    if is_owner():
        data["missing_rates"] = rates_service.missing_rates()
    return jsonify(data)


@app.route("/api/orgs/<int:org_id>/usage", methods=["GET"])
@owner_required
def org_usage(org_id):
    org = orgs_service.get_org(org_id)
    if not org:
        return jsonify({"error": "Not found"}), 404
    data = _org_usage(org, _usage_days(), pricing=True)
    data["recent"] = usage_service.recent(org_id, limit=50)
    data["missing_rates"] = rates_service.missing_rates()
    return jsonify(data)


@app.route("/api/orgs/<int:org_id>/credits", methods=["POST"])
@owner_required
def add_org_credits(org_id):
    """Grant a top-up, or correct a balance. Negative amounts are an adjustment."""
    org = orgs_service.get_org(org_id)
    if not org:
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    try:
        amount = float(data.get("credits"))
    except (TypeError, ValueError):
        return jsonify({"error": "credits must be a number"}), 400
    if amount == 0:
        return jsonify({"error": "credits cannot be zero"}), 400
    note = str(data.get("note") or "")[:200]
    if amount < 0 or data.get("reason") == "adjustment":
        balance = usage_service.adjust(org_id, amount, actor_id=session.get("user_id"),
                                       note=note)
    else:
        balance = usage_service.grant(org_id, amount, actor_id=session.get("user_id"),
                                      note=note)
    return jsonify({"balance": rates_service.credits(balance),
                    "reconcile": usage_service.reconcile(org_id)})


@app.route("/api/usage/grant-monthly", methods=["POST"])
@owner_required
def usage_grant_monthly():
    """Run the monthly allowance now. Idempotent, so a second press is harmless."""
    period = (request.get_json(silent=True) or {}).get("period") or None
    granted = usage_service.grant_monthly(period)
    return jsonify({"granted": granted, "period": period})


@app.route("/api/usage/rates", methods=["GET"])
@owner_required
def list_usage_rates():
    return jsonify({"rates": rates_service.list_rates(),
                    "built_in": rates_service.built_in_rates(),
                    "missing": rates_service.missing_rates()})


@app.route("/api/usage/rates", methods=["POST"])
@owner_required
def save_usage_rate():
    data = request.get_json(silent=True) or {}
    try:
        numbers = {
            field: float(data.get(field) or 0)
            for field in ("input_per_1m", "cached_input_per_1m", "cache_write_per_1m",
                          "output_per_1m", "per_unit")
        }
    except (TypeError, ValueError):
        return jsonify({"error": "rates must be numbers, in dollars"}), 400
    if min(numbers.values()) < 0:
        return jsonify({"error": "rates cannot be negative"}), 400
    numbers["note"] = str(data.get("note") or "")[:200]
    try:
        row = rates_service.set_rate(data.get("provider"), data.get("model"),
                                     data.get("kind") or "model", **numbers)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"rate": row}), 201


@app.route("/api/usage/rates/<int:rate_id>", methods=["DELETE"])
@owner_required
def delete_usage_rate(rate_id):
    rates_service.delete_rate(rate_id)
    return jsonify({"ok": True})


@app.route("/api/usage/reconciliation", methods=["GET"])
@owner_required
def list_usage_reconciliation():
    return jsonify({"rows": usage_service.reconciliations()})


@app.route("/api/usage/reconciliation", methods=["POST"])
@owner_required
def save_usage_reconciliation():
    """Our computed cost beside one provider invoice, for the month given."""
    data = request.get_json(silent=True) or {}
    try:
        row = usage_service.save_reconciliation(
            data.get("provider"), data.get("period"), data.get("billed_usd"),
            actor_id=session.get("user_id"), note=data.get("note") or "")
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc) or "billed_usd must be a number"}), 400
    return jsonify({"reconciliation": row}), 201


# ---------------------------------------------------------------------------
# Deliverables (the content a client publishes)
#
# Blogs, funnels and emails. The Library tab is the same list without a kind
# filter, because "everything the team produced" is exactly their union.
# ---------------------------------------------------------------------------
def _deliverable_for_request(deliverable_id):
    """A deliverable the caller may act on, or None. 404 for another client's."""
    item = deliverables_service.get_deliverable(deliverable_id)
    if not item or not can_access_org(item.get("org_id")):
        return None
    return item


def _studio_artifact(raw):
    """``(item, error)`` for the artifact a Studio request names.

    Deliberately stricter than ``_deliverable_for_request``. The operator may read any
    client's draft, but a Manager job belongs to exactly one client, and putting
    another client's page into its prompt copies that content into this tenant's
    transcript. So the draft must belong to the client this request is acting as.
    A signed-in user with no client picked gets a sentence, not a silent new draft.
    """
    try:
        named = studio_service.normalise(raw)
    except studio_service.StudioError as exc:
        return None, (jsonify({"error": str(exc)}), 400)
    if not named:
        return None, None
    kind, artifact_id = named
    if kind != "deliverable":
        return None, (jsonify({"error": "That kind of artifact is not editable yet."}), 400)
    item = _deliverable_for_request(artifact_id)
    if not item:
        return None, (jsonify({"error": "That draft was not found."}), 404)
    org = current_org()
    if org is None:
        return None, (jsonify({
            "error": "Pick a client in the workspace switcher before editing a draft - "
                     "the work has to belong to someone."
        }), 400)
    if item.get("org_id") != org:
        # Same answer as a missing row: never confirm another client's draft exists.
        return None, (jsonify({"error": "That draft was not found."}), 404)
    return item, None


@app.route("/api/deliverables", methods=["GET"])
@login_required
def list_deliverables():
    kind = deliverables_service.canonical_kind(request.args.get("kind") or "") or None
    if kind and kind not in deliverables_service.KINDS:
        return jsonify({"error": "kind must be one of: %s"
                                 % ", ".join(deliverables_service.KINDS)}), 400
    # The Studio asks which drafts the run it is watching just wrote. Scoped by the
    # same list_scope() as every other read, so a job id cannot be used to reach
    # another client's rows.
    job_filter = request.args.get("job_id")
    if job_filter not in (None, ""):
        try:
            job_filter = int(job_filter)
        except (TypeError, ValueError):
            return jsonify({"error": "job_id must be a number"}), 400
    else:
        job_filter = None
    scope = list_scope()
    return jsonify({
        "deliverables": deliverables_service.list_deliverables(
            kind, scope, job_id=job_filter,
            include_content=not _wants_summary()),
        "counts": deliverables_service.counts(scope),
        "kinds": list(deliverables_service.KINDS),
        "statuses": list(deliverables_service.STATUSES),
    })


@app.route("/api/deliverables/unowned", methods=["GET"])
@owner_required
def list_unowned_deliverables():
    """Drafts with no client. Only the operator can see or place them."""
    return jsonify({"deliverables": deliverables_service.list_unowned()})


@app.route("/api/deliverables/unowned/assign", methods=["POST"])
@owner_required
def assign_unowned_deliverables():
    """Give unowned drafts to one client. Only rows with org_id NULL are touched."""
    data = request.get_json(silent=True) or {}
    try:
        assigned = deliverables_service.assign_unowned(data.get("ids"), data.get("org_id"))
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"assigned": assigned})


def _media_for_request(media_id):
    """A media row the caller may act on, or None. 404 for another client's."""
    item = media_service.get_media(media_id)
    if not item or not can_access_org(item.get("org_id")):
        return None
    return item


@app.route("/api/media", methods=["GET"])
@login_required
def list_media():
    kind = (request.args.get("kind") or "").strip().lower() or None
    if kind and kind not in media_service.KINDS:
        return jsonify({"error": "kind must be one of: %s"
                                 % ", ".join(media_service.KINDS)}), 400
    try:
        rows = media_service.list_media(
            list_scope(), request.args.get("q") or "", kind)
    except media_service.MediaError as exc:
        return jsonify({"error": str(exc)}), 400
    base = request.host_url.rstrip("/")
    return jsonify({
        "media": [media_service.out(row, base) for row in rows],
        "max_bytes": media_service.max_bytes(),
        "kinds": list(media_service.KINDS),
    })


@app.route("/api/media", methods=["POST"])
@client_admin_required
def create_media():
    if current_org() is None:
        # A media row with no client is invisible to every workspace, the same rule
        # deliverables follow. Refuse before reading the upload.
        return jsonify({
            "error": "Pick a client in the workspace switcher first - media has to "
                     "belong to someone."
        }), 400
    limit = media_service.max_bytes()
    if request.content_length and request.content_length > limit + 1_000_000:
        return jsonify({"error": "That upload is larger than the %d MB limit."
                                 % (limit // 1_000_000)}), 413
    try:
        row = media_service.create_media(
            request.files.get("file"),
            current_org(),
            request.form.get("alt_text"),
            request.form.get("description"),
            created_by=session.get("user_id"),
        )
    except media_service.MediaTooLarge as exc:
        return jsonify({"error": str(exc)}), 413
    except media_service.MediaError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"media": media_service.out(
        row, request.host_url.rstrip("/"))}), 201


@app.route("/api/media/<int:media_id>", methods=["GET"])
@login_required
def get_media(media_id):
    row = _media_for_request(media_id)
    if not row:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"media": media_service.out(
        row, request.host_url.rstrip("/"))})


@app.route("/api/media/<int:media_id>", methods=["PUT"])
@client_admin_required
def update_media(media_id):
    row = _media_for_request(media_id)
    if not row:
        return jsonify({"error": "Not found"}), 404
    try:
        updated = media_service.update_media(
            media_id, request.get_json(silent=True) or {}, org_id=row.get("org_id"))
    except media_service.MediaError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"media": media_service.out(
        updated, request.host_url.rstrip("/"))})


@app.route("/api/media/<int:media_id>", methods=["DELETE"])
@client_admin_required
def delete_media(media_id):
    row = _media_for_request(media_id)
    if not row:
        return jsonify({"error": "Not found"}), 404
    if not media_service.delete_media(media_id, row.get("org_id")):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/deliverables", methods=["POST"])
@client_admin_required
def create_deliverable():
    if current_org() is None:
        # Same rule as a job: an unowned draft shows up in nobody's tab, so it is refused
        # here rather than saved where it cannot be found.
        return jsonify({
            "error": "Pick a client in the workspace switcher first - a draft has to "
                     "belong to someone."
        }), 400
    try:
        item = deliverables_service.create_deliverable(
            request.get_json(silent=True) or {},
            org_id=current_org(),
            created_by=session.get("user_id"),
        )
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"deliverable": item}), 201


@app.route("/api/deliverables/<int:deliverable_id>", methods=["GET"])
@login_required
def get_deliverable(deliverable_id):
    item = _deliverable_for_request(deliverable_id)
    if not item:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"deliverable": item})


@app.route("/api/deliverables/<int:deliverable_id>", methods=["PUT"])
@client_admin_required
def update_deliverable(deliverable_id):
    if not _deliverable_for_request(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    try:
        item = deliverables_service.update_deliverable(
            deliverable_id, request.get_json(silent=True) or {}
        )
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"deliverable": item})


@app.route("/api/deliverables/<int:deliverable_id>", methods=["DELETE"])
@client_admin_required
def delete_deliverable(deliverable_id):
    if not _deliverable_for_request(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    deliverables_service.delete_deliverable(deliverable_id)
    return jsonify({"ok": True})


@app.route("/api/deliverables/<int:deliverable_id>/versions", methods=["GET"])
@client_admin_required
def list_deliverable_versions(deliverable_id):
    """The content this draft had before its recent saves. It is the undo a review job
    cannot bypass."""
    if not _deliverable_for_request(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"versions": deliverables_service.versions(deliverable_id)})


@app.route("/api/deliverables/<int:deliverable_id>/versions/<int:version_id>/restore",
           methods=["POST"])
@client_admin_required
def restore_deliverable_version(deliverable_id, version_id):
    if not _deliverable_for_request(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    try:
        item = deliverables_service.restore_version(deliverable_id, version_id)
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    if not item:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"ok": True, "deliverable": item})


@app.route("/api/deliverables/<int:deliverable_id>/publish", methods=["POST"])
@client_admin_required
def publish_deliverable(deliverable_id):
    """Push a website page onto one of this client's sites.

    The write itself goes through ``provisioner``'s target, so it hits the same policy
    check and approval table as an agent-initiated write - the difference is only that
    this request records the decision instead of waiting for it.
    """
    if not _deliverable_for_request(deliverable_id):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    try:
        result = deliverables_service.publish_deliverable(
            deliverable_id,
            site_id=data.get("site_id"),
            actor=session.get("email") or session.get("name") or "operator",
            as_home=bool(data.get("as_home")),
            # A subpage target is explicit, never inferred from a title.
            relative=data.get("path") or data.get("relative"),
            # The console's publish dialog names the target and is the confirmation.
            replace=bool(data.get("replace")),
        )
    except deliverables_service.DeliverableError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


# ---------------------------------------------------------------------------
# Platform email (GoHighLevel)
#
# Operator-only. The GHL credentials are ordinary platform settings, read and written
# through /api/settings like every other deployment value; these routes cover what is
# not a scalar: senders, the custom-field catalogue, and a real test send.
# ---------------------------------------------------------------------------
@app.route("/api/platform/email", methods=["GET"])
@owner_required
def platform_email_status():
    import platform_mail

    fields = []
    error = ""
    if platform_mail.is_configured():
        try:
            fields = platform_mail.custom_fields()
        except platform_mail.MailError as exc:
            error = str(exc)
    return jsonify({
        "configured": platform_mail.is_configured(),
        "senders": platform_mail.senders(),
        "custom_fields": fields,
        "error": error,
        "invites": invites_service.list_invites(limit=50),
        "roles": list(invites_service.ROLES),
        "template": {
            "subject": settings.get("INVITE_SUBJECT"),
            "body": settings.get("INVITE_BODY_HTML") or invites_service.DEFAULT_BODY,
            "default_body": invites_service.DEFAULT_BODY,
            "expires_days": settings.get_int("INVITE_EXPIRES_DAYS", 7),
        },
        # The editor builds its chips and its preview from this, so the tokens it
        # advertises are exactly the ones render() fills.
        "tokens": [
            {"key": key, "label": label, "sample": sample}
            for key, label, sample in invites_service.TOKENS
        ],
    })


@app.route("/api/platform/email/test", methods=["POST"])
@owner_required
def platform_email_test():
    import platform_mail

    return jsonify(platform_mail.test_connection())


@app.route("/api/platform/email/senders", methods=["POST"])
@owner_required
def platform_email_save_sender():
    import platform_mail

    data = request.get_json(silent=True) or {}
    try:
        sender = platform_mail.save_sender(data, sender_id=data.get("id"))
    except platform_mail.MailError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"sender": sender}), 200 if data.get("id") else 201


@app.route("/api/platform/email/senders/<int:sender_id>", methods=["DELETE"])
@owner_required
def platform_email_delete_sender(sender_id):
    import platform_mail

    platform_mail.delete_sender(sender_id)
    return jsonify({"ok": True})


@app.route("/api/platform/email/send-test", methods=["POST"])
@owner_required
def platform_email_send_test():
    """Send a real email: the only reliable proof that a from-address is verified."""
    import platform_mail

    data = request.get_json(silent=True) or {}
    to = (data.get("to") or session.get("email") or "").strip()
    if not to:
        return jsonify({"error": "Give a recipient, or set your own account email"}), 400
    try:
        result = platform_mail.send(
            to,
            "AscendPlatform test email",
            "<p>This is a test from the platform's GoHighLevel sender.</p>"
            "<p>If you can read it, invitations will deliver.</p>",
        )
    except platform_mail.MailError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502
    return jsonify({"ok": True, "delivery": result})


# ---------------------------------------------------------------------------
# Invitations
#
# The link is password-equivalent, so it is emailed, single-use and expiring. Creating
# one also creates the (locked) account, which is why a failed send still leaves a
# usable invitation the operator can resend or hand over by copying the link.
# ---------------------------------------------------------------------------
def _invite_link(token):
    # /admin/ explicitly: "/" only redirects there, and relying on a redirect to carry
    # a fragment is asking for a broken link in some mail clients.
    return "%s/admin/#/accept/%s" % ((request.url_root or "").rstrip("/"), token)


@app.route("/api/invites", methods=["GET"])
@client_admin_required
def list_invites():
    org_id = request.args.get("org_id")
    if not is_owner():
        org_id = session.get("org_id")
        if not org_id:
            return jsonify({"error": "Pick a client before viewing invitations"}), 400
    else:
        try:
            org_id = int(org_id) if org_id not in (None, "") else None
        except (TypeError, ValueError):
            return jsonify({"error": "org_id must be a number"}), 400
    return jsonify({"invites": invites_service.list_invites(org_id=org_id)})


@app.route("/api/invites", methods=["POST"])
@client_admin_required
def create_invite():
    import platform_mail

    data = request.get_json(silent=True) or {}
    org_id = data.get("org_id")
    if not is_owner():
        org_id = session.get("org_id")
        if not org_id:
            return jsonify({"error": "Pick a client before inviting people"}), 400
    else:
        try:
            org_id = int(org_id) if org_id not in (None, "") else None
        except (TypeError, ValueError):
            return jsonify({"error": "org_id must be a number"}), 400
    try:
        invite, token = invites_service.create(
            data.get("email"),
            name=data.get("name") or "",
            org_id=org_id,
            role=data.get("role") or "client_admin",
            invited_by=session.get("user_id"),
        )
    except invites_service.InviteError as exc:
        return jsonify({"error": str(exc)}), 400

    subject, html = invites_service.render(
        invite, token, base_url=request.url_root, inviter=session.get("name") or ""
    )
    try:
        delivery = platform_mail.send(
            invite["email"], subject, html, custom_fields={"name": invite["name"]}
        )
    except platform_mail.MailError as exc:
        # The invitation exists and its link works - only the mail failed. Return the
        # invite anyway so the console can offer Resend or a copyable link.
        return jsonify({"invite": invite, "link": _invite_link(token), "error": str(exc)}), 502
    return jsonify({"invite": invite, "link": _invite_link(token), "delivery": delivery}), 201


def _can_manage_invite(invite):
    if not invite:
        return False
    return is_owner() or (session.get("org_id") is not None
                          and invite.get("org_id") == session.get("org_id"))


@app.route("/api/invites/<int:invite_id>/resend", methods=["POST"])
@client_admin_required
def resend_invite(invite_id):
    import platform_mail

    if not _can_manage_invite(invites_service.get_invite(invite_id)):
        return jsonify({"error": "Not found"}), 404
    try:
        invite, token = invites_service.resend(invite_id)
    except invites_service.InviteError as exc:
        return jsonify({"error": str(exc)}), 400
    subject, html = invites_service.render(
        invite, token, base_url=request.url_root, inviter=session.get("name") or ""
    )
    try:
        delivery = platform_mail.send(invite["email"], subject, html)
    except platform_mail.MailError as exc:
        return jsonify({"invite": invite, "link": _invite_link(token), "error": str(exc)}), 502
    return jsonify({"invite": invite, "link": _invite_link(token), "delivery": delivery})


@app.route("/api/invites/<int:invite_id>/revoke", methods=["POST"])
@client_admin_required
def revoke_invite(invite_id):
    if not _can_manage_invite(invites_service.get_invite(invite_id)):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"invite": invites_service.revoke(invite_id)})


# Public: the accept page has no session yet. The token is 256 bits of entropy, so the
# endpoint leaks nothing a bearer of the link does not already have.
@app.route("/api/invites/<token>", methods=["GET"])
def preview_invite(token):
    preview = invites_service.preview(token)
    if not preview:
        return jsonify({"error": "That invitation link is not valid."}), 404
    return jsonify({"invite": preview})


@app.route("/api/invites/accept", methods=["POST"])
def accept_invite():
    """Set the password and start the session - the whole point of the link."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object with the invitation token."}), 400
    password = data.get("password") or ""
    confirm = data.get("confirm_password")
    if confirm is not None and confirm != password:
        return jsonify({"error": "The two passwords do not match"}), 400
    problem = _check_new_password(password)
    if problem:
        return jsonify({"error": problem}), 400
    try:
        user = invites_service.accept(data.get("token"), password)
    except invites_service.InviteError as exc:
        return jsonify({"error": str(exc)}), 400

    if not account_is_active(user["role"], user["org_id"]):
        return _inactive_account()
    password_resets.revoke_all(user["id"])
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
            (now_str(), now_str(), user["id"]),
        )
    session.clear()
    _refresh_session(user)
    return jsonify({
        "ok": True,
        "user": {
            "id": user["id"],
            "email": user["email"],
            "name": user["name"],
            "role": user["role"],
            "is_owner": user_service.is_owner_role(user["role"]),
        },
    })


# ---------------------------------------------------------------------------
# Settings (operator-managed configuration)
#
# Two scopes. Platform fields (model keys, Pexels, the SSH limits) configure the
# deployment, so only the operator sees them. Client fields (SMTP) belong to one
# client and resolve per org, so a client admin configures their own mail.
#
# GET never returns a secret value: only whether it is set, where the effective
# value came from, and a short tail so keys can be told apart.
# ---------------------------------------------------------------------------
def settings_org(data=None):
    """The client bucket this settings request works in, or None for the platform.

    A client is always pinned to their own org - never read from request input. The
    operator defaults to the platform scope and may name a client with ``?org_id=N``
    (or in the body) to set that client up during onboarding.
    """
    if not is_owner():
        return current_org()
    raw = request.args.get("org_id")
    if not raw and data:
        raw = data.get("org_id")
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _settings_scope_or_403(data=None):
    """``(org, error)``. An unattached client login has no settings to show."""
    org = settings_org(data)
    if org is None and not is_owner():
        return None, (jsonify({"error": "This login is not attached to a client"}), 403)
    return org, None


def _client_settings_keys(org):
    """Keys a client is allowed to see and change on its own Settings page."""
    return {field["key"] for group in settings.all_for_ui(org)
            for field in group.get("fields") or []}


def _client_settings_history(rows, org):
    """Hide audit rows for backend-only groups from a client's own page."""
    if org is None or is_owner():
        return rows
    visible = _client_settings_keys(org)
    return [row for row in rows if row.get("key") in visible]


@app.route("/api/settings", methods=["GET"])
@client_admin_required
def get_settings():
    org, error = _settings_scope_or_403()
    if error:
        return error
    payload = {
        "groups": settings.all_for_ui(org),
        "history": _client_settings_history(settings.history(25, org), org),
        "scoped_to": org,
        "dry_run": actions.is_dry_run(),
    }
    if is_owner():
        # The console needs the client list to edit a client's own settings.
        payload["orgs"] = orgs_service.list_orgs()
        if org is not None:
            # Agency-only settings for this client. Never part of a client's payload.
            payload["managed_groups"] = settings.managed_for_ui(org)
    return jsonify(payload)


@app.route("/api/settings", methods=["PUT"])
@client_admin_required
def update_settings():
    """Save a batch. A blank secret means "leave the stored value alone"."""
    data = request.get_json(silent=True) or {}
    org, error = _settings_scope_or_403(data)
    if error:
        return error
    values = data.get("values") or {}
    clear = data.get("clear") or []
    if not isinstance(values, dict) or not isinstance(clear, (list, tuple)):
        return jsonify({"error": "values must be an object and clear a list"}), 400
    if org is not None and not is_owner():
        visible = _client_settings_keys(org)
        hidden = sorted((set(values) | set(clear)) - visible)
        if hidden:
            return jsonify({
                "error": ("%s is managed by Ascend, not editable here."
                          % ", ".join(hidden)),
            }), 400

    actor = session.get("email") or str(session.get("user_id") or "admin")
    if org is not None:
        actor = "%s (for client %s)" % (actor, org)
    try:
        changed = settings.update_many(values, clear, actor, org)
    except settings.SettingsError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        # An unexpected write failure must not reach the browser as a blank 500: the
        # toast shows this text, which is how the PostgreSQL "RETURNING id" bug would
        # have been identified in seconds instead of a round of guesswork.
        app.logger.exception("Settings update failed for %s", actor)
        return jsonify({"error": "Could not save (%s: %s)" % (type(exc).__name__, exc)}), 500
    app.logger.info(
        "Settings updated by %s: %s", actor, ", ".join(changed) or "(nothing changed)"
    )
    return jsonify({"changed": changed, "groups": settings.all_for_ui(org)})


@app.route("/api/settings/test/<group_id>", methods=["POST"])
@client_admin_required
def test_settings_group(group_id):
    """Run a group's live check - e.g. a real Pexels search with the saved key."""
    org, error = _settings_scope_or_403(request.get_json(silent=True) or {})
    if error:
        return error
    if not is_owner():
        # A client may test its own SMTP, never a platform group: running the provider
        # check would spend the agency's key and confirm that it exists.
        allowed = {group["id"] for group in settings.all_for_ui(org)}
        if group_id not in allowed:
            return jsonify({"error": "That configures the platform, not your workspace."}), 403
    return jsonify(settings.test(group_id, org))


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Agents (designatable roster)
#
# Platform-operator only: the roster is the product itself, not client data, so a
# client edits their own content rather than the team that writes it.
# ---------------------------------------------------------------------------
@app.route("/api/agents", methods=["GET"])
@owner_required
def list_agents():
    return jsonify({
        "agents": agent_roster.list_agents(),
        "tools": tool_registry.describe(),
        "providers": llm.list_providers(),
        "router": {
            "provider": (os.environ.get("AGENT_ROUTER_PROVIDER") or "deepseek").strip(),
            "model": (os.environ.get("AGENT_ROUTER_MODEL") or "").strip(),
        },
        "max_messages": int(os.environ.get("AGENT_MAX_MESSAGES", "20")),
    })


@app.route("/api/agents", methods=["POST"])
@owner_required
def create_agent():
    # ValueError covers a missing name and a duplicate one; the roster cannot contain
    # two agents with the same name because AutoGen identifies participants by name.
    try:
        return jsonify({"agent": agent_roster.create_agent(request.get_json(silent=True) or {})}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/agents/<int:agent_id>", methods=["PUT"])
@owner_required
def update_agent(agent_id):
    try:
        updated = agent_roster.update_agent(agent_id, request.get_json(silent=True) or {})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not updated:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"agent": updated})


@app.route("/api/agents/<int:agent_id>", methods=["DELETE"])
@owner_required
def delete_agent(agent_id):
    if not agent_roster.get_agent(agent_id):
        return jsonify({"error": "Not found"}), 404
    agent_roster.delete_agent(agent_id)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Servers (SSH targets the Operator may use)
#
# Platform-operator only. These are the *hosting fleet's* credentials, not client
# data: every route used to be @login_required, so any signed-in member could list
# the hosts, read their key paths, or delete them outright.
# ---------------------------------------------------------------------------
@app.route("/api/ssh-hosts", methods=["GET"])
@owner_required
def list_ssh_hosts():
    return jsonify({"hosts": servers_service.list_hosts(), "dry_run": actions.is_dry_run()})


@app.route("/api/ssh-hosts", methods=["POST"])
@owner_required
def create_ssh_host():
    data = request.get_json(silent=True) or {}
    if not (data.get("host") or "").strip():
        return jsonify({"error": "host is required"}), 400
    return jsonify({"host": servers_service.create_host(data)}), 201


@app.route("/api/ssh-hosts/<int:host_id>", methods=["PUT"])
@owner_required
def update_ssh_host(host_id):
    updated = servers_service.update_host(host_id, request.get_json(silent=True) or {})
    if not updated:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"host": updated})


@app.route("/api/ssh-hosts/<int:host_id>", methods=["DELETE"])
@owner_required
def delete_ssh_host(host_id):
    if not servers_service.get_host(host_id):
        return jsonify({"error": "Not found"}), 404
    servers_service.delete_host(host_id)
    return jsonify({"ok": True})


@app.route("/api/ssh-hosts/<int:host_id>/test", methods=["POST"])
@owner_required
def test_ssh_host(host_id):
    """Connect and run a read-only probe. Never mutates anything."""
    host = servers_service.get_host(host_id)
    if not host:
        return jsonify({"error": "Not found"}), 404
    target = "%s@%s:%s" % (host["username"], host["host"], host["port"])
    if actions.is_dry_run():
        return jsonify({
            "ok": False, "dry_run": True, "target": target,
            "output": "dry-run: set ALLOW_LIVE_ACTIONS=1 to probe a real server",
        })
    try:
        result = ssh_tool.check(host)
    except Exception as exc:
        result = {"ok": False, "target": target, "output": "%s: %s" % (type(exc).__name__, exc)}
    return jsonify(result)


# ---------------------------------------------------------------------------
# Sites (hosting)
# ---------------------------------------------------------------------------
def _site_for_request(site_id):
    """Load a site the caller is allowed to act on, or None.

    The platform owner may act on any client's site; a client only on one in their
    own org. Cross-tenant access returns 404 rather than 403 on purpose - a client
    should not be able to probe which site ids exist.
    """
    site = sites_service.get_site(site_id)
    if not site or not can_access_org(site.get("org_id")):
        return None
    return site


@app.route("/api/sites", methods=["GET"])
@login_required
def list_sites():
    """The caller's websites, plus the deploy targets they may choose.

    The server IP is included for everyone - a client has to point their DNS at it,
    which is the whole model. The SSH host list is *not*: it is the hosting fleet's
    own infrastructure, and it used to be returned to every signed-in user.
    """
    targets = [{"value": "local", "label": "This server (local)"}]
    if is_owner():
        for host in servers_service.list_hosts():
            if host["enabled"]:
                targets.append({
                    "value": str(host["id"]),
                    "label": "%s (%s@%s)" % (host["label"], host["username"], host["host"]),
                })
    return jsonify({
        "sites": sites_service.list_sites(
            list_scope(), include_content=not _wants_summary()),
        "targets": targets,
        "dry_run": actions.is_dry_run(),
        "server_ip": provisioner.SERVER_IP,
    })


@app.route("/api/platform/domains", methods=["GET"])
@owner_required
def platform_domains():
    """Every connected domain, or one client's domains with ``?org_id=N``."""
    raw = request.args.get("org_id")
    org_id = None
    if raw not in (None, ""):
        try:
            org_id = int(raw)
        except (TypeError, ValueError):
            return jsonify({"error": "org_id must be a number"}), 400
    rows, counts = sites_service.platform_domains(org_id=org_id)
    return jsonify({
        "domains": rows,
        "counts": counts,
        "org_id": org_id,
        "dry_run": actions.is_dry_run(),
        "server_ip": provisioner.SERVER_IP,
    })


@app.route("/api/sites", methods=["POST"])
@client_admin_required
def create_site():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object with a domain."}), 400
    domain = (data.get("domain") or "").strip().lower()
    if not tool_policy.check_domain(domain).allowed:
        return jsonify({"error": "That is not a valid domain name"}), 400
    # Domains stay globally unique: two clients cannot both own acme.com.
    if sites_service.get_site_by_domain(domain):
        return jsonify({"error": "That domain is already configured"}), 409
    # The tenant comes from the session, never from the payload. The operator may still
    # name one explicitly, but acting as a client is enough: before this fallback, a site
    # created while "acting as" a client was saved with org_id NULL - no client could see
    # it, and the DNS sweep skipped it, so a correctly-pointed domain looked undetected.
    org_id = current_org()
    if is_owner() and data.get("org_id"):
        org_id = data.get("org_id")
    try:
        site = sites_service.create_site(
            data, owner_id=session["user_id"], org_id=org_id)
    except sites_service.SiteError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"site": site}), 201


@app.route("/api/sites/<int:site_id>", methods=["GET"])
@login_required
def get_site(site_id):
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"site": site})


@app.route("/api/sites/<int:site_id>", methods=["PUT"])
@client_admin_required
def update_site(site_id):
    if not _site_for_request(site_id):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send a JSON object of fields to change."}), 400
    try:
        updated = sites_service.update_site(site_id, data)
    except sites_service.SiteError as exc:
        return jsonify({"error": str(exc)}), 400
    if not updated:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"site": updated})


@app.route("/api/sites/<int:site_id>", methods=["DELETE"])
@client_admin_required
def delete_site(site_id):
    """Disconnect a domain, then remove its record.

    This is intentionally not a row-only delete: doing that left the Caddy site block in
    place and the domain kept serving. The vhost is removed and Caddy reloaded first; the
    row is kept on failure so the operator can retry. Website files and history stay.
    """
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    legacy = site.get("org_id") is None or orgs_service.get_org(site.get("org_id")) is None
    result = sites_service.disconnect_site(
        site_id, actor=session.get("email") or session.get("name") or "operator",
        legacy_cleanup=legacy)
    if not result.get("ok"):
        return jsonify({"error": result.get("error") or "The domain could not be removed.",
                        "result": result}), 409 if result.get("busy") else 400
    return jsonify(result)


@app.route("/api/sites/<int:site_id>/dns", methods=["GET"])
@login_required
def site_dns(site_id):
    """The exact DNS records to create, plus what the domain resolves to now."""
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    return jsonify({
        "site": site,
        "records": provisioner.dns_records(site["domain"]),
        "check": provisioner.check_dns(site["domain"]),
        "server_ip": provisioner.SERVER_IP,
    })


@app.route("/api/sites/<int:site_id>/check", methods=["POST"])
@login_required
def check_site(site_id):
    """Re-check DNS. Read-only, so it needs no approval."""
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    info = provisioner.check_dns(site["domain"])
    updated = sites_service.update_site(site_id, {
        "dns_last_ip": ", ".join(info["resolved"])[:200],
        "dns_last_check": now_str(),
        "status": "dns_ok" if (info["ok"] and site["status"] != "live") else site["status"],
    })
    # Green DNS is the moment provisioning can succeed, so do not make the user wait for
    # the hourly sweep or press a second button. A member may look at the records but
    # only a client admin may start a write, which is the same rule as /provision.
    job = None
    needs = bool(info["ok"] and updated and updated.get("status") != "live")
    if needs and (is_owner() or session.get("role") == CLIENT_ADMIN_ROLE):
        job = sites_service.queue_provision(updated, session.get("user_id"))
    return jsonify({"site": updated, "check": info, "provision": job,
                    "needs_provision": needs})


# ---------- The spoken assistant ----------
# Gemini is the mouth; our agents are the hands. The browser holds the Live socket directly
# using a one-use token minted here, so the key never leaves the server and no WSGI worker
# holds a WebSocket open. The model gets two functions: delegate_to_team creates a normal
# manager job, and answer_team_question continues the job that asked the user a question -
# so every guard a typed request passes applies to a spoken one.

_VOICE_TURNS = {}


def _voice_public(payload):
    """Strip provider and model details from a voice payload for a non-owner.

    The endpoint is deliberately kept: it is the Google WebSocket URL the browser must
    open, not a secret. Removing it made a client-role session connect to
    ``undefined?access_token=...`` and fail as an opaque WebSocket close (1006). The
    model, API version, provider hints and available-model lists are still hidden.
    """
    if is_owner():
        return payload
    for key in ("model", "model_note", "api_version", "default_model", "voice",
                "available_models", "elsewhere", "hint", "transcription"):
        payload.pop(key, None)
    return payload


def _client_voice_reason(reason):
    """Keep the minutes message; replace provider setup errors with plain language."""
    text = str(reason or "")
    if "minute" in text.lower():
        return text
    return ("Voice is not available right now. Please type your request, or ask your "
            "agency to check the voice setup.")


@app.route("/api/voice/status", methods=["GET"])
@login_required
def voice_status():
    import voice

    # The model probe spends one request on Google's model list, so only the operator's
    # Settings screen may ask for it.
    probe = is_owner() and request.args.get("probe") in ("1", "true", "yes")
    payload = voice.status(session.get("user_id"), probe=probe)
    _voice_public(payload)
    if not is_owner() and payload.get("reason"):
        payload["reason"] = _client_voice_reason(payload["reason"])
    return jsonify(payload)


@app.route("/api/voice/session", methods=["POST"])
@login_required
def voice_session():
    """Mint a one-use token and the setup message that goes with it."""
    import voice

    state = voice.status(session.get("user_id"))
    if not state["available"]:
        expired = "minutes" in state["reason"]
        reason = state["reason"]
        if not is_owner():
            reason = _client_voice_reason(reason)
        payload = {"error": reason, "fallback": "text"}
        if is_owner():
            payload["model"] = state["model"]
        return jsonify(payload), 429 if expired else 400
    availability = voice.model_availability()
    if availability.get("checked") and not availability.get("ok"):
        if not is_owner():
            return jsonify({"error": "Voice is not available right now.",
                            "fallback": "text"}), 400
        # Do not open a socket that will sit silent until the 12-second setup timer.
        return jsonify({
            "error": availability["error"],
            "fallback": "text",
            "model": availability["model"],
            "api_version": availability["version"],
            "available_models": availability.get("available_models") or [],
            "elsewhere": availability.get("elsewhere") or [],
            "hint": ("Open Settings -> Voice -> Test. The Live voice model is separate "
                     "from the Gemini text model in AI providers."),
        }), 400
    data = request.get_json(silent=True) or {}
    page = str(data.get("page") or "").strip()[:40]
    intro = bool(data.get("intro"))
    org = orgs_service.get_org(current_org()) if current_org() else None
    org_name = str((org or {}).get("name") or "")
    setup_message = voice.setup(org_name=org_name, page=page, intro=intro,
                                role=str(session.get("role") or ""))
    try:
        token = voice.mint(live_setup=setup_message["setup"])
    except voice.VoiceError as exc:
        # The key is never in this message, and never logged.
        app.logger.warning("Voice session mint failed: %s", exc)
        payload = {"error": str(exc), "fallback": "text"}
        if is_owner():
            payload["model"] = voice.model()
            payload["api_version"] = voice.api_version()
        else:
            payload["error"] = _client_voice_reason(exc)
        return jsonify(payload), 502
    # Counted up front, not on hang-up: a browser that never closes the socket cleanly must
    # not become free minutes. The microphone is opened before this route is called, so a
    # refused permission no longer spends a session.
    voice.record_use(session.get("user_id"), voice.SESSION_SECONDS)
    # The reservation is recorded, not charged. The Live socket is browser->Google, so the
    # only honest measure of what was used is how long this token stays open: the browser
    # posts it back when the user stops, and the scheduler settles any that never return.
    voice_token = ""
    try:
        import usage as usage_service

        voice_token = usage_service.open_voice_session(
            current_org(), session.get("user_id"), voice.SESSION_SECONDS,
            provider="gemini", model=voice.model())
    except Exception:
        pass          # a broken meter must not stop the session
    session["voice_calls"] = 0
    # A new spoken session must not inherit the previous session's answer target. The voice
    # can still ask about the job, but only this session's question may be answered.
    session.pop("voice_job_id", None)
    return jsonify(_voice_public({
        "token": token,
        "session_id": voice_token,
        "setup": setup_message,
        "endpoint": voice.socket_url(),
        "model": voice.model(),
        "model_note": voice.model_note(),
        "api_version": voice.api_version(),
        "seconds": voice.SESSION_SECONDS,
        "calls": voice.SESSION_CALLS,
        "remaining_minutes": round(voice.remaining_minutes(session.get("user_id")), 1),
    }))


@app.route("/api/voice/usage", methods=["POST"])
@login_required
def voice_usage():
    """Settle one spoken session: the browser posts its token when the user stops.

    A token rather than a number of seconds: the server measures elapsed time from the
    mint, so a client cannot claim a shorter session. The reservation is the ceiling.
    """
    import usage as usage_service

    data = request.get_json(silent=True) or {}
    token = data.get("session_id") or request.form.get("session_id") or ""
    if not token:
        # sendBeacon may arrive as text/plain; read the body rather than lose the close.
        try:
            token = (json.loads(request.get_data(as_text=True) or "{}") or {}).get(
                "session_id") or ""
        except (TypeError, ValueError):
            token = ""
    settled = usage_service.settle_voice_session(token,
                                                 user_id=session.get("user_id"))
    if not settled:
        return jsonify({"error": "That voice session is not open."}), 409
    return jsonify(settled)


def _voice_assistant_session(raw):
    """``(assistant_session, error_response)`` for a spoken request.

    The voice is one door into the same thread as typing. A supplied id is checked
    against this user and acting client; a missing id is allowed for the scripted
    welcome, which creates a session only when the user asks for real work. A supplied
    but unknown id is a 404, never a silent new thread - the caller clears and retries.
    """
    if raw in (None, ""):
        return None, None
    try:
        session_id = int(raw)
    except (TypeError, ValueError):
        return None, (jsonify({"error": "session_id must be a number"}), 400)
    assistant_session = assistant_service.get_session(
        session_id, session.get("user_id"), current_org())
    if not assistant_session:
        return None, (jsonify({"error": "That chat was not found"}), 404)
    return assistant_session, None


@app.route("/api/voice/tool", methods=["POST"])
@login_required
def voice_tool():
    """The voice tools: delegate work, remember a rule, answer questions, publish a page.

    The browser relays these calls because the socket is browser-direct. That is safe because
    this route - not the model - is what executes: it needs a login, takes the tenant from the
    session, and starts the same manager job a typed request would. An answer is bound to the
    job this browser's voice session started; the model never supplies a job id.
    """
    import profile as profile_mod
    import voice

    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "")
    if name not in ("delegate_to_team", "remember_preference", "answer_team_question",
                    "publish_page", "list_domains", "suggest_next"):
        return jsonify({"error": "The voice may only delegate to the team, remember a "
                                 "writing rule, answer its questions, publish a page, "
                                 "list domains, or suggest next steps."}), 403
    # The voice can talk with Gemini alone, but the team it delegates to needs a chat
    # provider. Refuse before creating a job that would only fail in the transcript.
    import llm

    calls = int(session.get("voice_calls") or 0)
    if calls >= voice.SESSION_CALLS:
        return jsonify({"error": "That is plenty for one spoken session - say continue, or "
                                 "type it in the Assistant."}), 429
    turn = str(data.get("turn_id") or "").strip()
    seen = _VOICE_TURNS.setdefault(str(session.get("user_id")), {})
    if turn and turn in seen:
        # A model retry must not create the same job twice.
        return jsonify({"ok": True, "job_id": seen[turn], "duplicate": True,
                        "message": "Already on it."}), 200

    args = data.get("args") or {}
    if not isinstance(args, dict):
        args = {}

    if name == "list_domains":
        org = current_org()
        if org is None:
            return jsonify({"error": "Pick a client first; a domain belongs to one."}), 400
        rows = sites_service.list_sites(org, include_content=False)
        domains = [{
            "id": row.get("id"),
            "domain": row.get("domain") or "",
            "status": row.get("status") or "",
            "url": row.get("url") or (("https://" + row["domain"]) if row.get("domain") else ""),
        } for row in rows if row.get("domain")]
        names = ", ".join(item["domain"] for item in domains) or "none yet"
        return jsonify({
            "ok": True,
            "domains": domains,
            "message": "Your domains: %s." % names,
        }), 200

    if name == "suggest_next":
        org = current_org()
        if org is None:
            return jsonify({"error": "Pick a client first; suggestions belong to one."}), 400
        include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
        data = recommendations_service.get(
            org, include_admin=include_admin, requester_id=session.get("user_id"))
        rows = data.get("recommendations") or []
        message = ("Next steps: " + "; ".join(item.get("title") or "Next step"
                                              for item in rows[:4])
                   if rows else "No urgent next steps right now.")
        return jsonify({"ok": True, "recommendations": rows,
                        "message": message}), 200

    if name == "remember_preference":
        preference = str(args.get("preference") or "").strip()
        if not preference:
            return jsonify({"error": "There was no rule to save."}), 400
        org = current_org()
        if org is None:
            return jsonify({"error": "Pick a client first; a rule belongs to one."}), 400
        saved, message = profile_mod.add_preference(
            org, preference, owner_id=session.get("user_id"))
        session["voice_calls"] = calls + 1
        return jsonify({"ok": saved, "saved": saved, "message": message})

    if name == "publish_page":
        # The one write the voice performs itself. The spoken yes is the decision, so the

        # audit row is the same shape as the Publish button - but only the page validated

        # here can go out, and only to this client's site.

        item, artifact_error = _studio_artifact(data.get("artifact"))
        if artifact_error:
            return artifact_error
        if not item:
            return jsonify({"error": "Open the page you want to publish on the canvas "
                                     "first."}), 400
        if (item.get("kind") or "") != "website":
            return jsonify({"error": "Only a website page is published to a site."}), 400
        if turn and seen.get(turn):
            return jsonify({"ok": True, "duplicate": True,
                            "message": "Already published."})
        org_id = item.get("org_id")
        candidates = sites_service.list_sites(org_id)
        wanted = str(args.get("site_domain") or args.get("domain") or "").strip().lower()
        site = None
        if wanted:
            site = next((s for s in candidates
                         if (s.get("domain") or "").lower() == wanted), None)
            if not site:
                return jsonify({"error": "No site with that domain for this client.",
                                "domains": [s["domain"] for s in candidates[:8]]}), 404
        elif item.get("site_id"):
            site = sites_service.get_site(int(item["site_id"]))
        elif len(candidates) == 1:
            site = candidates[0]
        elif candidates:
            return jsonify({"error": "This client has several sites. Ask which domain to "
                                     "publish to.",
                            "domains": [s["domain"] for s in candidates[:8]]}), 400
        if not site:
            return jsonify({"error": "This client has no site yet. Add a domain in the "
                                     "Domains tab first."}), 400
        actor = session.get("email") or session.get("name") or "operator"
        as_home = bool(args.get("as_home") or args.get("home"))
        replace = bool(args.get("replace"))
        try:
            result = deliverables_service.publish_deliverable(
                item["id"], site_id=site["id"], actor=actor,
                as_home=as_home,
                relative=str(args.get("path") or args.get("subpage") or "").strip(),
                replace=replace)
        except deliverables_service.DeliverableError as exc:
            return jsonify({"error": str(exc)}), 400
        if turn:
            seen[turn] = "publish"
        if result.get("dry_run"):
            message = "[dry-run] would publish %r to %s" % (item.get("title"),
                                                            site["domain"])
        else:
            message = "Published %r to %s: %s" % (item.get("title"), site["domain"],
                                                  result.get("url") or "")
        if result.get("warning"):
            message += ". " + result["warning"]
        return jsonify({"ok": True, "url": result.get("url") or "",
                        "message": message})

    if name == "answer_team_question":
        answers = args.get("answers", args.get("answer", ""))
        if isinstance(answers, (list, tuple)):
            answers = " ".join(str(part) for part in answers if str(part).strip())
        answers_text = str(answers or "").strip()[:4000]
        if not answers_text:
            return jsonify({"error": "answer_team_question needs the user's answer"}), 400
    else:
        instruction_text = str(args.get("instruction") or "").strip()
        if not instruction_text:
            return jsonify({"error": "delegate_to_team needs an instruction"}), 400

    # The Studio's voice session names the draft on screen. Validate before the provider
    # check: a draft the caller may not touch is a 404 whether or not a key is configured.
    artifact_item, artifact_error = (None, None)
    if name == "delegate_to_team":
        artifact_item, artifact_error = _studio_artifact(data.get("artifact"))
        if artifact_error:
            return artifact_error

    if not llm.configured_providers():
        return jsonify({"error": "The team's assistant is not configured. Add an AI "
                                 "provider key in Settings -> AI providers."}), 503

    assistant_session = None
    if name in ("delegate_to_team", "answer_team_question"):
        assistant_session, session_error = _voice_assistant_session(
            data.get("session_id"))
        if session_error:
            return session_error
    created_thread = False

    if name == "answer_team_question":
        previous_id = session.get("voice_job_id")
        if not previous_id:
            return jsonify({"error": "The team is not waiting for an answer."}), 409
        try:
            previous = _job_for_request(int(previous_id))
        except (TypeError, ValueError):
            previous = None
        if (not previous
                or previous.get("requester_id") != session.get("user_id")):
            return jsonify({"error": "The team is not waiting for an answer."}), 409
        events = jobs.get_events(previous["id"], 0)
        asked = [event for event in events
                 if event.get("source") == "Manager" and event.get("type") == "question"]
        if not asked:
            return jsonify({"error": "The team is not waiting for an answer."}), 409
        try:
            parsed = json.loads(asked[-1].get("content") or "[]")
        except (TypeError, ValueError):
            parsed = [str(asked[-1].get("content") or "").strip()]
        if isinstance(parsed, str):
            parsed = [parsed]
        questions = [str(question).strip() for question in parsed
                     if str(question).strip()][:3] if isinstance(parsed, list) else []
        if not questions:
            return jsonify({"error": "The team asked a question, but it could not be read."}), 409

        # A manager turn is one question/answer boundary. The answer starts the next turn
        # with the previous prompt in front of it, which is what the console does with its
        # history. The conversation stays in the same client's jobs and audit trail.
        context = str(previous.get("prompt") or "").strip()
        if len(context) > 4000:
            context = context[:4000] + "…"
        question_text = "\n".join(" - " + question for question in questions)
        prompt = (
            "[Voice follow-up - continue the same request; do not start a new one]\n"
            "Previous request or context:\n%s\n\n"
            "The team asked the user:\n%s\n\n"
            "The user answered:\n%s\n\n"
            "Continue the same request now, using these answers. Do not ask those questions "
            "again. If something essential is still missing, ask at most one new brief "
            "question with ask_user; otherwise finish the work and report what you did."
            % (context or "(none stored)", question_text, answers_text)
        )
        if assistant_session is None:
            assistant_session = assistant_service.create_session(
                session.get("user_id"), current_org(), title=answers_text,
                deliverable_id=previous.get("deliverable_id"))
            created_thread = True
        job_id = jobs.create_job(
            "Voice follow-up", prompt, session.get("user_id"), "selector", "chat",
            org_id=previous.get("org_id"),
            deliverable_id=previous.get("deliverable_id"),
            read_only=bool(previous.get("read_only")))
        if created_thread:
            # The scripted welcome had no thread. This answer is the first real turn,
            # so link it to the job and let record_reply_for_job store the answer.
            assistant_service.add_message(assistant_session["id"], "user", answers_text,
                                          job_id=job_id)
        jobs.submit(job_id)
        session["voice_job_id"] = job_id
        if turn:
            seen[turn] = job_id
            if len(seen) > 50:
                seen.clear()
        session["voice_calls"] = calls + 1
        return jsonify({"ok": True, "job_id": job_id, "continued": True,
                        "session_id": assistant_session["id"],
                        "message": "The team has your answer and is continuing."}), 202

    # The draft on screen stays first: answer_team_question copies this prompt with a
    # 4000-character cap, and the draft id must never be what gets cut. The conversation
    # is next, compact and newest-first-trimmed; the instruction is last.
    block = (studio_service.deliverable_block(artifact_item, content_limit=2600)
             if artifact_item else "")
    history = ""
    if assistant_session:
        budget = max(400, 3600 - len(block) - len(instruction_text) - 80)
        history = assistant_service.history_text(
            assistant_session["id"], limit=6, width=300, max_chars=budget)
    history_block = ("Conversation so far:\n" + history) if history else ""
    voice_prompt = "\n\n".join(
        part for part in (block, history_block, instruction_text) if part)
    if assistant_session is None:
        # The scripted welcome had no thread. The first real request starts one; the
        # request is linked to the job so record_reply_for_job stores the answer.
        assistant_session = assistant_service.create_session(
            session.get("user_id"), current_org(), title=instruction_text,
            deliverable_id=(artifact_item["id"] if artifact_item else None))
        created_thread = True
    import intent

    job_id = jobs.create_job("Voice request", voice_prompt, session.get("user_id"),
                             "selector", "chat", org_id=current_org(),
                             deliverable_id=(artifact_item["id"] if artifact_item else None),
                             read_only=intent.looks_read_only(instruction_text))
    if created_thread:
        assistant_service.add_message(assistant_session["id"], "user", instruction_text,
                                      job_id=job_id)
    jobs.submit(job_id)
    session["voice_job_id"] = job_id
    if turn:
        seen[turn] = job_id
        if len(seen) > 50:
            seen.clear()
    session["voice_calls"] = calls + 1
    return jsonify({"ok": True, "job_id": job_id,
                    "session_id": assistant_session["id"],
                    "message": "Working on it - the team has the request."}), 202


@app.route("/api/domains/audit", methods=["POST"])
@client_admin_required
def domains_audit():
    """Check every domain this client has against the server's current address.

    After a move, the domains that still point at the old IP are silent: the site keeps
    loading from the old machine until somebody notices. One DNS lookup each is cheap, and
    the answer is more useful than a green tick on a page nobody re-reads.
    """
    import sites as sites_service

    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    domains = [row["domain"] for row in sites_service.list_sites(org, limit=100)
               if row.get("domain")]
    rows = provisioner.audit_domains(domains)
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return jsonify({"checked": len(rows), "counts": counts, "rows": rows,
                    "server_ip": rows[0]["expected"] if rows else provisioner.server_ip()})


@app.route("/api/domains/preview", methods=["POST"])
@login_required
def domain_preview():
    """Type a domain, get the records to copy - the way GoHighLevel does it.

    Reads DNS and writes nothing, so it is safe to call while somebody is still typing, and
    it must not create a site before the person has decided the domain is right.
    """
    data = request.get_json(silent=True) or {}
    raw = str(data.get("domain") or "").strip().lower()
    domain = re.sub(r"^https?://", "", raw).split("/")[0].strip().strip(".")
    if not re.match(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$", domain or ""):
        return jsonify({"error": "That does not look like a domain - try example.com"}), 400
    report = provisioner.dns_report(domain)
    expected = report["expected"]
    warnings = []
    if not expected:
        warnings.append("This server has no public IP configured yet, so the records would "
                        "have nothing to point at. Set it in Settings, or wait for detection.")
    if report.get("proxied"):
        warnings.append("This domain currently resolves through Cloudflare, so the certificate "
                        "cannot be issued until the record is DNS-only.")
    return jsonify({
        "domain": domain,
        "records": provisioner.dns_records(domain, expected),
        "copy_all": provisioner.dns_records_text(domain, expected),
        "server_ip": expected,
        "server_ip_source": report["expected_source"],
        "warnings": warnings,
        "report": report,
    })


@app.route("/api/sites/<int:site_id>/dns-report", methods=["GET"])
@login_required
def site_dns_report(site_id):
    """The Domains tab: every record with its own verdict, and where the IP came from."""
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    report = provisioner.dns_report(site["domain"])
    # One handshake per panel open: it is what tells the tab whether a certificate exists
    # and until when, and on a site nobody has visited it is also what asks Caddy for one.
    probe = provisioner.live_probe(site["domain"])
    return jsonify({
        "site": site,
        "report": report,
        "records": provisioner.dns_records(site["domain"], report["expected"]),
        "server_ip": report["expected"],
        "server_ip_source": report["expected_source"],
        "probe": probe,
        # Only a probe may claim HTTPS works - a finished job has not proven anything.
        "ssl_status": site.get("ssl_status"),
        "ssl_verified": probe["ok"] or site.get("ssl_status") == "verified",
    })


@app.route("/api/sites/<int:site_id>/verify", methods=["POST"])
@login_required
def verify_site(site_id):
    """Re-check DNS *and* knock on the site over HTTPS. Read-only, so no approval.

    The probe is the only thing allowed to call a site live: a finished job proves that
    files were written, not that a certificate exists.
    """
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    report = provisioner.dns_report(site["domain"])
    probe = provisioner.live_probe(site["domain"])
    fields = {
        "dns_last_ip": ", ".join(report["resolved"])[:200],
        "dns_last_check": now_str(),
    }
    if probe["ok"]:
        fields["status"] = "live"
        fields["ssl_status"] = "verified"
        fields["url"] = "https://" + site["domain"]
        fields["last_error"] = ""
    else:
        fields["ssl_status"] = "failed" if probe["error"] else "pending"
        fields["last_error"] = (probe["hint"] or probe["error"])[:200]
        if site["status"] != "live":
            fields["status"] = "dns_ok" if report["ok"] else "pending_dns"
    updated = sites_service.update_site(site_id, fields)
    # DNS is right but nothing answers: that is exactly the state provisioning exists to
    # fix, so queue it here too rather than leaving the user to guess the next step. The
    # same rule as /check: looking is open to a member, starting a write is not.
    job = None
    needs = bool(report["ok"] and not probe["ok"])
    if needs and (is_owner() or session.get("role") == CLIENT_ADMIN_ROLE):
        job = sites_service.queue_provision(updated or site)
    return jsonify({"site": updated, "report": report, "probe": probe,
                    "needs_provision": needs, "provision": job})


@app.route("/api/sites/<int:site_id>/provision", methods=["POST"])
@client_admin_required
def provision_site(site_id):
    """Queue provisioning as a job, so its transcript and approvals stream live."""
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    # Double-clicking Provision used to queue two runs that wrote the same two files and
    # asked for two approvals. One run per site at a time is the whole point.
    existing = sites_service.open_provision_job(site)
    if existing:
        return jsonify({"job": existing, "site": site, "already": True}), 200
    job = sites_service.queue_provision(site, session.get("user_id"), manual=True)
    if not job:
        # Lost a race with the hourly sweep between the check above and the insert.
        return jsonify({"job": sites_service.open_provision_job(site), "site": site,
                        "already": True}), 202
    return jsonify({"job": job, "site": site}), 201


@app.route("/api/sites/<int:site_id>/refresh-config", methods=["POST"])
@client_admin_required
def refresh_site_config(site_id):
    """Re-write a site's web-server block so its domain also serves its forms.

    This is deliberately not "provision again": it does not touch ``index.html`` or the
    page row. A client who already has a published site presses this once after the
    platform starts proxying ``/f/*``; the page content stays exactly as it is.
    """
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    try:
        result = provisioner.refresh_vhost(
            site, actor=session.get("email") or session.get("name") or "operator")
    except provisioner.ProvisionError as exc:
        return jsonify({"error": str(exc)}), 400
    if not result.get("ok"):
        error = result.get("error")
        if not error:
            for step in result.get("steps") or []:
                if not step.get("ok"):
                    error = "%s: %s" % (step.get("step"), step.get("detail") or "failed")
                    break
        return jsonify({"error": error or "The web config was not refreshed.",
                        "result": result}), 400
    return jsonify({"ok": True, "site": site, "result": result})


@app.route("/api/sites/<int:site_id>/widget", methods=["POST"])
@client_admin_required
def repair_site_widget(site_id):
    """Put the linked assistant's chat button on the page without waiting for a job."""
    site = _site_for_request(site_id)
    if not site:
        return jsonify({"error": "Not found"}), 404
    try:
        result = sites_service.refresh_widget(
            site_id,
            actor=session.get("email") or session.get("name") or "operator",
        )
    except sites_service.SiteError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


# ---------------------------------------------------------------------------
# Approvals (the action gate in live mode)
# ---------------------------------------------------------------------------
@app.route("/api/approvals", methods=["GET"])
@login_required
def list_approvals():
    status = request.args.get("status") or None
    # Keyword: list_approvals(status, limit, org_id) would read the org as a limit.
    return jsonify({
        "approvals": actions.list_approvals(status, org_id=list_scope()),
        "dry_run": actions.is_dry_run(),
    })


@app.route("/api/approvals/<int:approval_id>/<decision>", methods=["POST"])
@login_required
def decide_approval(approval_id, decision):
    if decision not in ("approve", "deny"):
        return jsonify({"error": "decision must be approve or deny"}), 400
    approval = actions.get_approval(approval_id)
    if not approval:
        return jsonify({"error": "Not found"}), 404
    # A client may only decide the writes its own runs asked for. Deciding another
    # client's approval would mean authorising a write to their server.
    if not can_access_org(actions.approval_org_id(approval_id)):
        return jsonify({"error": "Not found"}), 404
    result_text = ""
    if (decision == "approve" and approval.get("status") == "pending"
            and approval.get("tool") == "profile_fact"):
        # Business facts are different from writing rules: the AI may only propose them,
        # and this approval is the moment the fact is actually written.
        try:
            payload = json.loads(approval.get("args_json") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("That suggestion is malformed.")
            field = str(payload.get("field") or "")
            value = str(payload.get("value") or "")
            profile_mod.apply_fact(actions.approval_org_id(approval_id), field, value)
            result_text = "Business details updated."
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
    elif (decision == "approve" and approval.get("status") == "pending"
          and approval.get("tool") == "analytics_setup"):
        # The AI drafted the setup; this approval is the moment it becomes live. The
        # tenant comes from the job that asked, never from the approval's JSON.
        import analytics_setup

        try:
            payload = json.loads(approval.get("args_json") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("That Google setup is malformed.")
            org_id = actions.approval_org_id(approval_id)
            if org_id is None:
                raise ValueError("This approval is not attached to a client.")
            if actions.is_dry_run():
                raise ValueError("Live actions are disabled. Enable ALLOW_LIVE_ACTIONS "
                                 "before approving a Google setup.")
            if not (is_owner() or session.get("role") == CLIENT_ADMIN_ROLE):
                return jsonify({"error": "Only a client admin can approve a Google "
                                        "setup."}), 403
            site = None
            if payload.get("site_id") not in (None, "", 0):
                site = sites_service.get_site(int(payload.get("site_id")))
                if not site or site.get("org_id") != org_id:
                    raise ValueError("That website is not this client's.")
            token, connection = analytics_oauth.write_token_for_org(
                org_id, need_gtm=bool(payload.get("make_container")))
            result = analytics_setup.setup(
                org_id, "client", token, connection,
                session.get("name") or session.get("email") or "operator",
                payload, site)
            if result.get("errors"):
                result_text = ("Property created, but: %s"
                               % "; ".join(result["errors"]))
            else:
                result_text = "Created GA4 property %s; container %s." % (
                    (result.get("property") or {}).get("display_name") or "",
                    (result.get("container") or {}).get("public_id") or "none")
        except (TypeError, ValueError, analytics_oauth.OAuthError,
                analytics_setup.SetupError) as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"error": "Google setup failed: %s" % exc}), 502
    row = actions.decide_approval(
        approval_id,
        "approved" if decision == "approve" else "denied",
        decided_by=session.get("name") or session.get("email") or "operator",
        result=result_text,
    )
    return jsonify({"approval": row})


# ---------------------------------------------------------------------------
# Agent jobs (background AutoGen runs)
# ---------------------------------------------------------------------------
def _job_for_request(job_id):
    """Load a job the caller may see. 404 for another client's job, never 403."""
    job = jobs.get_job(job_id)
    if not job or not can_access_org(job.get("org_id")):
        return None
    return job


_PROVIDER_NAME = re.compile(
    r"\b(?:deepseek(?:-[\w.]+)?|gemini(?:-[\w.]+)?|anthropic|claude(?:-[\w.]+)?|"
    r"openai|gpt(?:-[\w.]+)?)\b", re.I)


def _client_job(job, owner=None):
    """A job row safe to show a client: no provider names in the error field."""
    if owner is None:
        owner = is_owner()
    if owner or not job:
        return job
    out = dict(job)
    if out.get("error"):
        out["error"] = ("That request could not be completed. Please try again, or "
                        "contact an Ascend specialist.")
    if out.get("result"):
        out["result"] = _PROVIDER_NAME.sub("assistant", str(out["result"]))
    return out


def _client_events(events, owner=None):
    """Strip provider names from error/system transcript entries for clients."""
    if owner is None:
        owner = is_owner()
    if owner:
        return events
    clean = []
    for event in events or []:
        item = dict(event)
        if item.get("type") == "error":
            item["content"] = ("The request could not be completed. Please try again, "
                               "or contact an Ascend specialist.")
        elif item.get("type") == "system":
            item["content"] = _PROVIDER_NAME.sub(
                "assistant", str(item.get("content") or ""))
        clean.append(item)
    return clean


@app.route("/api/jobs", methods=["GET"])
@login_required
def list_jobs():
    # Keyword, not positional: list_jobs(limit, org_id) would read an org id as a
    # row limit and quietly return every client's runs.
    rows = jobs.list_jobs(org_id=list_scope())
    return jsonify({"jobs": [_client_job(job) for job in rows]})


@app.route("/api/jobs", methods=["POST"])
@login_required
def create_job():
    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt is required"}), 400
    if current_org() is None:
        # Nothing this job produces would be visible to a client, so refuse at the door
        # rather than leave an orphan row behind.
        return jsonify({
            "error": "Pick a client in the workspace switcher first - work has to "
                     "belong to someone."
        }), 400
    title = (data.get("title") or "").strip() or prompt[:60]
    task_name = (data.get("task") or jobs.DEFAULT_TASK).strip()
    if task_name not in jobs.TASKS:
        return jsonify({"error": "Unknown task: %s" % task_name}), 400
    team_mode = (data.get("team_mode") or "selector").strip()
    import intent

    job_id = jobs.create_job(
        title, prompt, session.get("user_id"), team_mode, task_name,
        org_id=current_org(), read_only=intent.looks_read_only(prompt),
    )
    jobs.submit(job_id)
    return jsonify({"job": jobs.get_job(job_id)}), 201


@app.route("/api/jobs/<int:job_id>", methods=["GET"])
@login_required
def get_job(job_id):
    job = _job_for_request(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"job": _client_job(job), "artifacts": jobs.list_artifacts(job_id)})


@app.route("/api/jobs/<int:job_id>/events", methods=["GET"])
@login_required
def job_events(job_id):
    job = _job_for_request(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    after = request.args.get("after", type=int) or 0
    return jsonify({
        "job": _client_job(job),
        "events": _client_events(jobs.get_events(job_id, after)),
        "artifacts": jobs.list_artifacts(job_id),
    })


@app.route("/api/jobs/<int:job_id>/cancel", methods=["POST"])
@login_required
def cancel_job(job_id):
    if not _job_for_request(job_id):
        return jsonify({"error": "Not found"}), 404
    jobs.cancel_job(job_id)
    return jsonify({"job": _client_job(jobs.get_job(job_id))})


# ---------------------------------------------------------------------------
# Generated artifacts (images the team produced)
#
# Public on purpose: a published page or an email renders <img src> with no session
# attached, so anything else would break the very thing the file exists for.
# send_from_directory refuses traversal, and filenames are per-job.
# ---------------------------------------------------------------------------
ARTIFACTS_ROOT = os.path.abspath(os.environ.get("ARTIFACTS_DIR") or "artifacts")


@app.route("/artifacts/<path:filename>", methods=["GET"])
def artifact_file(filename):
    # Uploaded media lives under artifacts/media but is served only through /media/,
    # which checks the row, forces nosniff and downloads documents instead of rendering
    # them. Serving the same files here would bypass all of that.
    first = filename.replace("\\", "/").lstrip("/").split("/", 1)[0].lower()
    media_dir = os.path.abspath(media_service.media_root())
    if first == "media" or os.path.abspath(
            os.path.join(ARTIFACTS_ROOT, filename)).startswith(media_dir + os.sep):
        return jsonify({"error": "Not found"}), 404
    response = send_from_directory(ARTIFACTS_ROOT, filename, max_age=86400)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# Uploaded media is public on purpose: an email or a published page loads <img src>
# with no session. The UUID filename is the unguessable part; the id alone is not
# enough. PDFs download instead of rendering inline, which avoids handing arbitrary
# document content to a browser viewer.
def _media_file_response(media_id, filename, thumb=False):
    row = media_service.get_media(media_id)
    if not row:
        return jsonify({"error": "Not found"}), 404
    expected = row.get("thumb_filename") if thumb else row.get("filename")
    if not expected or expected != filename:
        return jsonify({"error": "Not found"}), 404
    path = media_service.thumb_path(row) if thumb else media_service.file_path(row)
    if not path or not os.path.isfile(path):
        return jsonify({"error": "Not found"}), 404
    kwargs = {"max_age": 31536000, "conditional": True}
    if not thumb and row.get("kind") == "document":
        kwargs["as_attachment"] = True
        kwargs["download_name"] = row.get("original_name") or filename
    response = send_from_directory(
        os.path.dirname(path), os.path.basename(path), **kwargs)
    response.headers["Content-Type"] = (
        "image/jpeg" if thumb else (row.get("mime") or "application/octet-stream"))
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@app.route("/media/<int:media_id>/thumb/<path:filename>", methods=["GET"])
def media_thumb(media_id, filename):
    return _media_file_response(media_id, filename, thumb=True)


@app.route("/media/<int:media_id>/<path:filename>", methods=["GET"])
def media_file(media_id, filename):
    return _media_file_response(media_id, filename, thumb=False)


@app.route("/api/deliverables/<int:deliverable_id>/refine", methods=["POST"])
@client_admin_required
def refine_deliverable(deliverable_id):
    """Ask the team to change an existing draft, in a job of its own.

    The job is given the draft's id, so its ``save_deliverable`` call updates this row
    instead of creating a second one - the same draft comes back, changed.
    """
    item = _deliverable_for_request(deliverable_id)
    if not item:
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    instruction = (data.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": "Say what to change"}), 400

    prompt = (
        "Refine an existing %s titled %r (deliverable #%d).\n\n"
        "Current content:\n%s\n\n"
        "The user asks: %s\n\n"
        "Return the complete updated document - not a description, not a diff - and save "
        "it with save_deliverable(kind=%r, title=%r, content=<the whole updated "
        "document>, deliverable_id=%d) so it replaces the existing draft. Keep the "
        "existing styling and every image URL that still works."
        % (item["kind"], item["title"], item["id"], (item.get("content") or "")[:12000],
           instruction, item["kind"], item["title"], item["id"])
    )
    job_id = jobs.create_job(
        "Refine: %s" % item["title"],
        prompt,
        requester_id=session.get("user_id"),
        team_mode="selector",
        task_name="agent_team",
        org_id=item.get("org_id"),
    )
    # Without this the row exists, the UI polls it, and nothing ever picks it up -
    # which is exactly how a refine job sat "queued" forever.
    jobs.submit(job_id)
    return jsonify({"job_id": job_id, "deliverable_id": item["id"]}), 201


import automations as automations_service


@app.route("/api/automations", methods=["GET"])
@client_admin_required
def list_automations():
    return jsonify({"automations": automations_service.list_for_org(current_org())})


@app.route("/api/automations", methods=["POST"])
@client_admin_required
def create_automation():
    """A graph is validated before it is stored, so a bad one is rejected with reasons."""
    data = request.get_json(silent=True) or {}
    org = current_org()
    # org_id is NOT NULL: an automation belongs to a client. The operator has no org of
    # their own, so without a picked client this used to reach the database and 500.
    if org is None:
        return jsonify({"error": "Pick a client first - automations belong to a client."}), 400
    try:
        new_id = automations_service.create(
            org, data.get("name"), data.get("steps") or [],
            layout=data.get("layout"), trigger_type=data.get("trigger_type") or "manual",
            trigger_config=data.get("trigger_config"),
            description=data.get("description"), created_by=session.get("user_id"),
        )
    except automations_service.AutomationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"automation": automations_service.get(new_id, current_org())}), 201


@app.route("/api/automations/<int:automation_id>", methods=["GET"])
@client_admin_required
def get_automation(automation_id):
    automation = automations_service.get(automation_id, current_org())
    if not automation:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"automation": automation})


@app.route("/api/automations/<int:automation_id>", methods=["PUT"])
@client_admin_required
def update_automation(automation_id):
    data = request.get_json(silent=True) or {}
    # 404 before validation: a missing row and a bad graph are different answers, and
    # GET/DELETE already say 404 for the first.
    if not automations_service.get(automation_id, current_org()):
        return jsonify({"error": "Not found"}), 404
    try:
        automation = automations_service.update(automation_id, current_org(), **{
            key: data[key] for key in
            ("name", "description", "enabled", "trigger_type", "trigger_config",
             "steps", "layout") if key in data
        })
    except automations_service.AutomationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"automation": automation})


# ---------------------------------------------------------------------------
# Public lead capture. A form on a page we do not control has to post somewhere, so the
# URL carries an org token: derived from the app secret (nothing to store or rotate in a
# column) and useless for anything except adding a contact.
# ---------------------------------------------------------------------------
_RATE_HITS = {}
_RATE_REDIS = {"client": None, "failed_at": 0.0}


def _rate_redis():
    """The shared Redis client for rate limits, or None to use process memory.

    Production runs two uvicorn workers; per-process buckets doubled every limit and
    reset on each deploy. Redis is used only when the stack runs the redis job backend
    (it is already there and healthy). A Redis failure falls back to memory for 30
    seconds rather than failing the request.
    """
    if (os.environ.get("JOB_BACKEND") or "").strip().lower() != "redis":
        return None
    url = (os.environ.get("REDIS_URL") or "").strip()
    if not url or time.time() - _RATE_REDIS["failed_at"] < 30:
        return None
    if _RATE_REDIS["client"] is None:
        try:
            import redis

            _RATE_REDIS["client"] = redis.Redis.from_url(
                url, socket_timeout=0.5, socket_connect_timeout=0.5)
        except Exception:
            _RATE_REDIS["failed_at"] = time.time()
            return None
    return _RATE_REDIS["client"]


def _rate_ok_redis(client, bucket, key, limit, window):
    """Fixed-window counter shared by every worker; None when Redis is unreachable."""
    slot = int(time.time() // window)
    name = "rl:%s:%s:%d" % (bucket, key, slot)
    try:
        pipe = client.pipeline()
        pipe.incr(name)
        pipe.expire(name, int(window) + 5)
        count = pipe.execute()[0]
    except Exception as exc:
        _RATE_REDIS["failed_at"] = time.time()
        app.logger.warning("Rate limit Redis unavailable, using memory: %s", exc)
        return None
    return int(count) <= limit


def _rate_ok(bucket, key, limit, window=60):
    """A token bucket shared by the public endpoints.

    Redis-backed (shared across workers) when available; otherwise per process.
    Bounded memory matters more than precision here: when a bucket grows past a few
    thousand keys it is cleared, which temporarily grants a fresh window.
    """
    client = _rate_redis()
    if client is not None:
        result = _rate_ok_redis(client, bucket, str(key), limit, window)
        if result is not None:
            return result
    store = _RATE_HITS.setdefault(bucket, {})
    if len(store) > 2000:
        store.clear()
    now = time.time()
    hits = [stamp for stamp in store.get(key, []) if now - stamp < window]
    hits.append(now)
    store[key] = hits
    return len(hits) <= limit


def lead_token(org_id):
    import hashlib
    import hmac

    mac = hmac.new(str(app.secret_key or "lead-capture").encode(),
                   ("lead:%d" % int(org_id)).encode(), hashlib.sha256)
    return "%d.%s" % (int(org_id), mac.hexdigest()[:32])


def _lead_org(token):
    import hmac

    parts = (token or "").split(".", 1)
    if len(parts) != 2 or not parts[0].isdigit():
        return None
    return int(parts[0]) if hmac.compare_digest(lead_token(parts[0]), token) else None


def _lead_rate_ok(ip, limit=10, window=60):
    """Per-IP token bucket. A public endpoint that can stuff a CRM is worse than no form."""
    return _rate_ok("lead", ip, limit, window)


def _chat_rate_ok(ip, limit=30, window=60):
    """The widget spends model credits, so one caller cannot loop it."""
    return _rate_ok("chat", ip, limit, window)


def _forgot_rate_ok(ip, limit=5, window=600):
    """Password-reset mail is a spam vector; per-IP, on top of the per-user throttle."""
    return _rate_ok("forgot", ip, limit, window)


@app.route("/api/public/lead/<path:token>", methods=["POST"])
def public_lead(token):
    """Unauthenticated: this is what a form on a customer's page posts to."""
    org = _lead_org(token)
    if org is None or not orgs_service.is_active(org):
        return jsonify({"error": "Unknown form"}), 404
    ip = _client_ip()
    if not _lead_rate_ok(ip):
        return jsonify({"error": "Too many submissions - try again in a minute"}), 429
    data = request.get_json(silent=True) or request.form or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send the form as an object."}), 400
    try:
        item = contacts_service.create_contact(data, org,
                                               source=(data.get("source") or "form"))
    except contacts_service.ContactError as exc:
        return jsonify({"error": str(exc)}), 400
    # The pasted-form path has no forms row, but it is still a lead the client must
    # hear about. Queue the same notification the hosted form uses.
    try:
        import notifications
        notifications.notify_lead_async(
            org, {"name": "Website form"}, contact_id=item["id"], answers=data)
    except Exception:
        pass
    return jsonify({"ok": True, "contact_id": item["id"]}), 201


@app.route("/api/contacts/lead-token", methods=["GET"])
@login_required
def contacts_lead_token():
    """The URL to paste into a form. Safe to expose: it can only add a contact."""
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first"}), 400
    token = lead_token(org)
    url = request.url_root.rstrip("/") + "/api/public/lead/" + token
    # A form they can paste into an existing site. Built here rather than in the console so
    # the URL cannot drift from the token, and so the honeypot travels with it.
    snippet = """<form id="lead-form">
  <input name="name" placeholder="Your name" required>
  <input name="email" type="email" placeholder="Email" required>
  <input name="phone" placeholder="Phone (optional)">
  <input name="company" tabindex="-1" autocomplete="off"
         style="position:absolute;left:-9999px" aria-hidden="true">
  <button type="submit">Send</button>
</form>
<script>
(function () {
  var form = document.getElementById('lead-form');
  form.addEventListener('submit', function (event) {
    event.preventDefault();
    if (form.company.value) { return; }          // honeypot: bots fill it, people do not
    fetch(%(url)r, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        name: form.name.value, email: form.email.value, phone: form.phone.value,
        source: 'form'
      })
    }).then(function (response) {
      if (!response.ok) { throw new Error('Could not save your details'); }
      form.reset();
      form.insertAdjacentHTML('afterend', '<p>Thanks - we will be in touch.</p>');
    }).catch(function (error) { alert(error.message); });
  });
})();
</script>""" % {"url": url}
    return jsonify({"token": token, "url": url, "snippet": snippet})


# ---------- Hosted forms: a page a visitor can actually open ----------
# The visitor-facing side of forms/surveys/quizzes. Two rules shape these routes:
# nothing about scoring is sent to the browser, and the browser never decides what comes
# next - /step runs the same engine the submit route does, so branching has one
# implementation and cannot be rewritten in devtools before submitting.

def _client_ip():
    """The caller's address for rate limits.

    Caddy overwrites ``X-Real-IP`` with ``{remote_host}``; that header is trusted
    first. A direct request has no proxy header, so the socket address wins over a
    caller-supplied ``X-Forwarded-For``. As a last resort, use the *last* forwarded
    hop - the one the nearest proxy appended - never the first value, which an
    attacker controls.
    """
    real = (request.headers.get("X-Real-IP") or "").strip()
    if real:
        return real
    remote = (request.remote_addr or "").strip()
    if remote and not (remote.startswith("127.") or remote in ("::1", "localhost")):
        return remote
    hops = [part.strip() for part in
            (request.headers.get("X-Forwarded-For") or "").split(",") if part.strip()]
    if hops:
        return hops[-1]
    return remote or "?"


def _ip_hash(ip):
    """A stable fingerprint for abuse control, not a record of who visited."""
    import hashlib

    return hashlib.sha256((str(ip) + str(app.secret_key or "")).encode()).hexdigest()[:32]


def _form_for(slug, preview=False):
    """The form behind a public URL, or None.

    A published form is public. A draft is reachable only through ``preview=1`` by somebody
    logged in whose session tenant owns it - the tenant comes from the session, never from
    the query string.
    """
    import forms as forms_service

    if not preview:
        return forms_service.get_by_slug(slug, published_only=True)
    if not session.get("user_id"):
        return None
    org = current_org()
    if org is None:
        return None
    return forms_service.get_by_slug(slug, published_only=False, org_id=org)


def _wants_preview():
    return request.args.get("preview") in ("1", "true", "yes")


def _wants_summary():
    """A list request that does not need full documents.

    The console asks for ``summary=1`` on dashboards and pickers, then fetches the
    one draft or site it opens. It keeps the payload bounded without changing what an
    editor sees.
    """
    return request.args.get("summary") in ("1", "true", "yes")


@app.route("/f/<slug>", methods=["GET"])
def public_form_page(slug):
    """The page a client links to or embeds. No login: a form nobody can open is not a form."""
    import forms_page
    import tag_install

    preview = _wants_preview()
    form = _form_for(slug, preview=preview)
    if not form or not orgs_service.is_active(form.get("org_id")):
        return ("This form is not available.", 404,
                {"Content-Type": "text/plain; charset=utf-8"})
    # A preview must not put visits into the client's analytics.
    container = None
    if not preview:
        try:
            container = tag_install.container_for_org(form.get("org_id"))
        except Exception:
            # The form must still open if analytics is unavailable or not migrated.
            container = None
    gtm_id = (container or {}).get("public_id") or ""
    suffix = "?preview=1" if preview else ""
    body = forms_page.page(
        form, forms_page.payload_for(form, {}),
        "/api/public/forms/%s/step%s" % (slug, suffix),
        "/api/public/forms/%s%s" % (slug, suffix), gtm_id=gtm_id)
    response = app.make_response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    # The page is self-contained except for the client's own GTM container. Keep the
    # strict policy when there is no container; a tagged page needs only Google's tag
    # hosts, still with no third-party CDN or font access.
    if gtm_id:
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline' https://www.googletagmanager.com "
            "https://www.google-analytics.com; "
            "connect-src 'self' https://*.google-analytics.com "
            "https://analytics.google.com https://*.analytics.google.com "
            "https://www.googletagmanager.com; "
            "img-src 'self' data: https://*.google-analytics.com "
            "https://www.googletagmanager.com https://www.google.com "
            "https://www.googleadservices.com; "
            "frame-src https://www.googletagmanager.com; "
            "form-action 'self'; base-uri 'none'")
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "connect-src 'self'; form-action 'self'; img-src 'self' data:; base-uri 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/api/public/forms/<slug>/step", methods=["POST"])
def public_form_step(slug):
    """The next group of questions, decided by the server.

    Answers travel back and forth but nothing is written here: a form is only a submission
    when it is submitted, so an abandoned visit leaves no half-row behind.
    """
    import forms_page

    form = _form_for(slug, preview=_wants_preview())
    if not form or not orgs_service.is_active(form.get("org_id")):
        return jsonify({"error": "Unknown form"}), 404
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    answers = data.get("answers") if isinstance(data.get("answers"), dict) else {}
    payload = forms_page.payload_for(form, answers)
    payload["ok"] = True
    return jsonify(payload)


@app.route("/api/public/forms/<slug>", methods=["POST"])
def public_form_submit(slug):
    """Validate, score and store one submission."""
    import forms as forms_service
    import forms_page

    preview = _wants_preview()
    form = _form_for(slug, preview=preview)
    if not form or not orgs_service.is_active(form.get("org_id")):
        return jsonify({"error": "Unknown form"}), 404
    data = request.get_json(silent=True) or request.form or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Send the form as an object."}), 400
    if str(data.get("company") or "").strip():
        # The honeypot. Answer as though it worked: a bot that learns this form rejects it
        # goes and tries another one, and there is nothing here for it to learn from.
        return jsonify({"ok": True, "message": "Thanks - we have your answer."}), 202
    ip = _client_ip()
    if not preview and not _lead_rate_ok(ip):
        return jsonify({"error": "Too many submissions - try again in a minute"}), 429
    answers = data.get("answers") if isinstance(data.get("answers"), dict) else data
    try:
        result = forms_service.submit(form, answers, ip_hash=_ip_hash(ip),
                                      create_contact=not preview, store=not preview)
    except forms_service.FormServiceError as exc:
        return jsonify({"error": str(exc)}), 400
    said = forms_page.summary(form, result)
    return jsonify({"ok": True, "message": said["message"], "label": said["label"],
                    "score": result["score"], "preview": preview}), 201


# ---------- Forms in the console ----------
# Owner-scoped CRUD, responses and a CSV. Every query is filtered by the session's tenant;
# a form id belonging to somebody else is a 404, not a 403, because whether a row exists is
# not something one client should learn about another.

def _forms_org():
    org = current_org()
    if org is None:
        return None, (jsonify({"error": "Pick a client in the workspace switcher first"}), 400)
    return org, None


def _builds_org():
    return _forms_org()


def _build_for_request(build_id, org_id):
    """A build belonging to this tenant, or None (never leak another client's id)."""
    import builds as builds_service

    if not builds_service._row(build_id, org_id):
        return None
    return builds_service.get(build_id, org_id,
                              step=request.args.get("step"))


def _with_current_form_links(build, org):
    """Point a stored build result at its forms' current public links.

    A build records the link it saw at the time it ran. A guided website often creates
    the site before that site is live, so the stored link is the platform fallback. When
    the domain goes live later, a build card that replayed the stored result kept sending
    people to the platform even though the Forms tab already used the client domain.
    Resolving here keeps one link decision (``forms.public_url``) for both views.
    """
    import forms as forms_service

    if not build:
        return build
    result = build.get("result") or {}
    if not result:
        return build

    def form_for(link):
        form_id = link.get("form_id")
        if form_id:
            try:
                found = forms_service.get_form(int(form_id), org)
            except (TypeError, ValueError):
                found = None
            if found:
                return found
        slug = str(link.get("slug") or "").strip()
        if not slug:
            for key in ("public_url", "url"):
                value = str(link.get(key) or "")
                if "/f/" in value:
                    slug = (value.split("/f/", 1)[1].split("?", 1)[0]
                            .split("#", 1)[0].strip("/"))
                    break
        if not slug:
            return None
        return forms_service.get_by_slug(slug, published_only=False, org_id=org)

    for link in result.get("form_links") or []:
        if not isinstance(link, dict):
            continue
        form = form_for(link)
        if form:
            link["public_url"] = forms_service.link_for_org(form, org)
            link.setdefault("form_id", form["id"])
            link.setdefault("slug", form["slug"])

    form = None
    if result.get("form_id"):
        try:
            form = forms_service.get_form(int(result["form_id"]), org)
        except (TypeError, ValueError):
            form = None
    elif result.get("form_url"):
        form = form_for({"public_url": result.get("form_url")})
    if form:
        result["form_url"] = forms_service.link_for_org(form, org)
    return build


def _forms_public_site(org):
    """The live site whose domain should carry this client's forms, if any."""
    for site in sites_service.list_sites(org):
        if site.get("status") == "live" and site.get("domain"):
            return site
    return None


def _form_with_url(form, site):
    """Attach the link a published page, the Forms tab and the Manager should use."""
    import forms as forms_service

    if form:
        form["public_url"] = forms_service.public_url(form, site)
    return form


@app.route("/api/forms", methods=["GET"])
@client_admin_required
def api_forms_index():
    import forms as forms_service
    import forms_engine

    org, problem = _forms_org()
    if problem:
        return problem
    site = _forms_public_site(org)
    rows = [_form_with_url(row, site) for row in forms_service.list_forms(org)]
    return jsonify({"forms": rows,
                    "kinds": list(forms_engine.KINDS),
                    "types": list(forms_engine.QUESTION_TYPES)})


@app.route("/api/forms", methods=["POST"])
@client_admin_required
def api_forms_create():
    import forms as forms_service

    org, problem = _forms_org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    try:
        item = forms_service.create_form(data, org, owner_id=session.get("user_id"))
    except forms_service.FormServiceError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"form": _form_with_url(item, _forms_public_site(org))}), 201


@app.route("/api/forms/<int:form_id>", methods=["GET", "PUT", "DELETE"])
@client_admin_required
def api_form(form_id):
    import forms as forms_service

    org, problem = _forms_org()
    if problem:
        return problem
    if request.method == "GET":
        item = forms_service.get_form(form_id, org)
        if not item:
            return jsonify({"error": "No such form"}), 404
        return jsonify({"form": _form_with_url(item, _forms_public_site(org))})
    if request.method == "DELETE":
        result = forms_service.delete_form(form_id, org)
        if not result:
            return jsonify({"error": "No such form"}), 404
        return jsonify(dict(result, ok=True))
    data = request.get_json(silent=True) or {}
    try:
        item = forms_service.update_form(form_id, org, data)
    except forms_service.FormServiceError as exc:
        return jsonify({"error": str(exc)}), 400
    if not item:
        return jsonify({"error": "No such form"}), 404
    return jsonify({"form": _form_with_url(item, _forms_public_site(org))})


@app.route("/api/forms/<int:form_id>/responses", methods=["GET"])
@client_admin_required
def api_form_responses(form_id):
    import forms as forms_service

    org, problem = _forms_org()
    if problem:
        return problem
    item = forms_service.get_form(form_id, org)
    if not item:
        return jsonify({"error": "No such form"}), 404
    return jsonify({"form": _form_with_url(item, _forms_public_site(org)),
                    "responses": forms_service.list_responses(form_id, org)})


@app.route("/api/forms/<int:form_id>/responses.csv", methods=["GET"])
@client_admin_required
def api_form_responses_csv(form_id):
    import forms as forms_service

    org, problem = _forms_org()
    if problem:
        return problem
    item = forms_service.get_form(form_id, org)
    if not item:
        return jsonify({"error": "No such form"}), 404
    body = forms_service.responses_csv(item, forms_service.list_responses(form_id, org))
    response = app.make_response(body)
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = (
        'attachment; filename="%s.csv"' % (item.get("slug") or "form"))
    return response




# ---------------------------------------------------------------------------
# Guided builds: a plain-language interview that becomes drafts, forms and templates.
# The build session owns the questions; the build job only runs after the user has
# reviewed every answer. Nothing here publishes or sends by itself.
# ---------------------------------------------------------------------------
@app.route("/api/builds", methods=["GET", "POST"])
@login_required
def api_builds():
    import build_guides
    import builds as builds_service
    import profile as profile_mod

    org, problem = _builds_org()
    if problem:
        return problem
    if request.method == "GET":
        return jsonify({
            "builds": builds_service.list_for_org(org),
            "kinds": [{"value": kind,
                       "label": build_guides.KIND_META[kind]["label"],
                       "blurb": build_guides.KIND_META[kind]["blurb"]}
                      for kind in build_guides.KINDS],
        })
    data = request.get_json(silent=True) or {}
    kind = build_guides.normalise_kind(data.get("kind"))
    if not kind:
        return jsonify({"error": "Choose a website, blog post, form or newsletter."}), 400
    seed = build_guides.seed_answers(
        kind, profile_mod.get_profile(org), str(data.get("goal") or "")[:500])
    try:
        build = builds_service.create(org, session.get("user_id"), kind, seed)
    except builds_service.BuildError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"build": build}), 201


@app.route("/api/builds/<int:build_id>", methods=["GET"])
@login_required
def api_build_get(build_id):
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    build = _with_current_form_links(_build_for_request(build_id, org), org)
    if not build:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"build": build})


@app.route("/api/builds/<int:build_id>/answers", methods=["POST"])
@login_required
def api_build_answers(build_id):
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    if not builds_service._row(build_id, org):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    try:
        step = int(data.get("step") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "step must be a number"}), 400
    try:
        build, errors = builds_service.save_answers(
            build_id, org, step, data.get("answers") or {})
    except builds_service.BuildError as exc:
        return jsonify({"error": str(exc)}), 400
    if errors:
        return jsonify({"error": " ".join(errors), "errors": errors}), 400
    return jsonify({"build": build})


@app.route("/api/builds/<int:build_id>/build", methods=["POST"])
@login_required
def api_build_start(build_id):
    import build_guides
    import build_service  # noqa: F401  - registers the worker task for the local runner
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    row = builds_service._row(build_id, org)
    if not row:
        return jsonify({"error": "Not found"}), 404
    if row.get("status") == "building" and row.get("job_id"):
        return jsonify({"build": _with_current_form_links(
                            builds_service.get(build_id, org), org),
                        "job_id": row["job_id"], "already": True})
    if row.get("status") == "done":
        return jsonify({"build": _with_current_form_links(
                            builds_service.get(build_id, org), org),
                        "already": True})
    answers = build_guides.effective_answers(
        row.get("kind"), builds_service._json(row.get("answers_json"), {}))
    if not build_guides.ready(row.get("kind"), answers):
        return jsonify({"error": "A few answers are still needed before this can be built."}), 400
    title = build_guides.title_for(row.get("kind"), answers)
    job_id = jobs.create_job(
        "Build: %s" % title, "Guided build: %s" % title, session.get("user_id"),
        "selector", "build", org_id=org)
    builds_service.mark_building(build_id, job_id)
    jobs.submit(job_id)
    return jsonify({"build": _with_current_form_links(
                        builds_service.get(build_id, org), org),
                    "job_id": job_id}), 201


@app.route("/api/builds/<int:build_id>/publish", methods=["POST"])
@client_admin_required
def api_build_publish(build_id):
    import build_service
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    if not builds_service._row(build_id, org):
        return jsonify({"error": "Not found"}), 404
    try:
        result = build_service.publish_site_build(
            build_id, org, actor=session.get("email") or session.get("name") or "operator")
    except build_service.BuildError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.route("/api/builds/<int:build_id>/refresh-blog", methods=["POST"])
@client_admin_required
def api_build_refresh_blog(build_id):
    import build_service
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    if not builds_service._row(build_id, org):
        return jsonify({"error": "Not found"}), 404
    try:
        result = build_service.refresh_blog_page(
            build_id, org, actor=session.get("email") or session.get("name") or "operator")
    except build_service.BuildError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


@app.route("/api/builds/<int:build_id>/cancel", methods=["POST"])
@login_required
def api_build_cancel(build_id):
    import builds as builds_service

    org, problem = _builds_org()
    if problem:
        return problem
    row = builds_service._row(build_id, org)
    if not row:
        return jsonify({"error": "Not found"}), 404
    if row.get("job_id"):
        jobs.cancel_job(row["job_id"])
    builds_service.cancel(build_id, org)
    return jsonify({"build": builds_service.get(build_id, org)})


@app.route("/api/agent-tools", methods=["GET"])
@login_required
def list_agent_tools():
    """Tools the agent has proposed. Approving one records it; nothing executes it yet."""
    import agent_tools

    org = current_org()
    if org is None:
        return jsonify({"tools": [], "reason": "Pick a client in the workspace switcher"})
    status = (request.args.get("status") or "").strip().lower() or None
    return jsonify({"tools": agent_tools.list_tools(org, status)})


@app.route("/api/agent-tools/<int:tool_id>/<decision>", methods=["POST"])
@login_required
def decide_agent_tool(tool_id, decision):
    import agent_tools

    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    if decision not in ("approve", "reject"):
        return jsonify({"error": "decision must be approve or reject"}), 400
    row = agent_tools.decide(tool_id, org, approve=(decision == "approve"))
    if not row:
        return jsonify({"error": "No pending tool with that id"}), 404
    return jsonify({"tool": row})


@app.route("/api/templates", methods=["GET"])
@login_required
def list_templates():
    """Reusable email wording a send step can point at."""
    import templates_service

    org = current_org()
    if org is None:
        return jsonify({"templates": [], "reason": "Pick a client in the workspace switcher"})
    return jsonify({"templates": templates_service.list_templates(org)})


@app.route("/api/templates", methods=["POST"])
@login_required
def create_template():
    import templates_service

    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first"}), 400
    try:
        item = templates_service.save_template(request.get_json(silent=True) or {}, org)
    except templates_service.TemplateError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"template": item}), 201


@app.route("/api/templates/<int:template_id>/preview", methods=["GET"])
@client_admin_required
def api_template_preview(template_id):
    """A template as an inbox would show it, with a sample contact in the placeholders.

    Rendered by ``templates_service.render`` - the same function a send uses - so a preview
    and a real email cannot drift apart. Deliberately a *sample* contact: previewing with a
    real lead would put one client's details in front of whoever is looking.
    """
    import json
    import templates_service

    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    item = templates_service.get_template(template_id, org)
    if not item:
        return jsonify({"error": "No such template"}), 404
    sample = {"name": "Ada Lovelace", "email": "ada@example.test", "phone": "+44 0000 000000",
              "id": "0", "status": "new", "tags": "sample", "company": "Example Ltd"}
    subject = templates_service.render(item.get("subject") or "", sample)
    body = templates_service.render(item.get("body") or "", sample)
    looks_html = any(token in body.lower() for token in ("<html", "<!doctype", "<body"))
    if looks_html:
        # The console puts this in a sandboxed iframe. A generated newsletter is a
        # document, not text to escape; a plain template still gets the readable pre.
        html = body
    else:
        safe = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        html = ("<!doctype html><html><head><meta charset='utf-8'>"
                "<style>body{margin:0;padding:20px;font:15px/1.6 system-ui,-apple-system,"
                "'Segoe UI',Roboto,sans-serif;color:#111827}pre{white-space:pre-wrap;"
                "font:inherit;margin:0}</style></head><body><pre>" + safe +
                "</pre></body></html>")
    return jsonify({"template": item, "subject": subject, "body": body, "html": html,
                    "sample": json.dumps(sample)})


@app.route("/api/templates/<int:template_id>", methods=["PUT", "DELETE"])
@login_required
def template_detail(template_id):
    import templates_service

    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    if request.method == "DELETE":
        if not templates_service.delete_template(template_id, org):
            return jsonify({"error": "Not found"}), 404
        return jsonify({"ok": True})
    try:
        item = templates_service.save_template(request.get_json(silent=True) or {}, org,
                                               template_id=template_id)
    except templates_service.TemplateError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"template": item})


@app.route("/api/contacts", methods=["GET"])
@login_required
def list_contacts():
    """The mini CRM: this client's leads, newest first."""
    org = current_org()
    if org is None:
        return jsonify({"contacts": [], "reason": "Pick a client in the workspace switcher"})
    status = (request.args.get("status") or "").strip().lower() or None
    try:
        limit = min(500, max(1, int(request.args.get("limit") or 200)))
    except (TypeError, ValueError):
        limit = 200
    rows = [contacts_service.public_contact(row)
            for row in contacts_service.list_contacts(org, status, limit)]
    return jsonify({"contacts": rows,
                    "statuses": list(contacts_service.STATUSES), "limit": limit})


@app.route("/api/contacts", methods=["POST"])
@login_required
def create_contact():
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first"}), 400
    try:
        item = contacts_service.create_contact(request.get_json(silent=True) or {}, org,
                                               source="manual")
    except contacts_service.ContactError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"contact": contacts_service.public_contact(item)}), 201


@app.route("/api/contacts/<int:contact_id>", methods=["PUT"])
@login_required
def update_contact(contact_id):
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    item = contacts_service.update_contact(contact_id, org, request.get_json(silent=True) or {})
    if not item:
        return jsonify({"error": "Not found"}), 404
    return jsonify({"contact": contacts_service.public_contact(item)})


@app.route("/api/contacts/sync", methods=["GET", "POST"])
@login_required
def contacts_sync():
    """Read the last mirror result, or start a two-way sync for this workspace.

    A member may read the status; only a client admin (or the operator) may start a
    write. The route never accepts an org id from the request body.
    """
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client in the workspace switcher first"}), 400
    import platform_mail

    if request.method == "GET":
        return jsonify({"state": contact_sync.state(org),
                        "configured": platform_mail.client_configured(org)})
    if not (is_owner() or session.get("role") == CLIENT_ADMIN_ROLE):
        return jsonify({"error": "Forbidden"}), 403
    if not platform_mail.client_configured(org):
        return jsonify({"error": "Sync with AscendPlatform is not set up for this "
                                 "workspace yet. Ask an Ascend specialist to connect it."}), 400
    try:
        job_id = contact_sync.start_sync(org, session.get("user_id"))
    except Exception as exc:
        return jsonify({"error": "Sync with AscendPlatform could not start. Please "
                                 "try again.", "detail": str(exc)[:300]}), 502
    return jsonify({"ok": True, "job_id": job_id}), 202


@app.route("/api/automations/proposals", methods=["GET"])
@client_admin_required
def list_automation_proposals():
    """Graphs the agents have drafted and are waiting for a human to apply."""
    org = current_org()
    if org is None:
        return jsonify({"proposals": [],
                        "reason": "Pick a client in the workspace switcher"})
    status = (request.args.get("status") or "pending").strip()
    return jsonify({"proposals": automations_service.list_proposals(org, status)})


@app.route("/api/automations/proposals/<int:proposal_id>/apply", methods=["POST"])
@client_admin_required
def apply_automation_proposal(proposal_id):
    """The only path from a draft to a saved automation, and it re-validates first."""
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    try:
        saved, _ = automations_service.apply_proposal(proposal_id, org,
                                                      session.get("user_id"))
    except automations_service.AutomationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"automation": saved})


@app.route("/api/automations/proposals/<int:proposal_id>/discard", methods=["POST"])
@client_admin_required
def discard_automation_proposal(proposal_id):
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    if not automations_service.discard_proposal(proposal_id, org):
        return jsonify({"error": "No pending proposal with that id"}), 404
    return jsonify({"ok": True})


@app.route("/api/automations/<int:automation_id>", methods=["DELETE"])
@client_admin_required
def delete_automation(automation_id):
    if not automations_service.delete(automation_id, current_org()):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"deleted": automation_id})


@app.route("/api/automations/<int:automation_id>/run", methods=["POST"])
@client_admin_required
def run_automation(automation_id):
    """Queue a run. The walk happens in a job, so it is watchable like anything else."""
    try:
        queued = automations_service.start(automation_id, current_org(),
                                           session.get("user_id"))
    except automations_service.AutomationError as exc:
        return jsonify({"error": str(exc)}), 404
    return jsonify(queued), 202


@app.route("/api/automations/<int:automation_id>/resume", methods=["POST"])
@client_admin_required
def resume_automation(automation_id):
    """Continue the run that is parked at a gate, from the node after it."""
    try:
        queued = automations_service.resume(automation_id, current_org(),
                                            session.get("user_id"))
    except automations_service.AutomationError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(queued), 202


@app.route("/api/session/org", methods=["GET"])
@login_required
def get_acting_org():
    """Who is this session acting as? The switcher in the sidebar reads this."""
    if not is_owner():
        org = orgs_service.get_org(current_org() or 0)
        return jsonify({"acting_org": current_org(), "name": (org or {}).get("name"),
                        "orgs": []})
    acting = session.get("acting_org_id")
    orgs = orgs_service.list_orgs(limit=1000)   # a switcher that silently truncates is a bug
    org = orgs_service.get_org(acting) if acting else None
    return jsonify({
        "acting_org": acting,
        "name": (org or {}).get("name"),
        "orgs": [{"id": o["id"], "name": o["name"]} for o in orgs],
    })


@app.route("/api/session/org", methods=["POST"])
@owner_required
def set_acting_org():
    """Pick the client to act as. Written to the session, never trusted from the URL."""
    data = request.get_json(silent=True) or {}
    raw = data.get("org_id")
    if raw in (None, "", 0, "0"):
        session.pop("acting_org_id", None)
        return jsonify({"acting_org": None, "name": None})
    try:
        org_id = int(raw)
    except (TypeError, ValueError):
        return jsonify({"error": "org_id must be a number"}), 400
    org = orgs_service.get_org(org_id)
    if not org:
        return jsonify({"error": "No such client"}), 404
    session["acting_org_id"] = org_id
    return jsonify({"acting_org": org_id, "name": org.get("name")})


@app.route("/api/assistant/sessions", methods=["GET"])
@login_required
def list_assistant_sessions():
    """The logged-in Assistant's own sessions for this acting client."""
    return jsonify({"sessions": assistant_service.list_sessions(
        session.get("user_id"), current_org())})


@app.route("/api/assistant/sessions", methods=["POST"])
@login_required
def create_assistant_session():
    data = request.get_json(silent=True) or {}
    try:
        created = assistant_service.create_session(
            session.get("user_id"), current_org(), data.get("title") or "")
    except assistant_service.AssistantSessionError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"session": created}), 201


@app.route("/api/assistant/sessions/import", methods=["POST"])
@login_required
def import_assistant_session():
    """One-time import of the old browser thread into a server session."""
    data = request.get_json(silent=True) or {}
    try:
        result = assistant_service.import_messages(
            session.get("user_id"), current_org(),
            data.get("messages") or [], data.get("title") or "")
    except assistant_service.AssistantSessionError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result), 201


@app.route("/api/assistant/sessions/<int:session_id>", methods=["GET"])
@login_required
def get_assistant_session(session_id):
    data = assistant_service.get_session_with_messages(
        session_id, session.get("user_id"), current_org())
    if not data:
        return jsonify({"error": "Not found"}), 404
    return jsonify(data)


@app.route("/api/assistant/sessions/<int:session_id>/messages", methods=["POST"])
@login_required
def add_assistant_message(session_id):
    """Append a voice turn (or another UI-produced turn) to a session."""
    if not assistant_service.get_session(
            session_id, session.get("user_id"), current_org()):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    try:
        message = assistant_service.add_message(
            session_id, data.get("role"), data.get("content"))
    except assistant_service.AssistantSessionError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"message": message}), 201


@app.route("/api/assistant/sessions/<int:session_id>/draft", methods=["POST"])
@login_required
def set_assistant_session_draft(session_id):
    """Remember which draft this chat is about, so reopening it restores the canvas.

    The browser sends only an id (or null); the draft is loaded through this request's
    own tenant scope, and the chat must belong to this user and acting client.
    """
    if not assistant_service.get_session(
            session_id, session.get("user_id"), current_org()):
        return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    raw = data.get("deliverable_id")
    if raw in (None, "", 0, "0"):
        assistant_service.set_deliverable(session_id, None)
        return jsonify({"session_id": session_id, "deliverable_id": None})
    item, error = _studio_artifact({"kind": "deliverable", "id": raw})
    if error:
        return error
    assistant_service.set_deliverable(session_id, item["id"])
    return jsonify({"session_id": session_id, "deliverable_id": item["id"]})


@app.route("/api/manager/chat", methods=["POST"])
@login_required
def manager_chat():
    """One manager turn, as a job so it has a transcript and the usual tenancy rules.

    Bounded history: the last ten turns, capped per turn, so a long conversation cannot
    quietly become an expensive prompt.
    """
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Say something first"}), 400
    # The screen the user is on is prompt context, not part of the conversation. The
    # floating sheet used to prepend "[context: ...]" to the message, which then became
    # the chat title and the stored turn. Keep the stored turn as the user's words.
    context = " ".join(str(data.get("context") or "").split())[:300]
    # The Studio names the artifact on its canvas. Validate before the provider check, so
    # an unusable draft is a 404 with a reason rather than a 503 about API keys.
    artifact_item, artifact_error = _studio_artifact(data.get("artifact"))
    if artifact_error:
        return artifact_error
    # Answer with the reason immediately rather than creating a job that fails with
    # "No answer" a second later. The manager picks the first configured provider when
    # DeepSeek is absent, so one Gemini (or Claude) key is enough for a local install.
    import llm

    if not llm.configured_providers():
        if is_owner():
            return jsonify({"error": "The assistant is not configured. Add an AI provider "
                                     "key in Settings -> AI providers; DeepSeek is the "
                                     "default, and Gemini or Claude also work."}), 503
        return jsonify({"error": "Your AI team is not switched on for your account yet. "
                                 "This is on our side, not something you did. Please let "
                                 "your Ascend specialist know and they will turn it on."}), 503
    # Every chat door names its session now. The `history` fallback remains for the old
    # Manager panel and older clients, but the Studio and the Ask sheet use the server
    # transcript, so "continue" means the same thing after a reload or another device.
    assistant_session = None
    session_id = data.get("session_id")
    if session_id not in (None, ""):
        try:
            session_id = int(session_id)
        except (TypeError, ValueError):
            return jsonify({"error": "session_id must be a number"}), 400
        assistant_session = assistant_service.get_session(
            session_id, session.get("user_id"), current_org())
        if not assistant_session:
            return jsonify({"error": "That chat was not found"}), 404
        lines = [
            "%s: %s" % (turn["role"], str(turn["content"])[:800])
            for turn in assistant_service.list_messages(session_id, limit=10)
        ]
    elif data.get("create_session"):
        try:
            assistant_session = assistant_service.create_session(
                session.get("user_id"), current_org(),
                deliverable_id=(artifact_item["id"] if artifact_item else None))
        except assistant_service.AssistantSessionError as exc:
            return jsonify({"error": str(exc)}), 400
        lines = []
    else:
        lines = []
        for turn in (data.get("history") or [])[-10:]:
            if isinstance(turn, dict) and turn.get("content"):
                lines.append("%s: %s" % (turn.get("role", "user"),
                                          str(turn["content"])[:800]))
    prompt = ("%s\n\n%s" % ("\n".join(lines), message)) if lines else message
    if context:
        prompt = "[context: the user is on the %s]\n\n%s" % (context, prompt)
    # The editor says what the user has open, so "add an approval before the publish step"
    # revises that graph instead of drafting a new one. Plain text: the model needs the id
    # in front of it to pass it to propose_automation.
    open_id = data.get("automation_id")
    if open_id:
        try:
            open_auto = automations_service.get(int(open_id), current_org() or 0)
        except (TypeError, ValueError):
            open_auto = None
        if open_auto:
            prompt = ("[context: the user has automation #%d “%s” open with %d steps. To "
                      "change it, call propose_automation with automation_id=%d. Do not "
                      "create a new automation unless they ask for one.]\n\n%s"
                      % (open_auto["id"], open_auto.get("name") or "",
                         len(open_auto.get("steps") or []), open_auto["id"], prompt))
    # The Studio's artifact context goes in front of everything: the voice follow-up
    # copies the previous prompt with a 4000-character cap, and the draft's id must
    # never be the part that gets cut.
    if artifact_item:
        prompt = "%s\n\n%s" % (studio_service.deliverable_block(artifact_item), prompt)
    # Which draft this run edits: the one on the canvas, else the one this chat already
    # remembered. Bound to the job row so a child job the Manager delegates still edits
    # that draft even if the model does not repeat the id - trusting the prompt alone is
    # how a "make it warmer" turn used to save a second draft beside the first.
    target_id = artifact_item["id"] if artifact_item else None
    if target_id is None and assistant_session:
        target_id = assistant_session.get("deliverable_id") or None
    # A review is decided here, from what the user actually asked, not from what a
    # downstream agent later writes in a prompt. The job row carries it and the tool
    # registry enforces it.
    import intent

    read_only = intent.looks_read_only(message)
    job_id = jobs.create_job(
        "Manager chat", prompt, session.get("user_id"), "selector", "chat",
        org_id=current_org(), deliverable_id=target_id, read_only=read_only,
    )
    if assistant_session:
        try:
            assistant_service.add_message(
                assistant_session["id"], "user", message, job_id=job_id)
        except assistant_service.AssistantSessionError as exc:
            jobs.cancel_job(job_id)
            return jsonify({"error": str(exc)}), 400
        if artifact_item:
            # The chat is now about this page, so reopening it restores the canvas.
            assistant_service.set_deliverable(assistant_session["id"], artifact_item["id"])
    jobs.submit(job_id)
    return jsonify({
        "job_id": job_id,
        "session_id": assistant_session["id"] if assistant_session else None,
        "deliverable_id": target_id,
    }), 201


@app.route("/api/analytics/summary", methods=["GET"])
@login_required
def analytics_summary():
    """The weekly brief as data: current vs previous window, deltas, pages, errors.

    Same function the review job reads, so the dashboard and the digest can never
    disagree about what happened.
    """
    import review

    org = current_org()
    if org is None and is_owner() and request.args.get("org_id"):
        try:
            org = int(request.args["org_id"])
        except ValueError:
            return jsonify({"error": "org_id must be a number"}), 400
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    try:
        days = max(1, min(90, int(request.args.get("days") or 7)))
    except ValueError:
        days = 7
    return jsonify(review.brief(org, days=days))


@app.route("/api/data-sources", methods=["GET"])
@login_required
def list_data_sources():
    """Where this workspace's numbers come from.

    Members may read this list; only a client admin or the operator may change it.
    A login attached to no workspace gets an empty list, never the unscoped catalogue.
    """
    org = current_org()
    if org is None:
        if not is_owner() or not request.args.get("org_id"):
            return jsonify({"sources": [], "kinds": [], "can_manage": False})
        try:
            org = int(request.args["org_id"])
        except ValueError:
            return jsonify({"error": "org_id must be a number"}), 400
    kinds = analytics_service.KINDS if is_owner() else analytics_service.CLIENT_KINDS
    return jsonify({
        "sources": analytics_service.sources(org),
        "kinds": [
            {"kind": kind, "label": analytics_service.LABELS[kind]}
            for kind in kinds
        ],
        "can_manage": is_owner() or session.get("role") == CLIENT_ADMIN_ROLE,
        # A public service-account address, not a secret. The client needs it to grant
        # read access to their GA4 property before the first sync can work.
        "ga4_email": settings.get("GA4_SERVICE_ACCOUNT_EMAIL") or "",
        "oauth_ready": analytics_oauth.configured(),
        "oauth_connected": analytics_oauth.connected(org),
        "dry_run": actions.is_dry_run(),
        "client_oauth_connected": bool(analytics_oauth.get_connection(org, "client")),
        "agency_oauth_connected": bool(analytics_oauth.get_agency_connection()),
        "oauth_redirect_uri": analytics_oauth.redirect_uri(),
        "oauth_scopes": analytics_oauth.granted_scopes(
            analytics_oauth.get_connection(org, "client")
            or analytics_oauth.get_agency_connection()),
        "oauth_write_ready": all(
            analytics_oauth.has_scope(
                analytics_oauth.get_connection(org, "client")
                or analytics_oauth.get_agency_connection(), scope)
            for scope in analytics_oauth.WRITE_SCOPES
        ),
        "client_oauth_write_ready": all(
            analytics_oauth.has_scope(analytics_oauth.get_connection(org, "client"), scope)
            for scope in analytics_oauth.WRITE_SCOPES
        ) if analytics_oauth.get_connection(org, "client") else False,
        "agency_oauth_write_ready": all(
            analytics_oauth.has_scope(analytics_oauth.get_agency_connection(), scope)
            for scope in analytics_oauth.WRITE_SCOPES
        ) if analytics_oauth.get_agency_connection() else False,
        "client_oauth_bigquery_ready": bool(
            analytics_oauth.get_connection(org, "client")
            and analytics_oauth.has_scope(
                analytics_oauth.get_connection(org, "client"),
                analytics_oauth.SCOPE_BIGQUERY_READONLY)),
        "agency_oauth_bigquery_ready": bool(
            analytics_oauth.get_agency_connection()
            and analytics_oauth.has_scope(
                analytics_oauth.get_agency_connection(),
                analytics_oauth.SCOPE_BIGQUERY_READONLY)),
        "properties": analytics_service.properties(org),
        "containers": analytics_service.containers(org),
    })


@app.route("/api/data-sources", methods=["POST"])
@client_admin_required
def save_data_source():
    data = request.get_json(silent=True) or {}
    org = current_org()
    if org is None:
        # Only the operator may choose a workspace explicitly. A client login with no
        # workspace must never turn payload org_id into access to someone else's data.
        if not is_owner():
            return jsonify({"error": "Pick a client first"}), 400
        org = data.get("org_id")
        try:
            org = int(org) if org not in (None, "") else None
        except (TypeError, ValueError):
            return jsonify({"error": "org_id must be a number"}), 400
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    kind = str(data.get("kind") or "").strip().lower()
    if not is_owner() and kind not in analytics_service.CLIENT_KINDS:
        return jsonify({"error": "That analytics source is not available here."}), 400
    source_id = data.get("id") or None
    old_connection_id = None
    if source_id:
        existing = analytics_service.get_source(source_id)
        if not existing or not can_access_org(existing.get("org_id")):
            return jsonify({"error": "Not found"}), 404
        old_connection_id = analytics_oauth.connection_id_from_source(existing)
    try:
        source = analytics_service.save_source(
            data, source_id=source_id, org_id=org
        )
    except analytics_service.SourceError as exc:
        return jsonify({"error": str(exc)}), 400
    if old_connection_id is not None and not analytics_oauth.is_oauth_source(source):
        # Switching an OAuth source back to the service account should not leave a
        # long-lived Google refresh token behind with no source using it.
        analytics_oauth.drop_if_unused(org, old_connection_id)
    return jsonify({"source": source}), 200 if source_id else 201


def _oauth_notice(kind, message, auto_setup=False, page="analytics"):
    session["ga4_oauth_notice"] = {
        "kind": kind, "message": str(message)[:500],
        "auto_setup": bool(auto_setup) and kind == "ok",
    }
    page = page if page in ("analytics", "google", "seo") else "analytics"
    return redirect("/admin/#/app/%s/oauth-%s" % (page, "ok" if kind == "ok" else "error"))


def _oauth_upsert_ga4_source(org_id, pending, marker):
    """Create or reconnect the GA4 source that points at the OAuth connection."""
    external_id = pending.get("external_id") or ""
    label = (pending.get("label") or "").strip()[:200]
    source_id = pending.get("source_id")
    existing = None
    if source_id:
        existing = analytics_service.get_source(source_id)
        if (not existing or existing.get("org_id") != org_id
                or existing.get("kind") != "ga4"):
            raise analytics_oauth.OAuthError(
                "That analytics connection no longer exists. Start again from Analytics."
            )
    else:
        for row in analytics_service.sources(org_id):
            if (row.get("kind") == "ga4"
                    and row.get("external_id") == external_id):
                existing = row
                break
    data = {
        "kind": "ga4",
        "external_id": external_id,
        "label": label or (existing or {}).get("label") or "Google Analytics",
        "credential_ref": marker,
    }
    if existing:
        data["enabled"] = existing.get("enabled", True)
    return analytics_service.save_source(
        data, source_id=existing["id"] if existing else None, org_id=org_id
    )


@app.route("/api/analytics/oauth/google/start", methods=["POST"])
@client_admin_required
def start_google_analytics_oauth():
    """Start a Google consent: a client grant, or the agency grant at org 0."""
    data = request.get_json(silent=True) or {}
    scope = str(data.get("connection_scope") or "client").strip().lower()
    if scope == "agency":
        if not is_owner():
            return jsonify({"error": "Only the agency owner can connect the agency "
                                     "Google account."}), 403
        org = PLATFORM_ORG
    else:
        scope = "client"
        org = current_org()
        if org is None and is_owner():
            raw = data.get("org_id")
            if raw not in (None, ""):
                try:
                    org = int(raw)
                except (TypeError, ValueError):
                    return jsonify({"error": "org_id must be a number"}), 400
                if not orgs_service.get_org(org):
                    return jsonify({"error": "That client does not exist."}), 404
        if org is None:
            return jsonify({"error": "Pick a client before connecting Google."}), 400
    external_id = ""
    if data.get("external_id"):
        try:
            external_id = analytics_oauth.normalize_property(data.get("external_id"))
        except analytics_oauth.OAuthError as exc:
            return jsonify({"error": str(exc)}), 400
    source_id = data.get("source_id") or None
    if source_id:
        try:
            source_id = int(source_id)
        except (TypeError, ValueError):
            return jsonify({"error": "source_id must be a number"}), 400
        existing = analytics_service.get_source(source_id)
        if (not existing or existing.get("org_id") != org
                or existing.get("kind") != "ga4"):
            return jsonify({"error": "That analytics connection was not found."}), 404
    if not analytics_oauth.configured():
        return jsonify({
            "error": "Google sign-in is not configured. Missing: %s."
                     % ", ".join(analytics_oauth.missing_config())
        }), 400
    state = analytics_oauth.new_state()
    session["ga4_oauth"] = {
        "state": state,
        "org_id": org,
        "connection_scope": scope,
        "external_id": external_id,
        "label": (data.get("label") or "").strip()[:200],
        "source_id": source_id,
        "write": bool(data.get("write")),
        "bigquery": bool(data.get("bigquery")),
        "auto_setup": bool(data.get("auto_setup")),
        "created_at": time.time(),
    }
    try:
        auth_url = analytics_oauth.authorization_url(
            state, write=bool(data.get("write")),
            bigquery=bool(data.get("bigquery")))
    except analytics_oauth.OAuthError as exc:
        session.pop("ga4_oauth", None)
        return jsonify({"error": str(exc)}), 400
    return jsonify({"auth_url": auth_url, "connection_scope": scope})


@app.route("/api/analytics/oauth/google/callback", methods=["GET"])
def google_analytics_oauth_callback():
    """Google's browser redirect. Never returns or logs a token."""
    _user, error = _session_account()
    if error:
        return redirect("/admin/#/login")
    pending = session.pop("ga4_oauth", None)
    if not pending:
        return _oauth_notice("error", "No Google authorization request was found.")
    page = pending.get("return_to") if pending.get("return_to") in ("google", "seo")         else "analytics"
    supplied = request.args.get("state") or ""
    expected = pending.get("state") or ""
    if not supplied or not expected or not secrets.compare_digest(supplied, expected):
        return _oauth_notice("error", "The Google authorization state did not match.", page=page)
    try:
        created = float(pending.get("created_at") or 0)
    except (TypeError, ValueError):
        created = 0
    if not created or time.time() - created > analytics_oauth.STATE_TTL:
        return _oauth_notice("error", "The Google authorization request expired. Try again.", page=page)
    if request.args.get("error"):
        return _oauth_notice("error", "Google access was cancelled.", page=page)
    code = request.args.get("code") or ""
    if not code:
        return _oauth_notice("error", "Google did not return an authorization code.", page=page)
    org_id = pending.get("org_id")
    scope = pending.get("connection_scope") or "client"
    if scope == "agency":
        if not is_owner():
            return _oauth_notice("error", "That agency connection is not available here.", page=page)
    elif (not can_access_org(org_id)
          or (not is_owner() and current_org() != org_id)):
        return _oauth_notice("error", "That client is not available in this session.", page=page)
    try:
        tokens = analytics_oauth.exchange_code(code)
        connection = analytics_oauth.save_connection(
            org_id, tokens, account_email=analytics_oauth.email_from_tokens(tokens),
            connection_scope=scope)
        if scope == "client" and pending.get("external_id"):
            _oauth_upsert_ga4_source(
                org_id, pending, analytics_oauth.source_marker(connection["id"])
            )
    except analytics_oauth.OAuthError as exc:
        app.logger.warning("Google OAuth callback failed for org %s: %s", org_id, exc)
        return _oauth_notice("error", str(exc), page=page)
    except Exception:  # pragma: no cover - defensive
        app.logger.exception("Google OAuth callback crashed for org %s", org_id)
        return _oauth_notice("error", "Google could not be connected. Try again.", page=page)
    # Pages that asked for one extra permission: say plainly if the box was unticked.
    upgrades = {
        "google": (analytics_oauth.SCOPE_BUSINESS_MANAGE,
                   "Google connected, but the Business Profile box was not ticked. "
                   "Connect again and allow managing your Google listing.",
                   "Google connected. Choose your Google listing."),
        "seo": (analytics_oauth.SCOPE_SEARCH_CONSOLE,
                "Google connected, but the Search Console box was not ticked. Connect "
                "again and allow access to Search Console.",
                "Google connected. Choose your website in Search Console."),
    }
    if pending.get("return_to") in upgrades:
        needed, unticked, done = upgrades[pending["return_to"]]
        if not analytics_oauth.has_scope(connection, needed):
            return _oauth_notice("error", unticked, page=page)
        return _oauth_notice("ok", done, page=page)
    auto_setup = bool(pending.get("auto_setup")) and not pending.get("external_id")
    if auto_setup:
        return _oauth_notice(
            "ok", "Google connected. Starting Analytics setup automatically.",
            auto_setup=True)
    if scope == "agency" or not pending.get("external_id"):
        return _oauth_notice("ok", "Google connected. Choose a GA4 property.")
    return _oauth_notice("ok", "Google Analytics connected.")


def _analytics_google_target(data=None, get=False):
    """(org_id, connection_scope, error_response) for a Google discovery call."""
    data = data or {}
    raw_scope = (request.args.get("connection_scope") if get
                 else data.get("connection_scope")) or "client"
    scope = "agency" if str(raw_scope).strip().lower() == "agency" else "client"
    if scope == "agency" and not is_owner():
        return None, None, (jsonify(
            {"error": "Only the agency owner can use the agency Google connection."}), 403)
    org = current_org()
    raw_org = request.args.get("org_id") if get else data.get("org_id")
    if org is None and is_owner() and raw_org not in (None, ""):
        try:
            org = int(raw_org)
        except (TypeError, ValueError):
            return None, None, (jsonify({"error": "org_id must be a number"}), 400)
    if org is None:
        return None, None, (jsonify({"error": "Pick a client first"}), 400)
    return org, scope, None


@app.route("/api/analytics/google/properties", methods=["GET"])
@client_admin_required
def google_analytics_properties():
    """The properties this Google grant can reach, for the picker."""
    import ga4_admin

    org, scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    try:
        token = analytics_oauth.access_token_for_org(org, scope=scope)
        properties = ga4_admin.list_properties(token)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except ga4_admin.GoogleApiError as exc:
        return jsonify({"error": str(exc)}), 502
    return jsonify({"properties": properties, "connection_scope": scope})


@app.route("/api/analytics/google/containers", methods=["GET"])
@client_admin_required
def google_tag_containers():
    """The GTM web containers this Google grant can reach."""
    import gtm_admin

    org, scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    try:
        token = analytics_oauth.access_token_for_org(org, scope=scope)
        containers = gtm_admin.list_containers(token)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except gtm_admin.GtmApiError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"containers": containers, "connection_scope": scope})


def _analytics_write_token(org, scope, need_gtm=False):
    """A write-capable Google token, or a clear sentence about the missing upgrade."""
    return analytics_oauth.write_token_for_org(
        org, scope=scope, need_gtm=need_gtm)


def _analytics_consent_problem(org):
    if analytics_consent.active(org):
        return None
    return jsonify({
        "error": "Grant full setup automation first. The consent explains what is "
                 "created, what stays your responsibility, and how to revoke it."
    }), 403


def _analytics_setup_status(org, scope):
    """The setup card's server-owned truth. No Google call is made here."""
    connection = analytics_oauth.get_connection(org, scope)
    scopes = analytics_oauth.granted_scopes(connection)
    write_ready = bool(connection) and all(
        item in scopes for item in analytics_oauth.WRITE_SCOPES)
    bigquery_ready = bool(connection) and analytics_oauth.SCOPE_BIGQUERY_READONLY in scopes
    properties = analytics_service.properties(org)
    containers = analytics_service.containers(org)
    sites = sites_service.list_sites(org)
    return {
        "connection_scope": scope,
        "oauth_ready": analytics_oauth.configured(),
        "connected": bool(connection),
        "account_email": (connection or {}).get("account_email") or "",
        "write_ready": write_ready,
        "bigquery_ready": bigquery_ready,
        "live_actions": not actions.is_dry_run(),
        "autonomy": settings.get_bool("ANALYTICS_AUTONOMY", False, org_id=org),
        "consent": analytics_consent.status(org),
        "properties": properties,
        "containers": containers,
        "sites": [{"id": row.get("id"), "domain": row.get("domain")} for row in sites],
        "account_ticket_redirect_uri": analytics_oauth.account_ticket_redirect_uri(),
    }


@app.route("/api/analytics/setup/status", methods=["GET"])
@client_admin_required
def google_setup_status():
    """What is connected, consented to, and already created for this workspace.

    ``discover=1`` also asks Google which accounts the grant can reach, so the setup
    card can say "no Analytics account yet" before the person clicks a button. It is
    opt-in because the page must still load when Google is slow or unavailable.
    """
    import ga4_admin
    import gtm_admin

    org, scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    payload = _analytics_setup_status(org, scope)
    if (request.args.get("discover") or "").strip() in ("1", "true", "yes"):
        payload["ga_accounts"] = None
        payload["gtm_accounts"] = None
        connection = analytics_oauth.get_connection(org, scope)
        if connection:
            try:
                token = analytics_oauth.access_token_for_org(org, scope=scope)
                payload["ga_accounts"] = ga4_admin.list_accounts(token)
                payload["gtm_accounts"] = gtm_admin.list_accounts(token)
            except analytics_oauth.OAuthError as exc:
                payload["discovery_error"] = str(exc)
            except (ga4_admin.GoogleApiError, gtm_admin.GtmApiError) as exc:
                payload["discovery_error"] = str(exc)
    return jsonify(payload)


@app.route("/api/analytics/setup/consent", methods=["POST"])
@client_admin_required
def google_setup_consent():
    """Record the explicit, versioned waiver behind one-click setup."""
    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    if data.get("accepted") is not True:
        return jsonify({"error": "Tick the consent box before granting setup."}), 400
    if str(data.get("version") or "").strip() != analytics_consent.VERSION:
        return jsonify({
            "error": "The setup terms changed. Reload Analytics and read the current "
                     "consent before accepting it."
        }), 409
    actor = session.get("email") or session.get("name") or "operator"
    try:
        analytics_consent.grant(
            org, session.get("user_id"), actor=actor,
            scopes=list(analytics_oauth.WRITE_SCOPES + analytics_oauth.BIGQUERY_SCOPES),
            metadata={"connection_scope": scope})
    except analytics_consent.ConsentError as exc:
        return jsonify({"error": str(exc)}), 400
    analytics_service.record_action(
        org, "analytics_consent_granted", target=scope,
        payload={"version": analytics_consent.VERSION}, actor=actor)
    return jsonify(_analytics_setup_status(org, scope)), 201


@app.route("/api/analytics/setup/revoke", methods=["POST"])
@client_admin_required
def google_setup_revoke():
    """Stop future autonomous setup without deleting anything already created."""
    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    actor = session.get("email") or session.get("name") or "operator"
    analytics_consent.revoke(org, actor=actor)
    analytics_service.record_action(
        org, "analytics_consent_revoked", target=scope, actor=actor)
    return jsonify(_analytics_setup_status(org, scope))


@app.route("/api/analytics/google/accounts", methods=["GET"])
@client_admin_required
def google_analytics_accounts():
    """Analytics accounts available for creating a new property."""
    import ga4_admin

    org, scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    try:
        token = analytics_oauth.access_token_for_org(org, scope=scope)
        accounts = ga4_admin.list_accounts(token)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except ga4_admin.GoogleApiError as exc:
        return jsonify({"error": str(exc)}), 502
    return jsonify({"accounts": accounts, "connection_scope": scope})


@app.route("/api/analytics/google/gtm-accounts", methods=["GET"])
@client_admin_required
def google_tag_manager_accounts():
    """Tag Manager accounts available for creating a container."""
    import gtm_admin

    org, scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    try:
        token = analytics_oauth.access_token_for_org(org, scope=scope)
        accounts = gtm_admin.list_accounts(token)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except gtm_admin.GtmApiError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"accounts": accounts, "connection_scope": scope})


@app.route("/api/analytics/google/connect", methods=["POST"])
@client_admin_required
def connect_google_analytics_property():
    """Attach an existing GA4 property (and optional GTM container) to this client."""
    import ga4_admin

    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        external_id = analytics_oauth.normalize_property(data.get("external_id"))
        token = analytics_oauth.access_token_for_org(org, scope=scope)
        meta = ga4_admin.get_property(token, external_id)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except ga4_admin.GoogleApiError as exc:
        return jsonify({"error": str(exc)}), 502
    connection = (analytics_oauth.get_agency_connection() if scope == "agency"
                  else analytics_oauth.get_connection(org, "client"))
    if not connection:
        return jsonify({"error": "Connect Google first, then choose a property."}), 400

    existing = next(
        (row for row in analytics_service.sources(org)
         if row.get("kind") == "ga4"
         and row.get("external_id") == meta["property"]), None)
    old_connection_id = (analytics_oauth.connection_id_from_source(existing)
                         if existing else None)
    source = analytics_service.save_source({
        "kind": "ga4",
        "external_id": meta["property"],
        "label": (data.get("label") or meta.get("display_name")
                  or "Google Analytics"),
        "credential_ref": analytics_oauth.source_marker(connection["id"]),
    }, source_id=existing["id"] if existing else None, org_id=org)
    if old_connection_id and old_connection_id != connection["id"]:
        analytics_oauth.drop_if_unused(org, old_connection_id)

    container = None
    container_id = str(data.get("container_id") or "").strip()
    if container_id:
        container = analytics_service.save_container({
            "org_id": org,
            "connection_id": connection["id"],
            "account_id": data.get("container_account_id"),
            "container_id": container_id,
            "public_id": data.get("container_public_id"),
            "name": data.get("container_name"),
            "domain_name": data.get("container_domain"),
            "kind": "web",
        })
    property_row = analytics_service.save_property({
        "org_id": org,
        "source_id": source["id"],
        "property_id": meta["property_id"],
        "display_name": meta.get("display_name") or "",
        "account_name": data.get("account_name") or meta.get("account") or "",
        "time_zone": meta.get("time_zone") or "",
        "currency_code": meta.get("currency_code") or "",
        "tag_container_id": container["id"] if container else None,
    })
    return jsonify({"source": source, "property": property_row,
                    "container": container}), 201


@app.route("/api/analytics/google/setup", methods=["POST"])
@client_admin_required
def setup_google_analytics():
    """Create a GA4 property/stream, a GTM container and install the snippet."""
    import analytics_setup

    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    if data.get("make_container") and not str(data.get("gtm_account_id") or "").strip():
        return jsonify({"error": "Choose the Tag Manager account that will own the "
                                 "container."}), 400
    site = None
    if data.get("site_id") not in (None, ""):
        try:
            site_id = int(data.get("site_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "site_id must be a number"}), 400
        site = sites_service.get_site(site_id)
        if not site or site.get("org_id") != org:
            return jsonify({"error": "That website was not found for this client."}), 404
    actor = session.get("email") or session.get("name") or "operator"
    # Creating a property/container is a live external write. Dry-run must be a hard stop,
    # not a simulation: there is no sandbox Google account to write the pretend object to.
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are disabled. Turn on ALLOW_LIVE_ACTIONS "
                                 "before creating Google Analytics or Tag Manager "
                                 "resources."}), 409
    if analytics_service.recent_action_count(
            org, "ga4_create_property", minutes=60) >= 3:
        return jsonify({"error": "This client has had three GA4 setup attempts in the "
                                 "last hour. Wait before trying again."}), 429
    try:
        token, connection = _analytics_write_token(
            org, scope, need_gtm=bool(data.get("make_container")))
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    approval_id = actions.request_approval(
        "analytics_setup",
        "Create GA4 property / Tag Manager setup for client %s" % org,
        {"org_id": org, "site_id": (site or {}).get("id"),
         "connection_scope": scope,
         "property_name": data.get("property_name") or ""},
        None)
    decided = actions.decide_approval(
        approval_id, "approved", actor,
        "Approved by the person who clicked Create GA4 property.")
    if not decided or decided.get("status") != "approved":
        return jsonify({"error": "This setup could not be recorded as approved."}), 500
    try:
        result = analytics_setup.setup(
            org, scope, token, connection, actor, data, site)
    except analytics_setup.SetupError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        body = {"error": str(exc)}
        body.update(exc.partial or {})
        return jsonify(body), 502
    except Exception as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return jsonify({"error": "Google setup failed: %s" % exc}), 502
    actions.set_result(
        approval_id,
        "property %s; container %s" % (
            (result.get("property") or {}).get("property_id") or "",
            (result.get("container") or {}).get("public_id") or "none"))
    return jsonify(result), 201


@app.route("/api/analytics/setup/bootstrap", methods=["POST"])
@client_admin_required
def bootstrap_google_setup():
    """One-click, idempotent GA4/GTM/site setup after explicit consent."""
    import analytics_setup
    import ga4_admin
    import gtm_admin

    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    consent_problem = _analytics_consent_problem(org)
    if consent_problem:
        return consent_problem
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are disabled. An operator must enable "
                                 "ALLOW_LIVE_ACTIONS before Google setup can write."}), 409
    site = None
    if data.get("site_id") not in (None, ""):
        try:
            site_id = int(data.get("site_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "site_id must be a number"}), 400
        site = sites_service.get_site(site_id)
        if not site or site.get("org_id") != org:
            return jsonify({"error": "That website was not found for this client."}), 404
    properties = analytics_service.properties(org)
    if not properties and analytics_service.recent_action_count(
            org, "ga4_create_property", minutes=60) >= 3:
        return jsonify({"error": "This client has had three GA4 setup attempts in the "
                                 "last hour. Wait before trying again."}), 429
    make_container = bool(data.get("make_container", True))
    try:
        token, connection = _analytics_write_token(
            org, scope, need_gtm=make_container)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400

    if not properties and not str(data.get("account") or "").strip():
        try:
            accounts = ga4_admin.list_accounts(token)
        except ga4_admin.GoogleApiError as exc:
            return jsonify({"error": str(exc)}), 502
        if not accounts:
            return jsonify({
                "ok": False, "needs": ["ga4_account"],
                "error": "No Google Analytics account is available. Create one with "
                         "Google's account form, then run setup again.",
            })
        data["account"] = accounts[0]["account"]
        data["account_name"] = accounts[0].get("display_name") or ""

    needs_gtm = False
    if make_container and not str(data.get("gtm_account_id") or "").strip():
        try:
            gtm_accounts = gtm_admin.list_accounts(token)
        except gtm_admin.GtmApiError as exc:
            gtm_accounts = []
            data["gtm_error"] = str(exc)
        if gtm_accounts:
            data["gtm_account_id"] = gtm_accounts[0]["account_id"]
        else:
            make_container = False
            needs_gtm = True
            data["make_container"] = False

    if not str(data.get("property_name") or "").strip():
        data["property_name"] = (site or {}).get("domain") or "Website"
    if not str(data.get("default_uri") or "").strip() and site:
        data["default_uri"] = "https://" + site["domain"]
    actor = session.get("email") or session.get("name") or "operator"
    approval_id = actions.request_approval(
        "analytics_setup_bootstrap",
        "Complete GA4/GTM setup for client %s" % org,
        {"org_id": org, "site_id": (site or {}).get("id"),
         "connection_scope": scope, "make_container": make_container},
        None)
    decided = actions.decide_approval(
        approval_id, "approved", actor,
        "Approved by the person who clicked Set up everything.")
    if not decided or decided.get("status") != "approved":
        return jsonify({"error": "This setup could not be recorded as approved."}), 500
    try:
        result = analytics_setup.ensure_setup(
            org, scope, token, connection, actor, data, site)
    except analytics_setup.SetupError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        body = {"error": str(exc)}
        body.update(exc.partial or {})
        return jsonify(body), 502
    except Exception as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return jsonify({"error": "Google setup failed: %s" % exc}), 502
    if needs_gtm:
        result.setdefault("needs", [])
        if "gtm_account" not in result["needs"]:
            result["needs"].append("gtm_account")
    actions.set_result(
        approval_id, "property %s; container %s" % (
            (result.get("property") or {}).get("property_id") or "",
            (result.get("container") or {}).get("public_id") or "none"))
    analytics_service.record_action(
        org, "analytics_setup_bootstrap", target=(site or {}).get("domain") or "",
        payload={"connection_scope": scope, "make_container": make_container},
        status="ok" if result.get("ok") else "error",
        result="%s; %s" % (result.get("mode") or "setup",
                           ", ".join(result.get("created") or []) or "no new resources"),
        actor=actor)
    result["ok"] = bool(result.get("ok")) and not needs_gtm
    return jsonify(result)


@app.route("/api/analytics/google/account-ticket", methods=["POST"])
@client_admin_required
def create_google_analytics_account_ticket():
    """Start Google's own Analytics account form when no account is visible."""
    import ga4_admin

    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    consent_problem = _analytics_consent_problem(org)
    if consent_problem:
        return consent_problem
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are disabled. An operator must enable "
                                 "ALLOW_LIVE_ACTIONS before starting Google account "
                                 "creation."}), 409
    if analytics_service.recent_action_count(
            org, "ga4_account_ticket", minutes=60) >= 3:
        return jsonify({"error": "This client has started account creation three times "
                                 "in the last hour. Wait before trying again."}), 429
    try:
        token, connection = _analytics_write_token(org, scope, need_gtm=False)
        accounts = ga4_admin.list_accounts(token)
    except analytics_oauth.OAuthError as exc:
        return jsonify({"error": str(exc)}), 400
    except ga4_admin.GoogleApiError as exc:
        return jsonify({"error": str(exc)}), 502
    if accounts:
        return jsonify({
            "error": "A Google Analytics account is already available. Refresh the "
                     "page and choose it instead of creating another."
        }), 409
    redirect_uri = analytics_oauth.account_ticket_redirect_uri()
    if not redirect_uri:
        return jsonify({"error": "The Google account setup redirect URI is not "
                                 "configured. Set PLATFORM_URL or "
                                 "GA4_ACCOUNT_TICKET_REDIRECT_URI in Settings."}), 400
    display_name = str(data.get("display_name") or "").strip()
    if not display_name:
        display_name = "AscendPlatform Analytics"
    try:
        ticket = ga4_admin.provision_account_ticket(
            token, display_name, redirect_uri)
    except ga4_admin.GoogleApiError as exc:
        return jsonify({"error": str(exc)}), 502
    actor = session.get("email") or session.get("name") or "operator"
    session["ga4_account_ticket"] = {
        "org_id": org, "scope": scope, "ticket": ticket["account_ticket_id"],
        "auto_setup": bool(data.get("auto_setup")),
        "user_id": session.get("user_id"), "created_at": time.time(),
    }
    analytics_service.record_action(
        org, "ga4_account_ticket", target=ticket["account_ticket_id"],
        payload={"connection_scope": scope, "redirect_uri": redirect_uri},
        result=ticket["account_ticket_id"], actor=actor)
    return jsonify({
        "account_ticket_id": ticket["account_ticket_id"],
        "redirect_uri": redirect_uri,
        "tos_url": ga4_admin.account_ticket_url(
            ticket["account_ticket_id"], connection.get("account_email") or ""),
        "fallback_url": "https://analytics.google.com/analytics/web/",
    }), 201


@app.route("/api/analytics/google/account-ticket/callback", methods=["GET"])
def google_analytics_account_ticket_callback():
    """Google returns here after the person accepts its Analytics terms."""
    _user, error = _session_account()
    if error:
        return redirect("/admin/#/login")
    pending = session.pop("ga4_account_ticket", None)
    if not pending:
        return _oauth_notice("error", "No Google Analytics account setup request was "
                                      "found. Start it again from Analytics.")
    try:
        created = float(pending.get("created_at") or 0)
    except (TypeError, ValueError):
        created = 0
    if not created or time.time() - created > analytics_oauth.STATE_TTL:
        return _oauth_notice("error", "The Google Analytics account setup request "
                                      "expired. Start it again.")
    if request.args.get("error"):
        return _oauth_notice("error", "Google Analytics account setup was cancelled.")
    org_id = pending.get("org_id")
    if not can_access_org(org_id) or pending.get("user_id") != session.get("user_id"):
        return _oauth_notice("error", "That Google Analytics account setup is not "
                                      "available in this session.")
    auto_setup = bool(pending.get("auto_setup"))
    return _oauth_notice(
        "ok", ("Google Analytics account setup finished. Resuming setup automatically."
               if auto_setup else
               "Google Analytics account setup finished. Refresh Analytics to select "
               "the account, then click Set up everything."),
        auto_setup=auto_setup)


@app.route("/api/analytics/google/tag/install", methods=["POST"])
@client_admin_required
def install_google_tag():
    """Install the client's Google tag (container, else GA4 stream) on the site's pages."""
    import tag_install

    data = request.get_json(silent=True) or {}
    org, _scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        site_id = int(data.get("site_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Choose a website first"}), 400
    site = sites_service.get_site(site_id)
    if not site or site.get("org_id") != org:
        return jsonify({"error": "That website was not found for this client."}), 404
    ident = tag_install.tag_for_org(org)
    if not ident:
        # A property created before its measurement ID was stored: ask Google once.
        try:
            import analytics_setup
            analytics_setup.backfill_measurement_ids(
                org, analytics_oauth.access_token_for_org(org, scope=_scope))
        except analytics_oauth.OAuthError as exc:
            return jsonify({"error": str(exc)}), 400
        ident = tag_install.tag_for_org(org)
    if not ident:
        return jsonify({"error": "Create a GA4 property or connect a Tag Manager "
                                 "container first."}), 400
    result = tag_install.install_for_site(site, ident)
    analytics_service.record_action(
        org, "gtm_install_snippet", target=site.get("domain") or "",
        payload={"site_id": site_id, "container": ident},
        status="ok" if result.get("ok") else "error",
        result="%s file(s), %s updated" % (result.get("files"), result.get("updated")),
        actor=session.get("email") or session.get("name") or "operator")
    return jsonify(result)


@app.route("/api/analytics/google/bigquery-link", methods=["POST"])
@client_admin_required
def link_google_bigquery():
    """Create a GA4 BigQuery export link on the selected property."""
    import ga4_admin

    data = request.get_json(silent=True) or {}
    org, scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        source_id = int(data.get("source_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Choose a GA4 connection first."}), 400
    source = analytics_service.get_source(source_id)
    if (not source or source.get("org_id") != org
            or source.get("kind") != "ga4"):
        return jsonify({"error": "That analytics connection was not found."}), 404
    meta = analytics_service.property_for_source(source_id)
    if not meta or not meta.get("property_id"):
        return jsonify({"error": "Connect a GA4 property before linking BigQuery."}), 400
    project = str(data.get("project") or "").strip()
    if project.startswith("projects/"):
        project = project.split("/", 1)[1]
    if not project:
        return jsonify({"error": "Enter the Google Cloud project ID that will own the "
                                 "export."}), 400
    location = str(data.get("location") or "US").strip() or "US"
    daily_export = bool(data.get("daily_export", True))
    streaming_export = bool(data.get("streaming_export", False))
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are disabled. Turn on ALLOW_LIVE_ACTIONS "
                                 "before creating a BigQuery export."}), 409
    if analytics_service.recent_action_count(
            org, "bigquery_link", minutes=10) >= 2:
        return jsonify({"error": "This client has already linked BigQuery twice in the "
                                 "last ten minutes. Wait before trying again."}), 429
    actor = session.get("email") or session.get("name") or "operator"
    approval_id = actions.request_approval(
        "bigquery_link",
        "Link GA4 property %s to BigQuery project %s"
        % (meta.get("property_id"), project),
        {"org_id": org, "source_id": source_id, "project": project,
         "location": location}, None)
    decided = actions.decide_approval(
        approval_id, "approved", actor,
        "Approved by the person who clicked Link BigQuery.")
    if not decided or decided.get("status") != "approved":
        return jsonify({"error": "This BigQuery link could not be recorded as "
                                 "approved."}), 500
    try:
        token, connection = _analytics_write_token(org, scope, need_gtm=False)
        link = ga4_admin.create_bigquery_link(
            token, meta["property_id"], project, location,
            daily_export=daily_export, streaming_export=streaming_export)
    except analytics_oauth.OAuthError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return jsonify({"error": str(exc)}), 400
    except ga4_admin.GoogleApiError as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:
        actions.set_result(approval_id, "failed: %s" % exc)
        return jsonify({"error": "BigQuery link failed: %s" % exc}), 502
    property_id = str(meta.get("property_id")).split("/")[-1]
    dataset = "analytics_%s" % property_id
    updated = dict(meta)
    updated.update({
        "org_id": org,
        "source_id": source_id,
        "bigquery_project": project,
        "bigquery_dataset": dataset,
        "bigquery_location": location,
        "bigquery_link_status": "linked",
    })
    try:
        property_row = analytics_service.save_property(updated)
    except Exception as exc:
        analytics_service.record_action(
            org, "bigquery_link", target=project, status="error",
            result=str(exc), actor=actor)
        actions.set_result(approval_id, "link created but not stored: %s" % exc)
        return jsonify({"error": "The BigQuery link was created but could not be "
                                 "stored: %s" % exc}), 502
    analytics_service.record_action(
        org, "bigquery_link", target=project,
        payload={"source_id": source_id, "location": location,
                 "daily_export": daily_export,
                 "streaming_export": streaming_export},
        result=dataset, actor=actor)
    actions.set_result(approval_id, "linked %s/%s" % (project, dataset))
    return jsonify({"link": link, "property": property_row}), 201


@app.route("/api/analytics/bigquery/sync", methods=["POST"])
@client_admin_required
def sync_google_bigquery():
    """Read the GA4 BigQuery export and store daily aggregate facts."""
    import bigquery

    data = request.get_json(silent=True) or {}
    org, _scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        source_id = int(data.get("source_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Choose a GA4 connection first."}), 400
    source = analytics_service.get_source(source_id)
    if (not source or source.get("org_id") != org
            or source.get("kind") != "ga4"):
        return jsonify({"error": "That analytics connection was not found."}), 404
    meta = analytics_service.property_for_source(source_id)
    if not meta:
        return jsonify({"error": "Connect a GA4 property before syncing BigQuery."}), 400
    try:
        days = max(1, min(90, int(data.get("days") or 7)))
    except (TypeError, ValueError):
        days = 7
    actor = session.get("email") or session.get("name") or "operator"
    try:
        result = bigquery.sync(source, meta, days=days)
    except bigquery.BigQueryError as exc:
        analytics_service.record_action(
            org, "bigquery_sync", target=meta.get("bigquery_dataset") or "",
            status="error", result=str(exc), actor=actor)
        return jsonify({"error": str(exc)}), 400
    analytics_service.record_action(
        org, "bigquery_sync", target=meta.get("bigquery_dataset") or "",
        payload={"source_id": source_id, "days": days},
        result="%s fact(s), %s" % (result.get("rows"),
                                   ", ".join(result.get("reports") or [])),
        actor=actor)
    return jsonify(result)


@app.route("/api/analytics/insights", methods=["GET"])
@login_required
def analytics_insights():
    """Explainable period-over-period changes for this client."""
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    try:
        days = max(1, min(90, int(request.args.get("days") or 7)))
    except ValueError:
        days = 7
    return jsonify(analytics_alerts.insights(org, days=days))


@app.route("/api/recommendations", methods=["GET"])
@login_required
def recommendations_index():
    """The cached, evidence-backed next steps for the acting client."""
    org = current_org()
    if org is None:
        return jsonify({
            "recommendations": [], "generated_at": "", "source": "rules",
            "refreshing": False, "stale": False,
            "reason": "Pick a client in the workspace switcher first.",
        })
    include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
    return jsonify(recommendations_service.get(
        org, include_admin=include_admin, requester_id=session.get("user_id")))


@app.route("/api/recommendations/refresh", methods=["POST"])
@login_required
def recommendations_refresh():
    """Rebuild the deterministic batch and ask the configured model to refine it."""
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
    return jsonify(recommendations_service.refresh(
        org, requester_id=session.get("user_id"), include_admin=include_admin))


@app.route("/api/recommendations/<key>/dismiss", methods=["POST"])
@login_required
def recommendations_dismiss(key):
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
    result = recommendations_service.set_status(
        org, key, "dismissed", include_admin=include_admin)
    if result is None:
        return jsonify({"error": "Not found"}), 404
    return jsonify(result)


@app.route("/api/recommendations/<key>/done", methods=["POST"])
@login_required
def recommendations_done(key):
    org = current_org()
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
    result = recommendations_service.set_status(
        org, key, "done", include_admin=include_admin)
    if result is None:
        return jsonify({"error": "Not found"}), 404
    return jsonify(result)


@app.route("/api/suggestions", methods=["GET"])
@login_required
def suggestions_index():
    """Context-aware clickable suggestions for one completed assistant answer."""
    raw_job = request.args.get("job_id")
    try:
        job_id = int(raw_job)
    except (TypeError, ValueError):
        return jsonify({"recommendations": [], "error": "job_id must be a number"}), 400
    job = _job_for_request(job_id)
    if not job:
        return jsonify({"error": "Not found"}), 404
    org = job.get("org_id")
    if org is None:
        return jsonify({"recommendations": [], "source": "rules",
                        "refreshing": False}), 200

    def _int_arg(name):
        raw = request.args.get(name)
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    events = jobs.get_events(job_id, 0)
    spoken = [event for event in events
              if event.get("source") == "Manager" and event.get("type") == "message"]
    last_answer = spoken[-1].get("content") if spoken else (job.get("result") or "")
    context = {
        "surface": str(request.args.get("surface") or "")[:40],
        "site_id": _int_arg("site_id"),
        "deliverable_id": _int_arg("deliverable_id"),
        "session_id": _int_arg("session_id"),
        "last_user": job.get("prompt") or "",
        "last_answer": last_answer or "",
    }
    include_admin = is_owner() or session.get("role") == CLIENT_ADMIN_ROLE
    return jsonify(recommendations_service.turn_suggestions(
        org, job_id, context=context, include_admin=include_admin,
        requester_id=session.get("user_id")))


@app.route("/api/analytics/alerts", methods=["GET"])
@login_required
def analytics_alerts_list():
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    status = (request.args.get("status") or "").strip().lower() or None
    return jsonify({"alerts": analytics_alerts.list_alerts(org, status=status)})


@app.route("/api/analytics/alerts/<int:alert_id>/<status>", methods=["POST"])
@client_admin_required
def analytics_alert_status(alert_id, status):
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(data={})
    if problem:
        return problem
    try:
        alert = analytics_alerts.mark_alert(org, alert_id, status)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not alert:
        return jsonify({"error": "That alert was not found."}), 404
    return jsonify({"alert": alert})


@app.route("/api/analytics/alert-rules", methods=["GET"])
@client_admin_required
def analytics_alert_rules_list():
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    return jsonify({"rules": analytics_alerts.list_rules(org)})


@app.route("/api/analytics/alert-rules", methods=["POST"])
@client_admin_required
def analytics_alert_rule_save():
    import analytics_alerts

    data = request.get_json(silent=True) or {}
    org, _scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        rule = analytics_alerts.save_rule(
            org, data, rule_id=data.get("id") or None)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if not rule:
        return jsonify({"error": "That alert rule was not found."}), 404
    return jsonify({"rule": rule}), 201


@app.route("/api/analytics/alert-rules/<int:rule_id>", methods=["DELETE"])
@client_admin_required
def analytics_alert_rule_delete(rule_id):
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(data={})
    if problem:
        return problem
    if not analytics_alerts.delete_rule(org, rule_id):
        return jsonify({"error": "That alert rule was not found."}), 404
    return jsonify({"ok": True})


@app.route("/api/analytics/alert-rules/defaults", methods=["POST"])
@client_admin_required
def analytics_alert_defaults():
    import analytics_alerts

    org, _scope, problem = _analytics_google_target(data={})
    if problem:
        return problem
    if not analytics_alerts.alerts_enabled(org):
        return jsonify({"error": "Analytics alerts are switched off in Settings."}), 409
    return jsonify({"rules": analytics_alerts.ensure_default_rules(org)}), 201


@app.route("/api/analytics/alerts/evaluate", methods=["POST"])
@client_admin_required
def analytics_alerts_evaluate():
    """Run the rules now. Email is skipped in dry-run; in-app alerts are still stored."""
    import analytics_alerts

    data = request.get_json(silent=True) or {}
    org, _scope, problem = _analytics_google_target(data=data)
    if problem:
        return problem
    try:
        days = max(1, min(90, int(data.get("days") or 7)))
    except (TypeError, ValueError):
        days = 7
    if not analytics_alerts.alerts_enabled(org):
        return jsonify({"error": "Analytics alerts are switched off in Settings."}), 409
    result = analytics_alerts.evaluate(org, days=days, notify=True)
    analytics_service.record_action(
        org, "alerts_evaluate", target="analytics",
        payload={"days": days}, status="ok",
        result="%s alert(s)" % result.get("alerts"),
        actor=session.get("email") or session.get("name") or "operator")
    return jsonify(result)


@app.route("/api/analytics/actions", methods=["GET"])
@client_admin_required
def analytics_action_log():
    """The client's recent GA4/GTM/site write history."""
    org, _scope, problem = _analytics_google_target(get=True)
    if problem:
        return problem
    return jsonify({"actions": analytics_service.actions(org, limit=50)})


@app.route("/api/analytics/reports", methods=["GET"])
@login_required
def analytics_reports():
    """The multi-dimensional GA4 facts for the report tabs."""
    import datetime as _dt

    org = current_org()
    if org is None and is_owner() and request.args.get("org_id"):
        try:
            org = int(request.args["org_id"])
        except ValueError:
            return jsonify({"error": "org_id must be a number"}), 400
    if org is None:
        return jsonify({"error": "Pick a client first"}), 400
    try:
        days = max(1, min(90, int(request.args.get("days") or 7)))
    except ValueError:
        days = 7
    since = (_dt.datetime.now(_dt.timezone.utc)
             - _dt.timedelta(days=days)).strftime("%Y-%m-%d")
    grouped = {}
    for row in analytics_service.facts(org, since, limit=20000):
        grouped.setdefault(row["report"], []).append(row)
    return jsonify({"since": since, "days": days, "reports": grouped})


@app.route("/api/analytics/oauth/notice", methods=["GET"])
@client_admin_required
def google_analytics_oauth_notice():
    """Pop the one-shot callback message so it is not repeated on refresh."""
    return jsonify({"notice": session.pop("ga4_oauth_notice", None)})


@app.route("/api/sites/<int:site_id>/versions", methods=["GET"])
@client_admin_required
def list_site_versions(site_id):
    import versions as versions_mod

    if not sites_service.get_site(site_id) or not can_access_org(
        sites_service.get_site(site_id).get("org_id")
    ):
        return jsonify({"error": "Not found"}), 404
    return jsonify({"versions": versions_mod.versions(site_id)})


@app.route("/api/versions/<int:version_id>/restore", methods=["POST"])
@client_admin_required
def restore_site_version(version_id):
    import versions as versions_mod

    version = versions_mod.get(version_id)
    if not version or not can_access_org(version.get("org_id")):
        return jsonify({"error": "Not found"}), 404
    try:
        site = versions_mod.restore(
            version_id, actor=session.get("email") or session.get("name") or "operator")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"ok": True, "site": site})


@app.route("/api/data-sources/sync", methods=["POST"])
@client_admin_required
def sync_data_sources():
    """Pull the site logs now, instead of waiting for the daily run.

    Operator-only even though the data it writes is attributed per client: reading the
    whole log is a deployment-level action, and a client triggering it repeatedly would
    just burn the same work for everyone.
    """
    if not is_owner():
        return jsonify({"error": "Forbidden"}), 403
    import site_logs

    return jsonify(site_logs.sync())


@app.route("/api/data-sources/<int:source_id>/sync", methods=["POST"])
@client_admin_required
def sync_data_source(source_id):
    """Refresh one workspace-owned source without touching the global log sweep."""
    source = analytics_service.get_source(source_id)
    if not source or not can_access_org(source.get("org_id")):
        return jsonify({"error": "Not found"}), 404
    kind = source.get("kind")
    if kind == "caddy":
        if not is_owner():
            return jsonify({"error": "Site logs refresh automatically."}), 403
        import site_logs

        return jsonify(site_logs.sync())
    if kind != "ga4":
        return jsonify({"error": "This source refreshes automatically."}), 400
    run = analytics_service.start_sync(source["id"])
    try:
        import ga4

        result = ga4.sync(source)
    except Exception as exc:
        analytics_service.finish_sync(run, "error", error=str(exc))
        app.logger.warning("GA4 source %s sync failed: %s", source["id"], exc)
        return jsonify({"error": "Google Analytics could not be refreshed. Check the "
                                 "connection details."}), 502
    analytics_service.finish_sync(run, "ok", rows=result.get("rows", 0))
    return jsonify(result)


@app.route("/api/data-sources/<int:source_id>", methods=["DELETE"])
@client_admin_required
def delete_data_source(source_id):
    existing = analytics_service.get_source(source_id)
    if not existing or not can_access_org(existing.get("org_id")):
        return jsonify({"error": "Not found"}), 404
    if not is_owner() and existing.get("kind") not in analytics_service.CLIENT_KINDS:
        return jsonify({"error": "That source is managed by Ascend."}), 403
    connection_id = analytics_oauth.connection_id_from_source(existing)
    analytics_service.delete_source(source_id)
    if connection_id is not None:
        analytics_oauth.drop_if_unused(existing.get("org_id"), connection_id)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Providers (agent model routing)
# ---------------------------------------------------------------------------
@app.route("/api/providers", methods=["GET"])
@owner_required
def providers():
    """Which providers the platform's keys configure.

    Operator information: the agents are site-wide and run on the platform's keys, so
    a client has no business enumerating them. This route had no guard at all.
    """
    return jsonify({
        "providers": llm.list_providers(),
        "configured": llm.configured_providers(),
        "default": llm.DEFAULT_PROVIDER,
    })


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def health():
    """Anonymous liveness probe.

    Counts, the job backend and the database engine are operator information; the
    Docker healthcheck only needs a 200. The console still reads ``brand`` to show the
    configured product name.
    """
    return jsonify({"status": "ok", "brand": brand()})


# ---------------------------------------------------------------------------
# Admin panel + widget static files
# ---------------------------------------------------------------------------
ADMIN_DIR = os.path.join(BASE_DIR, "admin")
WIDGET_DIR = os.path.join(BASE_DIR, "widget")


@app.route("/")
def root():
    return redirect("/admin/")


@app.route("/admin")
def admin_index():
    return redirect("/admin/")


CONSOLE_CSP = (
    "script-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)


@app.route("/admin/")
def admin_slash():
    """The console shell, stamped with the build that served it.

    The stamp sits in the HTML rather than being fetched, so "which build is this?"
    survives a cached bundle or a broken script: curl the page and read the attribute.
    """
    import os

    label, commit = build_label()
    path = os.path.join(ADMIN_DIR, "index.html")
    with open(path, encoding="utf-8") as handle:
        page = handle.read()
    stamp = ("%s (%s)" % (label, commit)).replace('"', "&quot;")
    return page.replace("<html", '<html data-build="%s"' % stamp, 1), 200, {
        "Content-Type": "text/html; charset=utf-8",
        # The console must not be framed. The public forms and widget stay embeddable.
        "X-Frame-Options": "SAMEORIGIN",
        # Scripts only from this origin's own files: no inline script, no eval, no
        # injected <script src>. That is what turns a missed esc() into a no-op instead
        # of a takeover of the agency console. Draft previews are srcdoc iframes, which
        # inherit this policy; they are sandbox="" (scripts never run in them anyway),
        # so img/style/font sources are deliberately left open for their CDN assets.
        "Content-Security-Policy": CONSOLE_CSP,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }


def build_label():
    """(version label, commit) for this deployment.

    The env wins over the file: the environment is what the running container was handed
    at creation, while the file on disk may already have been bumped by a later deploy.
    """
    import os

    commit = (os.environ.get("GIT_COMMIT") or "").strip() or "unknown"
    label = (os.environ.get("APP_VERSION") or "").strip()
    if not label:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   ".build-version"), encoding="utf-8") as handle:
                label = handle.read().strip()
        except OSError:
            label = ""
    return label or "unknown", commit


@app.route("/api/version", methods=["GET"])
def version():
    """Which build is this, and when did this process start?

    Written because "I deployed but I still see the old page" has two indistinguishable
    causes - a stale container and a cached bundle - and guessing between them wastes
    real time. ``started_at`` exposes a container that was never recreated; ``commit``
    comes from the shell that ran deploy.sh, so it names the code actually being served.
    """
    import os
    import platform as platform_mod
    import time

    label, commit = build_label()
    return jsonify({
        "version": label,
        "commit": commit,
        "build_time": (os.environ.get("BUILD_TIME") or "").strip() or "unknown",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                    time.gmtime(getattr(app, "booted_at", time.time()))),
        "python": platform_mod.python_version(),
    })


@app.route("/admin/<path:filename>")
def admin_assets(filename):
    """Console assets revalidate on every load.

    They used to inherit a five-minute max-age, which meant a deploy could be invisible
    for minutes with nothing on screen to say so. Revalidation costs a 304.
    """
    response = send_from_directory(ADMIN_DIR, filename)
    if filename.endswith((".js", ".css")):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.route("/widget.js")
def widget_js():
    """The embeddable widget.

    It is loaded from pages we do not control, so a redesign has to reach existing
    embeds in minutes rather than whenever a browser decides to revalidate. Werkzeug
    still sends ETag/Last-Modified, so the steady-state cost is a 304.
    """
    response = send_from_directory(WIDGET_DIR, "widget.js")
    response.headers["Cache-Control"] = "public, max-age=300, must-revalidate"
    return response


@app.route("/demo")
def demo():
    return send_from_directory(WIDGET_DIR, "index.html")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
init_db()
try:
    encrypted_tokens = analytics_oauth.encrypt_legacy_tokens()
    if encrypted_tokens:
        app.logger.info("Encrypted %d legacy Google token row(s).", encrypted_tokens)
except Exception as exc:
    app.logger.warning("Legacy Google token encryption skipped: %s", exc)
seed_initial_data()

# Seed the default agent roster (no-op once agents exist).
agent_roster.ensure_roster()

# Start the in-process job runner (idempotent). With JOB_BACKEND=redis the
# app enqueues onto the arq worker instead; the runner stays idle.
jobs.get_runner().start()

# Weekly reviews run through the same job machinery as everything else, so the
# transcript, tools and approvals behave identically.
import review as review_mod


# The floating manager: one agent, registered like any other task so its replies get a
# transcript, the activity UI and the same tenancy rules.
import manager as manager_mod


# Automations run as ordinary jobs, so a run gets a transcript, live node events and the
# same tenancy rules as everything else.
import automations as automations_mod


import analytics_alerts as analytics_alerts_mod  # noqa: F401  (registers the task)

# Recurring analytics sync, when configured (SITE_LOG_SYNC_HOURS). Off by default.
import scheduler as scheduler_mod

scheduler_mod.start()

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False)
