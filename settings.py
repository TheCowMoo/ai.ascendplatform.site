"""
Operator-managed settings (stage S6).

The admin Settings tab writes to the ``settings`` table; :func:`get` layers that
over the process environment, resolving left to right:

    client value  ->  panel value  ->  environment variable  ->  SPEC default

**Scope.** Every field is either ``platform`` (the deployment's own configuration -
model keys, Pexels, the SSH limits) or ``client`` (the SMTP credentials a client
sends mail with). A client value only ever exists for a client-scoped field, and it
lives in ``client_settings`` keyed by ``(org_id, key)``. A client therefore still
*uses* the platform's ``DEEPSEEK_API_KEY`` to generate their content - they simply
cannot read it or change it, and :func:`all_for_ui` omits platform groups entirely
when an org is given.

Why the panel wins: it matches the per-channel Meta override that already exists
("a secret set in the admin panel overrides the globals"), and it is the only way
to reconfigure a running container, where ``env_file`` was read at start-up.

Three rules keep this safe:

* **Only keys in SPEC are writable.** Arbitrary environment mutation from a
  request handler is a code-execution vector (``PATH``, ``LD_PRELOAD``), so an
  unknown key is rejected rather than stored.
* **Secrets are write-only.** :func:`all_for_ui` reports whether a secret is set,
  where its value came from and a short tail - never the value itself.
* **Changes are audited.** Every write records the actor and key in
  ``settings_events``, and never the secret value.

Values are read per call, so a field marked ``applies: "live"`` takes effect
without a restart. A short TTL cache keeps the lookups off the hot path while
still letting another process (the arq worker) see a change.

``DATABASE_URL`` and ``SECRET_KEY`` are deliberately absent: they bootstrap the
connection and the session signing, so they belong to `.env`/compose.
"""

import os
import re
import threading
import time

import model_compat
from db import get_connection, now_str

# A panel write in one process has to become visible to the others (web + worker),
# which a per-process cache cannot do on its own. A few seconds of staleness is a
# better trade than a database query on every tool call.
CACHE_TTL = float(os.environ.get("SETTINGS_CACHE_TTL") or 3.0)

LIVE = "live"
RESTART = "restart"

# Which bucket a field belongs to. PLATFORM fields configure the deployment and
# only the operator may change them; CLIENT fields can be overridden per org.
PLATFORM = "platform"
CLIENT = "client"


def _f(key, label, **kw):
    """One settings field, carrying the defaults every field shares."""
    field = {
        "key": key,
        "label": label,
        "kind": "text",       # text | int | bool | choice
        "secret": False,
        "default": "",
        "help": "",
        "applies": LIVE,
        "choices": (),
        "risky": False,
        "readonly": False,
        # None means "inherit the group's scope" - see the FIELDS build below. It
        # must not default to PLATFORM here, or every field would override the
        # client-scoped email group and no client could configure their own SMTP.
        "scope": None,
    }
    field.update(kw)
    return field


SPEC = [
    {
        "id": "llm",
        "label": "AI providers",
        "icon": "cpu",
        # The agency's own credentials: a client may never see the group or its key
        # names. Explicit so a future edit cannot inherit a client scope by accident.
        "scope": PLATFORM,
        "blurb": "Credentials for the models the agents run on. Applied immediately.",
        "test": "llm",
        "fields": [
            _f("DEEPSEEK_API_KEY", "DeepSeek API key", secret=True,
               help="The default provider for every agent."),
            _f("DEEPSEEK_BASE_URL", "DeepSeek base URL",
               default="https://api.deepseek.com"),
            _f("MODEL", "DeepSeek model", default=model_compat.DEEPSEEK_MODEL),
            _f("ANTHROPIC_API_KEY", "Anthropic API key", secret=True),
            _f("ANTHROPIC_MODEL", "Claude model", default=model_compat.CLAUDE_MODEL),
            _f("GEMINI_API_KEY", "Google Gemini API key", secret=True,
               help="Also used by the Image Artist for generate_image."),
            _f("GEMINI_MODEL", "Gemini model", default=model_compat.GEMINI_MODEL,
               help="Text model only; voice uses the Live model in the Voice group."),
            _f("GEMINI_IMAGE_MODEL", "Gemini image model",
               default=model_compat.GEMINI_IMAGE_MODEL,
               help="Used by generate_image; pictures are saved in the client's Images."),
            _f("GEMINI_VIDEO_MODEL", "Gemini video model",
               default=model_compat.GEMINI_VIDEO_MODEL,
               help="Used by generate_video for short clips (Reels, TikTok, Shorts). "
                    "Billed per second; add a 'video' row to the rate card."),
            _f("VIDEO_TIMEOUT_SECONDS", "Video generation timeout (seconds)", kind="int",
               default="420",
               help="How long generate_video waits for a clip before giving up."),
        ],
    },
    {
        "id": "voice",
        "label": "Voice",
        "icon": "chat",
        "blurb": "The spoken assistant: the Live model, its voice, and the daily cap.",
        "test": "voice",
        "fields": [
            _f("GEMINI_LIVE_MODEL", "Gemini Live voice model",
               default="gemini-3.8-live",
               help="A Live-capable model, separate from the Gemini text model in AI "
                    "providers. Leave blank for the default; Test lists what this key can "
                    "open and the API version where it is available."),
            _f("GEMINI_LIVE_API_VERSION", "Live API version", kind="choice",
               choices=("v1beta",), default="v1beta",
               help="Ephemeral Live tokens are v1beta-only. The v1alpha flow could "
                    "mint a token but never complete a constrained session, so this "
                    "build always uses v1beta."),
            _f("GEMINI_VOICE", "Spoken voice", default="Kore",
               help="Kore, Puck, Charon, Aoede or Fenrir"),
            _f("VOICE_DAILY_MINUTES", "Voice minutes per user per day", kind="int",
               default="10",
               help="A spoken session costs far more than a typed one, so it is capped."),
        ],
    },
    {
        "id": "pexels",
        "label": "Stock photography",
        "icon": "image",
        "blurb": "Lets the agents pull real photos into the content they build.",
        "test": "pexels",
        "fields": [
            _f("PEXELS_API_KEY", "Pexels API key", secret=True,
               help="Free key from pexels.com/api."),
            _f("PEXELS_PER_PAGE", "Results per search", kind="int", default="5",
               help="Between 1 and 80."),
            _f("PEXELS_TIMEOUT", "Request timeout (seconds)", kind="int",
               default="20"),
            _f("PEXELS_MAX_BYTES", "Maximum download size (bytes)", kind="int",
               default="8000000"),
        ],
    },
    {
        "id": "actions",
        "label": "Safety & approvals",
        "icon": "shield",
        "blurb": "How far the agents may go on their own.",
        "fields": [
            _f("ALLOW_LIVE_ACTIONS", "Allow live actions", kind="bool", default="0",
               risky=True,
               help="Off = dry-run: writes, SSH and publishing are simulated. "
                    "On = the agents act for real, each action awaiting approval."),
            _f("APPROVAL_TIMEOUT", "Approval timeout (seconds)", kind="int",
               default="300"),
        ],
    },
    {
        "id": "email",
        "label": "Send email from your own address",
        "icon": "mail",
        "blurb": "Optional. Leave blank and email goes out from AscendPlatform's address. "
                 "Your email provider (Google Workspace, Microsoft 365, your host) can "
                 "give you these details.",
        "test": "smtp",
        # The one client-visible group: a client sends from their own domain, so
        # these resolve per org. Everything else here configures the deployment.
        "scope": CLIENT,
        "fields": [
            _f("SMTP_HOST", "Mail server (SMTP host)", help="For example smtp.gmail.com"),
            _f("SMTP_PORT", "Port", kind="int", default="587", help="Usually 587."),
            _f("SMTP_USER", "Username", help="Usually your full email address."),
            _f("SMTP_PASS", "Password", secret=True, help="Often an app password from your email provider."),
            _f("SMTP_FROM", "Send as", help="The address people see. Defaults to the username."),
            _f("SMTP_TLS", "Secure connection (STARTTLS)", kind="bool", default="1", help="Leave on unless your provider says otherwise."),
        ],
    },
    {
        "id": "client_email_ghl",
        "label": "Client email (GoHighLevel)",
        "icon": "mail",
        "blurb": "Send this client's email through their own GoHighLevel sub-account. "
                 "When these are set they take priority over SMTP; leave them blank to "
                 "keep sending through SMTP.",
        "test": "client_email_ghl",
        "scope": CLIENT,
        # Backend-only integration. A client gets one advanced email door: SMTP.
        # Keeping the group client-scoped lets the operator configure it per client,
        # while client_visible/client_writable keep it out of the client's page and
        # API writes (the route checks those flags; direct backend calls still work).
        "client_visible": False,
        "client_writable": False,
        "fields": [
            _f("GHL_CLIENT_API_TOKEN", "GoHighLevel API token", secret=True,
               help="Private Integration token from this client's sub-account."),
            _f("GHL_CLIENT_LOCATION_ID", "Location ID",
               help="The sub-account that sends this client's email."),
            _f("GHL_CLIENT_API_VERSION", "API version", default="2021-07-28",
               help="Sent as the Version header. Change only if GoHighLevel asks."),
            _f("GHL_CLIENT_API_BASE", "API base URL",
               default="https://services.leadconnectorhq.com"),
            _f("GHL_CLIENT_FROM_NAME", "From name"),
            _f("GHL_CLIENT_FROM_EMAIL", "From address",
               help="Must be verified in this client's GoHighLevel account."),
            _f("GHL_CLIENT_REPLY_TO", "Reply-to address"),
            _f("GHL_CLIENT_OPPORTUNITIES", "Mirror form leads as opportunities",
               kind="bool", default="1",
               help="Create or update one opportunity for each contact with a lead "
                    "status. A client never sees this integration."),
            _f("GHL_CLIENT_SOCIAL_ENABLED", "Schedule social posts through Social Planner",
               kind="bool", default="1",
               help="Approved posts from the client's social calendar are scheduled in "
                    "this sub-account's Social Planner. The token needs the scopes "
                    "socialplanner/account.readonly, socialplanner/post.readonly and "
                    "socialplanner/post.write."),
            _f("GHL_CLIENT_SOCIAL_USER_ID", "Social Planner user id (optional)",
               help="A user id in this sub-account, sent as userId/createdBy on posts "
                    "(GoHighLevel requires one). Leave blank to use the sub-account's "
                    "first admin, looked up once with the users.readonly scope."),
            _f("GHL_CLIENT_LEAD_WORKFLOW_ID", "Follow-up workflow for new leads",
               help="A lead from a form, the chatbot or a pasted form is added to this "
                    "workflow in the sub-account, for example a welcome text. Leave "
                    "blank for no automatic follow-up. Needs live actions and the "
                    "scopes workflows.readonly and contacts.write."),
            _f("GHL_CLIENT_BOOKING_CALENDAR_ID", "Booking calendar for the chatbot",
               help="The website chatbot offers this calendar's open times and books "
                    "them. Leave blank for no booking. Needs live actions and the "
                    "scopes calendars.readonly and calendars/events.write."),
            _f("GHL_CLIENT_MESSAGES_ENABLED", "Show and send customer messages",
               kind="bool", default="1",
               help="The client reads their texts and WhatsApp messages under My "
                    "customers and can reply. Texts are billed by the sub-account. "
                    "Needs the scopes conversations.readonly, "
                    "conversations/message.readonly and conversations/message.write."),
            _f("GHL_CLIENT_OPPORTUNITY_PIPELINE_ID", "Opportunity pipeline id (optional)",
               help="Leave blank to use the first pipeline in the sub-account."),
            _f("GHL_CLIENT_OPPORTUNITY_STAGE_ID", "Opportunity stage id (optional)",
               help="Leave blank to use the first stage in that pipeline."),
        ],
    },
    {
        "id": "platform_email",
        "label": "Platform email (GoHighLevel)",
        "icon": "mail",
        "blurb": "How the platform itself sends invitations and notices. Clients send "
                 "through their own SMTP above; this token belongs to the operator.",
        "test": "ghl",
        # PLATFORM, explicitly. The SMTP group above is the only client-scoped one, so
        # no client may ever resolve — or overwrite — the operator's GHL credentials.
        "scope": PLATFORM,
        "fields": [
            _f("GHL_API_TOKEN", "GoHighLevel API token", secret=True,
               help="Private Integration token from the sub-account where invites live."),
            _f("GHL_LOCATION_ID", "Location ID",
               help="The sub-account that sends the invitations."),
            _f("GHL_API_VERSION", "API version", default="2021-07-28",
               help="Sent as the Version header. Change only if GoHighLevel asks you to."),
            _f("GHL_API_BASE", "API base URL",
               default="https://services.leadconnectorhq.com"),
            _f("GHL_FROM_NAME", "From name", help="What the recipient sees in their inbox."),
            _f("GHL_FROM_EMAIL", "From address",
               help="Must be verified in GoHighLevel - an unverified sender is rejected "
                    "at send time, which is what the Test send proves."),
            _f("GHL_REPLY_TO", "Reply-to address"),
            _f("PLATFORM_URL", "Platform URL",
               help="Used for invitation/form links and the chat widget; e.g. "
                    "https://ai.example.com."),
            _f("NOTIFICATIONS_ENABLED", "Send client notifications", kind="bool", default="1",
               help="Email the client's admins about new leads and automation notices."),
            _f("INVITE_EXPIRES_DAYS", "Invitation lifetime (days)", kind="int", default="7"),
            _f("INVITE_SUBJECT", "Invitation subject",
               default="You're invited to AscendPlatform"),
            _f("INVITE_BODY_HTML", "Invitation body (HTML)",
               help="Merge fields: {{name}}, {{org}}, {{role}}, {{link}}, {{expires}}."),
        ],
    },
    {
        "id": "analytics",
        "label": "Analytics",
        "icon": "trend",
        "blurb": "Google Analytics connections. Clients can authorize their own GA4 "
                 "property with Google; the service-account fields remain as a fallback.",
        "fields": [
            _f("GA4_OAUTH_CLIENT_ID", "Google OAuth client ID",
               help="Web application OAuth client from Google Cloud Console."),
            _f("GA4_OAUTH_CLIENT_SECRET", "Google OAuth client secret", secret=True,
               help="The client secret paired with the OAuth client ID."),
            _f("GA4_OAUTH_REDIRECT_URI", "Google OAuth redirect URI",
               help="Must exactly match Google Cloud. Leave blank to use PLATFORM_URL "
                    "plus /api/analytics/oauth/google/callback."),
            _f("GA4_ACCOUNT_TICKET_REDIRECT_URI", "Google account setup redirect URI",
               help="Add this exact URI to the same Google OAuth client. Leave blank "
                    "to use PLATFORM_URL plus "
                    "/api/analytics/google/account-ticket/callback."),
            _f("GA4_SERVICE_ACCOUNT_KEY_PATH", "GA4 service-account key path",
               help="Fallback for sources not connected with Google OAuth. Path to the "
                    "mounted service-account JSON inside the app container."),
            _f("GA4_SERVICE_ACCOUNT_EMAIL", "GA4 service-account email",
               help="Shown to clients as an agency-managed fallback so they can grant "
                    "read access to their GA4 property."),
            _f("GOOGLE_PLACES_API_KEY", "Google Places API key", secret=True,
               help="Server-side key with the Places API (New) enabled. Used to compare "
                    "a client's Google rating with nearby businesses. Never sent to a "
                    "browser."),
            _f("GOOGLE_MAPS_EMBED_KEY", "Google Maps Embed API key",
               help="Optional browser key with only the Maps Embed API enabled, "
                    "restricted to your sites' domains. It appears in published pages. "
                    "Blank uses Google's keyless map embed."),
            _f("GOOGLE_PAGESPEED_API_KEY", "Google PageSpeed Insights API key",
               secret=True,
               help="Optional server-side key with the PageSpeed Insights API enabled. "
                    "Without it speed checks still run, on Google's small shared quota."),
            _f("INDEXNOW_ENABLED", "Tell search engines about new pages", kind="bool",
               default="1",
               help="After a live publish: write sitemap.xml (and robots.txt if the site "
                    "has none), ping IndexNow (Bing, Yandex and others) and submit the "
                    "sitemap to Google Search Console when the client has linked it."),
        ],
    },
    {
        "id": "google_files",
        "label": "Google Drive & Photos",
        "icon": "image",
        "blurb": "Lets client admins bring files and photos from their own Google account "
                 "into Media. Uses the Google OAuth client from Analytics unless a "
                 "separate one is set here.",
        "fields": [
            _f("GOOGLE_PICKER_API_KEY", "Google Picker API key", secret=True,
               help="A browser key for the Drive file picker, restricted to the Google "
                    "Picker API and to two websites: this platform's address and "
                    "https://docs.google.com (Google's picker window runs there)."),
            _f("GOOGLE_PICKER_APP_ID", "Google Cloud project number",
               help="The number, not the project name. It must be the project that owns "
                    "the OAuth client."),
            _f("GOOGLE_OAUTH_REDIRECT_URI", "Google Drive & Photos redirect URI",
               help="Add this exact URI to the Google OAuth client. Leave blank to use "
                    "PLATFORM_URL plus /api/google/oauth/callback."),
            _f("GOOGLE_OAUTH_CLIENT_ID", "Separate Google OAuth client ID",
               help="Optional. Blank reuses the Analytics client. Use a client from "
                    "another Google Cloud project when people connect the same Google "
                    "account to Analytics and to Drive."),
            _f("GOOGLE_OAUTH_CLIENT_SECRET", "Separate Google OAuth client secret",
               secret=True, help="Only needed with a separate client ID."),
        ],
    },
    {
        "id": "analytics_automation",
        "label": "Website statistics",
        "icon": "trend",
        "scope": CLIENT,
        "blurb": "How much the AI may do on its own to set up and watch your website "
                 "statistics (Google Analytics). Every change it makes is listed under "
                 "Home, on the Website visitors tab.",
        "fields": [
            _f("ANALYTICS_AUTONOMY", "Let the AI set up Google Analytics for me",
               kind="bool", default="0",
               help="Off: the AI prepares the setup and waits for someone to approve it. "
                    "On: it connects Google Analytics to your website by itself. You can "
                    "switch this off at any time."),
            _f("ANALYTICS_ALERTS_ENABLED", "Tell me about big changes in my traffic",
               kind="bool", default="1",
               help="For example a sudden drop in visitors or a page that stops working. "
                    "Turning this off keeps your alert rules but stops new alerts."),
        ],
    },
    {
        "id": "social",
        "label": "Social media",
        "icon": "chat",
        "scope": CLIENT,
        "blurb": "How your AI team plans and schedules your social media posts.",
        "fields": [
            _f("SOCIAL_TIMEZONE", "Your time zone",
               help="Posts are scheduled in this time zone, for example America/New_York "
                    "or Europe/London. Leave blank for UTC."),
        ],
    },
    {
        "id": "hosting",
        "label": "Servers & hosting",
        "icon": "server",
        "blurb": "Limits applied whenever the Operator reaches a server.",
        "fields": [
            _f("SERVER_IP", "Public IP of this server",
               help="The address customers point their domain's A record at. Leave blank "
                    "to detect it; set it if this box sits behind NAT."),
            _f("SSH_TIMEOUT", "SSH connect timeout (seconds)", kind="int",
               default="15"),
            _f("SSH_CMD_TIMEOUT", "SSH command timeout (seconds)", kind="int",
               default="60"),
            _f("SSH_MAX_OUTPUT", "Maximum SSH output (bytes)", kind="int",
               default="40000"),
        ],
    },
    {
        "id": "usage",
        "label": "Usage & credits",
        "icon": "trend",
        "blurb": "What a call costs, what each plan includes, and whether the console "
                 "stops a client at zero. Rates themselves live in the rate card, in "
                 "dollars, so a price change never needs a deploy.",
        "fields": [
            _f("USAGE_ENFORCE", "Enforcement", kind="choice", default="shadow",
               choices=("shadow", "warn", "hard"),
               help="shadow records only; warn records and logs; hard refuses new work "
                    "once a client's balance reaches zero."),
            _f("USAGE_PLAN_TRIAL", "Trial: credits per month", kind="int", default="0",
               help="0 means no automatic grant. Set what this plan includes; it is "
                    "granted once per month to active clients."),
            _f("USAGE_PLAN_STANDARD", "Standard: credits per month", kind="int",
               default="0"),
            _f("USAGE_PLAN_PRO", "Pro: credits per month", kind="int", default="0"),
            _f("USAGE_PLAN_ENTERPRISE", "Enterprise: credits per month", kind="int",
               default="0", help="0 means no automatic grant; add credits by hand."),
            _f("USAGE_LOW_WATER", "Warn below (credits)", kind="int", default="",
               help="Blank warns at a fifth of the client's plan."),
            _f("CREDIT_PRICE_USD", "Credit sale price (USD)", kind="text", default="0.05",
               help="What one credit sells for. A credit costs $0.001 at the rate card, "
                    "so 0.05 is a 4,900% markup (98% margin). Clients only ever see "
                    "credits; the price and the margin are shown to the operator."),
        ],
    },
    {
        "id": "app",
        "label": "App & branding",
        "icon": "sliders",
        "blurb": "Presentation and platform limits.",
        "fields": [
            _f("BRAND_NAME", "Product name", default="AscendPlatform"),
            _f("MAX_KB_CHARS", "Knowledge-base cap (characters)", kind="int",
               default="30000"),
            _f("MEDIA_MAX_BYTES", "Media upload limit (bytes)", kind="int",
               default="50000000",
               help="Largest image, video or PDF the Media tab accepts. "
                    "Default 50 MB."),
            _f("GRAPH_API_VERSION", "Meta Graph API version", default="v21.0"),
        ],
    },
    {
        "id": "infra",
        "label": "Infrastructure",
        "icon": "wrench",
        "blurb": "Structural settings - they choose the topology (which queue, "
                 "where artifacts live), so they cannot change under a running "
                 "process. Shown for visibility: edit .env and restart instead.",
        "fields": [
            _f("ARTIFACTS_DIR", "Artifacts directory", applies=RESTART,
               readonly=True),
            _f("MEDIA_DIR", "Media directory", applies=RESTART, readonly=True,
               help="Where uploaded images, video and PDFs live. Defaults to "
                    "<artifacts>/media."),
            _f("REDIS_URL", "Redis URL", applies=RESTART, readonly=True),
            _f("JOB_BACKEND", "Job backend", applies=RESTART, readonly=True),
            _f("LLM_GATEWAY_URL", "LiteLLM gateway URL", applies=RESTART,
               readonly=True),
            _f("DATABASE_URL", "Database URL", applies=RESTART, readonly=True),
            _f("HOST", "Bind host", applies=RESTART, readonly=True),
            _f("PORT", "Bind port", applies=RESTART, readonly=True),
        ],
    },
]

# key -> field (+ its group), built once so validation and the UI share one source.
# The scope is resolved here and written back onto the field dicts in SPEC, so the
# panel builder sees the same value the validators do.
FIELDS = {}
for _group in SPEC:
    for _field in _group["fields"]:
        # The group decides the scope unless a field names its own.
        _field["scope"] = _field.get("scope") or _group.get("scope", PLATFORM)
        _entry = dict(_field)
        _entry["group_id"] = _group["id"]
        _entry["group_label"] = _group["label"]
        _entry["group_test"] = _group.get("test")
        _entry["client_visible"] = bool(_group.get("client_visible", True))
        _entry["client_writable"] = bool(_group.get("client_writable", True))
        FIELDS[_entry["key"]] = _entry


def group_scope(group):
    """``platform`` or ``client`` for a whole group."""
    return group.get("scope", PLATFORM)


class SettingsError(Exception):
    """Raised for unknown keys, read-only keys and invalid values."""


_cache = {}
_lock = threading.Lock()


def _cache_key(key, org_id=None):
    return "%s:%s" % (org_id if org_id is not None else "", key)


def _panel_value(key, org_id=None):
    """The panel-stored value for ``key``, or None. TTL-cached.

    ``org_id`` reads that client's override; without it this is the platform value.
    """
    cache_key = _cache_key(key, org_id)
    now = time.time()
    with _lock:
        hit = _cache.get(cache_key)
        if hit and hit[0] > now:
            return hit[1]
    with get_connection() as conn:
        if org_id is None:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT value FROM client_settings WHERE org_id = ? AND key = ?",
                (org_id, key),
            ).fetchone()
    value = row["value"] if row else None
    with _lock:
        _cache[cache_key] = (now + CACHE_TTL, value)
    return value


def forget(key=None):
    """Drop cached values: every scope of one key, or all of them."""
    with _lock:
        if key is None:
            _cache.clear()
            return
        suffix = ":" + key
        for cache_key in [k for k in _cache if k.endswith(suffix)]:
            _cache.pop(cache_key, None)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def get(key, default="", org_id=None):
    """Effective value for ``key``.

    Resolution: the client's override (client-scoped fields only), else the panel,
    else the environment, else the SPEC default. A client still *uses* a platform
    key such as ``DEEPSEEK_API_KEY`` - it just cannot read or change it.
    """
    field = FIELDS.get(key)
    if org_id is not None and field and field["scope"] == CLIENT:
        value = _panel_value(key, org_id)
        if value:
            return value
    panel = _panel_value(key)
    if panel:
        return panel
    env = (os.environ.get(key) or "").strip()
    if env:
        return env
    if field and field["default"]:
        return field["default"]
    return default


def get_int(key, default=0, org_id=None):
    """Effective integer, falling back to ``default`` when unusable."""
    try:
        return int(str(get(key, org_id=org_id) or "").strip())
    except (TypeError, ValueError):
        return default


def get_bool(key, default=False, org_id=None):
    """Effective boolean. Accepts 1/true/yes/on and 0/false/no/off."""
    raw = str(get(key, org_id=org_id) or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return default


def source_of(key, org_id=None):
    """Where the effective value came from: client, panel, environment or unset."""
    field = FIELDS.get(key)
    if (org_id is not None and field and field["scope"] == CLIENT
            and _panel_value(key, org_id)):
        return "client"
    if _panel_value(key):
        return "panel"
    if (os.environ.get(key) or "").strip():
        return "environment"
    return "unset"


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def mask(value, tail=4):
    """A safe preview of a secret: bullets plus the last few characters."""
    value = (value or "").strip()
    if not value:
        return "(empty)"
    if len(value) <= tail:
        return "*" * len(value)
    return "\u2022" * 4 + value[-tail:]


def _validate(field, value):
    value = "" if value is None else str(value).strip()
    kind = field["kind"]
    if kind == "int":
        if not value:
            return ""
        try:
            number = int(value)
        except ValueError:
            raise SettingsError("%s must be a whole number" % field["label"])
        if number < 0:
            raise SettingsError("%s cannot be negative" % field["label"])
        return str(number)
    if kind == "bool":
        low = value.lower()
        if low in ("1", "true", "yes", "on"):
            return "1"
        if low in ("0", "false", "no", "off", ""):
            return "0"
        raise SettingsError("%s must be on or off" % field["label"])
    if kind == "choice":
        if value and value not in field["choices"]:
            raise SettingsError(
                "%s must be one of: %s"
                % (field["label"], ", ".join(field["choices"]))
            )
        return value
    if value and field["key"].endswith("FROM_EMAIL") and not re.fullmatch(
            r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", value):
        # A bare domain was once saved here, and every email from that client failed.
        raise SettingsError(
            "%s must be a full email address, like hello@yourbusiness.com" % field["label"])
    return value


def _detail(field, value):
    """What to record in the audit trail: a mask for secrets, never the value."""
    if not value:
        return "cleared"
    if field["secret"]:
        return "set (%s)" % mask(value)
    return "set to %r" % value


def _writable_field(key, org_id=None):
    """The field for ``key``, refusing unknown, structural or wrong-scope writes.

    An ``org_id`` means a client is writing, and a client may only ever write its
    own scope - so it can never reach a platform key such as ``DEEPSEEK_API_KEY``.
    """
    field = FIELDS.get(key)
    if field is None:
        raise SettingsError("unknown setting %r" % key)
    if field.get("readonly"):
        raise SettingsError("%s is structural - edit .env and restart instead" % key)
    if org_id is not None and field["scope"] != CLIENT:
        raise SettingsError("%s configures the platform and is not yours to change" % key)
    return field


def set_value(key, value, actor="", org_id=None):
    """Store one panel value, audit it and drop the cache. Returns the key."""
    field = _writable_field(key, org_id)
    value = _validate(field, value)
    detail = _detail(field, value)
    if org_id is not None:
        detail = "client %s: %s" % (org_id, detail)
    is_secret = 1 if field["secret"] else 0

    if org_id is None:
        table, where, params = "settings", "key = ?", (key,)
        insert = (
            "INSERT INTO settings (key, value, is_secret, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?)",
            (key, value, is_secret, now_str(), actor),
        )
        update = (
            "UPDATE settings SET value = ?, is_secret = ?, updated_at = ?, "
            "updated_by = ? WHERE key = ?",
            (value, is_secret, now_str(), actor, key),
        )
    else:
        table, where, params = "client_settings", "org_id = ? AND key = ?", (org_id, key)
        insert = (
            "INSERT INTO client_settings (org_id, key, value, is_secret, updated_at, "
            "updated_by) VALUES (?, ?, ?, ?, ?, ?)",
            (org_id, key, value, is_secret, now_str(), actor),
        )
        update = (
            "UPDATE client_settings SET value = ?, is_secret = ?, updated_at = ?, "
            "updated_by = ? WHERE org_id = ? AND key = ?",
            (value, is_secret, now_str(), actor, org_id, key),
        )

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT key FROM %s WHERE %s" % (table, where), params
        ).fetchone()
        conn.execute(*(update if existing else insert))
        conn.execute(
            "INSERT INTO settings_events (key, action, actor, detail) "
            "VALUES (?, ?, ?, ?)",
            (key, "set", actor, detail),
        )
    forget(key)
    return key


def clear_value(key, actor="", org_id=None):
    """Remove a stored value so the next layer (or the default) applies again."""
    _writable_field(key, org_id)
    if org_id is None:
        sql, params = "DELETE FROM settings WHERE key = ?", (key,)
        detail = "cleared; falling back to the environment"
    else:
        sql = "DELETE FROM client_settings WHERE org_id = ? AND key = ?"
        params = (org_id, key)
        detail = "client %s: cleared; falling back to the platform value" % org_id
    with get_connection() as conn:
        conn.execute(sql, params)
        conn.execute(
            "INSERT INTO settings_events (key, action, actor, detail) "
            "VALUES (?, ?, ?, ?)",
            (key, "clear", actor, detail),
        )
    forget(key)
    return key


def update_many(values, clear=(), actor="", org_id=None):
    """Apply a batch. A blank secret means "keep what is stored".

    The form never receives the existing secret, so an empty box has to mean
    "unchanged" - otherwise every save would wipe the key it cannot display.
    """
    changed = []
    for key, value in (values or {}).items():
        field = _writable_field(key, org_id)
        if field["secret"] and not str(value or "").strip():
            continue
        set_value(key, value, actor, org_id)
        changed.append(key)
    for key in clear or ():
        clear_value(key, actor, org_id)
        changed.append(key)
    return changed


# ---------------------------------------------------------------------------
# Admin UI payload
# ---------------------------------------------------------------------------
def _field_for_ui(field, org_id=None):
    """One field as the panel needs it. Secret values are never included."""
    key = field["key"]
    client_value = None
    if org_id is not None and field["scope"] == CLIENT:
        client_value = _panel_value(key, org_id)
    # A client never resolves a platform value. all_for_ui() already omits those
    # groups, but the two layers must agree: one regression should not be enough to
    # hand a client the operator's model names and endpoints.
    allowed = org_id is None or field["scope"] == CLIENT
    panel = _panel_value(key) if allowed else ""
    env = (os.environ.get(key) or "").strip() if allowed else ""
    if client_value:
        origin, value = "client", client_value
    elif panel:
        origin, value = "panel", panel
    elif env:
        origin, value = "environment", env
    else:
        origin, value = "unset", ""
    out = {
        "key": key,
        "label": field["label"],
        "kind": field["kind"],
        "secret": field["secret"],
        "help": field["help"],
        "applies": field["applies"],
        "readonly": bool(field.get("readonly")),
        "risky": bool(field.get("risky")),
        "choices": list(field["choices"]),
        "default": field["default"],
        "scope": field["scope"],
        "set": bool(value),
        "source": origin,
    }
    if value and field["secret"]:
        # Never ship the value itself - only a hint that it is set.
        out["preview"] = mask(value)
    elif not field["secret"]:
        out["value"] = value
    if key == "GOOGLE_OAUTH_REDIRECT_URI" and allowed:
        # What Google must be told, including when the box is blank.
        import google_files

        out["effective"] = google_files.redirect_uri()
    return out


def all_for_ui(org_id=None):
    """Grouped settings for the panel. Secret values are never included.

    With ``org_id`` set only client-scoped groups are returned - a client's own
    SMTP, and nothing else. That keeps the platform's key names off a client's
    page entirely, rather than merely blanking their values.
    """
    return [_group_for_ui(group, org_id) for group in SPEC
            if org_id is None or (group_scope(group) == CLIENT
                                  and group.get("client_visible", True))]


def managed_for_ui(org_id):
    """One client's groups that only the agency sees, such as their GoHighLevel account.

    For the operator's client page. A route must never send this to a client login.
    """
    return [_group_for_ui(group, org_id) for group in SPEC
            if group_scope(group) == CLIENT and not group.get("client_visible", True)]


def _group_for_ui(group, org_id=None):
    return {
        "id": group["id"],
        "label": group["label"],
        "icon": group["icon"],
        "blurb": group["blurb"],
        "test": group.get("test"),
        "scope": group_scope(group),
        "fields": [_field_for_ui(field, org_id) for field in group["fields"]],
    }


def history(limit=50, org_id=None):
    """The most recent settings changes, newest first.

    With ``org_id`` set, only that client's changes. The audit table has no org
    column - the org is recorded in the detail prefix - so this filters on that
    rather than widening the table for one query. The pattern is a bound parameter
    so no dialect has to escape it.
    """
    query = "SELECT id, key, action, actor, detail, created_at FROM settings_events "
    params = []
    if org_id is None:
        query += "WHERE detail NOT LIKE ?"
        params.append("client %")
    else:
        query += "WHERE detail LIKE ?"
        params.append("client %s: " % org_id + "%")
    query += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Live checks (the "Test" buttons)
# ---------------------------------------------------------------------------
def _group(group_id):
    """Find a group by its id *or* by its test name.

    They are not always the same: the email group's test is called ``smtp``, so
    looking up by id alone made the SMTP "Test" button answer "No test available".
    """
    for group in SPEC:
        if group["id"] == group_id or group.get("test") == group_id:
            return group
    return None


def test(group_id, org_id=None):
    """Check one group for real. Returns ``{ok, output}`` and never raises.

    With an ``org_id`` only client-scoped groups may be tested: running the
    platform's Pexels check would spend the operator's key on a client's behalf and
    confirm to them that it is there.
    """
    group = _group(group_id)
    if group is None:
        return {"ok": False, "output": "No test available for %r." % group_id}
    if org_id is not None and group_scope(group) != CLIENT:
        return {"ok": False, "output": "That group configures the platform, not a client."}
    runner = {
        "pexels": _test_pexels,
        "llm": _test_llm,
        "smtp": _test_smtp,
        "ghl": _test_ghl,
        "client_email_ghl": _test_client_ghl,
        "voice": _test_voice,
    }.get(group.get("test"))
    if runner is None:
        return {"ok": False, "output": "No test available for %r." % group_id}
    try:
        return runner(org_id)
    except Exception as exc:  # pragma: no cover - defensive
        return {"ok": False, "output": "%s: %s" % (type(exc).__name__, exc)}


def _test_pexels(org_id=None):
    if not get("PEXELS_API_KEY", org_id=org_id):
        return {"ok": False, "output": "No Pexels API key set yet."}
    from tools import pexels  # lazy: settings must not import tools at module level

    try:
        payload = pexels.search("office", per_page=1)
    except pexels.PexelsError as exc:
        return {"ok": False, "output": str(exc)}
    return {
        "ok": True,
        "output": "Working - %s matches for a test query."
        % payload.get("total_results", 0),
    }


def _test_llm(org_id=None):
    import llm  # lazy for the same reason

    if llm.gateway_enabled():
        return {
            "ok": True,
            "output": "Routed through the LiteLLM gateway at %s." % llm.LLM_GATEWAY_URL,
        }
    ready = sorted(llm.configured_providers())
    if not ready:
        return {"ok": False, "output": "No provider has a key yet."}
    probes = [(provider, llm.probe_provider(provider)) for provider in ready]
    failed = [provider for provider, result in probes if not result.get("ok")]
    lines = ["%s: %s" % (provider, result.get("output") or "no detail")
             for provider, result in probes]
    return {
        "ok": not failed,
        "output": " | ".join(lines),
    }


def _test_voice(org_id=None):
    """Prove the key can complete the constrained v1beta Live setup.

    A blind "key present" check is what let a retired model id look healthy while every
    session was refused. This asks for the v1beta model list, mints a token with
    bidiGenerateContentSetup, then opens the exact constrained socket and waits for
    setupComplete. A failed probe prints Google's own error.
    """
    if org_id is not None:
        return {"ok": False, "output": "That group configures the platform, not a client."}
    import voice  # lazy: voice imports settings

    if not voice.api_key():
        return {"ok": False,
                "output": "No Google Gemini key set. Add one under AI providers first."}
    state = voice.status()
    lines = ["Model: %s (%s), voice %s." % (state["model"], state["api_version"],
                                            state["voice"])]
    if state.get("model_note"):
        lines.append(state["model_note"])
    probe = voice.live_models_by_version(force=True)
    versions = probe.get("versions") or {}
    for version in voice.API_VERSIONS:
        info = versions.get(version) or {}
        if info.get("ok"):
            models = info.get("models") or []
            lines.append("%s Live models: %s." %
                         (version, ", ".join(models[:8]) or "none"))
        else:
            lines.append("%s model list failed: %s" %
                         (version, info.get("error") or "unknown error"))
    session_version = state["api_version"]
    session_models = (versions.get(session_version) or {}).get("models") or []
    if state["model"] in session_models:
        matrix = voice.probe_matrix(voice.setup()["setup"])
        lines.append("Live setup probe: %s" % matrix["output"])
        return {"ok": bool(matrix.get("current_ok")), "output": " ".join(lines)}
    elsewhere = [version for version in voice.API_VERSIONS
                 if state["model"] in ((versions.get(version) or {}).get("models") or [])]
    if elsewhere:
        lines.append("Not available on %s, but listed on %s. Switch Live API version "
                     "to %s, or choose a model listed for %s." %
                     (session_version, ", ".join(elsewhere), elsewhere[0],
                      session_version))
    else:
        lines.append("Not available on %s. Choose one of the Live models listed above, "
                     "or use a key/project with Live access." % session_version)
    return {"ok": False, "output": " ".join(lines)}


def _test_smtp(org_id=None):
    host = get("SMTP_HOST", org_id=org_id)
    if not host:
        return {"ok": False, "output": "No SMTP host set."}
    import smtplib

    port = get_int("SMTP_PORT", 587, org_id=org_id)
    user = get("SMTP_USER", org_id=org_id)
    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.ehlo()
            if get_bool("SMTP_TLS", True, org_id=org_id):
                server.starttls()
                server.ehlo()
            if user:
                server.login(user, get("SMTP_PASS", org_id=org_id))
    except Exception as exc:
        return {"ok": False, "output": "%s: %s" % (type(exc).__name__, exc)}
    return {
        "ok": True,
        "output": "Connected to %s:%d%s."
        % (host, port, " and signed in" if user else ""),
    }


def _test_ghl(org_id=None):
    """Prove the GHL token by reading the location and its custom fields.

    Two calls on purpose: the location call proves the token and the version header,
    and the custom-fields call proves the scope the sender screen needs. A token that
    can do one but not the other would otherwise fail later, mid-invitation.
    """
    if org_id is not None:
        return {"ok": False, "output": "That group configures the platform, not a client."}
    import platform_mail  # lazy: platform_mail imports this module

    return platform_mail.test_connection()


def _test_client_ghl(org_id=None):
    """Prove this client's own token and location, never the platform's.

    Scheduled posts need more scopes than email does, so a token that connects is not
    enough: unless social scheduling is off, the social check has to pass too.
    """
    if org_id is None:
        return {"ok": False, "output": "Pick a client first."}
    if not get("GHL_CLIENT_API_TOKEN", org_id=org_id) or not get(
            "GHL_CLIENT_LOCATION_ID", org_id=org_id):
        return {"ok": False,
                "output": "Set this client's GoHighLevel token and location id first."}
    import platform_mail  # lazy: platform_mail imports this module

    result = platform_mail.test_connection(org_id)
    if not result["ok"]:
        return result
    import social_planner  # lazy for the same reason

    ok = True
    lines = [result["output"]]
    if social_planner.ready(org_id):
        social = social_planner.check(org_id)
        ok = social["ok"]
        lines.append(social["output"])
    # Each line says what one feature can do with this token. A workflow or calendar
    # the agency chose must work; messages, reviews and ads only report, because a
    # client may simply not use them.
    import ad_results
    import booking
    import customer_messages
    import lead_followup
    import reviews_hub

    for module, required in ((lead_followup, True), (booking, True),
                             (customer_messages, False), (reviews_hub, False),
                             (ad_results, False)):
        try:
            found = module.check(org_id)
        except Exception as exc:
            found = {"ok": False, "output": "%s: %s" % (type(exc).__name__, exc)}
        if required and not found["ok"]:
            ok = False
        lines.append(found["output"])
    return {"ok": ok, "output": "\n".join(lines)}
