"""Social media planner: the AI plans and writes posts, a person approves, and approved
posts are scheduled through the client's GoHighLevel Social Planner.

The calendar lives here (``social_plans``/``social_posts``): one row per post per
network, because a caption is written for one network and GoHighLevel trims a shared
caption to the strictest network in the request. Scheduling sends one request per row
to ``POST /social-media-posting/{locationId}/posts`` with ``status: scheduled``; a
cancel deletes it there; a sync reads ``/posts/list`` back so the calendar shows what
was published or failed.

Boundaries:
* Only the client's **own** sub-account is used (``platform_mail.client_configured``).
  The platform's GoHighLevel location is never a fallback for a client's posts.
* Planning and editing stay inside the platform. Scheduling is public: a client admin
  with live actions on (routes), or ``actions.gate`` (agent tools).
* A client never sees the provider name; ``public_error`` rewrites provider failures.

Times are stored in UTC. A time without a zone is read in the client's
``SOCIAL_TIMEZONE`` (blank means UTC). Tests replace ``platform_mail._transport``.
"""

import datetime
import json
import re

import platform_mail
import settings
from db import get_connection, now_str

NETWORKS = {
    "facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn",
    "google": "Google Business", "tiktok": "TikTok", "twitter": "X (Twitter)",
    "youtube": "YouTube", "pinterest": "Pinterest", "threads": "Threads",
    "bluesky": "Bluesky", "community": "Community",
}
ALIASES = {"x": "twitter", "gmb": "google", "google_business": "google",
           "googlebusiness": "google", "fb": "facebook", "ig": "instagram"}
CAPTION_LIMITS = {
    "facebook": 63206, "linkedin": 3000, "instagram": 2200, "tiktok": 2200,
    "google": 1500, "pinterest": 800, "threads": 500, "bluesky": 300, "twitter": 280,
    "youtube": 5000, "community": 100000,
}
NEEDS_MEDIA = {"instagram": "an image or video", "tiktok": "a video",
               "youtube": "a video", "pinterest": "an image"}
MEDIA_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/gif", "video/mp4",
               "video/mov", "video/webm"}
POST_TYPES = ("post", "story", "reel")
EDITABLE = ("draft", "approved", "failed", "cancelled")
MAX_PLAN_POSTS = 60
MIN_LEAD_MINUTES = 3


class SocialError(Exception):
    """A problem phrased for the person who can fix it."""


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------
def ready(org_id):
    """The client has its own sub-account configured and social scheduling is on."""
    return bool(org_id is not None and platform_mail.client_configured(org_id)
                and settings.get_bool("GHL_CLIENT_SOCIAL_ENABLED", True, org_id=org_id))


def _location(org_id):
    if not ready(org_id):
        raise SocialError("Social media scheduling is not connected for this business "
                          "yet. An Ascend specialist can connect it.")
    return platform_mail.connection(org_id)["location"]


def _api(method, path, org_id, payload=None):
    try:
        return platform_mail.api_call(method, path, payload=payload, org_id=org_id)
    except platform_mail.MailError as exc:
        raise SocialError(str(exc))


def public_error(text, owner=False):
    """What a client may read: provider failures become one plain sentence."""
    text = str(text or "")
    if owner or not text:
        return text
    if re.search(r"gohighlevel|leadconnector|ghl|cloudflare|\(\d{3}\)", text, re.I):
        return ("The scheduling service did not accept this. An Ascend specialist can "
                "see the details.")
    return text


def normalize_network(value):
    name = re.sub(r"[^a-z_]", "", str(value or "").lower())
    name = ALIASES.get(name, name)
    if name not in NETWORKS:
        raise SocialError("%s is not a network we can post to. Use one of: %s."
                          % (value or "That", ", ".join(NETWORKS.values())))
    return name


def accounts(org_id):
    """Connected social accounts: ``[{id, name, network, label, type, usable}]``."""
    data = _api("GET", "/social-media-posting/%s/accounts" % _location(org_id), org_id)
    out = []
    for row in ((data.get("results") or {}).get("accounts") or []):
        platform = ALIASES.get(str(row.get("platform") or "").lower(),
                               str(row.get("platform") or "").lower())
        out.append({
            "id": str(row.get("id") or ""), "name": str(row.get("name") or ""),
            "network": platform, "label": NETWORKS.get(platform, platform.title()),
            "type": str(row.get("type") or ""),
            "usable": bool(row.get("id")) and not row.get("isExpired")
            and row.get("active", True) is not False,
        })
    return out


# ---------------------------------------------------------------------------
# Time
# ---------------------------------------------------------------------------
def _zone(org_id):
    name = (settings.get("SOCIAL_TIMEZONE", org_id=org_id) or "").strip()
    if name:
        try:
            from zoneinfo import ZoneInfo

            return ZoneInfo(name), name
        except Exception:
            pass
    return datetime.timezone.utc, "UTC"


def parse_when(value, org_id):
    """UTC ``YYYY-MM-DD HH:MM:SS`` from ISO (with or without zone) or 'YYYY-MM-DD HH:MM'.

    A time without a zone is the client's local time.
    """
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        raise SocialError("Give each post a date and time, like 2026-12-10 09:30.")
    try:
        moment = datetime.datetime.fromisoformat(text.replace(" ", "T", 1))
    except ValueError:
        raise SocialError("%r is not a date and time. Use 2026-12-10 09:30." % value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_zone(org_id)[0])
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def local_time(stamp, org_id):
    """A UTC stamp in the client's zone, for the AI to read back."""
    if not stamp:
        return ""
    zone, name = _zone(org_id)
    moment = datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=datetime.timezone.utc).astimezone(zone)
    return moment.strftime("%Y-%m-%d %H:%M ") + name


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------
def _media_items(org_id, media_ids=None, urls=None):
    """Public ``[{url, type, media_id?, alt?}]`` from the client's Media and web links."""
    items = []
    if media_ids:
        import media_library

        base = media_library.public_base()
        if not base.startswith("https://"):
            raise SocialError("Images from your Images page need the platform's public "
                              "https address. An Ascend specialist can set it up; until "
                              "then use an https image link.")
        for raw in media_ids:
            try:
                media_id = int(raw)
            except (TypeError, ValueError):
                raise SocialError("Media ids are numbers from the Images page.")
            row = media_library.get_media(media_id, org_id)
            if not row:
                raise SocialError("There is no image %s in this business's Images."
                                  % media_id)
            item = media_library.out(row, base)
            mime = str(item.get("mime") or "").lower()
            if mime not in MEDIA_TYPES:
                raise SocialError("%s is not an image or video social networks accept."
                                  % (item.get("original_name") or "That file"))
            items.append({"url": item["url"], "type": mime, "media_id": media_id,
                          "alt": str(item.get("alt_text") or "")[:500]})
    for url in urls or []:
        url = str(url or "").strip()
        if not url:
            continue
        if not re.match(r"^https://[^\s]+$", url):
            raise SocialError("Image links must be full https:// addresses.")
        lower = url.lower().split("?", 1)[0]
        mime = ("video/mp4" if lower.endswith(".mp4") else "image/png"
                if lower.endswith(".png") else "image/gif" if lower.endswith(".gif")
                else "image/jpeg")
        items.append({"url": url, "type": mime})
    return items[:10]


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------
def _row(row):
    if not row:
        return None
    out = {key: row[key] for key in row.keys()}
    try:
        out["media"] = json.loads(out.pop("media_json") or "[]")
    except ValueError:
        out["media"] = []
    out["network_label"] = NETWORKS.get(out["network"], out["network"])
    return out


def get_post(org_id, post_id):
    try:
        post_id = int(post_id)
    except (TypeError, ValueError):
        return None
    with get_connection() as conn:
        return _row(conn.execute("SELECT * FROM social_posts WHERE id = ? AND org_id = ?",
                                 (post_id, org_id)).fetchone())


def _require(org_id, post_id):
    post = get_post(org_id, post_id)
    if not post:
        raise LookupError("post")
    return post


def calendar(org_id, start=None, end=None, limit=300):
    """Posts between two UTC stamps (default: two weeks back to ten weeks ahead)."""
    now = _utc_now()
    start = start or (now - datetime.timedelta(days=14)).strftime("%Y-%m-%d %H:%M:%S")
    end = end or (now + datetime.timedelta(days=70)).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM social_posts WHERE org_id = ? AND scheduled_at >= ? "
            "AND scheduled_at <= ? AND status != 'deleted' ORDER BY scheduled_at, id "
            "LIMIT ?", (org_id, start, end, int(limit))).fetchall()
    return [_row(row) for row in rows]


def display_names(org_id, available=None):
    """Who each post appears from: ``{network: account name, "": business name}``.

    Connected account names win (a post really goes out as that page); otherwise the
    business name. Never raises: a preview must not fail because a lookup did.
    """
    names = {}
    with get_connection() as conn:
        row = conn.execute("SELECT name FROM orgs WHERE id = ?", (org_id,)).fetchone()
    names[""] = (row["name"] if row else "") or "Your business"
    if available is None:
        available = []
        if ready(org_id):
            try:
                available = accounts(org_id)
            except SocialError:
                available = []
    for account in available:
        if account.get("usable") and account.get("name") and account["network"] not in names:
            names[account["network"]] = account["name"]
    return names


def preview_cards(org_id, posts, available=None):
    """``{post id: mockup html}`` for the Social posts page."""
    import social_mockup

    zone, _name = _zone(org_id)
    names = display_names(org_id, available)
    return {p["id"]: social_mockup.card(p, names.get(p["network"]) or names[""],
                                        social_mockup.local_moment(p["scheduled_at"], zone))
            for p in posts}


def preview_document(org_id, posts, title):
    """A full page of platform mockups (Studio's canvas)."""
    import social_mockup

    zone, zone_name = _zone(org_id)
    return social_mockup.document(
        title, posts, display_names(org_id), zone_name,
        {p["id"]: social_mockup.local_moment(p["scheduled_at"], zone) for p in posts})


def plan_posts(org_id, plan_id):
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM social_posts WHERE org_id = ? AND plan_id = ? "
                            "ORDER BY scheduled_at, id", (org_id, plan_id)).fetchall()
    return [_row(row) for row in rows]


def get_plan(org_id, plan_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM social_plans WHERE id = ? AND org_id = ?",
                           (plan_id, org_id)).fetchone()
    return {key: row[key] for key in row.keys()} if row else None


def plans(org_id, limit=20):
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM social_plans WHERE org_id = ? ORDER BY id DESC "
                            "LIMIT ?", (org_id, int(limit))).fetchall()
    return [{key: row[key] for key in row.keys()} for row in rows]


def _clean_post(org_id, data, partial=False, current=None):
    """Validated column values from ``data`` (a plan item or an edit)."""
    values = {}
    current = current or {}
    if not partial or "network" in data:
        values["network"] = normalize_network(data.get("network"))
    network = values.get("network") or current.get("network")
    if not partial or "caption" in data:
        caption = str(data.get("caption") or "").strip()
        if not caption:
            raise SocialError("Every post needs a caption.")
        limit = CAPTION_LIMITS.get(network, 2200)
        if len(caption) > limit:
            raise SocialError("%s captions can be %d characters; this one is %d."
                              % (NETWORKS[network], limit, len(caption)))
        if network == "instagram" and caption.count("#") > 30:
            raise SocialError("Instagram allows 30 hashtags at most.")
        values["caption"] = caption
    elif "network" in values and current.get("caption"):
        limit = CAPTION_LIMITS.get(network, 2200)
        if len(current["caption"]) > limit:
            raise SocialError("That caption is too long for %s (%d characters at most)."
                              % (NETWORKS[network], limit))
    if not partial or "when" in data:
        values["scheduled_at"] = parse_when(data.get("when"), org_id)
        if values["scheduled_at"] < now_str():
            raise SocialError("%s is in the past. Pick a future date and time."
                              % data.get("when"))
    if not partial or "media_ids" in data or "image_urls" in data:
        values["media_json"] = json.dumps(_media_items(
            org_id, data.get("media_ids") or [], data.get("image_urls") or []))
    if not partial or "post_type" in data:
        kind = str(data.get("post_type") or "post").lower()
        if kind not in POST_TYPES:
            raise SocialError("A post type is post, story or reel.")
        values["post_type"] = kind
    if not partial or "topic" in data:
        values["topic"] = str(data.get("topic") or "").strip()[:200]
    return values


def _user_id(value):
    """``created_by`` is an INTEGER user id. PostgreSQL refuses text there (SQLite does
    not), so anything that is not a user id is stored as no user."""
    if isinstance(value, bool):
        return None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


MAX_VARIANTS = 3
VARIANT_LABELS = "ABC"


def _expand_variants(item):
    """A plan item with ``variants`` as one post per version (same slot, own caption
    and media); ``[(item, "")]`` for an ordinary post."""
    variants = item.get("variants")
    if not variants:
        return [(item, "")]
    if not isinstance(variants, list):
        raise SocialError("variants is a list of {caption, media_ids} objects.")
    variants = [v for v in variants if v]
    if len(variants) < 2:
        return [(dict(item, **(variants[0] if variants and isinstance(variants[0], dict)
                               else {})), "")] if variants else [(item, "")]
    if len(variants) > MAX_VARIANTS:
        raise SocialError("Write at most %d versions of one post." % MAX_VARIANTS)
    out = []
    for label, version in zip(VARIANT_LABELS, variants):
        if isinstance(version, str):
            version = {"caption": version}
        if not isinstance(version, dict):
            raise SocialError("Each version is a {caption, media_ids} object.")
        merged = {key: value for key, value in item.items() if key != "variants"}
        merged.update({key: value for key, value in version.items()
                       if key in ("caption", "media_ids", "image_urls", "post_type",
                                  "topic")})
        out.append((merged, label))
    return out


def create_plan(org_id, title, goal, posts, created_by=None):
    """Save a batch of planned posts as drafts. All or nothing.

    A post with ``variants`` becomes two or three versions of the same slot (A, B, C);
    the client keeps one when approving.
    """
    created_by = _user_id(created_by)
    if not isinstance(posts, list) or not posts:
        raise SocialError("A plan needs at least one post.")
    cleaned = []
    for index, item in enumerate(posts, 1):
        if not isinstance(item, dict):
            raise SocialError("Post %d is not a post object." % index)
        try:
            for version, label in _expand_variants(item):
                values = _clean_post(org_id, version)
                values["_slot"] = index if label else 0
                values["_label"] = label
                cleaned.append(values)
        except SocialError as exc:
            raise SocialError("Post %d: %s" % (index, exc))
    if len(cleaned) > MAX_PLAN_POSTS:
        raise SocialError("Plan at most %d posts at a time." % MAX_PLAN_POSTS)
    days = sorted(value["scheduled_at"][:10] for value in cleaned)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO social_plans (org_id, title, goal, start_date, end_date, "
            "created_by) VALUES (?, ?, ?, ?, ?, ?)",
            (org_id, str(title or "Social plan").strip()[:200],
             str(goal or "").strip()[:1000], days[0], days[-1], created_by))
        plan_id = cur.lastrowid
        ids = []
        for values in cleaned:
            group = ("pl%d-%d" % (plan_id, values["_slot"])) if values["_slot"] else ""
            cur = conn.execute(
                "INSERT INTO social_posts (org_id, plan_id, network, post_type, caption, "
                "media_json, topic, scheduled_at, created_by, variant_group, "
                "variant_label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (org_id, plan_id, values["network"], values["post_type"],
                 values["caption"], values["media_json"], values["topic"],
                 values["scheduled_at"], created_by, group, values["_label"]))
            ids.append(cur.lastrowid)
    return {"plan_id": plan_id, "post_ids": ids}


def create_post(org_id, data, created_by=None):
    created_by = _user_id(created_by)
    values = _clean_post(org_id, data)
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO social_posts (org_id, network, post_type, caption, media_json, "
            "topic, scheduled_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (org_id, values["network"], values["post_type"], values["caption"],
             values["media_json"], values["topic"], values["scheduled_at"], created_by))
    return get_post(org_id, cur.lastrowid)


def update_post(org_id, post_id, data):
    """Change a post that is not on the schedule yet. An edit needs a fresh approval."""
    post = _require(org_id, post_id)
    if post["status"] not in EDITABLE:
        raise SocialError("This post is already scheduled. Cancel it first, then edit it.")
    values = _clean_post(org_id, data, partial=True, current=post)
    if not values:
        return post
    values.update({"status": "draft", "approved_by": "", "approved_at": "",
                   "error": "", "updated_at": now_str()})
    cols = ", ".join("%s = ?" % key for key in values)
    with get_connection() as conn:
        conn.execute("UPDATE social_posts SET %s WHERE id = ? AND org_id = ?" % cols,
                     tuple(values.values()) + (post["id"], org_id))
    return get_post(org_id, post["id"])


def delete_post(org_id, post_id):
    post = _require(org_id, post_id)
    if post["status"] == "scheduled":
        raise SocialError("This post is scheduled. Cancel it first.")
    with get_connection() as conn:
        conn.execute("DELETE FROM social_posts WHERE id = ? AND org_id = ?",
                     (post["id"], org_id))
    return True


def _set(post_id, **fields):
    fields["updated_at"] = now_str()
    cols = ", ".join("%s = ?" % key for key in fields)
    with get_connection() as conn:
        conn.execute("UPDATE social_posts SET %s WHERE id = ?" % cols,
                     tuple(fields.values()) + (post_id,))


def variant_siblings(org_id, post):
    """Every version in ``post``'s slot (itself included); [] when it has none."""
    if not post or not post.get("variant_group"):
        return []
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM social_posts WHERE org_id = ? AND variant_group = ? "
            "ORDER BY variant_label, id", (org_id, post["variant_group"])).fetchall()
    return [_row(row) for row in rows]


def keep_variant(org_id, post_id):
    """Keep this version of a post and delete the other unscheduled versions."""
    post = _require(org_id, post_id)
    for other in variant_siblings(org_id, post):
        if other["id"] != post["id"] and other["status"] in EDITABLE:
            with get_connection() as conn:
                conn.execute("DELETE FROM social_posts WHERE id = ? AND org_id = ?",
                             (other["id"], org_id))
    if post.get("variant_group"):
        _set(post["id"], variant_group="", variant_label="")
    return get_post(org_id, post["id"])


def approve(org_id, post_ids, actor=""):
    """Approve posts. Approving one version of a post keeps it and drops the others,
    so two versions of the same slot can never both go out."""
    posts = [_require(org_id, post_id) for post_id in post_ids]
    slots = {}
    for post in posts:
        if post.get("variant_group"):
            slots.setdefault(post["variant_group"], []).append(post)
    for group in slots.values():
        if len(group) > 1:
            raise SocialError("Pick one version of the %s post on %s first; only one can "
                              "go out." % (group[0]["network_label"],
                                           local_time(group[0]["scheduled_at"], org_id)))
    done = []
    for post in posts:
        if post.get("variant_group"):
            post = keep_variant(org_id, post["id"])
        if post["status"] in ("draft", "failed", "cancelled"):
            _set(post["id"], status="approved", approved_by=str(actor)[:200],
                 approved_at=now_str(), error="")
        done.append(post["id"])
    return done


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------
def _iso(stamp):
    return stamp.replace(" ", "T") + "Z"


NO_USER = ("Social posts need a user on the client's GHL sub-account to post as. Set "
           "GHL_CLIENT_SOCIAL_USER_ID for this client, or give its GHL token the "
           "users.readonly scope so the platform can look one up.")


def check(org_id):
    """Whether this client's token can schedule posts: ``{ok, output}``. Sends nothing."""
    try:
        found = accounts(org_id)
    except SocialError as exc:
        return {"ok": False, "output": "Scheduled posts will not work yet: the token needs "
                "the socialplanner scopes. %s" % exc}
    try:
        post_as(org_id)
    except SocialError as exc:
        return {"ok": False, "output": "Scheduled posts will not work yet. %s" % exc}
    usable = [a for a in found if a["usable"]]
    if not usable:
        return {"ok": True, "output": "No social accounts are connected there yet; connect "
                "them in the sub-account's Social Planner before scheduling posts."}
    return {"ok": True, "output": "Social accounts ready: %s."
            % ", ".join("%s (%s)" % (a["name"] or a["label"], a["label"]) for a in usable)}


def post_as(org_id, location=None):
    """The GHL user id posts are created by. GHL refuses a post without one.

    ``GHL_CLIENT_SOCIAL_USER_ID`` wins; otherwise the sub-account's first admin (else
    first user) is looked up once and remembered in that setting.
    """
    user = (settings.get("GHL_CLIENT_SOCIAL_USER_ID", org_id=org_id) or "").strip()
    if user:
        return user
    location = location or _location(org_id)
    try:
        data = _api("GET", "/users/?locationId=%s" % location, org_id)
    except SocialError as exc:
        raise SocialError("%s (%s)" % (NO_USER, exc))
    people = [u for u in (data.get("users") or []) if isinstance(u, dict) and u.get("id")
              and not u.get("deleted")]
    admins = [u for u in people if str((u.get("roles") or {}).get("role") or "").lower()
              == "admin"]
    if not people:
        raise SocialError(NO_USER)
    user = str((admins or people)[0]["id"])
    try:
        settings.set_value("GHL_CLIENT_SOCIAL_USER_ID", user, "social planner", org_id)
    except Exception:
        pass  # remembering it is a convenience; the post still goes out
    return user


def build_request(org_id, post, available, user=""):
    """GoHighLevel's create-post body for one row, or a SocialError saying why not."""
    targets = [a["id"] for a in available if a["network"] == post["network"] and a["usable"]]
    if not targets:
        raise SocialError("No %s account is connected. Connect it in your social "
                          "accounts, or move this post to another network."
                          % post["network_label"])
    media = [{"url": m["url"], "type": m["type"],
              **({"altText": m["alt"]} if m.get("alt") else {})} for m in post["media"]]
    if post["network"] in NEEDS_MEDIA and not media:
        raise SocialError("%s posts need %s. Add one to this post."
                          % (post["network_label"], NEEDS_MEDIA[post["network"]]))
    if post["post_type"] == "reel" and not any(m["type"].startswith("video/")
                                               for m in media):
        raise SocialError("A reel needs a video.")
    when = datetime.datetime.strptime(post["scheduled_at"], "%Y-%m-%d %H:%M:%S")
    if when < _utc_now() + datetime.timedelta(minutes=MIN_LEAD_MINUTES):
        raise SocialError("This post's time has passed. Pick a new time, then schedule it.")
    body = {"type": post["post_type"], "accountIds": targets, "summary": post["caption"],
            "media": media, "status": "scheduled", "scheduleDate": _iso(post["scheduled_at"])}
    user = user or (settings.get("GHL_CLIENT_SOCIAL_USER_ID", org_id=org_id) or "").strip()
    if user:
        body["userId"] = user
        body["createdBy"] = user
    if post["network"] in ("instagram", "facebook"):
        body["%sPostDetails" % post["network"]] = {"type": post["post_type"]}
    return body


def schedule(org_id, post_ids, actor=""):
    """Send approved posts to the scheduler. Returns per-post results; never half-raises."""
    location = _location(org_id)
    available = accounts(org_id)
    user = post_as(org_id, location)
    results = []
    for post_id in post_ids:
        post = get_post(org_id, post_id)
        if not post:
            results.append({"id": post_id, "ok": False, "error": "Post not found."})
            continue
        if post["status"] == "scheduled":
            results.append({"id": post["id"], "ok": True, "already": True})
            continue
        if post["status"] not in ("approved", "draft", "failed"):
            results.append({"id": post["id"], "ok": False,
                            "error": "Only approved posts can be scheduled."})
            continue
        try:
            body = build_request(org_id, post, available, user)
            data = _api("POST", "/social-media-posting/%s/posts" % location, org_id, body)
        except SocialError as exc:
            _set(post["id"], status="failed", error=str(exc)[:1000])
            results.append({"id": post["id"], "ok": False, "error": str(exc)})
            continue
        made = ((data.get("results") or {}).get("post") or data.get("post") or {})
        _set(post["id"], status="scheduled", ghl_post_id=str(made.get("_id") or "")[:100],
             ghl_status=str(made.get("status") or "scheduled")[:40], error="",
             approved_by=post.get("approved_by") or str(actor)[:200],
             approved_at=post.get("approved_at") or now_str())
        results.append({"id": post["id"], "ok": True})
    return results


def cancel(org_id, post_id):
    """Take a scheduled post off the schedule (deletes it at the scheduling service)."""
    post = _require(org_id, post_id)
    if post["status"] != "scheduled":
        raise SocialError("Only a scheduled post can be cancelled.")
    if post["ghl_post_id"]:
        _api("DELETE", "/social-media-posting/%s/posts/%s"
             % (_location(org_id), post["ghl_post_id"]), org_id)
    _set(post["id"], status="cancelled", ghl_status="deleted")
    return get_post(org_id, post["id"])


STATUS_MAP = {"published": "published", "failed": "failed", "deleted": "cancelled",
              "scheduled": "scheduled", "in_progress": "scheduled", "pending": "scheduled",
              "in_review": "scheduled", "notification_sent": "scheduled"}


def sync(org_id):
    """Read the scheduler's view back: published, failed or removed posts."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM social_posts WHERE org_id = ? AND ghl_post_id != '' "
            "AND status = 'scheduled'", (org_id,)).fetchall()
    tracked = {row["ghl_post_id"]: _row(row) for row in rows}
    if not tracked:
        return {"updated": 0}
    earliest = min(p["scheduled_at"] for p in tracked.values())
    start = (datetime.datetime.strptime(earliest, "%Y-%m-%d %H:%M:%S")
             - datetime.timedelta(days=1))
    data = _api("POST", "/social-media-posting/%s/posts/list" % _location(org_id), org_id,
                {"type": "all", "skip": "0", "limit": "100",
                 "fromDate": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "toDate": (_utc_now() + datetime.timedelta(days=120))
                 .strftime("%Y-%m-%dT%H:%M:%SZ")})
    updated = 0
    for item in ((data.get("results") or {}).get("posts") or []):
        post = tracked.get(str(item.get("_id") or ""))
        if not post:
            continue
        remote = str(item.get("status") or "")
        status = STATUS_MAP.get(remote, post["status"])
        error = item.get("error") or ""
        if isinstance(error, dict):
            error = error.get("message") or json.dumps(error)[:300]
        if status != post["status"] or remote != post["ghl_status"]:
            _set(post["id"], status=status, ghl_status=remote[:40],
                 preview_link=str(item.get("previewLink") or "")[:500],
                 error=str(error)[:1000] if status == "failed" else "")
            updated += 1
    return {"updated": updated}


def summary(org_id):
    """Counts for the page header and the AI."""
    now = now_str()
    week = (_utc_now() + datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        def count(sql, params):
            return conn.execute(sql, params).fetchone()["n"]
        return {
            # Versions of one post are one post waiting for a decision.
            "drafts": count("SELECT COUNT(DISTINCT CASE WHEN variant_group = '' THEN "
                            "'i' || CAST(id AS TEXT) ELSE variant_group END) AS n FROM "
                            "social_posts WHERE org_id = ? AND status IN ('draft', "
                            "'approved') AND scheduled_at >= ?", (org_id, now)),
            "scheduled_next_7_days": count(
                "SELECT COUNT(*) AS n FROM social_posts WHERE org_id = ? AND status = "
                "'scheduled' AND scheduled_at >= ? AND scheduled_at <= ?",
                (org_id, now, week)),
            "failed": count("SELECT COUNT(*) AS n FROM social_posts WHERE org_id = ? AND "
                            "status = 'failed'", (org_id,)),
        }


# ---------------------------------------------------------------------------
# Background status sync
# ---------------------------------------------------------------------------
try:
    import jobs as _jobs

    @_jobs.task("social_sync")
    async def _social_sync_task(job, emit):
        """Scheduler task: read published/failed status back for one client."""
        import asyncio

        org_id = job.get("org_id")
        if org_id is None:
            return "failed: no client"
        try:
            result = await asyncio.to_thread(sync, org_id)
        except SocialError as exc:
            emit("social", "error", "Social status sync failed: %s" % exc)
            return "failed: %s" % exc
        emit("social", "system", "Updated %d social post(s)." % result["updated"])
        return "updated %d" % result["updated"]
except Exception:  # pragma: no cover - a bare import without the job system
    pass
