"""Automatic follow-up: a new lead starts a workflow in the client's own sub-account.

The agency picks one workflow per client (``GHL_CLIENT_LEAD_WORKFLOW_ID``), for example
a welcome text. When a lead is captured by a form, the chatbot or a pasted form, the
contact is created in the sub-account if it is not there yet and added to that workflow.

* It can never lose or slow a lead: ``enroll_async`` runs on a daemon thread and every
  failure is recorded, not raised.
* A workflow messages a member of the public, so it needs live actions switched on, like
  every other outward action.
* One contact is added to one workflow once. ``ghl_object_links`` (kind
  ``lead_followup``) remembers it, with the error when it failed.
"""

import logging
import threading

import actions
import client_crm
import contacts as contacts_service
import settings
from db import get_connection, now_str

LOGGER = logging.getLogger(__name__)
KIND = "lead_followup"
# A person someone typed in by hand, or one imported by the mirror, is not a new lead.
LEAD_SOURCES = ("form", "widget", "webhook")
READ_SCOPE = "workflows.readonly"
WRITE_SCOPE = "contacts.write"


def workflow_id(org_id):
    return (settings.get("GHL_CLIENT_LEAD_WORKFLOW_ID", org_id=org_id) or "").strip()


def ready(org_id):
    """Connected, a workflow chosen, and live actions on."""
    return bool(client_crm.ready(org_id) and workflow_id(org_id)
                and not actions.is_dry_run())


def workflows(org_id):
    """The sub-account's workflows: ``[{id, name, published}]``, published first."""
    body = client_crm.api("GET", "/workflows/", org_id,
                          query={"locationId": client_crm.location(org_id)},
                          needs=READ_SCOPE)
    out = []
    for row in body.get("workflows") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        out.append({"id": str(row["id"]), "name": str(row.get("name") or "Untitled"),
                    "published": str(row.get("status") or "").lower() == "published"})
    out.sort(key=lambda item: (not item["published"], item["name"].lower()))
    return out


def _link(org_id, contact_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM ghl_object_links WHERE org_id = ? AND object_kind = ? "
            "AND local_id = ?", (org_id, KIND, contact_id)).fetchone()
    return dict(row) if row else None


def _save(org_id, contact_id, workflow, error=""):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM ghl_object_links WHERE org_id = ? AND object_kind = ? "
            "AND local_id = ?", (org_id, KIND, contact_id)).fetchone()
        if row:
            conn.execute(
                "UPDATE ghl_object_links SET remote_record_id = ?, synced_at = ?, "
                "error = ? WHERE id = ?", (workflow, now_str(), error[:700], row["id"]))
        else:
            conn.execute(
                "INSERT INTO ghl_object_links (org_id, object_kind, local_id, "
                "remote_record_id, synced_at, error) VALUES (?, ?, ?, ?, ?, ?)",
                (org_id, KIND, contact_id, workflow, now_str(), error[:700]))


def enroll(org_id, contact_id):
    """Add one contact to the client's follow-up workflow. Never raises.

    Returns ``{ok, skipped, error}``; ``skipped`` says why nothing was sent.
    """
    if not ready(org_id):
        return {"ok": False, "skipped": "follow-up is not set up", "error": ""}
    workflow = workflow_id(org_id)
    contact = contacts_service.get_contact(contact_id, org_id)
    if not contact:
        return {"ok": False, "skipped": "contact not found", "error": ""}
    link = _link(org_id, contact_id)
    if link and link.get("remote_record_id") == workflow and not link.get("error"):
        return {"ok": True, "skipped": "already started", "error": ""}
    try:
        remote = client_crm.ensure_remote_contact(org_id, contact)
        client_crm.api(
            "POST", "/contacts/%s/workflow/%s" % (
                client_crm.safe_id(remote, "contact"),
                client_crm.safe_id(workflow, "workflow")),
            org_id, {}, needs=WRITE_SCOPE)
    except (client_crm.CrmError, LookupError) as exc:
        message = str(exc)
        LOGGER.warning("lead follow-up failed for org %s contact %s: %s",
                       org_id, contact_id, message)
        try:
            _save(org_id, contact_id, workflow, message)
        except Exception:
            pass
        return {"ok": False, "skipped": "", "error": message}
    _save(org_id, contact_id, workflow, "")
    return {"ok": True, "skipped": "", "error": ""}


def enroll_async(org_id, contact_id):
    """Start the follow-up without holding up whoever captured the lead."""
    try:
        if not ready(org_id):
            return None
    except Exception:
        return None
    thread = threading.Thread(target=enroll, args=(org_id, contact_id),
                              name="lead-followup", daemon=True)
    thread.start()
    return thread


def for_new_contact(org_id, contact):
    """Called by ``contacts.create_contact``: only a captured lead starts a follow-up."""
    if (contact or {}).get("source") in LEAD_SOURCES:
        return enroll_async(org_id, contact["id"])
    return None


def recent(org_id, limit=5):
    """The latest follow-ups for the agency's client page, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT l.local_id, l.synced_at, l.error, c.name, c.email, c.phone "
            "FROM ghl_object_links l LEFT JOIN contacts c ON c.id = l.local_id "
            "AND c.org_id = l.org_id WHERE l.org_id = ? AND l.object_kind = ? "
            "ORDER BY l.synced_at DESC, l.id DESC LIMIT ?",
            (org_id, KIND, max(1, int(limit)))).fetchall()
    return [{"contact_id": row["local_id"],
             "who": row["name"] or row["email"] or row["phone"] or "A lead",
             "when": row["synced_at"] or "", "error": row["error"] or ""}
            for row in rows]


def check(org_id):
    """One line for the agency's Test connection button."""
    chosen = workflow_id(org_id)
    try:
        found = workflows(org_id)
    except client_crm.CrmError as exc:
        if not chosen:
            return {"ok": True, "output": "Follow-up: no workflow chosen."}
        return {"ok": False, "output": "Follow-up will not work yet. %s" % exc}
    if not chosen:
        return {"ok": True, "output": "Follow-up: no workflow chosen."}
    match = [item for item in found if item["id"] == chosen]
    if not match:
        return {"ok": False, "output": "Follow-up: the chosen workflow is no longer in "
                "this sub-account. Pick another."}
    if not match[0]["published"]:
        return {"ok": False, "output": "Follow-up: the workflow \u201c%s\u201d is a draft, so "
                "it will not run. Publish it in the sub-account." % match[0]["name"]}
    if actions.is_dry_run():
        return {"ok": True, "output": "Follow-up: \u201c%s\u201d is chosen, but live actions "
                "are off, so no lead is added to it." % match[0]["name"]}
    return {"ok": True, "output": "Follow-up: new leads start \u201c%s\u201d."
            % match[0]["name"]}
