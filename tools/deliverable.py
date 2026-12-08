"""Turn agent output into a deliverable the client can open.

Before this existed, a generated email lived only in the job transcript: the team could
write it, but nothing put it in the Emails tab, and the Operator could push HTML at a
*site* but never save a draft. That is why "create me an email" produced words in chat
and nothing else.

Ownership comes from the job row, not from the model: ``org_id`` and ``requester_id``
are read from ``jobs``, so a tool call can never write into another client's Library.
"""

import json

import deliverables as deliverables_service
from db import get_connection

from . import register

DESCRIPTION = (
    "Save a finished piece of content as a draft the user can open in the console. "
    "Call this whenever you have produced something the user asked for - an email, a "
    "blog post, a funnel step, a website page - instead of only pasting it into the "
    "chat and stopping there. "
    "kind is one of: blog, funnel, email, website, asset. "
    "title is the name it will be listed under. "
    "content is the complete document, not a description of it: for email and website "
    "that means self-contained HTML with inline CSS (email clients strip <style> and "
    "<head>), no markdown code fences and no commentary around it. "
    "summary is one sentence describing it. "
    "For a second website page, pass slug='about' (and site_id when known) so it is a "
    "sibling page, not an overwrite of the page on the canvas. "
    "It is always saved as a draft - the user decides when to publish or send. "
    "Versions to choose from: when the user asks for options, versions, variants or "
    "an A/B test, save the first one with variant='A', then each other one with "
    "variant='B' (then 'C') and variant_of=<the id the first save returned>. Make them "
    "genuinely different (angle, headline, layout or offer), not reworded copies. The "
    "client compares them side by side and keeps one. "
    "Not for social media posts: use save_social_plan, which saves them for scheduling "
    "and previews each one as it looks on Facebook, Instagram and so on."
)

READ_DESCRIPTION = (
    "Read one draft that belongs to this client, including its complete HTML content, "
    "so you can inspect or edit the actual source instead of guessing from the preview. "
    "Returns JSON with id, kind, title, status, slug, url, summary, characters, "
    "truncated and content. Use it before changing a page, and pass the same "
    "deliverable_id to save_deliverable with the complete revised content. If truncated "
    "is true, do not save a partial body; report that the draft is too large to read "
    "safely in this turn. A draft belonging to another client is reported as not found."
)


def _job_context(job_id):
    """(org_id, requester_id, read_only) for the job, so ownership and intent both come
    from the row and never from the model's wording."""
    if not job_id:
        return None, None, False
    with get_connection() as conn:
        row = conn.execute(
            "SELECT org_id, requester_id, read_only FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if not row:
        return None, None, False
    return row["org_id"], row["requester_id"], bool(row["read_only"])


def _job_requested_kind(job_id):
    """The tab kind the job's prompt asked for, or ``""``."""
    if not job_id:
        return ""
    with get_connection() as conn:
        row = conn.execute("SELECT prompt FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return deliverables_service.requested_kind(row["prompt"] if row else "")


def _artifact_images(job_id):
    """The images this job saved, as URLs the browser can actually load."""
    import os

    root = (os.environ.get("ARTIFACTS_DIR") or "artifacts").rstrip("/\\")
    folder = os.path.join(root, "images", "job-%s" % (job_id or "manual"))
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [
        "/artifacts/images/job-%s/%s" % (job_id or "manual", name)
        for name in names
        if name.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    ]


def _fill_image_placeholders(content, job_id):
    """Substitute real URLs for [INSERT IMAGE URL] markers, in order.

    Instructions alone do not stop a model leaving fill-in markers, and a draft full of
    them looks finished while shipping broken. The job has already downloaded the
    photos, so the server can finish the document itself.
    """
    import re

    images = _artifact_images(job_id)
    marker = re.compile(r"\[(?:INSERT|Insert|insert)[^\]]{0,60}(?:URL|Url|url)[^\]]{0,20}\]")
    if not images:
        # No photo to substitute. A saved email without that picture beats no email at
        # all, so drop the <img> that was waiting for it, then any marker left over.
        stripped = re.sub(
            r"<img\b[^>]*\[(?:INSERT|Insert|insert)[^\]]*\][^>]*>",
            "",
            content or "",
            flags=re.IGNORECASE,
        )
        return marker.sub("", stripped)
    counter = iter(images + images * 5)  # reuse the pool if there are more markers
    return marker.sub(lambda _match: next(counter, ""), content or "")


def _placeholders(content):
    """Image URL markers still left, i.e. the document is not publishable."""
    import re

    found = re.findall(r"\[(?:INSERT|Insert|insert)[^\]]{0,60}(?:URL|Url|url)[^\]]{0,20}\]",
                       content or "")
    return list(dict.fromkeys(found))


def _job_target(job_id):
    """The draft this job was bound to when it started, or 0."""
    if not job_id:
        return 0
    with get_connection() as conn:
        row = conn.execute(
            "SELECT deliverable_id FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    try:
        return int(row["deliverable_id"] or 0) if row else 0
    except (TypeError, ValueError):
        return 0


def _draft_from_this_job(job_id, org_id, kind, title):
    """This job's earlier draft with the same kind and title, if there is one."""
    if not job_id:
        return None
    wanted = (title or "").strip().lower()
    for item in deliverables_service.list_deliverables(kind, org_id):
        if item.get("job_id") == job_id and (item["title"] or "").strip().lower() == wanted:
            return item
    return None


def _build_save_deliverable(emit, job_id=None):
    async def save_deliverable(kind: str, title: str, content: str = "", summary: str = "",
                               deliverable_id: int = 0, slug: str = "",
                               site_id: int = 0, variant: str = "",
                               variant_of: int = 0) -> str:
        """Save content you have written as a draft the user can open in the console.

        For an additional page on the same site, pass a distinct ``slug`` (for example
        ``about``) and optionally ``site_id``. That creates a sibling page instead of
        overwriting the page currently bound to this job.
        """
        if not (content or "").strip():
            # A missing content argument used to surface as a pydantic validation error,
            # which tells the model nothing it can act on. Say it plainly instead.
            return (
                "Nothing was saved: content is required. Pass the complete document as "
                "content - self-contained HTML for an email or a website page."
            )
        content = _fill_image_placeholders(content, job_id)
        placeholders = _placeholders(content)
        if placeholders:
            # Only reachable when the job has no downloaded images to substitute: a
            # draft full of markers looks finished and ships broken.
            return (
                "Nothing was saved: content still contains %s and this job has no "
                "downloaded images. Call search_photos, then fetch_photo with a "
                "download_url, or remove that <img> entirely, then save again."
                % ", ".join(placeholders[:4])
            )
        org_id, requester, read_only = _job_context(job_id)
        if read_only:
            # The team build never grants this tool to a read-only job. This is the
            # second lock: a stale roster, a leaked markup call or a future tool path
            # still cannot replace the page a review was asked to inspect.
            message = ("This job is read-only. Do not save a report over the page; "
                       "report the findings in chat instead.")
            if emit is not None:
                emit("tool", "tool_error", "save_deliverable: " + message)
            return message
        if org_id is None:
            # A draft with no owner appears in no client's tab, so it is worse than a
            # refusal: it looks saved and is unreachable. Say so instead.
            return (
                "Nothing was saved: this job has no client attached, so the draft would "
                "belong to nobody. Pick a client in the workspace switcher, then run "
                "this again."
            )
        # The tab that started the job owns the kind. The model can describe a funnel as
        # "a website page", and saving that literally is how a draft ended up in Pages
        # instead of Funnels. The brief is in the prompt; the model's argument is not
        # allowed to overrule it.
        requested = _job_requested_kind(job_id)
        model_kind = deliverables_service.canonical_kind(kind)
        if requested and requested != model_kind and emit is not None:
            emit("system", "system",
                 "This job was started from the %s tab; saving as %s instead of %s."
                 % (deliverables_service.TABS.get(requested, "Library"),
                    requested, model_kind or "unspecified"))
        kind = requested or model_kind
        label = deliverables_service.variant_label(variant)
        if variant and not label:
            return "Nothing was saved: variant is a letter from A to D."
        try:
            variant_base = int(variant_of or 0)
        except (TypeError, ValueError):
            return "Nothing was saved: variant_of must be the id of the first version."
        if variant_base:
            return _save_variant(emit, job_id, org_id, requester, variant_base, label,
                                 title, content, summary)
        wanted_slug = ""
        raw_slug = str(slug or "").strip().strip("/")
        if raw_slug.lower().endswith(".html"):
            raw_slug = raw_slug[:-5]
        if raw_slug:
            wanted_slug = deliverables_service.slugify(raw_slug)
            if not wanted_slug:
                return "Nothing was saved: the slug must contain letters or numbers."
        page_site_id = None
        if site_id:
            try:
                page_site_id = int(site_id)
            except (TypeError, ValueError):
                return "Nothing was saved: site_id must be a number."
            import sites as sites_service
            site = sites_service.get_site(page_site_id)
            if not site or site.get("org_id") != org_id:
                return "Nothing was saved: that site does not belong to this client."
        # The draft this run must edit: the id the model named, else the one the job was
        # bound to when it started. Studio turns bind the job, so a delegated child that
        # forgets the argument still updates the page instead of saving a sibling.
        try:
            wanted = int(deliverable_id or 0)
        except (TypeError, ValueError):
            wanted = 0
        bound = _job_target(job_id)
        target = deliverables_service.get_deliverable(wanted) if wanted else None
        if target and org_id is not None and target.get("org_id") not in (None, org_id):
            target = None  # never write into another client's draft
        if target is None and bound and bound != wanted:
            target = deliverables_service.get_deliverable(bound)
            if target and target.get("org_id") not in (None, org_id):
                target = None
        # A new slug on the bound page means "add another page", not "rename the page
        # the user is looking at". Without this, asking for About in the same job that
        # created Home overwrote Home and then tried to publish it as the root again.
        if not wanted and target and wanted_slug and target.get("slug") != wanted_slug:
            target = None
        if target is not None or wanted:
            # An explicitly named draft may still change its slug.
            existing = target
        else:
            existing = _draft_from_this_job(job_id, org_id, kind, title)
            if existing and wanted_slug and existing.get("slug") != wanted_slug:
                existing = None
        try:
            if existing:
                changed = {
                    "kind": kind, "content": content,
                    # Recording the writer is what lets the canvas find an *edited*
                    # draft with ?job_id=, not only a newly created one.
                    "job_id": job_id,
                    "summary": summary or existing.get("summary") or "",
                }
                if wanted_slug:
                    changed["slug"] = wanted_slug
                if page_site_id:
                    changed["site_id"] = page_site_id
                item = deliverables_service.update_deliverable(existing["id"], changed)
                verb = "Updated"
            else:
                item = deliverables_service.create_deliverable(
                    {
                        "kind": kind,
                        "title": title,
                        "slug": wanted_slug,
                        "content": content,
                        "summary": summary,
                        "status": "draft",
                        "job_id": job_id,
                        "site_id": page_site_id,
                    },
                    org_id=org_id,
                    created_by=requester,
                )
                verb = "Saved"
        except deliverables_service.DeliverableError as exc:
            # A refused save must be visible to the model as a failure it can fix
            # (wrong kind, missing title) rather than a silent success.
            message = "Could not save: %s" % exc
            if emit is not None:
                emit("tool", "tool_error", "save_deliverable: " + message)
            return message

        if label and not item.get("variant_group"):
            item = deliverables_service.mark_first_variant(item, label)
        tab = deliverables_service.TABS.get(item["kind"], "Library")
        message = (
            "%s %s '%s' as draft #%s (%d characters). It is in the %s tab."
            % (verb, item["kind"], item["title"], item["id"], len(item["content"] or ""), tab)
        )
        if item.get("variant_label"):
            message += (" This is version %s; save the others with variant_of=%s."
                        % (item["variant_label"], item["id"]))
        if emit is not None:
            emit("tool", "tool_result", "save_deliverable: " + message)
        return message

    return save_deliverable


def _save_variant(emit, job_id, org_id, requester, base_id, label, title, content,
                  summary):
    """Save one more version of draft ``base_id`` (never another client's)."""
    base = deliverables_service.get_deliverable(base_id)
    if not base or base.get("org_id") != org_id:
        return "Nothing was saved: draft #%s does not belong to this client." % base_id
    try:
        item, created = deliverables_service.save_variant(
            base, {"title": title, "content": content, "summary": summary,
                   "job_id": job_id}, label, created_by=requester)
    except deliverables_service.DeliverableError as exc:
        message = "Could not save: %s" % exc
        if emit is not None:
            emit("tool", "tool_error", "save_deliverable: " + message)
        return message
    count = len(deliverables_service.variant_siblings(item))
    message = ("%s version %s of '%s' as draft #%s. There are %d versions; the client "
               "compares them on the canvas and keeps one."
               % ("Saved" if created else "Updated", item["variant_label"],
                  base["title"], item["id"], count))
    if emit is not None:
        emit("tool", "tool_result", "save_deliverable: " + message)
    return message


MAX_READ_CHARS = 200_000


def _build_read_deliverable(emit, job_id=None):
    async def read_deliverable(deliverable_id: int) -> str:
        """Return the source of one draft owned by this job's client."""
        org_id, _requester, _read_only = _job_context(job_id)
        if org_id is None:
            return ("This chat is not attached to a client, so it cannot read a draft. "
                    "Pick a client in the workspace switcher first.")
        try:
            wanted = int(deliverable_id or 0)
        except (TypeError, ValueError):
            wanted = 0
        if wanted <= 0:
            return "A draft id is required."
        item = deliverables_service.get_deliverable(wanted)
        # A missing row and another tenant's row get the same answer, so an id cannot
        # be probed from one client's chat.
        if not item or item.get("org_id") != org_id:
            return "No draft #%s belongs to this client." % wanted
        content = item.get("content") or ""
        clipped = content[:MAX_READ_CHARS]
        payload = {
            "id": item.get("id"),
            "kind": item.get("kind"),
            "title": item.get("title"),
            "status": item.get("status"),
            "slug": item.get("slug"),
            "url": item.get("url"),
            "summary": item.get("summary"),
            "characters": len(content),
            "returned_characters": len(clipped),
            "truncated": len(content) > MAX_READ_CHARS,
            "content": clipped,
        }
        if emit is not None:
            emit("tool", "tool_result",
                 "read_deliverable: #%s (%s chars%s)"
                 % (item.get("id"), len(clipped),
                    ", truncated" if payload["truncated"] else ""))
        return json.dumps(payload, indent=1)

    return read_deliverable


register("save_deliverable", DESCRIPTION, _build_save_deliverable)
register("read_deliverable", READ_DESCRIPTION, _build_read_deliverable)
