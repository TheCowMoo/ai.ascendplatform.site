"""
Database layer for CMBGrowthAI.

One ``DATABASE_URL`` selects the backend:

    DATABASE_URL=sqlite:///data/app.db                               (dev / small)
    DATABASE_URL=postgresql+psycopg://user:pass@host:5432/ascendplatform (production)

Queries keep the app's existing style — ``conn.execute(sql, params)`` with ``?``
placeholders — and this module adapts them to SQLAlchemy, so the rest of the
codebase does not care which database is in use. Rows behave like both mappings
and tuples (``row["name"]`` and ``row[0]`` both work).

The schema is defined once with SQLAlchemy Core metadata, so ``create_all()``
emits the right DDL for either dialect and Alembic can reuse the same metadata.
"""

import contextlib
import os
import re
import secrets
import threading
import datetime

import sqlalchemy as sa
from sqlalchemy import Column, Float, Index, Integer, MetaData, Table, Text, UniqueConstraint, text

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Legacy path, kept for backwards compatibility (SQLite default).
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "data", "app.db"))

DEFAULT_DATABASE_URL = "sqlite:///" + os.path.join(BASE_DIR, "data", "app.db").replace("\\", "/")
DATABASE_URL = (os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL).strip()


def now_str():
    """UTC 'YYYY-MM-DD HH:MM:SS' — the format SQLite's datetime('now') produced."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def days_ago(days):
    """UTC timestamp `days` days in the past, in the same format as now_str()."""
    moment = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _create_engine():
    kwargs = {"pool_pre_ping": True}
    if DATABASE_URL.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        path = DATABASE_URL.split("sqlite:///", 1)[-1]
        if path and path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    return sa.create_engine(DATABASE_URL, **kwargs)


engine = _create_engine()
DIALECT = engine.dialect.name
IS_POSTGRES = DIALECT == "postgresql"

# IntegrityError from either backend (used by the Meta channel unique constraint).
try:
    import sqlite3

    IntegrityError = (sqlite3.IntegrityError, sa.exc.IntegrityError)
except Exception:  # pragma: no cover
    IntegrityError = (sa.exc.IntegrityError,)

def _now_default():
    """Portable server default yielding 'YYYY-MM-DD HH:MM:SS' on both backends."""
    if IS_POSTGRES:
        return text("(to_char(now(), 'YYYY-MM-DD HH24:MI:SS'))")
    return text("(datetime('now'))")


def _literal(value):
    """A server_default that is a quoted SQL string literal."""
    return text("'%s'" % value)


def _created_at():
    return Column("created_at", Text, nullable=False, server_default=_now_default())


metadata = MetaData()

# The platform's own bucket for things that are unique per *org* but also belong to
# the platform itself: its Business Profile, and (in profile.py/settings.py) the
# operator's own client-scoped values. Not NULL, because a unique index permits any
# number of NULLs - NULL could not mean "the one platform row", it would silently
# allow duplicates. Org ids start at 1, so 0 is otherwise unused.
PLATFORM_ORG = 0

# Tenants: one row per client. The platform operator is not an org, and the
# ``owner`` role bypasses org scoping entirely.
#
# Domains stay globally unique - two clients cannot both own acme.com - while
# *access* to a site is scoped to its org. Conflating those two ideas is what let
# every logged-in user list every client's sites before this existed.
orgs = Table(
    "orgs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("slug", Text, nullable=False, unique=True),
    Column("plan", Text, nullable=False, server_default=_literal("standard")),
    Column("status", Text, nullable=False, server_default=_literal("active")),
    Column("notes", Text, nullable=False, server_default=_literal("")),
    # Onboarding captured at the client level: the business profile belongs to the
    # workspace, not to whichever admin happened to sign in first. A dismissal stops
    # the wizard re-opening without pretending the profile is complete.
    Column("setup_completed_at", Text),
    Column("setup_dismissed_at", Text),

    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    # owner = the platform operator (sees everything, belongs to no org);
    # client_admin = a client's admin; member = a client's staff.
    Column("role", Text, nullable=False, server_default=_literal("member")),
    Column("org_id", Integer),
    # Per-user administration: a suspended user is stopped even when the client account
    # itself is active. last_login_at gives the operator a real activity signal.
    Column("status", Text, nullable=False, server_default=_literal("active")),
    Column("last_login_at", Text),
    # The first login gets a short spoken welcome. Per account, not per browser: a second
    # device must not replay it, and clearing localStorage must not bring it back.
    Column("onboarded_at", Text),
    # The Studio walkthrough is versioned: a new guide can re-arm it without replaying the
    # old one, and completion follows the account to every device.
    Column("studio_tour_at", Text),
    Column("studio_tour_version", Text, nullable=False, server_default=_literal("")),
    # Activity feed (migration 0048): the bell counts what is newer than seen_at, and
    # the weekly summary email is opt-out per person with its own send clock.
    Column("notifications_seen_at", Text),
    Column("weekly_digest", Integer, nullable=False, server_default=text("1")),
    Column("digest_sent_at", Text),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

# User administration is an audited action. A row names the actor, the target and the
# client scope, so an agency can answer "who changed this account and when".
user_events = Table(
    "user_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("actor_id", Integer),
    Column("target_id", Integer),
    Column("org_id", Integer),
    Column("action", Text, nullable=False),
    Column("detail", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_user_events_target", user_events.c.target_id)
Index("idx_user_events_org", user_events.c.org_id)

# A password reset is a short-lived bearer token, exactly like an invitation. Only the
# hash is stored; the plaintext exists once, in the email that carries it.
password_resets = Table(
    "password_resets",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, nullable=False),
    Column("email", Text, nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("requested_at", Text, nullable=False),
    Column("expires_at", Text, nullable=False),
    Column("used_at", Text),
)

Index("idx_password_resets_user", password_resets.c.user_id)

# Internal agency bug tracking. This is deliberately not tenant data: client admins
# never see it. The affected client is optional context, not an access boundary.
bugs = Table(
    "bugs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("open")),
    Column("priority", Text, nullable=False, server_default=_literal("normal")),
    Column("org_id", Integer),
    Column("reporter_id", Integer),
    Column("assignee_id", Integer),
    Column("page", Text, nullable=False, server_default=_literal("")),
    Column("resolved_at", Text),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_bugs_status", bugs.c.status)
Index("idx_bugs_assignee", bugs.c.assignee_id)
Index("idx_bugs_org", bugs.c.org_id)

# One timeline row for creation, edits, status/priority/assignment and comments.
bug_events = Table(
    "bug_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("bug_id", Integer, nullable=False),
    Column("actor_id", Integer),
    Column("action", Text, nullable=False),
    Column("detail", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_bug_events_bug", bug_events.c.bug_id)

bots = Table(
    "bots", metadata,
    Column("id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("assistant_name", Text, nullable=False, server_default=_literal("Assistant")),
    Column("brand_color", Text, nullable=False, server_default=_literal("#4f46e5")),
    Column("logo_url", Text, nullable=False, server_default=_literal("")),
    Column("welcome_message", Text, nullable=False, server_default=_literal("")),
    Column("quick_replies", Text, nullable=False, server_default=_literal("[]")),
    Column("system_prompt", Text, nullable=False, server_default=_literal("")),
    Column("knowledge_base", Text, nullable=False, server_default=_literal("")),
    Column("webhook_url", Text, nullable=False, server_default=_literal("")),
    Column("profile_id", Integer),
    Column("use_profile_kb", Integer, nullable=False, server_default=text("1")),
    # owner_id = who created it (audit); org_id = the tenant that owns it.
    Column("owner_id", Integer),
    Column("org_id", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

messages = Table(
    "messages", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("bot_id", Text, nullable=False),
    Column("conversation_id", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("content", Text, nullable=False),
    _created_at(),
)

Index("idx_messages_bot", messages.c.bot_id)
Index("idx_messages_conv", messages.c.conversation_id)

# The logged-in Assistant's own conversation history. Separate from the public
# chatbot's `messages`: these are private to one user and the client they are acting
# as, and they link back to the manager job that produced each reply.
assistant_sessions = Table(
    "assistant_sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),              # NULL = the operator with no client selected
    Column("user_id", Integer, nullable=False),
    Column("title", Text, nullable=False, server_default=_literal("")),
    # The draft this conversation is working on, so reopening the chat brings its page
    # back onto the Studio canvas.
    Column("deliverable_id", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_assistant_sessions_user",
      assistant_sessions.c.user_id, assistant_sessions.c.org_id,
      assistant_sessions.c.updated_at)

assistant_messages = Table(
    "assistant_messages",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False),
    Column("role", Text, nullable=False, server_default=_literal("user")),
    Column("content", Text, nullable=False, server_default=_literal("")),
    Column("job_id", Integer),              # links a turn to its manager job transcript
    _created_at(),
)

Index("idx_assistant_messages_session", assistant_messages.c.session_id)
Index("idx_assistant_messages_job", assistant_messages.c.job_id)

# External messaging channels (Meta: Messenger / Instagram / WhatsApp).
# One bot can be linked to several channels/platform accounts.
channels = Table(
    "channels", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("bot_id", Text, nullable=False),
    Column("platform", Text, nullable=False),
    Column("external_id", Text, nullable=False),
    Column("access_token", Text, nullable=False, server_default=_literal("")),
    Column("app_secret", Text, nullable=False, server_default=_literal("")),
    Column("verify_token", Text, nullable=False, server_default=_literal("")),
    Column("enabled", Integer, nullable=False, server_default=text("1")),
    _created_at(),
    UniqueConstraint("platform", "external_id", name="uq_channels_platform_external"),
)

Index("idx_channels_bot", channels.c.bot_id)

# Idempotency ledger: Meta redelivers events, so we de-duplicate by message id.
meta_events = Table(
    "meta_events", metadata,
    Column("mid", Text, primary_key=True),
    _created_at(),
)

# Agent jobs: a long-running, audited AutoGen run.
jobs = Table(
    "jobs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("prompt", Text, nullable=False, server_default=_literal("")),
    Column("task", Text, nullable=False, server_default=_literal("echo")),
    Column("team_mode", Text, nullable=False, server_default=_literal("selector")),
    Column("requester_id", Integer),
    Column("org_id", Integer),
    # The draft this run is meant to change. Bound when the job is created (a Studio
    # turn names one) and inherited by delegated child jobs, so save_deliverable can
    # default to it instead of trusting the model to repeat the id.
    Column("deliverable_id", Integer),
    # A review, QA or audit run is read-only: the team gets only inspection tools and
    # the write tools refuse even if one is granted by a stale roster. The instruction
    # is not the guard; this column is.
    Column("read_only", Integer, nullable=False, server_default=_literal("0")),
    Column("status", Text, nullable=False, server_default=_literal("queued")),
    Column("result", Text, nullable=False, server_default=_literal("")),
    Column("error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("started_at", Text),
    Column("finished_at", Text),
)

Index("idx_jobs_status", jobs.c.status)
Index("idx_jobs_org_created", jobs.c.org_id, jobs.c.created_at)
Index("idx_jobs_task_org_created", jobs.c.task, jobs.c.org_id, jobs.c.created_at)

# Append-only transcript: agent messages, tool calls and command output.
job_events = Table(
    "job_events", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("job_id", Integer, nullable=False),
    Column("seq", Integer, nullable=False),
    Column("source", Text, nullable=False, server_default=_literal("")),
    Column("type", Text, nullable=False, server_default=_literal("message")),
    Column("content", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_job_events_job", job_events.c.job_id, job_events.c.seq)

# Automations: a named graph of steps, plus one row per run. The graph is JSON because a
# graph is a graph - normalising nodes and edges buys nothing and makes every read a join.
automations = Table(
    "automations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("description", Text, nullable=False, server_default=_literal("")),
    Column("enabled", Integer, nullable=False, server_default=_literal("0")),
    Column("trigger_type", Text, nullable=False, server_default=_literal("manual")),
    Column("trigger_config", Text, nullable=False, server_default=_literal("{}")),
    Column("steps", Text, nullable=False, server_default=_literal("[]")),
    Column("layout", Text, nullable=False, server_default=_literal("{}")),
    Column("created_by", Integer),
    _created_at(),
    Column("updated_at", Text),
    Column("last_run_at", Text),
    Column("next_run_at", Text),
)

Index("idx_automations_org", automations.c.org_id)

# resume_at is where a run parks when it reaches an approval gate, instead of blocking a
# worker for the length of the gate's timeout.
automation_runs = Table(
    "automation_runs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("automation_id", Integer, nullable=False),
    Column("job_id", Integer),
    Column("status", Text, nullable=False, server_default=_literal("queued")),
    Column("resume_at", Text),
    # A delay parks the run for hours or days, so the thing that triggered it has to
    # survive the pause: without this, email two of a drip goes to nobody.
    Column("context", Text, nullable=False, server_default=_literal("{}")),
    Column("wake_at", Text),
    _created_at(),
    Column("finished_at", Text),
    Column("error", Text, nullable=False, server_default=_literal("")),
)

Index("idx_automation_runs_automation", automation_runs.c.automation_id)
Index("idx_automation_runs_wake", automation_runs.c.status, automation_runs.c.wake_at)

# A graph an agent *drafted*. Deliberately a separate table: a proposal must never be able
# to change a saved automation, so the model writes here and a human applies it.
automation_proposals = Table(
    "automation_proposals",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("automation_id", Integer),          # null = a brand new automation
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("steps", Text, nullable=False, server_default=_literal("[]")),
    Column("layout", Text, nullable=False, server_default=_literal("{}")),
    # The draft carries its own trigger, so approving it can save *and switch on* a
    # complete automation instead of leaving the client to wire it by hand.
    Column("trigger_type", Text, nullable=False, server_default=_literal("manual")),
    Column("trigger_config", Text, nullable=False, server_default=_literal("{}")),
    Column("status", Text, nullable=False, server_default=_literal("pending")),
    Column("created_by", Integer),
    Column("job_id", Integer),
    Column("note", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_automation_proposals_org", automation_proposals.c.org_id)

# The mini CRM. Deliberately standalone: a client with no GoHighLevel still gets leads,
# statuses, tags and notes, and the GHL columns stay empty rather than being required.
contacts = Table(
    "contacts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("email", Text, nullable=False, server_default=_literal("")),
    Column("phone", Text, nullable=False, server_default=_literal("")),
    Column("source", Text, nullable=False, server_default=_literal("manual")),
    Column("status", Text, nullable=False, server_default=_literal("new")),
    Column("tags", Text, nullable=False, server_default=_literal("[]")),
    Column("notes", Text, nullable=False, server_default=_literal("")),
    # The mirror's contact fields. ``custom_fields`` holds the location's arbitrary
    # contact custom fields as JSON; ``ghl_snapshot`` is the last values both sides
    # agreed on, which is what makes a two-way merge possible without a second table.
    Column("custom_fields", Text, nullable=False, server_default=_literal("{}")),
    Column("ghl_contact_id", Text),
    Column("ghl_synced_at", Text),
    Column("ghl_remote_updated_at", Text),
    Column("ghl_snapshot", Text, nullable=False, server_default=_literal("{}")),
    Column("ghl_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text),
)

Index("idx_contacts_org", contacts.c.org_id)

# One row per workspace: when the last mirror ran and what it did. Per-contact state
# lives on ``contacts``; this keeps the banner honest even when a run finds no contacts.
contact_sync_state = Table(
    "contact_sync_state",
    metadata,
    Column("org_id", Integer, primary_key=True),
    Column("last_started_at", Text),
    Column("last_finished_at", Text),
    Column("last_status", Text, nullable=False, server_default=_literal("")),
    Column("last_result", Text, nullable=False, server_default=_literal("{}")),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
)

# The workspace-object mirror: one mapping row per local form, content draft,
# automation, site or form response that has a custom-object record in GHL.
# ``sync_hash`` makes a no-change run cheap and ``error`` keeps one bad record
# from hiding the rest of the workspace.
ghl_object_links = Table(
    "ghl_object_links",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("object_kind", Text, nullable=False),
    Column("local_id", Integer, nullable=False),
    Column("remote_record_id", Text),
    Column("schema_key", Text, nullable=False, server_default=_literal("")),
    Column("sync_hash", Text, nullable=False, server_default=_literal("")),
    Column("synced_at", Text),
    Column("error", Text, nullable=False, server_default=_literal("")),
    UniqueConstraint("org_id", "object_kind", "local_id", name="uq_ghl_object_links"),
)

Index("idx_ghl_object_links_org", ghl_object_links.c.org_id)

# Reusable email templates: what a "send an email from my templates" step points at.
email_templates = Table(
    "email_templates",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("subject", Text, nullable=False, server_default=_literal("")),
    Column("body", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text),
)

Index("idx_email_templates_org", email_templates.c.org_id)

# Forms, surveys and quizzes. The questions live in JSON rather than rows: a form is edited
# as a whole document, branching rules point at question ids inside it, and re-reading one
# JSON blob is cheaper and less error-prone than reassembling an ordered tree from rows.
forms = Table(
    "forms",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("slug", Text, nullable=False, unique=True),
    Column("kind", Text, nullable=False, server_default=_literal("form")),
    Column("pages", Text, nullable=False, server_default=_literal("[]")),
    Column("questions", Text, nullable=False, server_default=_literal("[]")),
    Column("settings", Text, nullable=False, server_default=_literal("{}")),
    Column("status", Text, nullable=False, server_default=_literal("draft")),
    Column("owner_id", Integer),
    _created_at(),
    Column("updated_at", Text),
)

Index("idx_forms_org", forms.c.org_id)

# One row per submission. Deliberately not `responses`: that word is already used for HTTP
# answers in this codebase, and a table named after a coincidental overlap invites confusion.
form_responses = Table(
    "form_responses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("form_id", Integer, nullable=False),
    Column("contact_id", Integer),
    Column("answers", Text, nullable=False, server_default=_literal("{}")),
    Column("score", Integer, nullable=False, server_default=text("0")),
    Column("max_score", Integer, nullable=False, server_default=text("0")),
    Column("outcome", Text, nullable=False, server_default=_literal("")),
    Column("ip_hash", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_form_responses_form", form_responses.c.form_id)
Index("idx_form_responses_org", form_responses.c.org_id)

# Tools the *agent* proposes. A row here is inert: nothing executes until status='approved',
# and no executor for either kind exists yet - the approval gate is being built before the
# thing it guards, deliberately.
agent_tools = Table(
    "agent_tools",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("description", Text, nullable=False, server_default=_literal("")),
    Column("kind", Text, nullable=False, server_default=_literal("recipe")),
    Column("args_schema", Text, nullable=False, server_default=_literal("{}")),
    Column("body", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("pending")),
    Column("created_by", Integer),
    Column("job_id", Integer),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("approved_at", Text),
)

Index("idx_agent_tools_org", agent_tools.c.org_id)

# Files/images produced by a job.
job_artifacts = Table(
    "job_artifacts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("job_id", Integer, nullable=False),
    Column("kind", Text, nullable=False, server_default=_literal("file")),
    Column("path", Text, nullable=False, server_default=_literal("")),
    Column("mime", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_job_artifacts_job", job_artifacts.c.job_id)

# Business Profile: the single place a business describes itself. Its content is
# rendered into the knowledge base the AI answers from, and supplies the
# branding + tone of voice for bots and the widget.
business_profiles = Table(
    "business_profiles", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    # One profile per org: the brand and voice belong to the client, not to
    # whichever login happened to create it. owner_id is kept as the creator.
    Column("owner_id", Integer, nullable=False),
    Column("org_id", Integer, unique=True),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("tagline", Text, nullable=False, server_default=_literal("")),
    Column("description", Text, nullable=False, server_default=_literal("")),
    Column("industry", Text, nullable=False, server_default=_literal("")),
    Column("website", Text, nullable=False, server_default=_literal("")),
    Column("logo_url", Text, nullable=False, server_default=_literal("")),
    Column("brand_color", Text, nullable=False, server_default=_literal("#4f46e5")),
    Column("brand_font", Text, nullable=False, server_default=_literal("")),
    Column("tone_of_voice", Text, nullable=False, server_default=_literal("")),
    Column("target_audience", Text, nullable=False, server_default=_literal("")),
    Column("services", Text, nullable=False, server_default=_literal("[]")),
    Column("pricing_notes", Text, nullable=False, server_default=_literal("")),
    Column("support_email", Text, nullable=False, server_default=_literal("")),
    Column("support_phone", Text, nullable=False, server_default=_literal("")),
    Column("address", Text, nullable=False, server_default=_literal("")),
    Column("business_hours", Text, nullable=False, server_default=_literal("")),
    Column("social", Text, nullable=False, server_default=_literal("{}")),
    Column("policies", Text, nullable=False, server_default=_literal("")),
    Column("faq", Text, nullable=False, server_default=_literal("[]")),
    Column("extra_notes", Text, nullable=False, server_default=_literal("")),
    # How to work for this client: short rules the Manager learns from the conversation
    # (one per line) and the block a written piece ends with. Not facts about the business
    # - those are the columns above - but instructions the team must follow every turn.
    Column("preferences", Text, nullable=False, server_default=_literal("")),
    Column("signature", Text, nullable=False, server_default=_literal("")),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

# Designatable agents: each row becomes one AutoGen AssistantAgent, so roles can
# be bound to a provider + model + tool set from the admin UI ("Gemini = image
# creator") without code changes.
agents = Table(
    "agents",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False),
    Column("role", Text, nullable=False, server_default=_literal("")),
    Column("provider", Text, nullable=False, server_default=_literal("deepseek")),
    Column("model", Text, nullable=False, server_default=_literal("")),
    Column("system_prompt", Text, nullable=False, server_default=_literal("")),
    Column("tools", Text, nullable=False, server_default=_literal("[]")),
    Column("turn_order", Integer, nullable=False, server_default=text("0")),
    Column("enabled", Integer, nullable=False, server_default=text("1")),
    Column("temperature", Float),
    Column("max_tokens", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    # AutoGen identifies participants by name and refuses a team with repeats
    # ("The participant names must be unique."), so the database enforces what the
    # runtime requires. Seeding raced on a fresh deploy and produced every agent
    # twice; this is the backstop that makes that impossible, not just unlikely.
    Index("uq_agents_name", "name", unique=True),
)

# Remote servers the Operator agent may act on. The key never leaves the box;
# only its path is stored, and host-key pinning is enforced on connect.
ssh_hosts = Table(
    "ssh_hosts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("label", Text, nullable=False, server_default=_literal("")),
    Column("host", Text, nullable=False, server_default=_literal("")),
    Column("port", Integer, nullable=False, server_default=text("22")),
    Column("username", Text, nullable=False, server_default=_literal("")),
    Column("private_key_path", Text, nullable=False, server_default=_literal("")),
    Column("host_key_fingerprint", Text, nullable=False, server_default=_literal("")),
    Column("allowed_root", Text, nullable=False, server_default=_literal("")),
    Column("sites_root", Text, nullable=False, server_default=_literal("")),
    Column("enabled", Integer, nullable=False, server_default=text("1")),
    _created_at(),
)

# Hosted customer sites. The row is the desired state; the provisioner makes the
# target match it. status: pending_dns -> dns_ok -> live (or error).
sites = Table(
    "sites",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("owner_id", Integer),
    Column("org_id", Integer),
    Column("domain", Text, nullable=False, unique=True),
    Column("aliases", Text, nullable=False, server_default=_literal("[]")),
    Column("docroot", Text, nullable=False, server_default=_literal("")),
    Column("content_html", Text, nullable=False, server_default=_literal("")),
    Column("linked_bot_id", Text, nullable=False, server_default=_literal("")),
    Column("target", Text, nullable=False, server_default=_literal("local")),
    Column("status", Text, nullable=False, server_default=_literal("pending_dns")),
    Column("ssl_status", Text, nullable=False, server_default=_literal("pending")),
    Column("dns_last_check", Text, nullable=False, server_default=_literal("")),
    Column("dns_last_ip", Text, nullable=False, server_default=_literal("")),
    Column("url", Text, nullable=False, server_default=_literal("")),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_sites_org", sites.c.org_id)

# Approval gate: write/exec actions requested by an agent while in live mode.
action_approvals = Table(
    "action_approvals",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("job_id", Integer),
    Column("tool", Text, nullable=False, server_default=_literal("")),
    Column("summary", Text, nullable=False, server_default=_literal("")),
    Column("args_json", Text, nullable=False, server_default=_literal("{}")),
    Column("status", Text, nullable=False, server_default=_literal("pending")),
    Column("result", Text, nullable=False, server_default=_literal("")),
    Column("requested_at", Text, nullable=False, server_default=_now_default()),
    Column("decided_at", Text),
    Column("decided_by", Text, nullable=False, server_default=_literal("")),
)

# One current recommendation batch per client. The payload is JSON so a batch can be
# read and updated atomically without a second table; the fingerprint is what makes
# cached advice go stale when the client's site, forms, leads or drafts change.
recommendation_batches = Table(
    "recommendation_batches",
    metadata,
    Column("org_id", Integer, primary_key=True),
    Column("fingerprint", Text, nullable=False, server_default=_literal("")),
    Column("source", Text, nullable=False, server_default=_literal("rules")),
    Column("payload", Text, nullable=False, server_default=_literal("[]")),
    Column("generated_at", Text, nullable=False, server_default=_now_default()),
    Column("ai_at", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)


# One suggestion batch for a completed assistant turn. The 12-hour
# recommendation_batches row stays the client-wide dashboard cache; this table keeps
# per-answer chips stable across reloads and prevents a retried poll from generating a
# second AI call for the same answer.
suggestion_turns = Table(
    "suggestion_turns",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("job_id", Integer, nullable=False, unique=True),
    Column("session_id", Integer),
    Column("surface", Text, nullable=False, server_default=_literal("")),
    Column("context_json", Text, nullable=False, server_default=_literal("{}")),
    Column("payload", Text, nullable=False, server_default=_literal("[]")),
    Column("source", Text, nullable=False, server_default=_literal("rules")),
    Column("generated_at", Text, nullable=False, server_default=_now_default()),
    Column("ai_at", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_suggestion_turns_org_created", suggestion_turns.c.org_id,
      suggestion_turns.c.created_at)


# What the team produced for a client: a blog post, a funnel, an email. The
# "Websites" tab is the ``sites`` table - these are the things published *onto* a
# site or sent from it.
#
# One table with a ``kind`` rather than three near-identical ones: a blog, a funnel
# step and an email differ in content, not in lifecycle. ``status`` is what the
# approval gate moves (draft -> scheduled -> published), and ``org_id`` is what makes
# them a client's rather than the platform's.
deliverables = Table(
    "deliverables",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),
    Column("site_id", Integer),
    Column("kind", Text, nullable=False, server_default=_literal("blog")),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("slug", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("draft")),
    Column("summary", Text, nullable=False, server_default=_literal("")),
    Column("content", Text, nullable=False, server_default=_literal("")),
    Column("url", Text, nullable=False, server_default=_literal("")),
    Column("job_id", Integer),
    Column("created_by", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    # Scheduled email (migration 0047): UTC send time, comma-separated recipients, the
    # scheduler's one-time claim, and what the send reported.
    Column("send_at", Text),
    Column("recipients", Text, nullable=False, server_default=_literal("")),
    Column("send_claimed_at", Text),
    Column("send_result", Text, nullable=False, server_default=_literal("")),
    # Versions to choose from (migration 0052): drafts that share a group are A/B/C
    # alternatives of one piece; "d<id>" names the first one, which keeps the result.
    Column("variant_group", Text, nullable=False, server_default=_literal("")),
    Column("variant_label", Text, nullable=False, server_default=_literal("")),
)

Index("idx_deliverables_org_updated", deliverables.c.org_id, deliverables.c.updated_at)
Index("idx_deliverables_job", deliverables.c.job_id)

# A guided build in progress: the questions the console is showing, the answers so far,
# and what the build produced. Kept server-side so a reload (or another device) resumes
# the same interview instead of starting over. answers_json is user-authored business
# information, scoped by org_id like every other client row.
build_sessions = Table(
    "build_sessions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),
    Column("user_id", Integer),
    Column("job_id", Integer),
    Column("kind", Text, nullable=False, server_default=_literal("website")),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("asking")),
    Column("step", Integer, nullable=False, server_default=text("0")),
    Column("answers_json", Text, nullable=False, server_default=_literal("{}")),
    Column("result_json", Text, nullable=False, server_default=_literal("{}")),
    Column("error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_build_sessions_org", build_sessions.c.org_id)


# The previous content of a draft, written before every change. The live page is not
# an undo: a QA or review run can replace the only copy of a draft, and the next reader
# sees a report instead of the page. One row per save is cheap; restoring one is a
# single update.
deliverable_versions = Table(
    "deliverable_versions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("deliverable_id", Integer, nullable=False),
    Column("org_id", Integer),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("content", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("draft")),
    Column("job_id", Integer),
    _created_at(),
    Index("ix_deliverable_versions_deliverable", "deliverable_id"),
)

# Uploaded media for a client: the images, videos and PDFs the team can use in
# emails and pages. The file bytes live under artifacts/media/<org_id>/; this row is
# the index, and the public URL is built from the id plus the unguessable filename.
# alt_text and description are mandatory at the service layer; the database holds
# non-null defaults so an old migration cannot create an unreadable row.
media = Table(
    "media",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("kind", Text, nullable=False, server_default=_literal("image")),
    Column("filename", Text, nullable=False, unique=True),
    Column("thumb_filename", Text, nullable=False, server_default=_literal("")),
    Column("original_name", Text, nullable=False, server_default=_literal("")),
    Column("mime", Text, nullable=False, server_default=_literal("")),
    Column("bytes", Integer, nullable=False, server_default=text("0")),
    Column("width", Integer),
    Column("height", Integer),
    Column("pages", Integer),
    Column("alt_text", Text, nullable=False, server_default=_literal("")),
    Column("description", Text, nullable=False, server_default=_literal("")),
    Column("created_by", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

Index("idx_media_org", media.c.org_id)

# The platform's own mail is not the clients' SMTP: invitations and operator notices
# go through GoHighLevel, and a client must never be able to see or spend that token.
# A sender is a *record of who we send as* - GHL remains the only place a from-address
# can be verified - plus the custom-field values stamped onto each contact it creates.
mail_senders = Table(
    "mail_senders",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),  # NULL = the platform's own sender
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("from_name", Text, nullable=False, server_default=_literal("")),
    Column("from_email", Text, nullable=False, server_default=_literal("")),
    Column("reply_to", Text, nullable=False, server_default=_literal("")),
    Column("signature", Text, nullable=False, server_default=_literal("")),
    Column("logo_url", Text, nullable=False, server_default=_literal("")),
    Column("custom_fields", Text, nullable=False, server_default=_literal("{}")),
    Column("is_default", Integer, nullable=False, server_default=text("0")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

# An invitation to join the platform. The token is stored as a SHA-256 hash: until it
# expires it is password-equivalent, so the database must not hold a usable copy.
# The user row is created at invite time (with an unusable random password) so email
# uniqueness and org scoping are enforced up front, and "resend" is only a new token.
invites = Table(
    "invites",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", Text, nullable=False, server_default=_literal("")),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("org_id", Integer),
    Column("role", Text, nullable=False, server_default=_literal("client_admin")),
    Column("user_id", Integer),
    Column("token_hash", Text, nullable=False, server_default=_literal("")),
    Column("invited_by", Integer),
    Column("expires_at", Text, nullable=False, server_default=_literal("")),
    Column("accepted_at", Text),
    Column("revoked_at", Text),
    _created_at(),
    Index("ix_invites_email", "email"),
    Index("ix_invites_token", "token_hash"),
)

# Where a client's numbers come from. GHL is always ours (a sub-account); GA4 and Meta
# belong to the client when they have them - which is why the credential is a
# *reference* (a path to a mounted key, or a token encrypted at rest) rather than a
# secret sitting in a column beside the data it unlocks.
data_sources = Table(
    "data_sources",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),  # NULL = the platform's own sources
    Column("kind", Text, nullable=False, server_default=_literal("caddy")),
    Column("external_id", Text, nullable=False, server_default=_literal("")),
    Column("label", Text, nullable=False, server_default=_literal("")),
    Column("credential_ref", Text, nullable=False, server_default=_literal("")),
    Column("enabled", Integer, nullable=False, server_default=text("1")),
    Column("last_sync_at", Text),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    Index("ix_data_sources_org", "org_id"),
)

# Google (and future provider) OAuth grants, one per client. The GA4 source points at
# this row with an internal `oauth:<id>` credential reference. Tokens never reach the
# browser or a data-source API response.
oauth_connections = Table(
    "oauth_connections",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("provider", Text, nullable=False, server_default=_literal("google")),
    Column("org_id", Integer, nullable=False),
    # 'client' = that client's own Google grant; 'agency' = the platform's grant at
    # org 0, usable for any client the operator chooses. Tokens are stored encrypted;
    # the legacy plaintext columns stay for older rows and are blanked on the next save.
    Column("connection_scope", Text, nullable=False, server_default=_literal("client")),
    Column("account_email", Text, nullable=False, server_default=_literal("")),
    Column("refresh_token", Text, nullable=False, server_default=_literal("")),
    Column("access_token", Text, nullable=False, server_default=_literal("")),
    Column("refresh_token_enc", Text, nullable=False, server_default=_literal("")),
    Column("access_token_enc", Text, nullable=False, server_default=_literal("")),
    Column("expires_at", Text),
    Column("scope", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("provider", "org_id", name="uq_oauth_provider_org"),
)

Index("idx_oauth_connections_org", oauth_connections.c.org_id)

# One person's Google Drive or Google Photos grant in one client. Kept apart from
# oauth_connections so Analytics keeps its own scopes and callback. Every query is by
# client AND person: Google's picker shows that person's own files, so a colleague must
# not inherit the grant. Tokens are encrypted and have no plaintext column.
google_connections = Table(
    "google_connections",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("user_id", Integer, nullable=False),
    Column("service", Text, nullable=False),  # drive | photos
    Column("account_email", Text, nullable=False, server_default=_literal("")),
    Column("scopes", Text, nullable=False, server_default=_literal("")),
    Column("refresh_token_enc", Text, nullable=False, server_default=_literal("")),
    Column("access_token_enc", Text, nullable=False, server_default=_literal("")),
    Column("expires_at", Text),
    Column("needs_reconnect", Integer, nullable=False, server_default=text("0")),
    # The one open Google Photos picking session, if any.
    Column("picker_session_id", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", "user_id", "service", name="uq_google_connections_owner"),
)

# Files a person picked in Google's picker. media_id is set once one is imported.
google_picked_files = Table(
    "google_picked_files",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("user_id", Integer, nullable=False),
    Column("service", Text, nullable=False),
    Column("external_id", Text, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("mime", Text, nullable=False, server_default=_literal("")),
    Column("bytes", Integer, nullable=False, server_default=text("0")),
    Column("width", Integer),
    Column("height", Integer),
    Column("taken_at", Text, nullable=False, server_default=_literal("")),
    # Google Photos only: a download address that Google expires after an hour.
    Column("source_url", Text, nullable=False, server_default=_literal("")),
    Column("source_ready", Integer, nullable=False, server_default=text("1")),
    Column("source_at", Text),
    Column("media_id", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", "user_id", "service", "external_id",
                     name="uq_google_picked_files_item"),
)

# GA4 metadata for one connected property. The data source is still the generic binding;
# this table holds what the Data/Admin APIs told us about it, and the chosen GTM container.
analytics_properties = Table(
    "analytics_properties",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("source_id", Integer, nullable=False),
    Column("property_id", Text, nullable=False, server_default=_literal("")),
    Column("display_name", Text, nullable=False, server_default=_literal("")),
    Column("account_name", Text, nullable=False, server_default=_literal("")),
    Column("time_zone", Text, nullable=False, server_default=_literal("")),
    Column("currency_code", Text, nullable=False, server_default=_literal("")),
    Column("tag_container_id", Integer),
    # The web stream's G- id (migration 0056). A property with no Tag Manager container
    # is tagged with the plain Google tag, which needs this and nothing else.
    Column("measurement_id", Text, nullable=False, server_default=_literal("")),
    Column("bigquery_project", Text, nullable=False, server_default=_literal("")),
    Column("bigquery_dataset", Text, nullable=False, server_default=_literal("")),
    Column("bigquery_location", Text, nullable=False, server_default=_literal("")),
    Column("bigquery_link_status", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", "source_id", name="uq_analytics_property_source"),
    Index("ix_analytics_properties_org", "org_id"),
)

# One GTM web container per client/site. Phase 1 lists and stores existing containers;
# Phase 2 creates/publishes versions and installs the snippet.
tag_containers = Table(
    "tag_containers",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("connection_id", Integer),
    Column("account_id", Text, nullable=False, server_default=_literal("")),
    Column("container_id", Text, nullable=False, server_default=_literal("")),
    Column("public_id", Text, nullable=False, server_default=_literal("")),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("domain_name", Text, nullable=False, server_default=_literal("")),
    Column("kind", Text, nullable=False, server_default=_literal("web")),
    Column("last_published_version", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", "container_id", name="uq_tag_container_org"),
    Index("ix_tag_containers_org", "org_id"),
)

# Multi-dimensional GA4 facts. `metrics_daily` stays the simple legacy series; this is
# where acquisition/events/audience rows go without exploding the old unique key.
analytics_facts = Table(
    "analytics_facts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("source_id", Integer, nullable=False),
    Column("report", Text, nullable=False, server_default=_literal("")),
    Column("metric", Text, nullable=False, server_default=_literal("")),
    Column("dimensions", Text, nullable=False, server_default=_literal("{}")),
    Column("dimension_key", Text, nullable=False, server_default=_literal("")),
    Column("day", Text, nullable=False, server_default=_literal("")),
    Column("value", Float, nullable=False, server_default=text("0")),
    UniqueConstraint("org_id", "source_id", "report", "metric", "dimension_key", "day",
                     name="uq_analytics_fact"),
    Index("ix_analytics_facts_org_day", "org_id", "day"),
    Index("ix_analytics_facts_source", "source_id"),
)

analytics_actions = Table(
    "analytics_actions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("action", Text, nullable=False, server_default=_literal("")),
    Column("target", Text, nullable=False, server_default=_literal("")),
    Column("payload", Text, nullable=False, server_default=_literal("{}")),
    Column("status", Text, nullable=False, server_default=_literal("ok")),
    Column("result", Text, nullable=False, server_default=_literal("")),
    Column("actor", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Index("ix_analytics_actions_org", "org_id"),
)

analytics_consents = Table(
    "analytics_consents",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("user_id", Integer),
    Column("kind", Text, nullable=False, server_default=_literal("setup_automation")),
    Column("version", Text, nullable=False, server_default=_literal("")),
    Column("scopes", Text, nullable=False, server_default=_literal("[]")),
    Column("accepted_at", Text, nullable=False, server_default=_now_default()),
    Column("revoked_at", Text, nullable=False, server_default=_literal("")),
    Column("metadata", Text, nullable=False, server_default=_literal("{}")),
    _created_at(),
    Index("ix_analytics_consents_org_kind", "org_id", "kind"),
)

analytics_alert_rules = Table(
    "analytics_alert_rules",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("metric", Text, nullable=False, server_default=_literal("pageviews")),
    Column("comparison", Text, nullable=False, server_default=_literal("drop")),
    Column("threshold", Float, nullable=False, server_default=text("30")),
    Column("window_days", Integer, nullable=False, server_default=text("7")),
    Column("enabled", Integer, nullable=False, server_default=text("1")),
    Column("email", Integer, nullable=False, server_default=text("0")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    Index("ix_analytics_alert_rules_org", "org_id"),
)

analytics_alerts = Table(
    "analytics_alerts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("rule_id", Integer),
    Column("metric", Text, nullable=False, server_default=_literal("")),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("detail", Text, nullable=False, server_default=_literal("")),
    Column("current_value", Float, nullable=False, server_default=text("0")),
    Column("previous_value", Float, nullable=False, server_default=text("0")),
    Column("change_pct", Float, nullable=False, server_default=text("0")),
    Column("period_key", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("open")),
    Column("notified_at", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    UniqueConstraint("org_id", "rule_id", "period_key",
                     name="uq_analytics_alert_period"),
    Index("ix_analytics_alerts_org_status", "org_id", "status"),
)

# The client's Google Business Profile (the listing on Google Search and Maps). One per
# client. ``connection_id`` is the Google grant that can manage it (the client's own, or
# the agency's); ``location_name`` is Google's id, ``locations/123``. Numbers and the
# last error are cached so the page and the AI do not call Google on every read.
google_listings = Table(
    "google_listings",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("connection_id", Integer),
    Column("account_name", Text, nullable=False, server_default=_literal("")),
    Column("location_name", Text, nullable=False, server_default=_literal("")),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("address", Text, nullable=False, server_default=_literal("")),
    Column("maps_uri", Text, nullable=False, server_default=_literal("")),
    Column("place_id", Text, nullable=False, server_default=_literal("")),
    Column("category", Text, nullable=False, server_default=_literal("")),
    Column("details_json", Text, nullable=False, server_default=_literal("{}")),
    Column("metrics_json", Text, nullable=False, server_default=_literal("{}")),
    Column("synced_at", Text, nullable=False, server_default=_literal("")),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", name="uq_google_listings_org"),
)

# Reviews of that listing, mirrored by the sync. ``created_at`` is when the platform
# first saw the review (the activity feed uses it); ``review_time`` is Google's.
# ``draft_reply`` is an unsent suggestion; ``reply`` is what Google shows publicly.
google_reviews = Table(
    "google_reviews",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("listing_id", Integer, nullable=False),
    Column("review_name", Text, nullable=False, server_default=_literal("")),
    Column("reviewer", Text, nullable=False, server_default=_literal("")),
    Column("rating", Integer, nullable=False, server_default=text("0")),
    Column("comment", Text, nullable=False, server_default=_literal("")),
    Column("review_time", Text, nullable=False, server_default=_literal("")),
    Column("reply", Text, nullable=False, server_default=_literal("")),
    Column("reply_time", Text, nullable=False, server_default=_literal("")),
    Column("draft_reply", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("listing_id", "review_name", name="uq_google_review"),
    Index("ix_google_reviews_org", "org_id", "review_time"),
)

# The client's website in Google Search Console. One per client. ``site_url`` is the
# property exactly as Google names it (``https://example.com/`` or ``sc-domain:example.com``).
# ``metrics_json`` caches the last 28 days: totals, top searches, top pages, searches close
# to page one, and searches that lost clicks.
search_console_sites = Table(
    "search_console_sites",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("connection_id", Integer),
    Column("site_url", Text, nullable=False, server_default=_literal("")),
    Column("metrics_json", Text, nullable=False, server_default=_literal("{}")),
    Column("synced_at", Text, nullable=False, server_default=_literal("")),
    Column("last_error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    UniqueConstraint("org_id", name="uq_search_console_sites_org"),
)

# Google PageSpeed (Lighthouse) results for a client's pages: four 0-100 scores, the
# loading numbers Google ranks on, and the top fixes. History is kept so a drop shows.
page_speed_checks = Table(
    "page_speed_checks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("url", Text, nullable=False, server_default=_literal("")),
    Column("strategy", Text, nullable=False, server_default=_literal("mobile")),
    Column("performance", Integer),
    Column("seo", Integer),
    Column("accessibility", Integer),
    Column("best_practices", Integer),
    Column("lcp_ms", Integer),
    Column("cls", Float),
    Column("tbt_ms", Integer),
    Column("issues_json", Text, nullable=False, server_default=_literal("[]")),
    Column("error", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Index("ix_page_speed_checks_org", "org_id", "created_at"),
)

# A social media plan: the goal and the dates a batch of posts was planned for. The posts
# carry the content; the plan is what the calendar groups them by.
social_plans = Table(
    "social_plans",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("title", Text, nullable=False, server_default=_literal("")),
    Column("goal", Text, nullable=False, server_default=_literal("")),
    Column("start_date", Text, nullable=False, server_default=_literal("")),
    Column("end_date", Text, nullable=False, server_default=_literal("")),
    Column("created_by", Integer),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    Index("ix_social_plans_org", "org_id"),
)

# One post on one network (a caption fits one network; the scheduler sends one request
# per row). ``scheduled_at`` is UTC. ``status``: draft -> approved -> scheduled ->
# published, or failed/cancelled. ``ghl_post_id`` is set once the scheduling service
# accepted it; ``media_json`` holds public image/video URLs (and media ids).
social_posts = Table(
    "social_posts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("plan_id", Integer),
    Column("network", Text, nullable=False, server_default=_literal("")),
    Column("post_type", Text, nullable=False, server_default=_literal("post")),
    Column("caption", Text, nullable=False, server_default=_literal("")),
    Column("media_json", Text, nullable=False, server_default=_literal("[]")),
    Column("topic", Text, nullable=False, server_default=_literal("")),
    Column("scheduled_at", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("draft")),
    Column("ghl_post_id", Text, nullable=False, server_default=_literal("")),
    Column("ghl_status", Text, nullable=False, server_default=_literal("")),
    Column("preview_link", Text, nullable=False, server_default=_literal("")),
    Column("error", Text, nullable=False, server_default=_literal("")),
    Column("created_by", Integer),
    Column("approved_by", Text, nullable=False, server_default=_literal("")),
    Column("approved_at", Text, nullable=False, server_default=_literal("")),
    _created_at(),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    # Versions to choose from (migration 0052): posts in one group are alternatives for
    # the same slot; approving one removes the others.
    Column("variant_group", Text, nullable=False, server_default=_literal("")),
    Column("variant_label", Text, nullable=False, server_default=_literal("")),
    Index("ix_social_posts_org_when", "org_id", "scheduled_at"),
)

# An appointment the website chatbot booked on the client's calendar (migration 0055).
# ``start_time`` is the slot exactly as the calendar offered it (ISO with its offset);
# ``remote_id`` is the calendar service's id. One conversation books at most once.
appointments = Table(
    "appointments",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("contact_id", Integer),
    Column("bot_id", Text, nullable=False, server_default=_literal("")),
    Column("conversation_id", Text, nullable=False, server_default=_literal("")),
    Column("calendar_id", Text, nullable=False, server_default=_literal("")),
    Column("remote_id", Text, nullable=False, server_default=_literal("")),
    Column("start_time", Text, nullable=False, server_default=_literal("")),
    Column("name", Text, nullable=False, server_default=_literal("")),
    Column("email", Text, nullable=False, server_default=_literal("")),
    Column("phone", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("booked")),
    _created_at(),
    Index("ix_appointments_org", "org_id", "start_time"),
)

# One row per metric per day per dimension: long and narrow so every source answers the
# same questions. Aggregates only - no user-level rows, so no PII can accumulate here.
metrics_daily = Table(
    "metrics_daily",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),
    Column("source", Text, nullable=False, server_default=_literal("")),
    Column("metric", Text, nullable=False, server_default=_literal("")),
    Column("dimension", Text, nullable=False, server_default=_literal("")),
    Column("day", Text, nullable=False, server_default=_literal("")),
    Column("value", Float, nullable=False, server_default=text("0")),
    UniqueConstraint("org_id", "source", "metric", "dimension", "day",
                     name="uq_metrics_point"),
    Index("ix_metrics_org_day", "org_id", "day"),
)

# One row per attempt to pull a source. GA4 quotas, expired Meta tokens and wrong
# property ids all fail *quietly*, and stale numbers look exactly like fresh ones - so
# every sync says whether it worked.
sync_runs = Table(
    "sync_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source_id", Integer),
    Column("started_at", Text, nullable=False, server_default=_now_default()),
    Column("finished_at", Text),
    Column("status", Text, nullable=False, server_default=_literal("running")),
    Column("rows", Integer, nullable=False, server_default=text("0")),
    Column("error", Text, nullable=False, server_default=_literal("")),
)

# Every published version of a site's content, so an autonomous edit is reversible.
# Written on each publish, restored in one call: without this, a weekly agent editing a
# live page has no undo, and the first bad run is unrecoverable.
site_versions = Table(
    "site_versions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("site_id", Integer, nullable=False),
    Column("org_id", Integer),
    Column("content_html", Text, nullable=False, server_default=_literal("")),
    Column("source", Text, nullable=False, server_default=_literal("")),
    Column("deliverable_id", Integer),
    # Which file this snapshot belongs to. Before this, publishing about.html recorded
    # the home page's content, so restoring it did not undo the subpage at all.
    Column("path", Text, nullable=False, server_default=_literal("index.html")),
    _created_at(),
    Index("ix_site_versions_site", "site_id"),
)

# Operator-managed configuration, written from the admin Settings tab. Values
# here are layered over the process environment by ``settings.get`` (panel wins),
# which is also what lets a change take effect without a restart. Only keys
# listed in ``settings.SPEC`` may be stored - letting a request handler write
# arbitrary environment names would be a code-execution vector.
settings = Table(
    "settings",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False, server_default=_literal("")),
    Column("is_secret", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    Column("updated_by", Text, nullable=False, server_default=_literal("")),
)

# Audit trail for settings changes: which key changed, by whom, and when. Secret
# values are never recorded here - only the fact that the value changed.
settings_events = Table(
    "settings_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("key", Text, nullable=False, server_default=_literal("")),
    Column("action", Text, nullable=False, server_default=_literal("set")),
    Column("actor", Text, nullable=False, server_default=_literal("")),
    Column("detail", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)

Index("idx_settings_events_key", settings_events.c.key)

# Per-client overrides for the settings whose scope is "client" - today the SMTP
# credentials a client sends mail with. Platform-scoped settings (model keys,
# Pexels, the SSH limits) stay in ``settings`` above, because they belong to the
# deployment rather than to any one client.
#
# A separate table rather than an ``org_id`` column on ``settings``: that table's
# primary key *is* the key name, so scoping it per client means re-keying it to
# (org_id, key), which rebuilds a table holding live credentials on every existing
# deployment. Additive is the safer shape for that migration.
client_settings = Table(
    "client_settings",
    metadata,
    Column("org_id", Integer, primary_key=True),
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False, server_default=_literal("")),
    Column("is_secret", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
    Column("updated_by", Text, nullable=False, server_default=_literal("")),
)


# ---------------------------------------------------------------------------
# Usage and credits (migration 0021)
# ---------------------------------------------------------------------------
# Every billable call lands in ``usage_events`` with the token split the provider
# actually billed. Cached input is separated from uncached input because they are
# priced differently - folding them together is what makes a meter drift.
#
# Money is stored in **milli-credits**: 1 credit = $0.001, 1 milli-credit = $0.000001.
# With a rate expressed in dollars per 1M tokens, the arithmetic collapses to
# ``milli = tokens x dollars``, so a cheap call does not round to zero.
usage_events = Table(
    "usage_events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer),
    Column("user_id", Integer),
    Column("job_id", Integer),
    Column("kind", Text, nullable=False, server_default=_literal("model")),
    Column("provider", Text, nullable=False, server_default=_literal("")),
    Column("model_configured", Text, nullable=False, server_default=_literal("")),
    Column("model_returned", Text, nullable=False, server_default=_literal("")),
    Column("label", Text, nullable=False, server_default=_literal("")),
    Column("input_uncached", Integer, nullable=False, server_default=text("0")),
    Column("input_cached", Integer, nullable=False, server_default=text("0")),
    Column("cache_write", Integer, nullable=False, server_default=text("0")),
    Column("output_tokens", Integer, nullable=False, server_default=text("0")),
    Column("reasoning_tokens", Integer, nullable=False, server_default=text("0")),
    Column("quantity", Integer, nullable=False, server_default=text("0")),
    Column("unit", Text, nullable=False, server_default=_literal("tokens")),
    Column("usage_source", Text, nullable=False, server_default=_literal("raw")),
    Column("credits_milli", Integer),          # NULL = no rate for this model yet
    Column("rate_json", Text, nullable=False, server_default=_literal("")),
    Column("meta_json", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)
Index("idx_usage_events_org", usage_events.c.org_id, usage_events.c.created_at)
Index("idx_usage_events_job", usage_events.c.job_id)

# Append-only money. The balance below is a cache of SUM(delta_milli); the ledger is
# the truth, and a balance that disagrees with it can be rebuilt.
credit_ledger = Table(
    "credit_ledger",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("org_id", Integer, nullable=False),
    Column("delta_milli", Integer, nullable=False, server_default=text("0")),
    Column("reason", Text, nullable=False, server_default=_literal("adjustment")),
    Column("usage_id", Integer),
    Column("actor_id", Integer),
    Column("note", Text, nullable=False, server_default=_literal("")),
    Column("period", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)
Index("idx_credit_ledger_org", credit_ledger.c.org_id, credit_ledger.c.created_at)

# A row existing is what "this client has credits" means. No row = not on the credit
# system yet, which is why enforcement never blocks a deployment that has not granted
# anything.
credit_balances = Table(
    "credit_balances",
    metadata,
    Column("org_id", Integer, primary_key=True),
    Column("balance_milli", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", Text, nullable=False, server_default=_now_default()),
)

# Rates are dollars, because that is what the provider dashboard shows: copy the
# number, do not convert it. ``kind`` is "model", "voice" or "image"; ``per_unit`` is
# dollars per minute or per image. Changing a row only affects future events - the
# credits each event cost are snapshotted on the event itself.
rate_card = Table(
    "rate_card",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("provider", Text, nullable=False, server_default=_literal("")),
    Column("model", Text, nullable=False, server_default=_literal("")),
    Column("kind", Text, nullable=False, server_default=_literal("model")),
    Column("input_per_1m", Float, nullable=False, server_default=text("0")),
    Column("cached_input_per_1m", Float, nullable=False, server_default=text("0")),
    Column("cache_write_per_1m", Float, nullable=False, server_default=text("0")),
    Column("output_per_1m", Float, nullable=False, server_default=text("0")),
    Column("per_unit", Float, nullable=False, server_default=text("0")),
    Column("note", Text, nullable=False, server_default=_literal("")),
    _created_at(),
)
Index("idx_rate_card_lookup", rate_card.c.provider, rate_card.c.model, rate_card.c.kind)


# A spoken session is charged when it ends, not when it starts. The browser holds this
# token and reports the seconds it used; if it never reports (closed tab, crash), the
# scheduler sweep settles the reservation instead, so the money is never lost.
voice_sessions = Table(
    "voice_sessions",
    metadata,
    Column("id", Text, primary_key=True),          # the token the browser holds
    Column("org_id", Integer),
    Column("user_id", Integer),
    Column("reserved_seconds", Integer, nullable=False, server_default=text("0")),
    Column("billed_seconds", Integer),
    Column("provider", Text, nullable=False, server_default=_literal("")),
    Column("model", Text, nullable=False, server_default=_literal("")),
    Column("status", Text, nullable=False, server_default=_literal("open")),
    _created_at(),
    Column("closed_at", Text),
)
Index("idx_voice_sessions_user", voice_sessions.c.user_id, voice_sessions.c.status)

# One row per provider invoice checked against our own meter. Variance is our computed
# cost minus what the provider billed, in milli-credits; a positive number means we are
# charging more than the invoice, which is the safe direction to be wrong in.
usage_reconciliations = Table(
    "usage_reconciliations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("provider", Text, nullable=False, server_default=_literal("")),
    Column("period", Text, nullable=False, server_default=_literal("")),
    Column("billed_usd", Float, nullable=False, server_default=text("0")),
    Column("computed_milli", Integer, nullable=False, server_default=text("0")),
    Column("variance_milli", Integer, nullable=False, server_default=text("0")),
    Column("note", Text, nullable=False, server_default=_literal("")),
    Column("actor_id", Integer),
    _created_at(),
)
Index("idx_usage_recon_period", usage_reconciliations.c.provider,
      usage_reconciliations.c.period)


# ---------------------------------------------------------------------------
# Connection / result adapters
# ---------------------------------------------------------------------------
class Row(dict):
    """A result row supporting both mapping and positional access.

    ``row["name"]`` and ``row[0]`` both work, and ``row.keys()`` behaves like
    ``sqlite3.Row.keys()`` so existing helpers such as ``as_dict`` keep working.
    """

    def __init__(self, mapping, values):
        super().__init__(mapping)
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


class Result:
    """Minimal cursor stand-in: fetchone / fetchall / rowcount / lastrowid."""

    def __init__(self, rows, rowcount=0, lastrowid=None):
        self._rows = rows
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)

    def __len__(self):
        return len(self._rows)


_QUESTION = re.compile(r"\?")


def _bind(sql, params):
    """Rewrite ``?`` placeholders into SQLAlchemy named binds.

    A placeholder/parameter count mismatch raises instead of silently binding
    ``None``: a mismatch means a broken statement, and quietly forcing
    ``WHERE id = NULL`` turns a bug into a no-op that is very hard to spot.
    """
    values = tuple(params or ())
    binds = {}

    def replace(_match):
        index = len(binds)
        binds["p%d" % index] = values[index]
        return ":p%d" % index

    def mismatch(found):
        raise ValueError(
            "parameter count mismatch: %d placeholder(s) but %d value(s) for: %s"
            % (found, len(values), " ".join(sql.split())[:160])
        )

    try:
        rewritten = _QUESTION.sub(replace, sql)
    except IndexError:
        mismatch(len(binds) + 1)

    if len(binds) != len(values):
        mismatch(len(binds))
    return rewritten, binds


_INSERT_TARGET = re.compile(
    r"(?is)^\s*INSERT\s+(?:OR\s+IGNORE\s+)?INTO\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def _insert_target(statement):
    """The table an INSERT writes to, or '' when it cannot be parsed."""
    match = _INSERT_TARGET.match(statement or "")
    return match.group(1).lower() if match else ""


def _has_id_column(table_name):
    """True when ``table_name`` actually has an ``id`` column to return.

    ``settings`` has ``key`` as its primary key and ``client_settings`` has a
    composite one, so ``RETURNING id`` on either is a SQL error - which is exactly
    what a first-time "save your API key" did on PostgreSQL (500, "column id does
    not exist") while every SQLite test passed, because SQLite never takes this path.
    """
    table = metadata.tables.get(table_name)
    return table is not None and "id" in table.c


def _prepare(statement, params, is_postgres):
    """Rewrite a ``?``-style statement for the active dialect.

    Returns ``(sql, binds, kind)`` where kind is ``'insert'``, ``'dml'`` or
    ``'select'``. Kept as a pure function so it can be unit-tested without a
    live database.
    """
    statement = statement.strip()
    upper = statement.upper()
    is_insert = upper.startswith("INSERT")
    suffix = ""

    # SQLite's INSERT OR IGNORE -> PostgreSQL's ON CONFLICT DO NOTHING.
    if is_postgres and upper.startswith("INSERT OR IGNORE"):
        statement = re.sub(r"(?i)^INSERT\s+OR\s+IGNORE", "INSERT", statement, count=1)
        suffix = " ON CONFLICT DO NOTHING"

    sql, binds = _bind(statement, params)

    if is_postgres and is_insert and "RETURNING" not in sql.upper():
        # Only ask for an id when there is one: settings and client_settings are
        # keyed by what they store, not by a surrogate id.
        if _has_id_column(_insert_target(statement)):
            suffix += " RETURNING id"

    if suffix:
        sql = sql.rstrip().rstrip(";") + suffix

    if is_insert:
        kind = "insert"
    elif upper.startswith("UPDATE") or upper.startswith("DELETE"):
        kind = "dml"
    elif upper.startswith(("CREATE", "ALTER", "DROP", "TRUNCATE")):
        # DDL returns no rows. Classifying it as a SELECT meant execute() called
        # fetchall() on a non-row result, which raised ResourceClosedError the first
        # time _ensure_columns actually had a column to add.
        kind = "ddl"
    else:
        kind = "select"
    return sql, binds, kind


class Connection:
    """Thin adapter giving a SQLAlchemy connection the sqlite3-style API."""

    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        # Mirrors `with sqlite3.connect(...)`: commit on success, rollback on error.
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self._conn.close()
        return False

    def close(self):
        self._conn.close()

    def execute(self, sql, params=()):
        prepared, binds, kind = _prepare(sql, params, IS_POSTGRES)
        raw = self._conn.execute(sa.text(prepared), binds)

        if kind == "insert":
            # fetchone() only makes sense when RETURNING was actually appended - on
            # PostgreSQL an insert without it is not a row-returning statement, and
            # calling fetchone() there raises ResourceClosedError.
            if IS_POSTGRES and "RETURNING" in prepared.upper():
                row = raw.fetchone()
                lastrowid = row[0] if row else None
                return Result([], rowcount=1 if lastrowid is not None else 0, lastrowid=lastrowid)
            return Result([], rowcount=raw.rowcount, lastrowid=getattr(raw, "lastrowid", None))

        if kind == "dml":
            return Result([], rowcount=raw.rowcount)

        if kind == "ddl":
            return Result([], rowcount=0)

        rows = [Row(r._mapping.items(), tuple(r)) for r in raw.fetchall()]
        return Result(rows, rowcount=len(rows))


def get_connection():
    return Connection(engine.connect())


# Any bigint works; it only has to be the same in every process that seeds.
SEED_LOCK_KEY = 20261020


def seed_lock(conn):
    """Serialise import-time seeding across worker processes.

    The app seeds at import time and serves with ``uvicorn --workers 2``, so two
    processes reach every "insert it if the table is empty" block at the same moment.
    On a fresh database both read an empty table and both insert - which is how a
    deploy came up with the whole agent roster duplicated, and every team build died
    inside AutoGen with "The participant names must be unique."

    Held until the surrounding transaction commits (``Connection.__exit__``), so the
    count, the inserts and the commit are one atomic step. SQLite needs no lock: the
    writer takes the file lock itself, and the tests are single-process.
    """
    if IS_POSTGRES:
        conn.execute("SELECT pg_advisory_xact_lock(?)", (SEED_LOCK_KEY,))


# Cross-process single-owner work (the scheduler tick) and per-client serialisation
# (a credit grant) use advisory locks. On PostgreSQL the lock is held by the session
# or the transaction; on SQLite the tests and the dev server are one process, so a
# threading lock has the same effect. Keys are stable integers, never values a caller
# can supply: two unrelated jobs must not share a lock by accident.
_LOCAL_LOCKS = {}
_LOCAL_LOCKS_GUARD = threading.Lock()


def _local_lock(key):
    with _LOCAL_LOCKS_GUARD:
        return _LOCAL_LOCKS.setdefault(int(key), threading.Lock())


@contextlib.contextmanager
def advisory_lock(key):
    """``with advisory_lock(key) as owned:`` - non-blocking, cluster-wide.

    The loser gets ``owned=False`` and must skip the work. The lock is released when
    the block ends (or the process dies), so a crashed worker cannot wedge the next
    tick. This is what makes the two uvicorn workers run one scheduler, not two.
    """
    if IS_POSTGRES:
        with get_connection() as conn:
            row = conn.execute("SELECT pg_try_advisory_lock(?)", (int(key),)).fetchone()
            held = bool(row and row[0])
            try:
                yield held
            finally:
                if held:
                    conn.execute("SELECT pg_advisory_unlock(?)", (int(key),))
        return

    lock = _local_lock(key)
    held = lock.acquire(blocking=False)
    try:
        yield held
    finally:
        if held:
            lock.release()


def advisory_xact_lock(conn, key):
    """Serialise one transaction for ``key``; released by the commit/rollback.

    PostgreSQL only. SQLite has a single-writer model and the dev server is one
    process, so callers can keep their check-then-insert code portable.
    """
    if IS_POSTGRES:
        conn.execute("SELECT pg_advisory_xact_lock(?)", (int(key),))


def _sqlite_unique_on(table, column):
    """The name of a SQLite UNIQUE constraint covering exactly ``column``, or None.

    ``PRAGMA index_list`` reports constraints created by ``Column(unique=True)`` with
    ``origin='u'``; those are the auto-indexes that carry no name of their own, which
    is why dropping one needs a table rebuild rather than a DROP CONSTRAINT.
    """
    try:
        indexes = engine.connect().exec_driver_sql(
            "PRAGMA index_list('%s')" % table
        ).fetchall()
    except Exception:
        return None
    for index in indexes:
        if not index[2] or str(index[3]) != "u":
            continue
        try:
            cols = engine.connect().exec_driver_sql(
                "PRAGMA index_info('%s')" % index[1]
            ).fetchall()
        except Exception:
            continue
        if [str(row[2]) for row in cols] == [column]:
            return str(index[1])
    return None


def _drop_legacy_owner_unique(conn):
    """Remove business_profiles' legacy UNIQUE(owner_id), which now breaks profiles.

    Profiles are keyed by org, so one user no longer owns exactly one profile - and
    ``owner_id`` is an audit field that is 0 for a row created before anyone has
    logged in. A database created by an older release carries this constraint *inside
    the column definition*, and the two dialects cannot drop it the same way:
    PostgreSQL gives it a name, SQLite does not. A fresh database has it neither way,
    because 0001 builds the table from the current metadata, so this is a no-op there.

    ``conn`` is a raw SQLAlchemy connection so both callers can pass what they have:
    ``_ensure_columns`` (the dev SQLite path) and migration 0006 via ``op.get_bind()``.

    Found the hard way: `POST /api/bots` returned 500 with
    ``UNIQUE constraint failed: business_profiles.owner_id`` on any upgraded dev
    database, because the profile lookup resolved to a second INSERT.
    """
    if IS_POSTGRES:
        conn.execute(sa.text(
            "ALTER TABLE business_profiles "
            "DROP CONSTRAINT IF EXISTS business_profiles_owner_id_key"
        ))
        return

    if not _sqlite_unique_on("business_profiles", "owner_id"):
        return

    # SQLite cannot drop a constraint, so the table is rebuilt: the documented
    # procedure, minus the steps this schema does not need (no foreign keys, no
    # triggers, no views). The old table is renamed first so its rows can be copied
    # into the fresh one, which metadata declares with the constraints we do want.
    table = metadata.tables["business_profiles"]
    conn.execute(sa.text("ALTER TABLE business_profiles RENAME TO business_profiles_legacy"))
    table.create(bind=conn)
    columns = ", ".join(c.name for c in table.columns)
    conn.execute(sa.text(
        "INSERT INTO business_profiles (%s) SELECT %s FROM business_profiles_legacy"
        % (columns, columns)
    ))
    conn.execute(sa.text("DROP TABLE business_profiles_legacy"))


# Additive column additions for databases created by an earlier version. The
# container runs `alembic upgrade head`, but a dev SQLite file that predates a
# revision never sees those migrations, so the same additions are declared here.
# Append-only.
_ADDITIVE_COLUMNS = (
    ("bots", "webhook_url", "webhook_url TEXT NOT NULL DEFAULT ''"),
    ("bots", "profile_id", "profile_id INTEGER"),
    ("bots", "use_profile_kb", "use_profile_kb INTEGER NOT NULL DEFAULT 1"),
    # Delays park a run for hours or days: it needs its trigger and its wake time, and an
    # existing database needs them added the same way every other column was.
    ("automation_runs", "context", "context TEXT NOT NULL DEFAULT '{}'"),
    ("automation_runs", "wake_at", "wake_at TEXT"),
    # A proposal now carries its trigger (migration 0036), so an approved draft can be
    # saved and switched on in one step.
    ("automation_proposals", "trigger_type", "trigger_type TEXT NOT NULL DEFAULT 'manual'"),
    ("automation_proposals", "trigger_config", "trigger_config TEXT NOT NULL DEFAULT '{}'"),
    # Google connections (migration 0037): agency/client scope and encrypted tokens.
    ("oauth_connections", "connection_scope",
     "connection_scope TEXT NOT NULL DEFAULT 'client'"),
    ("oauth_connections", "refresh_token_enc",
     "refresh_token_enc TEXT NOT NULL DEFAULT ''"),
    ("oauth_connections", "access_token_enc",
     "access_token_enc TEXT NOT NULL DEFAULT ''"),
    ("users", "org_id", "org_id INTEGER"),
    ("users", "onboarded_at", "onboarded_at TEXT"),
    ("users", "studio_tour_at", "studio_tour_at TEXT"),
    ("users", "studio_tour_version",
     "studio_tour_version TEXT NOT NULL DEFAULT ''"),
    ("users", "status", "status TEXT NOT NULL DEFAULT 'active'"),
    ("users", "last_login_at", "last_login_at TEXT"),
    ("users", "updated_at", "updated_at TEXT"),
    ("bots", "org_id", "org_id INTEGER"),
    ("sites", "org_id", "org_id INTEGER"),
    # Workspace setup (migration 0046). Existing clients are backfilled as complete
    # below only when the column is first added, so a dev database behaves like the
    # migrated one without sending long-standing clients through a new wizard.
    ("orgs", "setup_completed_at", "setup_completed_at TEXT"),
    ("orgs", "setup_dismissed_at", "setup_dismissed_at TEXT"),
    # Scheduled email (migration 0047).
    ("deliverables", "send_at", "send_at TEXT"),
    ("deliverables", "recipients", "recipients TEXT NOT NULL DEFAULT ''"),
    ("deliverables", "send_claimed_at", "send_claimed_at TEXT"),
    ("deliverables", "send_result", "send_result TEXT NOT NULL DEFAULT ''"),
    # Versions to choose from (migration 0052).
    ("deliverables", "variant_group", "variant_group TEXT NOT NULL DEFAULT ''"),
    ("deliverables", "variant_label", "variant_label TEXT NOT NULL DEFAULT ''"),
    ("social_posts", "variant_group", "variant_group TEXT NOT NULL DEFAULT ''"),
    ("social_posts", "variant_label", "variant_label TEXT NOT NULL DEFAULT ''"),
    # Activity feed and weekly summary (migration 0048).
    ("users", "notifications_seen_at", "notifications_seen_at TEXT"),
    ("users", "weekly_digest", "weekly_digest INTEGER NOT NULL DEFAULT 1"),
    ("users", "digest_sent_at", "digest_sent_at TEXT"),

    ("jobs", "org_id", "org_id INTEGER"),
    ("jobs", "deliverable_id", "deliverable_id INTEGER"),
    ("assistant_sessions", "deliverable_id", "deliverable_id INTEGER"),
    ("business_profiles", "org_id", "org_id INTEGER"),
    ("business_profiles", "preferences", "preferences TEXT NOT NULL DEFAULT ''"),
    ("business_profiles", "signature", "signature TEXT NOT NULL DEFAULT ''"),
    # Contact mirror (migration 0030). A dev SQLite file predates the revision; the
    # insert path must not fail just because the columns arrived after the table.
    ("contacts", "custom_fields", "custom_fields TEXT NOT NULL DEFAULT '{}'"),
    ("contacts", "ghl_remote_updated_at", "ghl_remote_updated_at TEXT"),
    ("contacts", "ghl_snapshot", "ghl_snapshot TEXT NOT NULL DEFAULT '{}'"),
)


def _ensure_columns():
    """Additive migrations for databases created by earlier versions."""
    try:
        tables = set(sa.inspect(engine).get_table_names())
    except Exception:
        return

    with get_connection() as conn:
        setup_completed_added = False
        for table, column, ddl in _ADDITIVE_COLUMNS:
            if table not in tables:
                continue
            try:
                present = {c["name"] for c in sa.inspect(engine).get_columns(table)}
            except Exception:
                continue
            if column not in present:
                conn.execute("ALTER TABLE %s ADD COLUMN %s" % (table, ddl))
                if table == "orgs" and column == "setup_completed_at":
                    setup_completed_added = True

        # The migration backfills existing clients so a release does not surprise
        # them with a setup wizard. Mirror that for a dev SQLite database created
        # before this column existed.
        if setup_completed_added:
            try:
                conn.execute(
                    "UPDATE orgs SET setup_completed_at = created_at "
                    "WHERE setup_completed_at IS NULL"
                )
            except Exception:
                pass

        # A Business Profile is unique per *org*, and the creating user is no longer
        # the key (see _drop_legacy_owner_unique for why an upgraded database needs
        # that constraint removed first).
        if "business_profiles" in tables:
            try:
                _drop_legacy_owner_unique(conn._conn)
            except Exception:
                pass
            try:
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_business_profiles_org "
                    "ON business_profiles (org_id)"
                )
            except Exception:
                pass
            # Migration 0006 puts the platform's own Business Profile at org 0; mirror
            # it here so a dev SQLite file behaves like a migrated one. Without this
            # the app finds no profile for org 0 and creates a second row.
            try:
                conn.execute(
                    "UPDATE business_profiles SET org_id = %d "
                    "WHERE org_id IS NULL AND id = ("
                    "  SELECT MIN(id) FROM business_profiles WHERE org_id IS NULL)"
                    % PLATFORM_ORG
                )
            except Exception:
                pass

        # Client-scoped settings overrides (migration 0006). create_all() makes the
        # table on a fresh database; this covers one created before it existed.
        if "client_settings" not in tables:
            try:
                metadata.tables["client_settings"].create(bind=engine)
            except Exception:
                pass
        if "contact_sync_state" not in tables:
            try:
                metadata.tables["contact_sync_state"].create(bind=engine)
            except Exception:
                pass
        if "ghl_object_links" not in tables:
            try:
                metadata.tables["ghl_object_links"].create(bind=engine)
            except Exception:
                pass
        if "appointments" not in tables:
            try:
                metadata.tables["appointments"].create(bind=engine)
            except Exception:
                pass
        if "user_events" not in tables:
            try:
                metadata.tables["user_events"].create(bind=engine)
            except Exception:
                pass
        if "password_resets" not in tables:
            try:
                metadata.tables["password_resets"].create(bind=engine)
            except Exception:
                pass
        if "bugs" not in tables:
            try:
                metadata.tables["bugs"].create(bind=engine)
            except Exception:
                pass
        if "bug_events" not in tables:
            try:
                metadata.tables["bug_events"].create(bind=engine)
            except Exception:
                pass
        # The old invitation spelling. A dev database does not run migration 0032,
        # so normalise it here too; the UI already labels both spellings as Member.
        if "invites" in tables:
            try:
                conn.execute(
                    "UPDATE invites SET role = 'member' WHERE role = 'client_member'"
                )
            except Exception:
                pass


def init_db():
    metadata.create_all(engine)
    _ensure_columns()


def new_bot_id():
    return secrets.token_urlsafe(8)
