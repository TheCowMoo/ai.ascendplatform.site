"""
The content a client publishes (the Websites, Blogs, Funnels, Emails and Library
tabs).

A **deliverable** is the thing that goes live: a blog post, a funnel step, an email
campaign. It is not an artifact (a file a run emitted) and not a site (the place it
lands), which is why it has its own table and its own lifecycle:

    draft -> scheduled -> published        (or failed, from any of them)

``kind`` carries the tab it belongs to. The Library tab shows every kind, because
"everything the team has produced for you" is exactly the union of them.
"""

import re

from db import get_connection, now_str

KINDS = ("blog", "funnel", "email", "website", "proposal", "asset")
STATUSES = ("draft", "scheduled", "published", "failed")

# Models describe content in their own words ("landing page", "blog post",
# "email campaign"). Those are the same tabs under a different name; refusing them
# used to lose the draft entirely, which is indistinguishable from a tab that never
# received it. Normalise before validation.
KIND_ALIASES = {
    "article": "blog", "post": "blog", "blog_post": "blog", "blogpost": "blog",
    "landing": "funnel", "landing_page": "funnel", "funnel_page": "funnel",
    "opt_in": "funnel", "optin": "funnel", "opt_in_page": "funnel",
    "campaign": "email", "email_campaign": "email", "email_sequence": "email",
    "newsletter": "email", "sequence": "email", "message": "email",
    "page": "website", "web_page": "website", "webpage": "website",
    "site": "website", "site_page": "website", "website_page": "website",
    "image": "asset", "photo": "asset", "images": "asset",
}


def canonical_kind(value):
    """The tab kind a model's wording means, or the cleaned value unchanged."""
    kind = re.sub(r"[\s-]+", "_", (value or "").strip().lower())
    return KIND_ALIASES.get(kind, kind)


_KIND_REQUEST = re.compile(
    r"save_deliverable[^\n]{0,80}?kind\s*(?:[=:]\s*)?[\"']?([A-Za-z][A-Za-z _-]{1,30})[\"']?",
    re.I,
)


def requested_kind(prompt):
    """The kind a console tab asked for in a job prompt, or ``""``.

    The tab composer prepends ``save_deliverable using kind "funnel"`` and the refine
    route names ``save_deliverable(kind='email', ...)``. The model still chooses the
    argument, so this is what lets the server keep the draft in the tab the user
    started from.
    """
    match = _KIND_REQUEST.search(str(prompt or ""))
    if not match:
        return ""
    kind = canonical_kind(match.group(1))
    return kind if kind in KINDS else ""


# Kind -> the console tab it appears in. Used by the save_deliverable tool's reply so
# the model can tell the user where to look.
TABS = {
    "blog": "Blogs",
    "funnel": "Funnels",
    "email": "Emails",
    "website": "Websites",
    "proposal": "Library",
    "asset": "Library",
}

TEXT_FIELDS = ("title", "slug", "status", "summary", "content", "url")


class DeliverableError(Exception):
    """Raised for invalid input."""


def _as_dict(row):
    return {k: row[k] for k in row.keys()}


def slugify(value):
    text = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower())
    return text.strip("-")[:80]


def out(row, include_content=True):
    item = _as_dict(row)
    if include_content:
        item["content"] = item.get("content") or ""
    else:
        # A list of 200 drafts should not carry 200 full documents. The editor and
        # preview fetch the one row they need from /api/deliverables/<id>.
        item.pop("content", None)
    for key in ("summary", "url", "slug", "recipients", "send_result", "variant_group",
                "variant_label"):
        item[key] = item.get(key) or ""
    # Internal scheduler bookkeeping; the card shows send_at and send_result.
    item.pop("send_claimed_at", None)
    return item


# The list projection: everything the cards use, without the document body.
_LIST_COLUMNS = (
    "id, org_id, site_id, kind, title, slug, status, summary, url, job_id, "
    "created_by, created_at, updated_at, send_at, recipients, send_result, "
    "variant_group, variant_label"
)


def list_deliverables(kind=None, org_id=None, limit=200, job_id=None,
                      include_content=True):
    """Deliverables for one client, newest first.

    ``org_id=None`` is the platform operator's view and returns every client's.
    ``kind=None`` returns all of them - which is the Library tab. ``job_id`` answers
    the Studio's question: which drafts did the run I am watching just write?
    ``include_content=False`` returns list metadata only; a caller that needs the
    document asks ``get_deliverable`` for it. The summary query also leaves the
    content column in the database instead of reading it and dropping it.
    """
    columns = "*" if include_content else _LIST_COLUMNS
    query = "SELECT %s FROM deliverables WHERE 1 = 1" % columns
    params = []
    if org_id is not None:
        query += " AND org_id = ?"
        params.append(org_id)
    if kind:
        query += " AND kind = ?"
        params.append(kind)
    if job_id is not None:
        query += " AND job_id = ?"
        params.append(int(job_id))
    query += " ORDER BY updated_at DESC, id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [out(row, include_content=include_content) for row in rows]


def get_deliverable(deliverable_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM deliverables WHERE id = ?", (deliverable_id,)
        ).fetchone()
    return out(row) if row else None


def list_unowned(limit=200):
    """Drafts with no client. They appear in no client's tab until assigned."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM deliverables WHERE org_id IS NULL "
            "ORDER BY updated_at DESC, id DESC LIMIT ?",
            (max(1, int(limit)),),
        ).fetchall()
    return [out(row) for row in rows]


def assign_unowned(ids, org_id):
    """Give unowned drafts to one client. Returns how many rows changed.

    Only ``org_id IS NULL`` rows are touched: an explicit assign is how an older
    orphan is recovered, never a way to move another client's draft.
    """
    try:
        org_id = int(org_id)
    except (TypeError, ValueError):
        raise DeliverableError("Choose the client these drafts belong to.")
    if isinstance(ids, str):
        ids = [part for part in ids.replace(" ", "").split(",") if part]
    try:
        wanted = sorted({int(value) for value in (ids or [])})
    except (TypeError, ValueError):
        raise DeliverableError("Choose at least one draft.")
    if not wanted:
        raise DeliverableError("Choose at least one draft.")

    marks = ",".join("?" for _ in wanted)
    with get_connection() as conn:
        org = conn.execute("SELECT id FROM orgs WHERE id = ?", (org_id,)).fetchone()
        if not org:
            raise DeliverableError("No client with id %s." % org_id)
        found = conn.execute(
            "SELECT id FROM deliverables WHERE id IN (%s) AND org_id IS NULL" % marks,
            tuple(wanted),
        ).fetchall()
        if not found:
            return 0
        conn.execute(
            "UPDATE deliverables SET org_id = ?, updated_at = ? "
            "WHERE id IN (%s) AND org_id IS NULL" % marks,
            tuple([org_id, now_str()] + wanted),
        )
    return len(found)


def counts(org_id=None):
    """``{kind: count}`` plus ``all``, for the tab badges."""
    query = "SELECT kind, COUNT(*) AS n FROM deliverables WHERE 1 = 1"
    params = []
    if org_id is not None:
        query += " AND org_id = ?"
        params.append(org_id)
    query += " GROUP BY kind"
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    result = {kind: 0 for kind in KINDS}
    total = 0
    for row in rows:
        result[row["kind"]] = row["n"]
        total += row["n"]
    result["all"] = total
    return result


def _clean(data, partial=False):
    """Validate a payload. ``partial`` keeps absent fields absent, for a PATCH."""
    kind = canonical_kind(data.get("kind") or "blog")
    if kind not in KINDS:
        raise DeliverableError("kind must be one of: %s" % ", ".join(KINDS))
    status = (data.get("status") or "draft").strip().lower()
    if status not in STATUSES:
        raise DeliverableError("status must be one of: %s" % ", ".join(STATUSES))
    title = (data.get("title") or "").strip()
    if not partial and not title:
        raise DeliverableError("A title is required")
    return kind, status, title


MAX_RECIPIENTS = 50
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def clean_recipients(value):
    """A normalised ``"a@x.com, b@y.com"`` string, or DeliverableError.

    Scheduled email goes to an explicit list. Sending to every contact would need an
    unsubscribe flow first, so it is deliberately not offered here.
    """
    if isinstance(value, (list, tuple)):
        parts = [str(v) for v in value]
    else:
        parts = re.split(r"[,;\n]+", str(value or ""))
    seen, out_list = set(), []
    for part in parts:
        address = part.strip()
        if not address:
            continue
        if not _EMAIL_RE.match(address):
            raise DeliverableError("%r is not an email address" % address[:80])
        if address.lower() not in seen:
            seen.add(address.lower())
            out_list.append(address)
    if len(out_list) > MAX_RECIPIENTS:
        raise DeliverableError("A scheduled email can go to at most %d recipients"
                               % MAX_RECIPIENTS)
    return ", ".join(out_list)


def clean_send_at(value):
    """UTC ``YYYY-MM-DD HH:MM:SS`` from an ISO timestamp, or ``None`` when blank.

    The browser sends ``new Date(local).toISOString()`` (UTC, ``Z``). A value without a
    zone is read as UTC, the same convention as every other stored timestamp.
    """
    import datetime as _dt

    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = _dt.datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        raise DeliverableError("send_at must be a date and time, e.g. 2026-12-24T09:00:00Z")
    if moment.tzinfo is not None:
        moment = moment.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def _schedule_values(data, existing, kind, status):
    """The send columns to write, validated against the final kind and status.

    Returns a dict of the columns to set (possibly empty). Any change to when, to whom
    or whether an email is scheduled releases the previous claim, so a rescheduled
    email is sent again rather than being treated as already handled.
    """
    existing = existing or {}
    values = {}
    if "recipients" in data:
        values["recipients"] = clean_recipients(data.get("recipients"))
    if "send_at" in data:
        values["send_at"] = clean_send_at(data.get("send_at"))
    recipients = values.get("recipients", existing.get("recipients") or "")
    send_at = values.get("send_at", existing.get("send_at"))
    if kind == "email" and status == "scheduled":
        if not send_at:
            raise DeliverableError("A scheduled email needs a send time")
        if not recipients:
            raise DeliverableError("A scheduled email needs at least one recipient")
    rescheduled = (
        values.get("recipients", existing.get("recipients")) != existing.get("recipients")
        or values.get("send_at", existing.get("send_at")) != existing.get("send_at")
        or (status == "scheduled" and existing.get("status") != "scheduled")
    )
    if rescheduled:
        values["send_claimed_at"] = None
        values["send_result"] = ""
    return values


def create_deliverable(data, org_id=None, created_by=None):
    data = data or {}
    kind, status, title = _clean(data)
    schedule = _schedule_values(data, {}, kind, status)
    site_id = data.get("site_id")
    try:
        site_id = int(site_id) if site_id not in (None, "") else None
    except (TypeError, ValueError):
        site_id = None
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO deliverables (org_id, site_id, kind, title, slug, status, "
            "summary, content, url, job_id, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                org_id,
                site_id,
                kind,
                title,
                (data.get("slug") or slugify(title)),
                status,
                data.get("summary") or "",
                data.get("content") or "",
                (data.get("url") or "").strip(),
                data.get("job_id"),
                created_by,
            ),
        )
        deliverable_id = cur.lastrowid
        if schedule.get("recipients") or schedule.get("send_at"):
            conn.execute(
                "UPDATE deliverables SET recipients = ?, send_at = ? WHERE id = ?",
                (schedule.get("recipients") or "", schedule.get("send_at"), deliverable_id))
    item = get_deliverable(deliverable_id)
    _record_version(item, job_id=data.get("job_id"))
    return item


def _record_version(item, job_id=None):
    """Keep the content being replaced, before it is replaced."""
    if not item:
        return None
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO deliverable_versions (deliverable_id, org_id, title, content, "
            "status, job_id) VALUES (?, ?, ?, ?, ?, ?)",
            (item["id"], item.get("org_id"), item.get("title") or "",
             item.get("content") or "", item.get("status") or "draft",
             job_id or item.get("job_id")),
        )
        return cur.lastrowid


def versions(deliverable_id, limit=20):
    """Snapshots of this draft, newest first, without the full content."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, deliverable_id, org_id, title, status, job_id, created_at, "
            "length(content) AS bytes FROM deliverable_versions "
            "WHERE deliverable_id = ? ORDER BY id DESC LIMIT ?",
            (deliverable_id, max(1, int(limit))),
        ).fetchall()
    return [{key: row[key] for key in row.keys()} for row in rows]


def get_version(version_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM deliverable_versions WHERE id = ?", (version_id,)
        ).fetchone()
    return {key: row[key] for key in row.keys()} if row else None


def restore_version(deliverable_id, version_id):
    """Put a stored draft back. The current content is snapshotted first, so this is
    itself undoable."""
    item = get_deliverable(deliverable_id)
    if not item:
        raise DeliverableError("Deliverable not found")
    version = get_version(version_id)
    if not version or version["deliverable_id"] != item["id"]:
        raise DeliverableError("That version does not belong to this draft.")
    if (version.get("org_id") is not None
            and item.get("org_id") is not None
            and version.get("org_id") != item.get("org_id")):
        raise DeliverableError("That version belongs to another client.")
    return update_deliverable(item["id"], {
        "content": version.get("content") or "",
        "title": version.get("title") or item.get("title") or "",
        "status": "draft",
    })


def update_deliverable(deliverable_id, data):
    """Patch a deliverable. Only the keys present are touched.

    A content change is snapshotted first, and a published page whose content changed is
    put back to ``draft``: its live file still holds the previous version, and a
    ``published`` badge on unpublished content is exactly how a QA report came to look
    live. Publishing sets it back to published after the write.
    """
    existing = get_deliverable(deliverable_id)
    if not existing:
        return None
    data = data or {}
    content_changed = (
        "content" in data
        and (data.get("content") or "") != (existing.get("content") or "")
    )
    if content_changed:
        _record_version(existing, job_id=data.get("job_id"))
        if (existing.get("status") or "") == "published":
            # Publishing is the dedicated route that writes the live file. A content
            # edit, from any caller, is unpublished until that route runs.
            data = dict(data)
            data["status"] = "draft"
    merged = dict(existing)
    merged.update({k: v for k, v in data.items() if k in TEXT_FIELDS or k in ("kind", "site_id")})
    kind, status, title = _clean(merged, partial=True)
    schedule = _schedule_values(data, existing, kind, status)

    sets = ["kind = ?", "status = ?", "title = ?", "updated_at = ?"]
    values = [kind, status, title, now_str()]
    for field, value in schedule.items():
        sets.append("%s = ?" % field)
        values.append(value)
    for field in ("slug", "summary", "content", "url"):
        if field in data:
            sets.append("%s = ?" % field)
            value = data.get(field)
            values.append(value.strip() if isinstance(value, str) else (value or ""))
    if "site_id" in data:
        sets.append("site_id = ?")
        try:
            values.append(int(data["site_id"]) if data["site_id"] not in (None, "") else None)
        except (TypeError, ValueError):
            values.append(None)
    # The latest writer, so a run that *edited* a draft is discoverable by ?job_id= just
    # like the run that created it. The Studio's canvas depends on that.
    if "job_id" in data:
        sets.append("job_id = ?")
        try:
            values.append(int(data["job_id"]) if data["job_id"] not in (None, "") else None)
        except (TypeError, ValueError):
            values.append(None)
    values.append(deliverable_id)
    with get_connection() as conn:
        conn.execute(
            "UPDATE deliverables SET %s WHERE id = ?" % ", ".join(sets), values
        )
    return get_deliverable(deliverable_id)


def delete_deliverable(deliverable_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM deliverable_versions WHERE deliverable_id = ?",
                     (deliverable_id,))
        conn.execute("DELETE FROM deliverables WHERE id = ?", (deliverable_id,))
    return True


# ---------------------------------------------------------------------------
# Versions to choose from (A/B/C)
# ---------------------------------------------------------------------------
# Not the same thing as ``versions()`` above, which is the undo history of one draft.
# These are alternatives written side by side: the first draft (the "base") names the
# group as ``d<id>`` and keeps the result, so its id, slug, site and publish history
# survive whichever version the client keeps.
MAX_VARIANTS = 4
VARIANT_LABELS = "ABCD"


def variant_label(value):
    """``"B"`` from ``"b"``, ``"Version B"`` or ``2``; ``""`` when it is not a label."""
    text = str(value or "").strip().upper()
    if text.isdigit() and 1 <= int(text) <= MAX_VARIANTS:
        return VARIANT_LABELS[int(text) - 1]
    text = re.sub(r"^(VERSION|VARIANT|OPTION)\s*", "", text).strip()
    return text if len(text) == 1 and text in VARIANT_LABELS else ""


def _variant_base_id(group):
    match = re.match(r"^d(\d+)$", str(group or ""))
    return int(match.group(1)) if match else 0


def variant_siblings(item):
    """Every version in ``item``'s group (itself included), by label; [] when none."""
    group = (item or {}).get("variant_group") or ""
    if not group:
        return []
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT " + _LIST_COLUMNS + " FROM deliverables WHERE variant_group = ? "
            "AND (org_id = ? OR (org_id IS NULL AND ? IS NULL)) "
            "ORDER BY variant_label, id",
            (group, item.get("org_id"), item.get("org_id"))).fetchall()
    return [out(row, include_content=False) for row in rows]


def _set_variant(deliverable_id, group, label):
    with get_connection() as conn:
        conn.execute("UPDATE deliverables SET variant_group = ?, variant_label = ? "
                     "WHERE id = ?", (group, label, deliverable_id))


def mark_first_variant(item, label=""):
    """Make ``item`` version A (or ``label``) of its own group, if it has none yet."""
    if not item or item.get("variant_group"):
        return item
    _set_variant(item["id"], "d%d" % item["id"], variant_label(label) or "A")
    return get_deliverable(item["id"])


def save_variant(base, data, label="", created_by=None):
    """Create or update one version of ``base``. Returns ``(item, created)``.

    ``data`` carries content, summary, title and job_id. The same label twice updates
    that version instead of adding another, so a retry does not pile up copies.
    """
    if not base:
        raise DeliverableError("The draft to add a version to was not found.")
    base = mark_first_variant(base)
    group = base["variant_group"]
    siblings = variant_siblings(base)
    taken = {row["variant_label"]: row for row in siblings}
    label = variant_label(label)
    if not label:
        label = next((ch for ch in VARIANT_LABELS if ch not in taken), "")
    if label in taken:
        changes = {"content": data.get("content") or "", "job_id": data.get("job_id")}
        if data.get("summary"):
            changes["summary"] = data["summary"]
        return update_deliverable(taken[label]["id"], changes), False
    if not label or len(siblings) >= MAX_VARIANTS:
        raise DeliverableError(
            "This draft already has %d versions. Ask the client to keep one first, or "
            "update an existing version by its letter." % len(siblings))
    slug = base.get("slug") or ""
    item = create_deliverable({
        "kind": base["kind"],
        "title": (data.get("title") or base.get("title") or "").strip() or base["title"],
        "slug": ("%s-v-%s" % (slug, label.lower())) if slug else "",
        "content": data.get("content") or "",
        "summary": data.get("summary") or "",
        "status": "draft",
        "job_id": data.get("job_id"),
        "site_id": base.get("site_id"),
    }, org_id=base.get("org_id"), created_by=created_by)
    _set_variant(item["id"], group, label)
    return get_deliverable(item["id"]), True


def keep_variant(deliverable_id):
    """Keep this version and remove the others. Returns the draft that holds it.

    The base row survives: when another version is kept, its content and summary are
    copied onto the base (recorded in the undo history like any edit) and the copy is
    removed. A draft with no versions is returned unchanged.
    """
    chosen = get_deliverable(deliverable_id)
    if not chosen:
        raise DeliverableError("Draft not found.")
    siblings = variant_siblings(chosen)
    if not siblings:
        return chosen
    base_id = _variant_base_id(chosen["variant_group"])
    base = next((row for row in siblings if row["id"] == base_id), None)
    keeper = chosen
    if base and base["id"] != chosen["id"]:
        keeper = update_deliverable(base["id"], {
            "content": chosen.get("content") or "",
            "summary": chosen.get("summary") or base.get("summary") or "",
        })
    for row in siblings:
        if row["id"] != keeper["id"]:
            delete_deliverable(row["id"])
    if keeper.get("slug"):
        plain = re.sub(r"-v-[a-d]$", "", keeper["slug"])
        if plain != keeper["slug"]:
            update_deliverable(keeper["id"], {"slug": plain})
    _set_variant(keeper["id"], "", "")
    return get_deliverable(keeper["id"])


# ---------------------------------------------------------------------------
# Publishing a page onto a provisioned site
# ---------------------------------------------------------------------------
def page_path(slug):
    """Where a page lives in a site's docroot.

    ``index.html`` for the home page, ``<slug>.html`` for everything else - so
    publishing a landing page never silently replaces the site's front page unless the
    slug says so.
    """
    cleaned = slugify(slug)
    if cleaned in ("", "home", "index"):
        return "index.html"
    return cleaned + ".html"


def relative_page_path(value):
    """Normalise an explicit subpage target, refusing directories and root.

    A publish target is a filename, not a request path: ``about``, ``/about`` and
    ``about.html`` all mean ``about.html``. The home page remains an explicit
    ``as_home=True`` choice so a typo cannot overwrite it.
    """
    raw = str(value or "").strip().replace("\\", "/").strip("/")
    if not raw:
        raise DeliverableError("Give the subpage a name, such as about.")
    if "/" in raw:
        raise DeliverableError(
            "Use a single subpage name, such as about; nested folders are not supported.")
    if raw.lower().endswith(".html"):
        raw = raw[:-5]
    cleaned = slugify(raw)
    if not cleaned:
        raise DeliverableError("Use letters or numbers for the subpage name.")
    if cleaned in ("home", "index"):
        raise DeliverableError(
            "Use the home-page option to publish at the site root, not a subpage path.")
    return cleaned + ".html"


def _resolve_site(item, site_id):
    """The site to publish to, or DeliverableError explaining what to do about it."""
    import sites as sites_service

    if site_id in (None, ""):
        site_id = item.get("site_id")
    if site_id not in (None, ""):
        try:
            site = sites_service.get_site(int(site_id))
        except (TypeError, ValueError):
            raise DeliverableError("site_id must be a number")
        if not site:
            raise DeliverableError("No site with id %r." % (site_id,))
        if item.get("org_id") is not None and site.get("org_id") != item.get("org_id"):
            # A page belongs to the client whose console holds it; publishing it onto
            # another client's server would be a cross-tenant write.
            raise DeliverableError("That site belongs to another client.")
        return site

    candidates = sites_service.list_sites(item.get("org_id"))
    if not candidates:
        raise DeliverableError(
            "There is no site to publish to yet. Add a domain in the Websites tab first."
        )
    if len(candidates) > 1:
        raise DeliverableError(
            "This client has %d sites; pick one to publish to." % len(candidates)
        )
    return candidates[0]


def _slug_conflict(item, site, relative=None):
    """Another published page already occupying the same file on the same site.

    Two drafts can share a slug while they are drafts; only publishing collides, and
    overwriting someone else's live page silently is exactly what this prevents.
    """
    wanted = relative or page_path(item.get("slug"))
    for other in (list_deliverables("website", item.get("org_id"))
                  + list_deliverables("blog", item.get("org_id"))):
        if other["id"] == item["id"] or other["status"] != "published":
            continue
        if page_path(other.get("slug")) != wanted:
            continue
        if other.get("site_id") in (None, site["id"]):
            return other
    return None


def publish_deliverable(deliverable_id, site_id=None, actor="", as_home=False,
                        replace=False, preapproved=False, relative=None):
    """Write a ``website`` deliverable to a site's docroot and mark it published.

    ``as_home`` publishes the page as the site's front page (``index.html``) and records
    that choice in the draft's slug. Without it, an explicit ``relative`` target wins;
    otherwise the slug decides the path. This lets a draft whose slug is ``home`` be
    published to ``about.html`` without touching the live front page.

    ``replace`` is the user's confirmation for writing over a non-empty, non-starter
    target. The console asks before setting it; the voice/Manager tool is expected to
    ask the user first. A subpage publish can no longer silently replace a live page.

    Returns ``{ok, url, path, relative, as_home, dry_run, output, warning, deliverable}``
    and raises ``DeliverableError`` for anything the operator can fix.
    """
    import actions
    import provisioner

    item = get_deliverable(deliverable_id)
    if not item:
        raise DeliverableError("Deliverable not found")
    if item["kind"] not in ("website", "blog"):
        raise DeliverableError(
            "Only website pages and blog posts can be published to a site; %r has "
            "kind %r." % (item["title"], item["kind"])
        )
    if not (item.get("content") or "").strip():
        raise DeliverableError("This page has no content to publish yet.")

    explicit_relative = None
    if as_home:
        relative = "index.html"
    elif relative not in (None, ""):
        relative = relative_page_path(relative)
        explicit_relative = relative
    else:
        relative = page_path(item.get("slug"))
    site = _resolve_site(item, site_id)
    conflict = _slug_conflict(item, site, relative=relative)
    if conflict:
        raise DeliverableError(
            "%r is already published at that address on %s. Change the slug, or unpublish "
            "that page first." % (conflict["title"], site["domain"])
        )

    target, docroot = provisioner.target_docroot(site)
    path = provisioner.join_path(docroot, relative)
    url = "https://%s/%s" % (site["domain"], "" if relative == "index.html" else relative)
    current = target.read_file(path)
    raw_content = item.get("content") or ""
    content = raw_content
    try:
        import tag_install

        container = tag_install.container_for_org(item.get("org_id"))
        content = tag_install.inject(raw_content, (container or {}).get("public_id"))
    except Exception:
        content = raw_content
    try:
        import widget_embed

        content = widget_embed.inject_for_site(content, site)
        comparable_current = widget_embed.inject_for_site(current, site)
    except Exception:
        comparable_current = current
    if (current.strip()
            and not provisioner.is_starter_content(current)
            and comparable_current.strip() != content.strip()
            and not replace):
        raise DeliverableError(
            "The live page at %s already has content. Publishing this page will replace "
            "it. Ask the user to confirm, then publish again with replace=True." % url)
    summary = "publish %r to %s%s" % (item["title"], site["domain"],
                                      " as the home page" if as_home else "")

    # The person clicking Publish *is* the operator the gate would wait for. Record the
    # decision, then pass preapproved so the write neither asks a second question nor
    # blocks. actions.gate() inserts its own pending row and waits APPROVAL_TIMEOUT (300s)
    # for it; this handler is synchronous Flask running on the uvicorn event loop, so two
    # clicks held both workers and the whole console answered 502 until the waits expired.
    # The audit row is still the same shape as an agent-initiated write, with this user on it.
    live = not actions.is_dry_run()
    approval_id = None
    if live and not preapproved:
        approval_id = actions.request_approval(
            "file_write", summary, {"path": path, "bytes": len(content)}, None
        )
        decided = actions.decide_approval(approval_id, "approved", actor or "operator")
        if not decided or decided.get("status") != "approved":
            raise DeliverableError(
                "This publish could not be recorded as approved (approval #%s)." % approval_id)

    result = target.write_file(path, content, None, None, summary=summary,
                               preapproved=live)
    if approval_id:
        actions.set_result(approval_id, result.get("output")
                           or ("wrote to %s" % path if result.get("ok") else "the write failed"))
    if not result.get("ok"):
        raise DeliverableError(result.get("output") or "The write failed.")

    if result.get("dry_run"):
        return {
            "ok": True,
            "dry_run": True,
            "path": path,
            "relative": relative,
            "as_home": bool(as_home),
            "url": "",
            "output": result.get("output") or "",
            "warning": "",
            "deliverable": item,
        }

    # Snapshot the file this publish is about to replace, with its path. Recording the
    # home page's content for an about.html publish made the undo restore the wrong page.
    import versions as versions_mod

    versions_mod.record(
        site["id"], current, source="publish",
        deliverable_id=item["id"], org_id=item.get("org_id"), path=relative,
    )
    update_data = {"status": "published", "url": url, "site_id": site["id"]}
    if as_home:
        # Make the choice stick: a later publish of this draft is still the home page.
        update_data["slug"] = "index"
    elif explicit_relative:
        # The explicit target is the page's address now. Without this, a home-slug
        # draft published once to /about.html would snap back to / on the next publish.
        update_data["slug"] = explicit_relative[:-5]
    updated = update_deliverable(item["id"], update_data)
    if relative == "index.html":
        # Mirror what write_site_content does, so the site row and the page agree.
        import sites as sites_service

        sites_service.update_site(site["id"], {"content_html": content})
    # A page written into a docroot nobody serves looks exactly like a publish that did
    # nothing. Say it in the response so the toast can, instead of leaving it to the domain.
    warning = ""
    if (site.get("status") or "") != "live":
        warning = ("The domain is not live yet - provision it from the Domains tab, then "
                   "this page will appear at %s." % url)
    elif relative != "index.html" and provisioner.is_starter_content(site.get("content_html")):
        warning = ("The site's home page still shows the starter page; this page is live "
                   "at %s. Publish it as the home page if it is meant to be the front page."
                   % url)
    if (site.get("status") or "") == "live":
        # Tell search engines about the new page (sitemap, IndexNow, Search Console).
        # Part of the publish already approved; runs in the background and never fails it.
        try:
            import search_presence

            search_presence.after_publish_async(site, url)
        except Exception:
            pass
    return {
        "ok": True,
        "dry_run": False,
        "path": path,
        "relative": relative,
        "as_home": bool(as_home),
        "url": url,
        "output": result.get("output") or "",
        "warning": warning,
        "deliverable": updated,
    }
