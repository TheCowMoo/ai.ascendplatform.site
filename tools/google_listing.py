"""Google listing tools: read the client's Google Business Profile and manage it.

The client comes from the job row, never from an argument. Reads are open to anyone in
the workspace. Saving a reply draft is a client-admin write that stays inside the
platform. Anything that reaches Google (a reply, a post, a change of hours) is public, so
it is client-admin only *and* goes through ``actions.gate``: dry-run by default, and an
approval in live mode.
"""

import asyncio
import json

import actions
import google_business as gb
from tools import access, register


def _org(job_id):
    return access.context(job_id)["org_id"]


def _no_listing(org_id):
    if org_id is None:
        return "Pick a client first - the Google listing belongs to a client."
    if not gb.get_listing(org_id):
        return ("This client has not linked a Google listing yet. A client admin can link "
                "it on the Google listing page (My website > Google listing).")
    return ""


async def _gate(tool, summary, args, job_id, emit):
    # The gate can wait minutes for a person; keep that wait off the job loop.
    return await asyncio.to_thread(actions.gate, tool, summary, args, job_id, emit)


def _build_overview(emit, job_id=None):
    async def google_listing_overview() -> str:
        """Read the client's Google listing: rating, review count, replies waiting, the
        last 28 days of views/calls/directions/website clicks, and hours/description."""
        org_id = _org(job_id)
        problem = _no_listing(org_id)
        if problem:
            return problem
        return json.dumps(gb.overview(org_id), indent=1)

    return google_listing_overview


def _build_list_reviews(emit, job_id=None):
    async def list_google_reviews(unanswered_only: bool = True, limit: int = 20) -> str:
        """List the listing's Google reviews (newest first) with any reply or draft."""
        org_id = _org(job_id)
        problem = _no_listing(org_id)
        if problem:
            return problem
        rows = gb.reviews(org_id, unanswered=bool(unanswered_only),
                          limit=max(1, min(50, int(limit or 20))))
        if not rows:
            return ("No reviews are waiting for a reply." if unanswered_only
                    else "No reviews yet.")
        return json.dumps(rows, indent=1)

    return list_google_reviews


def _build_draft_reply(emit, job_id=None):
    async def draft_google_review_reply(review_id: int, reply: str) -> str:
        """Save a suggested reply to one review as a draft for the client to approve.
        Nothing is posted to Google. Thank the reviewer, stay specific and under 90
        words, never offer refunds or discounts the client did not authorise."""
        ctx, error = access.manage_context(job_id, "draft review replies",
                                           allow_system=True)
        if error:
            return error
        try:
            gb.save_draft(ctx["org_id"], int(review_id or 0), reply)
        except LookupError:
            return "There is no review %s for this client." % review_id
        except gb.BusinessError as exc:
            return "Not saved: %s" % exc
        return ("Draft saved for review %s. The client can post it from the Google listing "
                "page." % review_id)

    return draft_google_review_reply


def _build_reply(emit, job_id=None):
    async def reply_to_google_review(review_id: int, reply: str) -> str:
        """Post a public reply to one Google review. Needs approval."""
        ctx, error = access.manage_context(job_id, "reply to Google reviews")
        if error:
            return error
        org_id = ctx["org_id"]
        try:
            _listing, review = gb._review(org_id, int(review_id or 0))
            text = gb._clean_text(reply, gb.REPLY_LIMIT, "reply")
        except LookupError:
            return "There is no review %s for this client." % review_id
        except gb.BusinessError as exc:
            return "Not posted: %s" % exc
        decision = await _gate(
            "google_review_reply",
            "reply publicly to %s's %d-star Google review"
            % (review["reviewer"], review["rating"]),
            {"review_id": review["id"], "reply": text[:500]}, job_id, emit)
        if not decision["allowed"]:
            return "Not posted: %s" % decision["reason"]
        if decision["dry_run"]:
            gb.save_draft(org_id, review["id"], text)
            return ("[dry-run] Did not post to Google; saved the reply as a draft on the "
                    "Google listing page instead.")
        try:
            await asyncio.to_thread(gb.reply, org_id, review["id"], text)
        except gb.BusinessError as exc:
            return "Google did not accept the reply: %s" % exc
        return "Replied publicly to %s's review." % review["reviewer"]

    return reply_to_google_review


def _build_list_posts(emit, job_id=None):
    async def list_google_posts() -> str:
        """List the listing's recent Google posts (updates, offers and events)."""
        org_id = _org(job_id)
        problem = _no_listing(org_id)
        if problem:
            return problem
        try:
            rows = await asyncio.to_thread(gb.posts, org_id)
        except gb.BusinessError as exc:
            return "Could not read posts: %s" % exc
        return json.dumps(rows, indent=1) if rows else "No Google posts yet."

    return list_google_posts


def _build_create_post(emit, job_id=None):
    async def create_google_post(summary: str, button: str = "", link: str = "",
                                 event_title: str = "", start_date: str = "",
                                 end_date: str = "", offer_code: str = "") -> str:
        """Publish a post on the Google listing. Needs approval.

        ``button`` is one of Book, Order, Shop, Learn more, Sign up, Call; every button
        but Call needs ``link`` (https://...). For an event or offer give
        ``event_title`` and ``start_date``/``end_date`` as YYYY-MM-DD; ``offer_code``
        makes it an offer. Keep ``summary`` under 1,500 characters, no phone numbers.
        """
        ctx, error = access.manage_context(job_id, "publish Google posts")
        if error:
            return error
        org_id = ctx["org_id"]
        problem = _no_listing(org_id)
        if problem:
            return problem
        try:
            body = gb.build_post(summary, button, link, event_title, start_date,
                                 end_date, offer_code)
        except gb.BusinessError as exc:
            return "Not posted: %s" % exc
        decision = await _gate("google_post", "publish a post on the Google listing",
                               {"summary": body["summary"][:500],
                                "topic": body["topicType"]}, job_id, emit)
        if not decision["allowed"]:
            return "Not posted: %s" % decision["reason"]
        if decision["dry_run"]:
            return "[dry-run] Would publish this %s post on Google: %s" % (
                body["topicType"].lower(), body["summary"][:200])
        try:
            post = await asyncio.to_thread(gb.create_post, org_id, body)
        except gb.BusinessError as exc:
            return "Google did not accept the post: %s" % exc
        return "Published on Google (%s). %s" % (post.get("state") or "submitted",
                                                 post.get("url") or "")

    return create_google_post


def _build_update(emit, job_id=None):
    async def update_google_listing(description: str = "", website: str = "",
                                    phone: str = "", hours: str = "") -> str:
        """Change the Google listing's description, website, phone or weekly hours.
        Needs approval. Leave a field empty to keep it. ``hours`` is JSON like
        {"monday": "09:00-17:00", "sunday": "closed"} and replaces the whole week, so
        read the current hours with google_listing_overview first."""
        ctx, error = access.manage_context(job_id, "change the Google listing")
        if error:
            return error
        org_id = ctx["org_id"]
        problem = _no_listing(org_id)
        if problem:
            return problem
        parsed_hours = None
        if str(hours or "").strip():
            try:
                parsed_hours = json.loads(hours)
            except ValueError:
                return 'Not changed: hours must be JSON like {"monday": "09:00-17:00"}.'
        try:
            body, mask = gb.build_update(
                description=description if str(description or "").strip() else None,
                website=website if str(website or "").strip() else None,
                phone=phone if str(phone or "").strip() else None,
                hours=parsed_hours)
        except gb.BusinessError as exc:
            return "Not changed: %s" % exc
        decision = await _gate("google_listing_update",
                               "change the Google listing (%s)" % ", ".join(mask),
                               {"fields": mask}, job_id, emit)
        if not decision["allowed"]:
            return "Not changed: %s" % decision["reason"]
        if decision["dry_run"]:
            return "[dry-run] Would update the Google listing: %s." % ", ".join(mask)
        try:
            await asyncio.to_thread(gb.update_details, org_id, body, mask)
        except gb.BusinessError as exc:
            return "Google did not accept the change: %s" % exc
        return "Updated the Google listing: %s." % ", ".join(mask)

    return update_google_listing


def _build_nearby(emit, job_id=None):
    async def compare_nearby_businesses(query: str = "") -> str:
        """Compare the client's Google rating and review count with nearby businesses
        of the same kind. ``query`` overrides the search (e.g. "bakery")."""
        org_id = _org(job_id)
        problem = _no_listing(org_id)
        if problem:
            return problem
        try:
            return json.dumps(await asyncio.to_thread(gb.competitors, org_id, query),
                              indent=1)
        except gb.BusinessError as exc:
            return str(exc)

    return compare_nearby_businesses


def _build_embed(emit, job_id=None):
    async def google_map_embed() -> str:
        """HTML for a map of the client's location, ready to place in a web page."""
        org_id = _org(job_id)
        problem = _no_listing(org_id)
        if problem:
            return problem
        return gb.map_embed(org_id)

    return google_map_embed


register("google_listing_overview",
         "Read the client's Google listing: rating, reviews waiting, views, calls, "
         "direction requests, website clicks, hours and description.", _build_overview)
register("list_google_reviews",
         "List the client's Google reviews, by default only those without a reply.",
         _build_list_reviews)
register("draft_google_review_reply",
         "Save a suggested reply to a Google review as a draft; nothing is posted.",
         _build_draft_reply)
register("reply_to_google_review",
         "Post a public reply to a Google review (needs approval).", _build_reply)
register("list_google_posts", "List the client's recent Google posts.", _build_list_posts)
register("create_google_post",
         "Publish an update, offer or event post on the client's Google listing "
         "(needs approval).", _build_create_post)
register("update_google_listing",
         "Change the Google listing's description, website, phone or hours "
         "(needs approval).", _build_update)
register("compare_nearby_businesses",
         "Compare the client's Google rating and reviews with nearby similar businesses.",
         _build_nearby)
register("google_map_embed",
         "HTML for a map of the client's location to put on a web page.", _build_embed)
