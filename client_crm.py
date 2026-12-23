"""Shared plumbing for features that use a client's own GoHighLevel sub-account.

Follow-up workflows, chatbot booking, customer messages, reviews and ad results all
make the same three moves: check the client is connected, call the API with the
client's own token, and turn a provider failure into a sentence the reader can act on.
The credentials and transport stay in ``platform_mail``; nothing here ever falls back
to the platform's own sub-account.

A client never sees the provider's name: ``public_error`` replaces provider detail with
one plain sentence unless the reader is the agency.
"""

import re
import urllib.parse

import contacts as contacts_service
import platform_mail

NOT_CONNECTED = ("This is not connected for this business yet. An Ascend specialist can "
                 "connect it.")
PUBLIC_FAILURE = ("The service did not accept this. An Ascend specialist can see the "
                  "details.")
_ID = re.compile(r"^[A-Za-z0-9_\-]{4,80}$")


class CrmError(Exception):
    """A problem phrased for the person who can fix it."""


def ready(org_id):
    """True when this client has their own token and location saved."""
    return bool(org_id is not None and platform_mail.client_configured(org_id))


def location(org_id):
    if not ready(org_id):
        raise CrmError(NOT_CONNECTED)
    return platform_mail.connection(org_id)["location"]


def safe_id(value, what="id"):
    """An id that is safe to put in a path. The API's ids are short and URL-safe."""
    text = str(value or "").strip()
    if not _ID.match(text):
        raise LookupError("That %s was not found." % what)
    return text


def api(method, path, org_id, payload=None, query=None, version=None, needs=""):
    """Call the client's sub-account. ``needs`` names the scopes, for the agency's eyes."""
    if not ready(org_id):
        raise CrmError(NOT_CONNECTED)
    if query:
        pairs = [(key, value) for key, value in query.items() if value not in (None, "")]
        if pairs:
            path += "?" + urllib.parse.urlencode(pairs)
    try:
        return platform_mail.api_call(method, path, payload=payload, org_id=org_id,
                                      version=version)
    except platform_mail.MailError as exc:
        text = str(exc)
        if needs and re.search(r"\((401|403)\)", text) and "1010" not in text:
            text += " The token may be missing the scope %s." % needs
        raise CrmError(text)


def public_error(text, owner=False):
    """What a client may read: provider failures become one plain sentence."""
    text = str(text or "")
    if owner or not text:
        return text
    if re.search(r"gohighlevel|highlevel|leadconnector|ghl|cloudflare|scope|token|"
                 r"\(\d{3}\)", text, re.I):
        return PUBLIC_FAILURE
    return text


def _split_name(name):
    parts = str(name or "").strip().split(None, 1)
    return (parts[0] if parts else ""), (parts[1] if len(parts) > 1 else "")


def ensure_remote_contact(org_id, contact):
    """The sub-account's id for a local contact, creating the contact there if needed.

    The contact mirror matches on email and phone, so a contact created here is the same
    one it updates on its next run. Only the identifying fields are sent; the mirror
    owns the rest.
    """
    existing = str(contact.get("ghl_contact_id") or "").strip()
    if existing:
        return existing
    email = str(contact.get("email") or "").strip()
    phone = str(contact.get("phone") or "").strip()
    if not (email or phone):
        raise CrmError("This person needs an email address or a phone number first.")
    first, last = _split_name(contact.get("name"))
    payload = {"locationId": location(org_id), "name": str(contact.get("name") or ""),
               "firstName": first, "lastName": last, "source": "AscendPlatform"}
    if email:
        payload["email"] = email
    if phone:
        payload["phone"] = phone
    body = api("POST", "/contacts/upsert", org_id, payload, needs="contacts.write")
    remote = body.get("contact") or body
    remote_id = str((remote or {}).get("id") or "")
    if not remote_id:
        raise CrmError("The contact was accepted but no id came back.")
    if contact.get("id"):
        contacts_service.update_contact(contact["id"], org_id,
                                        {"ghl_contact_id": remote_id})
    return remote_id
