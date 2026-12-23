"""Customer messages: read and answer texts and WhatsApp inside the client's workspace.

The conversations live in the client's own sub-account. Nothing is copied here: the page
reads the list and one thread live, and a reply is sent through the same sub-account, so
it comes from the number the customer already knows.

* Reading needs ``conversations.readonly`` and ``conversations/message.readonly``;
  sending needs ``conversations/message.write``.
* A text costs money and reaches a member of the public, so the route that sends also
  needs live actions and records the click as an approval.
* ``GHL_CLIENT_MESSAGES_ENABLED`` turns the whole page off for one client.
"""

import datetime
import re

import client_crm
import contacts as contacts_service
import platform_mail
import settings

READ_SCOPES = "conversations.readonly and conversations/message.readonly"
WRITE_SCOPE = "conversations/message.write"
MAX_TEXT = 1600
# What a person can send from here: the page's name for it, then the API's type.
CHANNELS = {"sms": ("Text message", "SMS"), "whatsapp": ("WhatsApp", "WhatsApp")}
_LABELS = {
    "TYPE_SMS": "Text message", "TYPE_CUSTOM_SMS": "Text message",
    "TYPE_CUSTOM_PROVIDER_SMS": "Text message", "TYPE_CAMPAIGN_SMS": "Text message",
    "TYPE_CAMPAIGN_MANUAL_SMS": "Text message", "TYPE_RCS": "Text message",
    "TYPE_WHATSAPP": "WhatsApp", "TYPE_EMAIL": "Email", "TYPE_CUSTOM_EMAIL": "Email",
    "TYPE_CUSTOM_PROVIDER_EMAIL": "Email", "TYPE_CAMPAIGN_EMAIL": "Email",
    "TYPE_CALL": "Call", "TYPE_CUSTOM_CALL": "Call", "TYPE_IVR_CALL": "Call",
    "TYPE_CAMPAIGN_CALL": "Call", "TYPE_CAMPAIGN_VOICEMAIL": "Voicemail",
    "TYPE_FACEBOOK": "Facebook", "TYPE_INSTAGRAM": "Instagram", "TYPE_GMB": "Google",
    "TYPE_LIVE_CHAT": "Website chat", "TYPE_WEBCHAT": "Website chat",
    "TYPE_TIKTOK": "TikTok", "TYPE_REVIEW": "Review",
}
_CHANNEL_OF = {"TYPE_WHATSAPP": "whatsapp"}
# Bookkeeping rows in a thread (a contact was created, a note was left) are not messages.
_HIDDEN = re.compile(r"^TYPE_(ACTIVITY_|INTERNAL_COMMENT|LIVE_CHAT_INFO|FACEBOOK_INFO)")


def enabled(org_id):
    return bool(client_crm.ready(org_id)
                and settings.get_bool("GHL_CLIENT_MESSAGES_ENABLED", True, org_id=org_id))


def _require(org_id):
    if not enabled(org_id):
        raise client_crm.CrmError(client_crm.NOT_CONNECTED)


def _when(value):
    """An ISO UTC time from the API's milliseconds or ISO string."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)) or re.match(r"^\d{10,}$", str(value)):
        seconds = float(value)
        if seconds > 1e11:
            seconds /= 1000.0
        return datetime.datetime.fromtimestamp(
            seconds, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


def _label(kind):
    return _LABELS.get(str(kind or ""), "Message")


def _who(row):
    return str(row.get("fullName") or row.get("contactName") or row.get("phone")
               or row.get("email") or "Unknown")


def _clip(text, limit=160):
    text = " ".join(platform_mail._plain_text(str(text or "")).split())
    return text[:limit] + ("\u2026" if len(text) > limit else "")


def conversations(org_id, query="", limit=30):
    """The latest conversations, newest first."""
    _require(org_id)
    body = client_crm.api("GET", "/conversations/search", org_id, query={
        "locationId": client_crm.location(org_id),
        "limit": max(1, min(int(limit), 50)),
        "sortBy": "last_message_date", "sort": "desc",
        "query": str(query or "").strip()[:80],
    }, needs=READ_SCOPES)
    out = []
    for row in body.get("conversations") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        kind = str(row.get("lastMessageType") or "")
        out.append({
            "id": str(row["id"]), "name": _who(row),
            "phone": str(row.get("phone") or ""), "email": str(row.get("email") or ""),
            "last": _clip(row.get("lastMessageBody")), "channel": _label(kind),
            "unread": int(row.get("unreadCount") or 0),
            "inbound": str(row.get("lastMessageDirection") or "") == "inbound",
            "when": _when(row.get("lastMessageDate") or row.get("dateUpdated")),
        })
    return out


def _conversation(org_id, conversation_id):
    conversation_id = client_crm.safe_id(conversation_id, "conversation")
    try:
        body = client_crm.api("GET", "/conversations/%s" % conversation_id, org_id,
                              needs=READ_SCOPES)
    except client_crm.CrmError as exc:
        if re.search(r"\((400|404|422)\)", str(exc)):
            raise LookupError("That conversation was not found.")
        raise
    row = body.get("conversation") if isinstance(body.get("conversation"), dict) else body
    # The token only reaches its own sub-account, but the page must not depend on that.
    if str(row.get("locationId") or "") != client_crm.location(org_id):
        raise LookupError("That conversation was not found.")
    return row


def thread(org_id, conversation_id, limit=60):
    """One conversation: who it is with and its messages, oldest first."""
    _require(org_id)
    row = _conversation(org_id, conversation_id)
    body = client_crm.api("GET", "/conversations/%s/messages" % row["id"], org_id,
                          query={"limit": max(1, min(int(limit), 100))},
                          needs=READ_SCOPES)
    holder = body.get("messages")
    raw = holder.get("messages") if isinstance(holder, dict) else holder
    messages = []
    last_channel = ""
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("messageType") or "")
        if _HIDDEN.match(kind):
            continue
        text = platform_mail._plain_text(str(item.get("body") or "")).strip()
        attachments = [str(url) for url in (item.get("attachments") or [])
                       if str(url).startswith("https://")]
        if not text and not attachments:
            continue
        messages.append({
            "id": str(item.get("id") or ""), "body": text[:5000],
            "inbound": str(item.get("direction") or "") == "inbound",
            "channel": _label(kind), "when": _when(item.get("dateAdded")),
            "status": str(item.get("status") or ""), "attachments": attachments[:6],
            "_kind": kind,
        })
    messages.sort(key=lambda message: message["when"])
    for message in messages:
        kind = message.pop("_kind")
        if kind in _LABELS and _LABELS[kind] in ("Text message", "WhatsApp"):
            last_channel = _CHANNEL_OF.get(kind, "sms")
    return {
        "conversation": {
            "id": str(row["id"]), "name": _who(row), "phone": str(row.get("phone") or ""),
            "email": str(row.get("email") or ""),
            # Answer on the channel the customer last used; a text is the fallback.
            "reply_channel": last_channel or "sms",
        },
        "messages": messages,
    }


def _text(value):
    text = str(value or "").strip()
    if not text:
        raise client_crm.CrmError("Write a message first.")
    if len(text) > MAX_TEXT:
        raise client_crm.CrmError("That message is too long. Keep it under %d characters."
                                  % MAX_TEXT)
    return text


def _channel(value):
    key = str(value or "sms").strip().lower()
    if key not in CHANNELS:
        raise client_crm.CrmError("Choose a text message or WhatsApp.")
    return key


def _send(org_id, remote_contact, channel, text):
    body = client_crm.api("POST", "/conversations/messages", org_id, {
        "type": CHANNELS[channel][1], "contactId": remote_contact, "message": text,
    }, needs=WRITE_SCOPE)
    return {"conversation_id": str(body.get("conversationId") or ""),
            "message_id": str(body.get("messageId") or "")}


def reply(org_id, conversation_id, channel, text):
    """Answer in an existing conversation."""
    _require(org_id)
    text, channel = _text(text), _channel(channel)
    row = _conversation(org_id, conversation_id)
    contact = str(row.get("contactId") or "")
    if not contact:
        raise client_crm.CrmError("This conversation has no contact to reply to.")
    return _send(org_id, contact, channel, text)


def send_to_contact(org_id, contact_id, channel, text):
    """Start a conversation with one of the client's own contacts."""
    _require(org_id)
    text, channel = _text(text), _channel(channel)
    contact = contacts_service.get_contact(contact_id, org_id)
    if not contact:
        raise LookupError("That person was not found.")
    if not str(contact.get("phone") or "").strip():
        raise client_crm.CrmError("This person has no phone number yet. Add one first.")
    remote = client_crm.ensure_remote_contact(org_id, contact)
    return _send(org_id, remote, channel, text)


def check(org_id):
    """One line for the agency's Test connection button."""
    if not settings.get_bool("GHL_CLIENT_MESSAGES_ENABLED", True, org_id=org_id):
        return {"ok": True, "output": "Messages: switched off for this client."}
    try:
        found = conversations(org_id, limit=1)
    except client_crm.CrmError as exc:
        return {"ok": False, "output": "Messages will not work yet. %s" % exc}
    return {"ok": True, "output": "Messages: the client can read %s."
            % ("their conversations" if found else "conversations (none yet)")}
