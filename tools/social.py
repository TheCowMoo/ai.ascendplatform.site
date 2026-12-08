"""Social media tools: the AI plans a social calendar, writes the posts and, once
approved, schedules them on the client's connected social accounts.

The client comes from the job row. Reading the calendar and accounts is open to the
workspace. Saving or editing drafts inherits the job's role (client admin, or an
automation a client admin created). Scheduling and cancelling publish or unpublish in
public, so they also go through ``actions.gate``; in dry-run the posts stay drafts.
"""

import asyncio
import json

import actions
import social_planner as sp
from tools import access, register


def _org(job_id):
    return access.context(job_id)["org_id"]


def _brief(org_id, post):
    return {
        "id": post["id"], "network": post["network"], "type": post["post_type"],
        "when": sp.local_time(post["scheduled_at"], org_id), "status": post["status"],
        "topic": post["topic"], "caption": post["caption"],
        "media": [m["url"] for m in post["media"]],
        **({"version": post["variant_label"]} if post.get("variant_label") else {}),
        **({"problem": post["error"]} if post.get("error") else {}),
    }


def show_plan(org_id, plan_id, job_id=None, requester=None):
    """Put the plan on Studio's canvas as platform mockups (one Library draft per plan).

    Returns the draft id, or None. Never raises: the posts are already saved, and a
    preview that could not be drawn must not turn that into a failure.
    """
    try:
        import deliverables as library

        plan = sp.get_plan(org_id, plan_id)
        if not plan:
            return None
        title = "Social posts: %s" % (plan["title"] or "plan #%d" % plan_id)
        content = sp.preview_document(org_id, sp.plan_posts(org_id, plan_id), title)
        slug = "social-plan-%d" % plan_id
        existing = next((d for d in library.list_deliverables("asset", org_id)
                         if d.get("slug") == slug), None)
        if existing:
            changes = {"content": content}
            if job_id:
                changes["job_id"] = job_id
            return library.update_deliverable(existing["id"], changes)["id"]
        return library.create_deliverable({
            "kind": "asset", "title": title, "slug": slug, "content": content,
            "summary": "How each post in this social plan will look on its network.",
            "status": "draft", "job_id": job_id}, org_id=org_id,
            created_by=sp._user_id(requester))["id"]
    except Exception:  # noqa: BLE001 - the preview is a convenience, the posts are saved
        import logging

        logging.getLogger(__name__).exception("social plan preview failed")
        return None


def _build_accounts(emit, job_id=None):
    async def list_social_accounts() -> str:
        """The client's connected social accounts (Facebook, Instagram, LinkedIn,
        Google Business, TikTok...) that posts can be scheduled on. Check this before
        planning so every post targets a network the client actually has."""
        org_id = _org(job_id)
        if org_id is None:
            return "Pick a client first."
        if not sp.ready(org_id):
            return ("Social scheduling is not connected for this client yet. You can still "
                    "plan and save drafts; an Ascend specialist connects the accounts.")
        try:
            found = await asyncio.to_thread(sp.accounts, org_id)
        except sp.SocialError as exc:
            return "Could not read the social accounts: %s" % exc
        if not found:
            return "No social accounts are connected yet."
        return json.dumps([{k: a[k] for k in ("network", "name", "usable")} for a in found],
                          indent=1)

    return list_social_accounts


def _build_calendar(emit, job_id=None):
    async def social_calendar() -> str:
        """The client's social calendar from two weeks ago to ten weeks ahead: every
        planned, approved, scheduled, published or failed post with its id, network,
        local time, topic and caption. Read it before planning so you do not repeat a
        topic or crowd a day."""
        org_id = _org(job_id)
        if org_id is None:
            return "Pick a client first."
        posts = await asyncio.to_thread(sp.calendar, org_id)
        _zone, name = sp._zone(org_id)
        return json.dumps({"timezone": name, "summary": sp.summary(org_id),
                           "posts": [_brief(org_id, p) for p in posts]}, indent=1)

    return social_calendar


def _build_plan(emit, job_id=None):
    async def save_social_plan(title: str, goal: str, posts: list) -> str:
        """Save a social media plan as drafts for the client to review. ``posts`` is a
        list of objects: {network: facebook|instagram|linkedin|google|tiktok|twitter|
        pinterest|threads|bluesky|youtube, when: "YYYY-MM-DD HH:MM" in the client's time
        zone, caption: the full post text written for that network (hashtags included),
        topic: a few words, media_ids: [ids from the client's Images] or image_urls:
        [https links], post_type: post|story|reel}. Write one post per network: a caption
        for LinkedIn should not be the Instagram caption. Instagram, TikTok, YouTube and
        Pinterest posts need an image or video: use the client's Images, or make one
        with generate_image (aspect 1:1 or 4:5; 9:16 for stories) or generate_video
        (9:16 for Reels and TikTok, 16:9 for YouTube) and pass its media_id.
        When the client asks for options or versions, give a post ``variants``: a list
        of 2-3 {caption, media_ids} objects that share its network and time. They are
        saved as versions A, B, C and the client keeps one. Nothing is published by
        saving."""
        ctx, error = access.manage_context(job_id, "save a social plan", allow_system=True)
        if error:
            return error
        if isinstance(posts, str):
            try:
                posts = json.loads(posts)
            except ValueError:
                return "posts must be a list of post objects."
        try:
            saved = await asyncio.to_thread(sp.create_plan, ctx["org_id"], title, goal,
                                            posts, ctx["requester_id"])
        except sp.SocialError as exc:
            return "Not saved: %s" % exc
        emit("social", "system", "Saved social plan with %d draft post(s)."
             % len(saved["post_ids"]))
        shown = await asyncio.to_thread(show_plan, ctx["org_id"], saved["plan_id"], job_id,
                                        ctx["requester_id"])
        preview = (" The preview (draft #%d) shows each post as it will look on its "
                   "network; do not also save the posts with save_deliverable." % shown
                   if shown else "")
        if shown:
            # Studio redraws its canvas when it sees a save in the run it is watching.
            emit("tool", "tool_result", "save_social_plan: preview draft #%d" % shown)
        return ("Saved %d draft post(s) in plan #%d (post ids %s). The client reviews and "
                "approves them on Create > Social posts; you can schedule approved ones with "
                "schedule_social_posts.%s" % (len(saved["post_ids"]), saved["plan_id"],
                                              ", ".join(map(str, saved["post_ids"])), preview))

    return save_social_plan


def _build_update(emit, job_id=None):
    async def update_social_post(post_id: int, caption: str = "", when: str = "",
                                 network: str = "", media_ids: list = None,
                                 image_urls: list = None) -> str:
        """Change a draft, approved or failed social post: its caption, time ("YYYY-MM-DD
        HH:MM" local), network or media. Leave a field empty to keep it. An edited post
        goes back to draft and needs approval again."""
        ctx, error = access.manage_context(job_id, "edit social posts", allow_system=True)
        if error:
            return error
        changes = {}
        for key, value in (("caption", caption), ("when", when), ("network", network)):
            if value:
                changes[key] = value
        if media_ids is not None:
            changes["media_ids"] = media_ids
        if image_urls is not None:
            changes["image_urls"] = image_urls
        try:
            post = await asyncio.to_thread(sp.update_post, ctx["org_id"], post_id, changes)
        except LookupError:
            return "There is no social post #%s for this client." % post_id
        except sp.SocialError as exc:
            return "Not changed: %s" % exc
        if post.get("plan_id"):
            shown = await asyncio.to_thread(show_plan, ctx["org_id"], post["plan_id"],
                                            job_id, ctx["requester_id"])
            if shown:
                emit("tool", "tool_result", "save_social_plan: preview draft #%d" % shown)
        return "Updated: %s" % json.dumps(_brief(ctx["org_id"], post))

    return update_social_post


def _build_schedule(emit, job_id=None):
    async def schedule_social_posts(post_ids: list) -> str:
        """Schedule posts on the client's social accounts at their planned times. Only
        do this after the client approved them or asked you to schedule. Needs
        approval; each post is sent on its own and the result says which went through."""
        ctx, error = access.manage_context(job_id, "schedule social posts")
        if error:
            return error
        org_id = ctx["org_id"]
        try:
            ids = [int(i) for i in (post_ids or [])]
        except (TypeError, ValueError):
            return "post_ids must be numbers from social_calendar."
        posts = [sp.get_post(org_id, i) for i in ids]
        missing = [str(i) for i, p in zip(ids, posts) if not p]
        if missing or not ids:
            return "Unknown post id(s): %s." % (", ".join(missing) or "none given")
        if not sp.ready(org_id):
            return ("Social scheduling is not connected for this client yet, so the posts "
                    "stay as drafts.")
        summary = "schedule %d social post(s): %s" % (len(ids), "; ".join(
            "%s %s" % (p["network_label"], sp.local_time(p["scheduled_at"], org_id))
            for p in posts))
        decision = await asyncio.to_thread(actions.gate, "social_schedule", summary,
                                           {"org_id": org_id, "post_ids": ids}, job_id, emit)
        if not decision["allowed"]:
            return "Not scheduled: %s" % decision["reason"]
        if decision["dry_run"]:
            return "[dry-run] Would %s. They stay as drafts." % summary
        try:
            await asyncio.to_thread(sp.approve, org_id, ids, "AI team (approved #%s)"
                                    % decision["approval_id"])
            results = await asyncio.to_thread(sp.schedule, org_id, ids, "AI team")
        except sp.SocialError as exc:
            actions.set_result(decision["approval_id"], "failed: %s" % exc)
            return ("Not scheduled: %s The posts stay approved; nothing will go out. Tell "
                    "the client an Ascend specialist is finishing the connection, and do "
                    "not ask them to reconnect anything." % sp.public_error(exc))
        for item in results:
            if item.get("error"):
                item["error"] = sp.public_error(item["error"])
        ok = sum(1 for r in results if r["ok"])
        actions.set_result(decision["approval_id"], "scheduled %d of %d" % (ok, len(ids)))
        return json.dumps({"scheduled": ok, "results": results}, indent=1)

    return schedule_social_posts


def _build_cancel(emit, job_id=None):
    async def cancel_social_post(post_id: int) -> str:
        """Take a scheduled social post off the schedule so it is not published. Needs
        approval. The post stays in the calendar as cancelled and can be edited."""
        ctx, error = access.manage_context(job_id, "cancel social posts")
        if error:
            return error
        post = sp.get_post(ctx["org_id"], post_id)
        if not post:
            return "There is no social post #%s for this client." % post_id
        decision = await asyncio.to_thread(
            actions.gate, "social_cancel", "cancel the %s post at %s" % (
                post["network_label"], sp.local_time(post["scheduled_at"], ctx["org_id"])),
            {"org_id": ctx["org_id"], "post_id": post["id"]}, job_id, emit)
        if not decision["allowed"]:
            return "Not cancelled: %s" % decision["reason"]
        if decision["dry_run"]:
            return "[dry-run] Would cancel social post #%d." % post["id"]
        try:
            await asyncio.to_thread(sp.cancel, ctx["org_id"], post["id"])
        except (sp.SocialError, LookupError) as exc:
            actions.set_result(decision["approval_id"], "failed: %s" % exc)
            return "Not cancelled: %s" % exc
        actions.set_result(decision["approval_id"], "cancelled")
        return "Cancelled social post #%d." % post["id"]

    return cancel_social_post


register("list_social_accounts",
         "The client's connected social accounts that posts can be scheduled on.",
         _build_accounts)
register("social_calendar",
         "The client's social calendar: planned, scheduled, published and failed posts.",
         _build_calendar)
register("save_social_plan",
         "Save a planned set of social posts (one per network, with times and captions) "
         "as drafts for review.", _build_plan)
register("update_social_post",
         "Edit a draft social post's caption, time, network or media.", _build_update)
register("schedule_social_posts",
         "Schedule approved social posts on the client's accounts (needs approval).",
         _build_schedule)
register("cancel_social_post",
         "Take a scheduled social post off the schedule (needs approval).", _build_cancel)
