"""Contacts: the mini CRM behind a captured lead.

A lead is written here first and synchronised to GoHighLevel afterwards, never the other
way round - a form submission must not fail because a CRM provider is down.
"""

import json

from db import get_connection, now_str

STATUSES = ("new", "contacted", "qualified", "customer", "archived")
SOURCES = ("form", "widget", "webhook", "manual", "ghl")
TEXT_FIELDS = ("name", "email", "phone", "source", "status", "notes",
               "ghl_contact_id", "ghl_synced_at", "ghl_remote_updated_at", "ghl_error")


class ContactError(ValueError):
    pass


def contact_out(row):
    if not row:
        return None
    out = dict(row)
    raw = out.get("tags") or "[]"
    try:
        out["tags"] = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except (TypeError, ValueError):
        out["tags"] = []
    raw = out.get("custom_fields") or "{}"
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        out["custom_fields"] = parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        out["custom_fields"] = {}
    raw = out.get("ghl_snapshot") or "{}"
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        out["ghl_snapshot"] = parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        out["ghl_snapshot"] = {}
    return out


def public_contact(contact):
    """A contact safe for the console: mirror bookkeeping is not user-facing."""
    if not contact:
        return contact
    out = dict(contact)
    for key in ("ghl_contact_id", "ghl_synced_at", "ghl_remote_updated_at",
                "ghl_snapshot", "ghl_error"):
        out.pop(key, None)
    return out


def create_contact(data, org_id, source=None, fire_event=True):
    """Insert a contact. ``email`` is the only thing that has to be there.

    ``fire_event=False`` is for a contact imported from the mirror: it is not a new
    lead in this workspace, so a ``contact.created`` automation must not fire for it.
    """
    data = data or {}
    email = (data.get("email") or "").strip().lower()
    if not email and not (data.get("name") or "").strip():
        raise ContactError("A contact needs at least a name or an email.")
    status = (data.get("status") or "new").strip().lower()
    if status not in STATUSES:
        raise ContactError("Unknown status: %s" % status)
    src = (source or data.get("source") or "manual").strip().lower()
    if src not in SOURCES:
        src = "manual"
    tags = data.get("tags")
    if isinstance(tags, str):
        tags = [part.strip() for part in tags.split(",") if part.strip()]
    with get_connection() as conn:
        custom = data.get("custom_fields")
        if isinstance(custom, str):
            try:
                custom = json.loads(custom or "{}")
            except ValueError:
                custom = {}
        cur = conn.execute(
            "INSERT INTO contacts (org_id, name, email, phone, source, status, tags, notes, "
            "custom_fields, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (org_id, (data.get("name") or "").strip()[:200], email[:200],
             (data.get("phone") or "").strip()[:60], src, status, json.dumps(tags or []),
             (data.get("notes") or "")[:4000], json.dumps(custom or {}),
             now_str(), now_str()),
        )
        row = conn.execute("SELECT * FROM contacts WHERE id = ?", (cur.lastrowid,)).fetchone()
    item = contact_out(row)
    # The event fires *after* the row exists, and cannot fail the capture: a broken
    # automation must never lose a lead.
    if fire_event:
        try:
            import automations

            automations.start_for_event(org_id, "contact.created",
                                        context={"contact.id": item["id"]})
        except Exception:
            pass
        # A captured lead also starts the client's follow-up workflow, when the agency
        # chose one. Queued on a thread: it can neither fail nor slow the capture.
        try:
            import lead_followup

            lead_followup.for_new_contact(org_id, item)
        except Exception:
            pass
    return item


def list_all_contacts(org_id):
    """Every contact for a mirror run. The console list stays capped; this is the sync."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM contacts WHERE org_id = ? ORDER BY id ASC", (org_id,)
        ).fetchall()
    return [contact_out(row) for row in rows]


def list_contacts(org_id, status=None, limit=200):
    query = "SELECT * FROM contacts WHERE org_id = ?"
    params = [org_id]
    if status:
        query += " AND status = ?"
        params.append(status)
    with get_connection() as conn:
        rows = conn.execute(query + " ORDER BY id DESC LIMIT %d" % max(1, int(limit)),
                            tuple(params)).fetchall()
    return [contact_out(row) for row in rows]


def get_contact(contact_id, org_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM contacts WHERE id = ? AND org_id = ?",
                           (contact_id, org_id)).fetchone()
    return contact_out(row)


def update_contact(contact_id, org_id, data):
    if not get_contact(contact_id, org_id):
        return None
    sets, values = [], []
    for field in TEXT_FIELDS:
        if field in (data or {}):
            value = data.get(field)
            sets.append("%s = ?" % field)
            values.append(value.strip() if isinstance(value, str) else (value or ""))
    if "tags" in (data or {}):
        raw = data.get("tags")
        if isinstance(raw, str):
            raw = [part.strip() for part in raw.split(",") if part.strip()]
        sets.append("tags = ?")
        values.append(json.dumps(raw or []))
    if "custom_fields" in (data or {}):
        raw = data.get("custom_fields")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw or "{}")
            except ValueError:
                raw = {}
        sets.append("custom_fields = ?")
        values.append(json.dumps(raw or {}))
    if not sets:
        return get_contact(contact_id, org_id)
    sets.append("updated_at = ?")
    values.append(now_str())
    values.extend([contact_id, org_id])
    with get_connection() as conn:
        conn.execute("UPDATE contacts SET %s WHERE id = ? AND org_id = ?" % ", ".join(sets),
                     tuple(values))
    return get_contact(contact_id, org_id)
