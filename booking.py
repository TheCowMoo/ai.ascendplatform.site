"""Appointment booking through the website chatbot.

The agency picks one calendar per client (``GHL_CLIENT_BOOKING_CALENDAR_ID``) in the
client's own sub-account. The chatbot is then shown that calendar's open times and may
ask the server to book one. The model never books anything itself:

* It only sees times the calendar reported as free (``prompt_block``).
* It asks by ending its reply with a ``BOOK_APPOINTMENT:`` line (``extract``).
* The server re-reads the calendar, checks the time is still free, finds or creates the
  contact and creates the appointment (``book``). The visitor's confirmation sentence is
  written here, so the chatbot cannot claim a booking that did not happen.

A booking writes to a real calendar for a member of the public, so it needs live actions
switched on. One conversation books at most one appointment.
"""

import datetime
import json
import logging
import re
import threading
import time

import actions
import client_crm
import contacts as contacts_service
import settings
from db import get_connection, now_str

LOGGER = logging.getLogger(__name__)
MARKER = "BOOK_APPOINTMENT"
READ_SCOPE = "calendars.readonly"
WRITE_SCOPE = "calendars/events.write"
DAYS_AHEAD = 7
MAX_DAYS_SHOWN = 5
MAX_PER_DAY = 8
CACHE_SECONDS = 180
_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
_cache = {}
_lock = threading.Lock()

FAILED = ("Sorry, I could not book that just now. Please try again in a moment, or "
          "contact us directly.")


def calendar_id(org_id):
    return (settings.get("GHL_CLIENT_BOOKING_CALENDAR_ID", org_id=org_id) or "").strip()


def ready(org_id):
    """Connected, a calendar chosen, and live actions on."""
    return bool(client_crm.ready(org_id) and calendar_id(org_id)
                and not actions.is_dry_run())


def calendars(org_id):
    """The sub-account's calendars: ``[{id, name, active}]``, active first."""
    body = client_crm.api("GET", "/calendars/", org_id,
                          query={"locationId": client_crm.location(org_id)},
                          needs=READ_SCOPE)
    out = []
    for row in body.get("calendars") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        out.append({"id": str(row["id"]), "name": str(row.get("name") or "Untitled"),
                    "active": row.get("isActive", True) is not False})
    out.sort(key=lambda item: (not item["active"], item["name"].lower()))
    return out


# ---------------------------------------------------------------------------
# Open times
# ---------------------------------------------------------------------------
def _parse(value):
    """An aware datetime from the calendar's ISO string, or None."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return when if when.tzinfo is not None else None


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def forget(org_id=None):
    with _lock:
        if org_id is None:
            _cache.clear()
        else:
            _cache.pop(org_id, None)


def open_slots(org_id, fresh=False):
    """Free start times for the next week, as the calendar's own ISO strings, soonest
    first. Cached for a few minutes: the chatbot reads this on every visitor message."""
    calendar = calendar_id(org_id)
    key = (calendar, (settings.get("SOCIAL_TIMEZONE", org_id=org_id) or "").strip())
    if not fresh:
        with _lock:
            hit = _cache.get(org_id)
        if hit and hit[0] > time.time() and hit[1] == key:
            return list(hit[2])
    start = _now()
    end = start + datetime.timedelta(days=DAYS_AHEAD)
    body = client_crm.api(
        "GET", "/calendars/%s/free-slots" % client_crm.safe_id(calendar, "calendar"),
        org_id, query={"startDate": int(start.timestamp() * 1000),
                       "endDate": int(end.timestamp() * 1000),
                       "timezone": key[1]}, needs=READ_SCOPE)
    slots = []
    for day, value in (body or {}).items():
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(day)) or not isinstance(value, dict):
            continue
        for slot in value.get("slots") or []:
            when = _parse(slot)
            if when is not None and when > start:
                slots.append((when, str(slot)))
    slots.sort(key=lambda pair: pair[0])
    out = [text for _when, text in slots]
    with _lock:
        _cache[org_id] = (time.time() + CACHE_SECONDS, key, out)
    return list(out)


def _hour(when):
    hour = when.hour % 12 or 12
    return "%d:%02d %s" % (hour, when.minute, "AM" if when.hour < 12 else "PM")


def describe(slot):
    """``Tuesday 5 January at 10:00 AM``, in the calendar's own time."""
    when = _parse(slot)
    if when is None:
        return str(slot)
    return "%s %d %s at %s" % (when.strftime("%A"), when.day, when.strftime("%B"),
                               _hour(when))


def _shown(slots):
    """A short spread of times: a few per day over the next few days."""
    days = {}
    for slot in slots:
        when = _parse(slot)
        key = when.date()
        if key not in days and len(days) >= MAX_DAYS_SHOWN:
            continue
        bucket = days.setdefault(key, [])
        if len(bucket) < MAX_PER_DAY:
            bucket.append(slot)
    return days


def prompt_block(org_id):
    """What the chatbot is told about booking, or ``""`` when it cannot book."""
    if not ready(org_id):
        return ""
    try:
        slots = open_slots(org_id)
    except (client_crm.CrmError, LookupError) as exc:
        LOGGER.warning("booking: open times unavailable for org %s: %s", org_id, exc)
        return ""
    if not slots:
        return ("\n\nBooking: there are no open appointment times in the next week. If "
                "the visitor asks to book, say so and suggest they contact the business.")
    lines = []
    for day, items in _shown(slots).items():
        lines.append("%s %d %s:" % (day.strftime("%A"), day.day, day.strftime("%B")))
        for slot in items:
            lines.append("  %s = %s" % (_hour(_parse(slot)), slot))
    return (
        "\n\nBooking appointments:\n"
        "You can book an appointment for the visitor. These are the only open times. "
        "Each line is a time the visitor sees, then the exact value to book it with:\n"
        + "\n".join(lines) +
        "\n\nRules for booking:\n"
        "- Offer only times from this list, and never invent or adjust one.\n"
        "- To book you need the visitor's full name, their email address, and one time "
        "from the list that they agreed to. Ask for whatever is missing. A phone number "
        "is optional.\n"
        "- When you have all of it, reply with this one line and nothing else:\n"
        "%s: {\"start\": \"<exact value from the list>\", \"name\": \"<full name>\", "
        "\"email\": \"<email>\", \"phone\": \"<phone or empty>\"}\n"
        "- Never tell the visitor an appointment is booked. The system confirms it."
        % MARKER)


def _json_object(text):
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                try:
                    found = json.loads(text[start:index + 1])
                except ValueError:
                    return None
                return found if isinstance(found, dict) else None
    return None


def extract(reply):
    """``(request, text)``: the booking the model asked for, and its reply without the
    marker line. ``request`` is None when the reply asks for no booking."""
    request = None
    kept = []
    for line in (reply or "").split("\n"):
        if MARKER in line:
            found = _json_object(line[line.find(MARKER) + len(MARKER):])
            if found is not None:
                request = found
            continue
        kept.append(line)
    return request, "\n".join(kept).strip()


# ---------------------------------------------------------------------------
# Booking
# ---------------------------------------------------------------------------
def _existing(org_id, conversation_id):
    if not conversation_id:
        return None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM appointments WHERE org_id = ? AND conversation_id = ? "
            "AND status = 'booked' ORDER BY id DESC LIMIT 1",
            (org_id, conversation_id)).fetchone()
    return dict(row) if row else None


def _contact_for(org_id, name, email, phone):
    """The existing contact with this email, or a new chatbot lead."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM contacts WHERE org_id = ? AND lower(email) = ? "
            "ORDER BY id ASC LIMIT 1", (org_id, email.lower())).fetchone()
    if row:
        contact = contacts_service.get_contact(row["id"], org_id)
        updates = {}
        if phone and not contact.get("phone"):
            updates["phone"] = phone
        if name and not contact.get("name"):
            updates["name"] = name
        if updates:
            contact = contacts_service.update_contact(contact["id"], org_id, updates)
        return contact, False
    contact = contacts_service.create_contact(
        {"name": name, "email": email, "phone": phone,
         "notes": "Booked an appointment through the website chatbot."},
        org_id, source="widget")
    return contact, True


def _options(slots, limit=3):
    picked = [describe(slot) for slot in slots[:limit]]
    if not picked:
        return ""
    if len(picked) == 1:
        return picked[0]
    return ", ".join(picked[:-1]) + " or " + picked[-1]


def book(org_id, bot, conversation_id, request):
    """Book what the chatbot asked for. Returns ``(booked, sentence for the visitor)``.

    Never raises: a visitor always gets a sentence they can act on.
    """
    if not ready(org_id):
        return False, FAILED
    request = request if isinstance(request, dict) else {}
    name = str(request.get("name") or "").strip()[:200]
    email = str(request.get("email") or "").strip()[:200]
    phone = str(request.get("phone") or "").strip()[:60]
    wanted = _parse(request.get("start"))
    if not name or not _EMAIL.match(email):
        return False, ("To book that I need your full name and a valid email address. "
                       "Could you share them?")
    already = _existing(org_id, conversation_id)
    if already:
        return False, ("You already have an appointment booked for %s. To change it, "
                       "please contact us directly." % describe(already["start_time"]))
    try:
        slots = open_slots(org_id, fresh=True)
    except (client_crm.CrmError, LookupError) as exc:
        LOGGER.warning("booking: calendar unavailable for org %s: %s", org_id, exc)
        return False, FAILED
    match = [slot for slot in slots if wanted is not None and _parse(slot) == wanted]
    if not match:
        choices = _options(slots)
        if not choices:
            return False, ("Sorry, there are no open times left this week. Please "
                           "contact us directly and we will find a time.")
        return False, ("Sorry, that time is no longer open. I can offer %s. Which "
                       "would you like?" % choices)
    slot = match[0]
    calendar = calendar_id(org_id)
    contact = None
    try:
        contact, created = _contact_for(org_id, name, email, phone)
        remote_contact = client_crm.ensure_remote_contact(org_id, contact)
        body = client_crm.api("POST", "/calendars/events/appointments", org_id, {
            "calendarId": calendar,
            "locationId": client_crm.location(org_id),
            "contactId": remote_contact,
            "startTime": slot,
            "title": ("%s - booked by the website chatbot" % name)[:200],
        }, needs=WRITE_SCOPE)
    except (client_crm.CrmError, contacts_service.ContactError, LookupError) as exc:
        LOGGER.warning("booking failed for org %s: %s", org_id, exc)
        forget(org_id)
        return False, FAILED
    forget(org_id)
    remote_id = str((body or {}).get("id") or "")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO appointments (org_id, contact_id, bot_id, conversation_id, "
            "calendar_id, remote_id, start_time, name, email, phone, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?)",
            (org_id, contact["id"], str((bot or {}).get("id") or ""),
             str(conversation_id or "")[:128], calendar, remote_id[:100], slot, name,
             email, phone, now_str()))
    try:
        import notifications

        notifications.notify_lead_async(
            org_id, {"name": "your chatbot (appointment booked for %s)" % describe(slot)},
            contact_id=contact["id"])
    except Exception:
        pass          # the booking stands even when the notice cannot be sent
    return True, "You're booked for %s. We look forward to seeing you." % describe(slot)


def upcoming(org_id, limit=50):
    """Appointments the chatbot booked, soonest first, for the client's page."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, contact_id, start_time, name, email, phone, status, created_at "
            "FROM appointments WHERE org_id = ? ORDER BY id DESC LIMIT ?",
            (org_id, max(1, int(limit)))).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        when = _parse(item["start_time"])
        item["when"] = describe(item["start_time"])
        item["past"] = bool(when and when < _now())
        out.append(item)
    out.sort(key=lambda item: (item["past"], item["start_time"]))
    return out


def check(org_id):
    """One line for the agency's Test connection button."""
    chosen = calendar_id(org_id)
    try:
        found = calendars(org_id)
    except client_crm.CrmError as exc:
        if not chosen:
            return {"ok": True, "output": "Booking: no calendar chosen."}
        return {"ok": False, "output": "Booking will not work yet. %s" % exc}
    if not chosen:
        return {"ok": True, "output": "Booking: no calendar chosen."}
    match = [item for item in found if item["id"] == chosen]
    if not match:
        return {"ok": False, "output": "Booking: the chosen calendar is no longer in this "
                "sub-account. Pick another."}
    try:
        slots = open_slots_for_check(org_id)
    except (client_crm.CrmError, LookupError) as exc:
        return {"ok": False, "output": "Booking will not work yet. %s" % exc}
    if actions.is_dry_run():
        return {"ok": True, "output": "Booking: \u201c%s\u201d is chosen, but live actions "
                "are off, so the chatbot will not offer times." % match[0]["name"]}
    return {"ok": True, "output": "Booking: the chatbot offers \u201c%s\u201d, with %d open "
            "time(s) in the next week." % (match[0]["name"], len(slots))}


def open_slots_for_check(org_id):
    return open_slots(org_id, fresh=True)
