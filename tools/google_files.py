"""The client's Google Drive and Google Photos picks, for the team.

Agents never browse a Google account. They see only what a person already picked in
Google's own picker on the Media page: files that are in Media now, plus the
requester's own picks that are still waiting. Importing one is a side effect, so it goes
through the approval gate with the alt text and description in view, and hands back the
same URL and HTML as ``list_media``.
"""

import actions
import google_files
import media_library

from . import access, register
from .library import _line

LIST_LIMIT = 30


def _media_line(media_id, org_id):
    row = media_library.get_media(media_id, org_id)
    return _line(media_library.out(row, media_library.public_base())) if row else ""


def _waiting_lines(ctx, service):
    """The requester's own picks; a job nobody asked for has none."""
    if not ctx["requester_id"]:
        return []
    lines = []
    for item in google_files.items(ctx["org_id"], ctx["requester_id"], service)[:LIST_LIMIT]:
        out = google_files.item_out(item)
        lines.append("file_id %d: %s (%s)%s — suggested alt: %s — suggested description: %s"
                     % (out["id"], out["name"], out["kind"] or "unsupported",
                        " — cannot be added: " + out["blocked"] if out["blocked"] else "",
                        out["alt_text"] or "none, look at the name and ask",
                        out["description"]))
    return lines


def _pick_first(service):
    return ("No %s files are waiting. Ask the user to open Media, choose Import from %s "
            "and pick the files first."
            % ((google_files.SERVICES[service]["label"],) * 2))


def _build_list(emit, job_id=None):
    async def list_google_drive_files() -> str:
        """List the Google Drive files the user picked for this client."""
        ctx = access.context(job_id)
        if ctx["org_id"] is None:
            return "Pick a client in the workspace switcher first."
        lines = []
        saved = google_files.imported(ctx["org_id"], google_files.DRIVE)[:LIST_LIMIT]
        if saved:
            lines.append("Already in Media:")
            lines += [_media_line(item["saved_id"], ctx["org_id"]) for item in saved]
        waiting = _waiting_lines(ctx, google_files.DRIVE)
        if waiting:
            lines.append("Picked but not in Media yet (use import_from_google_drive):")
            lines += waiting
        if emit:
            emit("tool", "tool_result", "list_google_drive_files: %d in Media, %d waiting"
                 % (len(saved), len(waiting)))
        return "\n".join(lines) or _pick_first(google_files.DRIVE)

    return list_google_drive_files


def _import(service, tool, file_id, alt_text, description, emit, job_id):
    label = google_files.SERVICES[service]["label"]
    ctx, error = access.manage_context(job_id, "add files from %s" % label)
    if error:
        return error
    org_id, user_id = ctx["org_id"], ctx["requester_id"]
    if not user_id:
        return "Only the person who picked the files in %s can add them." % label
    if not file_id:
        return "\n".join(_waiting_lines(ctx, service)) or _pick_first(service)
    approval_id, result = None, ""
    try:
        item = google_files.get_item(org_id, user_id, int(file_id), service)
        if item["saved_id"]:
            return "Already in Media:\n" + _media_line(item["saved_id"], org_id)
        blocked = google_files.blocked_reason(item)
        if blocked:
            return "Could not add %s: %s" % (item["name"], blocked)
        alt = media_library._clean_text(alt_text, "Alt text", media_library.MAX_ALT)
        desc = media_library._clean_text(description, "Description",
                                         media_library.MAX_DESCRIPTION)
        decision = actions.gate(
            tool, "Add %s from %s to Media. Alt text: %s. Description: %s"
            % (item["name"] or "a file", label, alt, desc),
            {"file_id": item["id"], "alt_text": alt, "description": desc}, job_id, emit)
        approval_id = decision.get("approval_id")
        if not decision["allowed"]:
            return "Not added to Media: %s" % decision["reason"]
        if decision["dry_run"]:
            return ("[dry-run] would add %s from %s to Media. Nothing was downloaded, so "
                    "there is no URL yet. The user can add it themselves in Media."
                    % (item["name"] or "the file", label))
        media = google_files.import_item(org_id, user_id, item["id"], alt, desc, service)
        result = "Added to Media:\n" + _media_line(media["id"], org_id)
    except (google_files.GoogleFilesError, media_library.MediaError) as exc:
        result = "Could not add the file from %s: %s" % (label, exc)
    if approval_id:
        actions.set_result(approval_id, result)
    if emit:
        emit("media", "tool_result", result.split("\n")[0])
    return result


def _build_import_drive(emit, job_id=None):
    async def import_from_google_drive(file_id: int = 0, alt_text: str = "",
                                       description: str = "") -> str:
        """Add one picked Google Drive file to this client's Media."""
        return _import(google_files.DRIVE, "import_from_google_drive", file_id, alt_text,
                       description, emit, job_id)

    return import_from_google_drive


def _build_import_photos(emit, job_id=None):
    async def import_from_google_photos(file_id: int = 0, alt_text: str = "",
                                        description: str = "") -> str:
        """Add one picked Google Photos item to this client's Media."""
        return _import(google_files.PHOTOS, "import_from_google_photos", file_id, alt_text,
                       description, emit, job_id)

    return import_from_google_photos


register(
    "list_google_drive_files",
    "List the Google Drive files the user picked for this client: those already in Media "
    "(with URL and HTML) and those waiting. Other Drive files are never visible.",
    _build_list,
)
register(
    "import_from_google_drive",
    "Add one picked Google Drive file to Media and return its URL and HTML. Needs the "
    "file_id from list_google_drive_files, alt text and a description. Docs, Sheets and "
    "Slides become PDFs. Asks for approval.",
    _build_import_drive,
)
register(
    "import_from_google_photos",
    "Add one picked Google Photos item to Media and return its URL and HTML. Call it "
    "without a file_id to list the picked items, then with file_id, alt text and a "
    "description. Asks for approval.",
    _build_import_photos,
)
