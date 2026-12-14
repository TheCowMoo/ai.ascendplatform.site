"""Tools for the floating manager: read the platform, edit drafts, delegate work.

Two rules baked in. Ownership comes from the **job row**, never from the model's
wording, so it cannot be talked into another client's data. And nothing outward-facing
is granted here - sending and publishing stay behind the team's own gated tools, because
a chat turn that blocks for five minutes on an approval is a worse experience than a job
you can watch.
"""

import json
import re

import actions
import deliverables as deliverables_service
import profile as profile_mod
import sites as sites_service
from db import get_connection

from . import access, policy, register


def _context(job_id):
    """(org_id, requester_id) for the job the tool call belongs to."""
    if not job_id:
        return None, None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT org_id, requester_id FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    if not row:
        return None, None
    return row["org_id"], row["requester_id"]


def _job_target(job_id):
    """The draft the job row is bound to, or 0 when it is a plain brief."""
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


def _form_link(form, site=None):
    """The public link for a form, preferring the client's own live domain."""
    import forms as forms_service

    return forms_service.public_url(form, site)


def _brand_color(org_id):
    """The client's profile colour, or the platform default when it is unset."""
    try:
        value = (profile_mod.get_profile(org_id) or {}).get("brand_color") or ""
    except Exception:
        value = ""
    return value if re.match(r"^#[0-9a-fA-F]{6}$", value) else "#4f46e5"


def _insert_cta(content, href, label, color="#4f46e5"):
    """Put one button into a page without disturbing its structure."""
    import html as html_mod

    color = color if re.match(r"^#[0-9a-fA-F]{6}$", color or "") else "#4f46e5"
    button = (
        '<p style="text-align:center;margin:32px 0">'
        '<a href="%s" style="display:inline-block;padding:14px 22px;border-radius:999px;'
        'background:%s;color:#ffffff;text-decoration:none;font-weight:600">%s</a></p>'
        % (html_mod.escape(href, quote=True), color, html_mod.escape(label))
    )
    lowered = content.lower()
    for marker in ("</main>", "</body>"):
        index = lowered.find(marker)
        if index != -1:
            return content[:index] + button + "\n" + content[index:]
    return content.rstrip() + "\n" + button + "\n"


def _build_remember_preference(emit, job_id=None):
    async def remember_preference(preference: str) -> str:
        """Save a lasting rule about how this client's work should be done."""
        import profile as profile_mod

        org_id, requester_id = _context(job_id)
        if org_id is None:
            return ("This chat is not attached to a client, so there is nowhere to save a "
                    "preference. Ask the user to pick one in the workspace switcher.")
        saved, message = profile_mod.add_preference(org_id, preference, owner_id=requester_id)
        if emit:
            emit("Preference", "system", message)
        return message

    return remember_preference


def _build_propose_business_fact(emit, job_id=None):
    async def propose_business_fact(field: str, value: str) -> str:
        """Propose a factual update to Business details for the client to approve."""
        org_id, _ = _context(job_id)
        if org_id is None:
            return ("This chat is not attached to a client, so there is nowhere to "
                    "propose a business fact.")
        label = profile_mod.FACT_LABELS.get(str(field or "").strip())
        if not label:
            return ("That is not a business fact I can propose. Use remember_preference "
                    "for a writing rule, or one of: %s."
                    % ", ".join(sorted(profile_mod.FACT_LABELS)))
        text = " ".join(str(value or "").split()).strip()[:4000]
        if not text:
            return "There is no fact to save."
        current = profile_mod.get_profile(org_id) or {}
        if str(current.get(field) or "").strip() == text:
            return "%s already says that." % label
        for pending in actions.list_approvals("pending", org_id=org_id):
            if pending.get("tool") != "profile_fact":
                continue
            try:
                payload = json.loads(pending.get("args_json") or "{}")
            except (TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            if payload.get("field") == field and payload.get("value") == text:
                return "That change is already waiting for your approval."
        approval_id = actions.request_approval(
            "profile_fact",
            "Add %s to Business details: %s" % (label, text[:180]),
            {"field": field, "value": text}, job_id)
        if emit:
            emit("Business details", "system",
                 "%s is waiting for your approval in Business details." % label)
        return ("I have put that under Business details for your approval (suggestion #%d). "
                "Nothing has changed yet." % approval_id)

    return propose_business_fact


def _build_list_sites(emit, job_id=None):
    async def list_sites() -> str:
        """List this client's websites with status and URL."""
        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - a site belongs to a client."
        rows = sites_service.list_sites(org_id, include_content=False)
        if not rows:
            return "No sites yet for this client."
        return json.dumps(
            [{"id": r["id"], "domain": r["domain"], "status": r["status"],
              "url": r["url"]} for r in rows],
            indent=1,
        )

    return list_sites


def _build_list_deliverables(emit, job_id=None):
    async def list_deliverables_of_kind(kind: str = "") -> str:
        """List recent drafts, optionally filtered to one kind (email, blog, website...)."""
        org_id, _ = _context(job_id)
        rows = deliverables_service.list_deliverables(kind.strip().lower() or None, org_id)
        if not rows:
            return "No drafts yet."
        return json.dumps(
            [{"id": r["id"], "kind": r["kind"], "title": r["title"], "status": r["status"]}
             for r in rows[:15]],
            indent=1,
        )

    return list_deliverables_of_kind


def _build_get_metrics(emit, job_id=None):
    async def get_metrics(days: int = 7) -> str:
        """This client's traffic for the last N days, against the window before it."""
        import review

        org_id, _ = _context(job_id)
        if org_id is None:
            return "This chat is not attached to a client, so there are no metrics."
        brief = review.brief(org_id, days=max(1, min(90, int(days or 7))))
        return json.dumps(brief, indent=1)

    return get_metrics


def _build_list_google_accounts(emit, job_id=None):
    async def list_google_accounts() -> str:
        """List the Google Analytics accounts and Tag Manager accounts this client can use."""
        import analytics_oauth
        import ga4_admin
        import gtm_admin

        org_id, _ = _context(job_id)
        if org_id is None:
            return "This chat is not attached to a client, so there is no Google grant."
        try:
            token = analytics_oauth.access_token_for_org(org_id)
            connection = (analytics_oauth.get_connection(org_id, "client")
                          or analytics_oauth.get_agency_connection())
            write_ready = bool(connection) and all(
                analytics_oauth.has_scope(connection, scope)
                for scope in analytics_oauth.WRITE_SCOPES)
            return json.dumps({
                "write_ready": write_ready,
                "analytics_accounts": ga4_admin.list_accounts(token),
                "tag_manager_accounts": gtm_admin.list_accounts(token),
            }, indent=1)
        except Exception as exc:
            return "Google is not ready for setup: %s" % exc

    return list_google_accounts


def _build_setup_analytics(emit, job_id=None):
    async def setup_analytics(account: str, property_name: str, site_id: int = 0,
                              gtm_account_id: str = "", container_name: str = "",
                              key_events: str = "form_submit",
                              audience_event: str = "",
                              make_container: bool = True) -> str:
        """Create a GA4 property and publish a GTM container for this client.

        This is a live Google write. With analytics autonomy off it only drafts an
        approval; with it on the setup runs directly. ``account`` and
        ``gtm_account_id`` come from list_google_accounts, and ``site_id`` from
        list_sites. Live actions must be enabled.
        """
        import analytics as analytics_service
        import analytics_oauth
        import analytics_setup
        import settings

        org_id, requester = _context(job_id)
        if org_id is None:
            return "This chat is not attached to a client, so there is nothing to set up."
        if not requester:
            return "This turn has no signed-in requester, so it cannot start a live setup."
        with get_connection() as conn:
            role_row = conn.execute("SELECT role FROM users WHERE id = ?",
                                    (requester,)).fetchone()
        if not role_row or role_row["role"] not in ("owner", "admin", "client_admin"):
            return "Only a client admin or the platform operator can start a Google setup."
        if not str(property_name or "").strip():
            return "A new GA4 property needs a name."
        if actions.is_dry_run():
            return ("Live actions are disabled. Ask the operator to enable "
                    "ALLOW_LIVE_ACTIONS before creating Google resources.")
        if analytics_service.recent_action_count(
                org_id, "ga4_create_property", minutes=60) >= 3:
            return ("This client has already had three GA4 setup attempts in the last "
                    "hour. Wait before trying again.")
        site = None
        if int(site_id or 0):
            site = sites_service.get_site(int(site_id))
            if not site or site.get("org_id") != org_id:
                return "That website is not this client's."
        if make_container and not str(gtm_account_id or "").strip():
            return ("Choose a Tag Manager account, or pass make_container=false to create "
                    "only the GA4 property.")
        payload = {
            "account": str(account or ""),
            "property_name": str(property_name).strip(),
            "site_id": (site or {}).get("id"),
            "gtm_account_id": str(gtm_account_id or ""),
            "container_name": str(container_name or ""),
            "key_events": str(key_events or "form_submit"),
            "audience_event": str(audience_event or ""),
            "make_container": bool(make_container),
        }
        if not settings.get_bool("ANALYTICS_AUTONOMY", False, org_id=org_id):
            for pending in actions.list_approvals("pending", org_id=org_id):
                if pending.get("tool") != "analytics_setup":
                    continue
                try:
                    if json.loads(pending.get("args_json") or "{}") == payload:
                        return ("That exact setup is already waiting in Approvals "
                                "(#%s). Nothing has been created." % pending["id"])
                except (TypeError, ValueError):
                    continue
            approval_id = actions.request_approval(
                "analytics_setup",
                "Create GA4 property %s and Tag Manager setup for this client"
                % payload["property_name"], payload, job_id)
            return ("Drafted the Google setup as approval #%d. Nothing has been created. "
                    "Ask the user to approve it in Approvals; approving runs the setup."
                    % approval_id)
        try:
            token, connection = analytics_oauth.write_token_for_org(
                org_id, need_gtm=bool(make_container))
            result = analytics_setup.setup(
                org_id, "client", token, connection,
                requester or "assistant", payload, site)
        except (analytics_oauth.OAuthError, analytics_setup.SetupError) as exc:
            return "Google setup did not run: %s" % exc
        except Exception as exc:
            return "Google setup failed: %s" % exc
        if result.get("errors"):
            return ("The property was created, but: %s"
                    % "; ".join(result["errors"]))
        return ("Created GA4 property %s and %s."
                % ((result.get("property") or {}).get("display_name") or payload["property_name"],
                   ("published container %s"
                    % ((result.get("container") or {}).get("public_id") or ""))
                   if make_container else "no Tag Manager container"))

    return setup_analytics


def _build_get_insights(emit, job_id=None):
    async def get_insights(days: int = 7) -> str:
        """Explain what changed in this client's analytics and list open alerts."""
        import analytics_alerts

        org_id, _ = _context(job_id)
        if org_id is None:
            return "This chat is not attached to a client, so there are no insights."
        days = max(1, min(90, int(days or 7)))
        data = analytics_alerts.insights(org_id, days=days)
        return json.dumps({
            "since": data.get("since"),
            "days": data.get("days"),
            "insights": data.get("insights") or [],
            "open_alerts": analytics_alerts.list_alerts(
                org_id, status="open", limit=10),
        }, indent=1)

    return get_insights


def _build_start_job(emit, job_id=None):
    async def start_job(prompt: str, title: str = "", deliverable_id: int = 0,
                        edit: bool = True) -> str:
        """Hand work to the agent team: writing, reviewing a site, building a page.

        ``deliverable_id`` names an existing draft the work must update. Without it the
        team saves a new draft, so a Studio edit delegated to the team would leave the
        page the user is looking at untouched and put a duplicate beside it.

        Set ``edit=False`` for a review, QA, audit or verification request. That child
        job is read-only: it gets inspection tools only, its prompt does not tell it to
        save, and save_deliverable/publish_page refuse. The parent's read-only state and
        explicit "do not change/republish" wording force the same answer.
        """
        import intent
        import jobs

        if not (prompt or "").strip():
            return "A prompt is required."
        org_id, requester = _context(job_id)
        if org_id is None:
            return (
                "I can't start work that belongs to no client - it would never show up "
                "in their Jobs or Library. Pick a client in the workspace switcher, then "
                "ask me again."
            )
        task = prompt.strip()
        try:
            target_id = int(deliverable_id or 0)
        except (TypeError, ValueError):
            target_id = 0
        # The model is asked to pass the id, but a delegated edit must not depend on it:
        # when none is given, the child inherits the draft its parent job was bound to.
        target_id = target_id or _job_target(job_id)
        parent = jobs.get_job(job_id) if job_id else None
        parent_read_only = bool((parent or {}).get("read_only"))
        read_only = (not edit) or parent_read_only or intent.looks_read_only(task)
        if read_only:
            # Do not ask for a document here. A review produces findings in the
            # transcript, not a replacement for the page it was asked to inspect.
            task = (
                "READ-ONLY REVIEW - do not save, edit, publish, send, provision, or "
                "change anything. Inspect what you can and report findings in chat. "
                "If a check needs a tool you do not have, say exactly what was not "
                "checked and why.\n\n" + task
            )
            if target_id:
                target = deliverables_service.get_deliverable(target_id)
                if target:
                    where = target.get("url") or "not published yet"
                    task += (
                        "\n\nThe target is draft #%d %r (%s, %s), live at: %s"
                        % (target_id, target.get("title") or "(untitled)",
                           target.get("kind") or "draft", target.get("status") or "draft",
                           where)
                    )
        elif target_id:
            # The child job's save_deliverable call must land on the same row. Ownership
            # is still checked there against the child job's own org, never this text.
            task += (
                "\n\nSave the finished document with "
                "save_deliverable(deliverable_id=%d, ...) so it updates draft #%d "
                "instead of creating a second draft. Social media posts are the "
                "exception: save those with save_social_plan, which makes its own "
                "preview." % (target_id, target_id)
            )
        new_id = jobs.create_job(
            title.strip() or prompt.strip()[:60],
            task,
            requester_id=requester,
            team_mode="selector",
            task_name="agent_team",
            org_id=org_id,
            deliverable_id=target_id or None,
            read_only=read_only,
        )
        jobs.submit(new_id)      # a created job that is never submitted queues forever
        title_text = title.strip() or prompt.strip()[:60]
        if emit:
            # The voice and the console must be able to follow the work the manager handed
            # to the team. The parent transcript is the durable link: no job schema change,
            # and a later viewer can see exactly which background run was started here.
            emit("Manager", "child_job", json.dumps(
                {"job_id": new_id, "title": title_text, "read_only": read_only}))
        if read_only:
            return ("Started read-only job #%d. It can inspect the site and report back; "
                    "it cannot change, save or publish anything." % new_id)
        return "Started job #%d. Open it in Jobs to follow along." % new_id

    return start_job


def _build_propose_automation(emit, job_id=None):
    async def propose_automation(name: str, steps: str, automation_id: int = 0,
                                 when: str = "manual", form_id: int = 0,
                                 every_minutes: int = 0) -> str:
        """Draft a complete automation - steps *and* trigger - for the client to approve.

        ``steps`` is a JSON array of node objects, each with ``id``, ``type``, ``title``
        and ``next`` (plus ``config`` for an agent or condition node) - the tool schema
        needs one type per argument, so a JSON string is what the model sends.

        ``when`` is plain: "form.submitted" (or "form") with the ``form_id`` from
        list_forms, "contact.created", "schedule" (with every_minutes), or "manual".
        The draft is not live until the user approves it; after their yes call
        apply_automation, which saves it with this trigger and switches it on.
        """
        import json

        import automations

        org_id, requester = _context(job_id)
        if org_id is None:
            return ("I can't draft an automation without a client. Pick one in the "
                    "workspace switcher, then ask again.")
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except ValueError as exc:
                return ("Those steps are not valid JSON (%s). Pass a list of node objects, "
                        "each with id, type, title and next." % exc)
        if not isinstance(steps, list) or not steps:
            return ("Pass steps as a list of node objects: id, type, title, next, and "
                    "config for an agent or condition node.")

        wanted = str(when or "manual").strip().lower()
        trigger_type, trigger_config = "manual", {}
        if wanted in ("form", "form.submitted", "a form", "form submitted"):
            try:
                chosen_form = int(form_id or 0)
            except (TypeError, ValueError):
                chosen_form = 0
            if not chosen_form:
                return ("Which form? Call list_forms and pass its id as form_id, or pass "
                        "a form name the user chose.")
            trigger_type = "event"
            trigger_config = {"event": "form.submitted", "form_id": chosen_form}
            import forms as forms_service

            if not forms_service.get_form(chosen_form, org_id):
                return ("There's no form #%d for this client. Call list_forms and use "
                        "one of those ids." % chosen_form)
        elif wanted in ("contact", "contact.created", "new contact", "contact created"):
            trigger_type = "event"
            trigger_config = {"event": "contact.created"}
        elif wanted in ("schedule", "scheduled", "on a schedule"):
            trigger_type = "schedule"
            try:
                every = int(every_minutes or 1440)
            except (TypeError, ValueError):
                every = 1440
            trigger_config = {"every_minutes": every}
        elif wanted in ("manual", "by hand", "only when i run it"):
            trigger_type, trigger_config = "manual", {}
        else:
            return ("Choose when it starts: form.submitted with a form_id, "
                    "contact.created, schedule, or manual.")

        # A tool name is otherwise only checked when the run reaches that step - after a
        # human approved the graph and a real contact was waiting on the email. Check it
        # while the model can still fix it.
        import tools as tool_registry

        unknown = []
        for step in steps:
            if not isinstance(step, dict) or step.get("type") != "tool":
                continue
            tool_name = str(((step.get("config") or {}).get("tool") or "")).strip()
            if tool_name and not tool_registry.resolve([tool_name], job_id=job_id):
                unknown.append(tool_name)
        if unknown:
            return ("Not saved: there is no tool called %s. Call describe_capabilities to "
                    "see the tools this client has." % ", ".join(sorted(set(unknown))))

        label = automations.trigger_label(trigger_type, trigger_config, org_id)
        plain_steps = " → ".join(str(step.get("title") or step.get("id") or "")
                                 for step in steps if isinstance(step, dict))
        note = ("%s: %s" % (label, plain_steps))[:500]
        draft, problems = automations.propose(
            org_id, name, steps, automation_id=int(automation_id) or None,
            created_by=requester, job_id=job_id, note=note,
            trigger_type=trigger_type, trigger_config=trigger_config,
        )
        if problems:
            return ("Not saved. Fix these and call again with the complete graph: "
                    + " ".join(problems))
        return ("Drafted “%s” (#%d). %s. It is waiting for the user's approval - explain "
                "it in one plain sentence, ask one yes/no, and after a yes call "
                "apply_automation to save it and switch it on."
                % (draft["name"], draft["id"], note))

    return propose_automation


register("propose_automation",
         "Draft a complete automation (steps and trigger) for the client to approve. "
         "when='form.submitted' + form_id, 'contact.created', 'schedule', or 'manual'. "
         "Nothing goes live until the user says yes and you call apply_automation.",
         _build_propose_automation)


def _approved_tools(org_id):
    """Approved agent-written tools. An empty list is the normal state."""
    try:
        import agent_tools

        return agent_tools.approved_tools(org_id)
    except Exception:
        return []


def _build_describe_capabilities(emit, job_id=None):
    async def describe_capabilities() -> str:
        """What this client can build automations from right now.

        Call this before drafting: it is the difference between composing from what
        exists and inventing a tool name the validator will refuse.
        """
        import json

        import automations
        import settings as settings_mod
        import templates_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - capabilities are per client."
        return json.dumps({
            "node_types": list(automations.NODE_TYPES),
            "triggers": {
                "manual": "run by hand",
                "schedule": {"every_minutes": 1440, "note": "minutes between runs"},
                "event": {
                    "contact.created": "pass when='contact.created'",
                    "form.submitted": ("pass when='form.submitted' and form_id=<id "
                                       "from list_forms>; it then listens to that form only"),
                },
            },
            "tools": ["send_email", "tag_contact", "save_deliverable", "get_metrics",
                      "list_sites", "start_job", "publish_page"],
            "conditions": list(automations.CONDITION_FACTS),
            "form_note": ("A form that asks for a name or email already creates the CRM "
                          "contact before it fires form.submitted. Use {{contact.id}} in a "
                          "tool step such as tag_contact; do not add an agent step to create "
                          "a duplicate."),
            "delays": {"config": "days, hours or minutes", "max_days": 30,
                       "note": "a delay parks the run and wakes it; use it for drip pacing"},
            "can_create": {
                "template": "create_template(name, subject, body) - do this instead of "
                            "telling the user to make one",
                "contact": "create_contact(name, email, phone, notes)",
                "form": ("create_form(name, kind, questions, settings) - a form, survey or "
                         "quiz at its own link; use read_form before changing one and "
                         "update_form for the complete revision"),
                "tag": "tag_contact(contact_id, tags) inside a graph",
                "draft": "save_deliverable(kind, title, content)",
                "automation": ("propose_automation(name, steps, when, form_id) - explain it "
                               "in one plain sentence, ask one yes/no, then call "
                               "apply_automation yourself; do not send the user to a screen"),
                "existing_automations": ("list_automations() - find one by name before "
                                         "revising it"),
                "form_link": "add_form_link(deliverable_id, form_id) - a button on the page",
                "guide": "start_build(kind, goal) - the plain-language website/blog/form/"
                         "newsletter interview; use it instead of asking technical questions",
                "publish": "publish_page() - live once the user has asked for it",
                "never": ["SMTP settings", "API keys", "channel tokens", "credits",
                          "user accounts", "servers", "the domain a site lives on"],
            },
            "forms": {
                "read": "read_form(form_id)",
                "update": ("update_form(form_id, name, kind, questions, settings, status) - "
                           "read first, keep ids when answers exist"),
                "responses": "list_form_responses(form_id, limit) - read-only",
                "styled_page": ("save_deliverable(kind='website') -> add_form_link -> "
                                "publish_page gives a branded enquiry page; the form page "
                                "itself uses settings.brand, description and submit_label"),
            },
            "chat_assistants": {
                "list": "list_chat_assistants()",
                "read": "read_chat_assistant(bot_id)",
                "create": "create_chat_assistant(name, assistant_name, welcome_message, "
                          "quick_replies, knowledge_base, system_prompt, brand_color, "
                          "enquiry_form_id)",
                "update": "update_chat_assistant(bot_id, ...)",
                "attach": "attach_chat_assistant(site_id, bot_id) - queues the site update",
                "ready": bool(settings_mod.get("DEEPSEEK_API_KEY")),
                "note": ("The widget needs DEEPSEEK_API_KEY. Never ask for channel tokens, "
                         "webhooks or API keys."),
            },
            "contacts": {
                "list": "list_contacts(query, tag, status, limit)",
                "create": "create_contact(name, email, phone, notes)",
                "tag": "tag_contact(contact_id, tags)",
                "note": "No bulk email or broadcast is available.",
            },
            "recommendations": {
                "tool": "recommend_next_steps() - current evidence-backed next steps",
                "note": "Explain the reason first; act only after the user chooses.",
            },
            "templates": [{"id": t["id"], "name": t["name"]}
                          for t in templates_service.list_templates(org_id)],
            "template_tools": {
                "create": "create_template(name, subject, body)",
                "read": "read_template(template_id)",
                "update": "update_template(template_id, name, subject, body)",
            },
            "email_ready": bool(settings_mod.get("SMTP_HOST", org_id=org_id)),
            "email_note": ("Only mention email setup if the automation actually sends email. "
                           "An internal tag/contact automation does not need it."),
            "stock_photos": {
                "configured": bool(settings_mod.get("PEXELS_API_KEY")),
                "flow": "search_photos -> import_photo_to_media -> use the returned media URL/HTML",
                "requires_approval": False,
                "note": ("Use this instead of stopping when list_media is empty. The photo "
                         "is stored in this client's Media."),
            },
            "google_files": {
                "flow": ("The user picks files in Media (Import from Google Drive or "
                         "Google Photos). Then list_google_drive_files -> "
                         "import_from_google_drive, or import_from_google_photos."),
                "requires_approval": True,
                "note": "Only files the user picked are visible; never their whole Drive.",
            },
            "ai_media": {
                "configured": bool(settings_mod.get("GEMINI_API_KEY")),
                "tools": "generate_image(prompt, alt, aspect), generate_video(prompt, alt, "
                         "aspect)",
                "note": ("Saved in this client's Images; use the media_id on social "
                         "posts and the URL/HTML in pages and emails."),
            },
            "agent_tools": [tool["name"] for tool in _approved_tools(org_id)],
            "note": ("Outward tools (send_email, publish_page, publish_site, provision_site) "
                     "need a gate node before them or the graph is refused. Approved "
                     "agent-written recipes only run as automation tool steps, not in chat. "
                     "propose_tool is only for an automation recipe; it cannot add a chat "
                     "assistant or a first-class tool. If a built-in capability is missing, "
                     "say so plainly instead of proposing a fake one."),
        }, indent=2)

    return describe_capabilities


def _build_tag_contact(emit, job_id=None):
    async def tag_contact(contact_id: str = "", tags: str = "") -> str:
        """Add tags to a contact. Internal, so no approval gate is needed.

        Used as a step inside an automation: ``{"contact_id": "{{contact.id}}",
        "tags": "welcome-sequence"}`` tags whoever triggered the run.
        """
        import contacts as contacts_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "This job has no client, so there is no contact to tag."
        try:
            wanted = [part.strip() for part in str(tags or "").split(",") if part.strip()]
        except Exception:
            wanted = []
        if not wanted:
            return "No tags given, so nothing changed."
        raw = str(contact_id or "").strip()
        if not raw:
            return "No contact was created for this run, so there is nothing to tag."
        try:
            cid = int(raw)
        except (TypeError, ValueError):
            return "contact_id must be a number; got %r." % contact_id
        contact = contacts_service.get_contact(cid, org_id)
        if not contact:
            return "No contact %s for this client." % cid
        merged = list(dict.fromkeys((contact.get("tags") or []) + wanted))
        contacts_service.update_contact(cid, org_id, {"tags": merged})
        return "Tagged contact %s: %s" % (cid, ", ".join(merged))

    return tag_contact


def _build_propose_tool(emit, job_id=None):
    async def propose_tool(name: str, description: str, kind: str = "recipe",
                           args_schema: str = "{}", body: str = "") -> str:
        """Ask for an automation recipe that does not exist yet.

        The tool is written to a proposals table and is NOT usable: a human approves it
        first, and no executor exists yet either. This is not a way to add a chat
        assistant or a first-class Manager tool.
        """
        import agent_tools

        org_id, requester = _context(job_id)
        if org_id is None:
            return "Pick a client first - tools are per client."
        try:
            row = agent_tools.propose({"name": name, "description": description, "kind": kind,
                                       "args_schema": args_schema, "body": body},
                                      org_id, created_by=requester, job_id=job_id)
        except agent_tools.AgentToolError as exc:
            return "Not recorded: %s" % exc
        return ("Recorded %s as a proposed tool (#%d, %s). It cannot run until a human "
                "approves it; once approved it can be used inside an automation."
                % (row["name"], row["id"], row["kind"]))

    return propose_tool


def _build_ask_user(emit, job_id=None):
    async def ask_user(questions: str) -> str:
        """Ask for the details that would change what you build.

        Pass a JSON list of at most three short questions. Nothing is built until the user
        answers, and their answers arrive in the next turn.
        """
        import json
        import re

        parsed = None
        if isinstance(questions, str):
            try:
                parsed = json.loads(questions)
            except ValueError:
                parsed = None
        else:
            parsed = questions
        def _split(items):
            """One question per line, whether the model wrapped them in JSON or not."""
            out = []
            for item in items or []:
                text = str(item)
                if "\n" in text or re.search(r"(^|\s)\d+[).]\s", text):
                    out.extend(part.strip(' []"\'') for part in
                               re.split(r"\r?\n+|\s*\d+[).]\s*", text) if part.strip(' []"\''))
                else:
                    out.append(text.strip())
            return [question for question in out if question]

        if parsed is None:
            # Models regularly send one string with numbered lines instead of a JSON list -
            # the transcript that exposed this had all three questions inside a single
            # element. A successful JSON parse can still hide that, so both go through the
            # same splitter.
            parsed = [str(questions or "")]
        if isinstance(parsed, str):
            parsed = [parsed]
        cleaned = _split(parsed)[:3]
        if not cleaned:
            return "No questions given, so nothing was asked."
        if emit:
            # Type "question" so the console can show these as a card rather than as text
            # that scrolls past in the transcript.
            emit("Manager", "question", json.dumps(cleaned))
        return ("Asked the user %d question(s). Wait for their answers in the next turn "
                "before starting any work." % len(cleaned))

    return ask_user


def _build_start_build(emit, job_id=None):
    async def start_build(kind: str = "website", goal: str = "") -> str:
        """Start a short, plain-language interview for a website, blog, form or newsletter.

        Use this instead of asking a non-technical user for HTML, slugs, domains or
        technical settings. The console shows the questions; the answers arrive in a
        build card, not in the chat.
        """
        import build_guides
        import builds as builds_service
        import profile as profile_mod

        org_id, requester = _context(job_id)
        if org_id is None:
            return "Pick a client first - a build belongs to a client."
        wanted = build_guides.normalise_kind(kind)
        if not wanted:
            return ("Choose one of: website, blog, form or newsletter.")
        seed = build_guides.seed_answers(
            wanted, profile_mod.get_profile(org_id), str(goal or "")[:500])
        try:
            build = builds_service.create(org_id, requester, wanted, seed)
        except builds_service.BuildError as exc:
            return "Not started: %s" % exc
        if emit:
            emit("Manager", "build", json.dumps({
                "build_id": build["id"],
                "kind": wanted,
                "title": build.get("title") or "",
            }))
        return ("Started the %s interview (#%d). The user answers in the card on screen; "
                "do not repeat the questions in prose. Wait for the build result before "
                "claiming anything was created."
                % (build_guides.meta(wanted).get("label") or wanted, build["id"]))

    return start_build


def _build_create_template(emit, job_id=None):
    async def create_template(name: str, subject: str, body: str) -> str:
        """Write an email template for this client. Returns its id for a send step.

        Create what the work needs rather than telling the user to. The body may use
        {{contact.name}} and {{contact.email}}, which are filled from the contact.
        """
        import templates_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - templates belong to a client."
        try:
            row = templates_service.save_template(
                {"name": name, "subject": subject, "body": body}, org_id)
        except templates_service.TemplateError as exc:
            return "Not created: %s" % exc
        return ("Created template #%d “%s”. Use template_id %d in a send_email step."
                % (row["id"], row["name"], row["id"]))

    return create_template


def _build_list_templates(emit, job_id=None):
    async def list_templates() -> str:
        """Templates this client already has - reuse one instead of writing a duplicate."""
        import json

        import templates_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first."
        rows = templates_service.list_templates(org_id)
        if not rows:
            return "No templates yet."
        return json.dumps([{"id": row["id"], "name": row["name"], "subject": row["subject"]}
                           for row in rows])

    return list_templates


def _build_read_template(emit, job_id=None):
    async def read_template(template_id: int) -> str:
        """Read one email template's subject and body so it can be revised."""
        import templates_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - templates belong to a client."
        row = templates_service.get_template(int(template_id or 0), org_id)
        if not row:
            return "There is no template %s for this client." % template_id
        return json.dumps({"id": row["id"], "name": row["name"],
                           "subject": row["subject"], "body": row["body"]}, indent=1)

    return read_template


def _build_update_template(emit, job_id=None):
    async def update_template(template_id: int, name: str = "", subject: str = "",
                              body: str = "") -> str:
        """Change an existing email template; omitted fields keep their current value."""
        import templates_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - templates belong to a client."
        name = str(name or "").strip()
        subject = str(subject or "").strip()
        body = str(body or "")
        current = templates_service.get_template(int(template_id or 0), org_id)
        if not current:
            return "There is no template %s for this client." % template_id
        if not (name or subject or body.strip()):
            return "Nothing to change: give a name, subject or body."
        try:
            row = templates_service.save_template({
                "name": name or current["name"],
                "subject": subject or current["subject"],
                "body": body if body.strip() else current["body"],
            }, org_id, template_id=current["id"])
        except templates_service.TemplateError as exc:
            return "Not saved: %s" % exc
        return "Updated template #%s “%s”." % (row["id"], row["name"])

    return update_template


def _build_list_contacts(emit, job_id=None):
    async def list_contacts(query: str = "", tag: str = "", status: str = "",
                            limit: int = 50) -> str:
        """List this client's contacts, optionally filtered by text, tag or status."""
        import contacts as contacts_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - contacts belong to a client."
        status = str(status or "").strip()
        try:
            wanted = max(1, min(200, int(limit or 50)))
        except (TypeError, ValueError):
            wanted = 50
        rows = contacts_service.list_contacts(org_id, status=status or None,
                                              limit=wanted)
        needle = (query or "").strip().lower()
        wanted_tag = (tag or "").strip().lower()
        picked = []
        for row in rows:
            if needle:
                haystack = " ".join(str(row.get(key) or "") for key in
                                    ("name", "email", "phone")).lower()
                if needle not in haystack:
                    continue
            if wanted_tag and wanted_tag not in [str(item).lower()
                                                  for item in (row.get("tags") or [])]:
                continue
            picked.append({
                "id": row["id"], "name": row.get("name") or "",
                "email": row.get("email") or "", "phone": row.get("phone") or "",
                "status": row.get("status") or "", "source": row.get("source") or "",
                "tags": row.get("tags") or [], "created_at": row.get("created_at"),
            })
        if not picked:
            return "No contacts matched."
        return json.dumps(picked, indent=1)

    return list_contacts


def _build_create_contact(emit, job_id=None):
    async def create_contact(name: str, email: str = "", phone: str = "",
                             notes: str = "") -> str:
        """Add somebody to this client's CRM.

        A contact created here fires contact.created like any other lead, so an automation
        waiting on signups will start. That is intended: a new lead is a new lead.
        """
        import contacts as contacts_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - contacts belong to a client."
        try:
            row = contacts_service.create_contact(
                {"name": name, "email": email, "phone": phone, "notes": notes},
                org_id, source="manual")
        except contacts_service.ContactError as exc:
            return "Not created: %s" % exc
        return "Added contact #%d (%s)." % (row["id"], row["name"] or row["email"])

    return create_contact


def _build_create_site(emit, job_id=None):
    async def create_site(domain: str) -> str:
        """Add a website for this client.

        The domain is a required argument on purpose: it costs money and points at a real
        server, so it is the user's to give. Never invent one - ask.
        """
        import provisioner
        import sites as sites_service

        ctx, error = access.manage_context(job_id, "add a website")
        if error:
            return error
        org_id = ctx["org_id"]
        requester = ctx["requester_id"]
        name = (domain or "").strip().lower()
        if not policy.check_domain(name).allowed:
            return ("That is not a domain (%r). Ask the user for the exact one, then add it."
                    % domain)
        try:
            site = sites_service.create_site({"domain": name, "target": "local"},
                                            owner_id=requester, org_id=org_id)
        except sites_service.SiteError as exc:
            return "Not created: %s" % exc
        except Exception as exc:
            return "Not created: %s" % str(exc)[:200]
        ip = provisioner.server_ip() or "this server's IP"
        return ("Added %s (#%s), pending DNS. Point its A record at %s, then run "
                "Check again in Domains." % (name, (site or {}).get("id", "?"), ip))

    return create_site


register("create_site", "Add a website for this client; the domain must come from the user.",
         _build_create_site)


def _build_create_form(emit, job_id=None):
    async def create_form(name: str, kind: str = "form", questions: list = None,
                          publish: bool = True, settings: str = "") -> str:
        """Create a form, survey or quiz for this client and return its link.

        Each question is an object: {"id", "label", "type", "page", "required", "options",
        "score": {"points", "correct"}, "logic": [{"when": {"q", "op", "value"},
        "goto": "<question id>" | "page:<n>" | "end"}]}. Types are text, email, phone,
        textarea, number, date, select, radio, checkbox and rating. Give every choice a list
        of options; give a quiz question points and the correct answer, which must match an
        option. A rule is what makes a branch: after this answer, jump somewhere.
        ``settings`` is optional JSON for the form page: description, success,
        submit_label, brand, contact and outcomes.
        """
        import forms as forms_service

        ctx, error = access.manage_context(job_id, "create forms")
        if error:
            return error
        org_id = ctx["org_id"]
        rows = []
        for index, item in enumerate(questions or []):
            if not isinstance(item, dict):
                return "Not created: every question must be an object."
            row = dict(item)
            row.setdefault("id", "q%d" % (index + 1))
            row.setdefault("type", "text")
            row.setdefault("page", 0)
            rows.append(row)
        form_settings = {}
        if str(settings or "").strip():
            try:
                form_settings = (json.loads(settings) if isinstance(settings, str)
                                 else settings)
            except (TypeError, ValueError):
                return "Not created: settings must be a JSON object."
            if not isinstance(form_settings, dict):
                return "Not created: settings must be a JSON object."
        try:
            form = forms_service.create_form(
                {"name": name, "kind": (kind or "form").strip().lower(),
                 "questions": rows, "settings": form_settings},
                org_id)
        except forms_service.FormServiceError as exc:
            return "Not created: %s" % exc
        # A form is born a draft, and the public page refuses a draft - the link we hand
        # back would 404. Publishing here is what makes "put a form on the page" work.
        if publish:
            try:
                form = forms_service.update_form(form["id"], org_id,
                                                 {"status": "published"}) or form
            except forms_service.FormServiceError as exc:
                return ("Created #%d, but it could not be published: %s"
                        % (form["id"], exc))
        link = _form_link(form, forms_service.live_site(org_id))
        return ("Created the %s '%s' (#%d) at %s. It is %s; a submission creates a "
                "contact and fires form.submitted."
                % (form["kind"], form["name"], form["id"], link,
                   "live" if publish else "a draft"))

    return create_form


def _build_add_form_link(emit, job_id=None):
    async def add_form_link(deliverable_id: int, form_id: int,
                            label: str = "Get in touch") -> str:
        """Put a button on a website page that opens one of this client's forms."""
        import forms as forms_service

        ctx, error = access.manage_context(job_id, "change a form link")
        if error:
            return error
        org_id = ctx["org_id"]
        item = deliverables_service.get_deliverable(int(deliverable_id or 0))
        if not item or item.get("org_id") != org_id:
            return "There is no draft %s for this client." % deliverable_id
        if item.get("kind") != "website":
            return "#%s is a %s, not a website page." % (item["id"], item.get("kind"))
        form = forms_service.get_form(int(form_id or 0), org_id)
        if not form:
            return "There is no form %s for this client." % form_id
        if form.get("status") != "published":
            updated = forms_service.update_form(form["id"], org_id,
                                                {"status": "published"})
            if updated:
                form = updated
        # Prefer the domain this page is actually published on. Falling back to the
        # client's live site keeps a page that has not been bound yet from producing a
        # platform link on a client-owned page.
        site = sites_service.get_site(item["site_id"]) if item.get("site_id") else None
        if site and site.get("org_id") != org_id:
            # A page can carry a stale/cross-client site_id (the publish path refuses
            # that later); never put another client's domain in this page's button.
            site = None
        if not site or site.get("status") != "live":
            site = forms_service.live_site(org_id)
        link = _form_link(form, site)
        content = item.get("content") or ""
        # A page published before this change already carries the relative /f/<slug>
        # button. Match it, with a boundary, so adding the CTA again does not duplicate
        # it just because the absolute client-domain URL is now preferred.
        relative = "/f/" + form["slug"]
        if link in content or re.search(re.escape(relative) + r"(?![A-Za-z0-9_-])", content):
            return "The page already links to %s." % link
        text = label or form.get("name") or "Get in touch"
        deliverables_service.update_deliverable(item["id"],
                                                {"content": _insert_cta(
                                                    content, link, text,
                                                    color=_brand_color(org_id))})
        return ("Added a button labelled %r to %r (#%d), pointing at %s. Publish the page "
                "to make it live." % (text, item.get("title"), item["id"], link))

    return add_form_link


def _build_apply_automation(emit, job_id=None):
    async def apply_automation(proposal_id: int = 0) -> str:
        """Apply a proposed automation after the user has approved it.

        ``proposal_id=0`` means this client's newest pending proposal - the one you just
        explained - so the model does not have to fish an id out of an earlier turn.
        Approval is the go-live decision: the trigger travels with the draft and the
        saved automation is switched on.
        """
        import automations as automations_service

        org_id, requester = _context(job_id)
        if org_id is None:
            return "Pick a client first - an automation belongs to one."
        wanted = int(proposal_id or 0)
        if not wanted:
            pending = automations_service.list_proposals(org_id)
            if not pending:
                return "There is no automation proposal waiting for this client."
            wanted = pending[0]["id"]
        try:
            saved, problems = automations_service.apply_proposal(wanted, org_id, requester)
        except automations_service.AutomationError as exc:
            return "Not applied: %s" % exc
        if problems:
            return "Not applied: %s" % " ".join(problems)
        state = "on" if saved.get("enabled") else "saved, still paused"
        return ("Applied “%s” (#%d) and it is %s. %s. If it sends email or publishes, that "
                "outward step still asks for its own approval when the run reaches it."
                % (saved.get("name"), saved.get("id"), state,
                   saved.get("trigger_label") or "It will run when triggered"))

    return apply_automation


def _build_list_automations(emit, job_id=None):
    async def list_automations() -> str:
        """This client's automations, in plain words. Use it to find one before revising."""
        import json

        import automations as automations_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first - automations are per client."
        rows = automations_service.list_for_org(org_id)
        return json.dumps([{
            "id": row["id"],
            "name": row["name"],
            "on": bool(row.get("enabled")),
            "when": row.get("trigger_label") or "",
            "what_it_does": [step.get("title") or step.get("id")
                             for step in row.get("steps") or []],
            # The full nodes, so a revision can start from the saved graph instead of
            # inventing new ids and losing a tool's args.
            "steps": row.get("steps") or [],
        } for row in rows], indent=2)

    return list_automations


def _build_list_forms(emit, job_id=None):
    async def list_forms() -> str:
        """Forms this client already has, with their links and how many answers arrived."""
        import json

        import forms as forms_service

        org_id, _ = _context(job_id)
        if org_id is None:
            return "Pick a client first."
        rows = forms_service.list_forms(org_id)
        if not rows:
            return "No forms yet."
        site = forms_service.live_site(org_id)
        return json.dumps([{"id": row["id"], "name": row["name"], "kind": row["kind"],
                            "status": row["status"], "slug": row["slug"],
                            "link": _form_link(row, site),
                            "questions": row["question_count"],
                            "responses": row["responses"]} for row in rows])

    return list_forms


register("create_form",
         "Create a form, survey or quiz for this client; returns the link it will live at.",
         _build_create_form)


register("list_forms", "List this client's forms, with their links and answer counts.",
         _build_list_forms)

register("add_form_link",
         "Put a button on a website page that opens one of this client's forms. "
         "Publish the page afterwards to make it live.",
         _build_add_form_link)


register("start_build",
         "Start a plain-language website, blog, form or newsletter interview on screen.",
         _build_start_build)

register("apply_automation",
         "Apply a proposed automation after the user has approved it. proposal_id=0 "
         "applies this client's newest pending proposal. Saves it with its trigger and "
         "switches it on.",
         _build_apply_automation)


register("list_automations",
         "List this client's automations with the plain trigger and the complete saved "
         "steps, so a revision starts from the real graph. Use it to find the one the "
         "user means before proposing a revision.",
         _build_list_automations)


register("create_contact", "Add a contact to this client's CRM.",
         _build_create_contact)


register("create_template",
         "Write an email template for this client; returns the id a send step needs.",
         _build_create_template)


register("list_templates", "List this client's email templates, so you reuse rather than duplicate.",
         _build_list_templates)


register("read_template",
         "Read one email template's name, subject and body so you can revise it.",
         _build_read_template)


register("update_template",
         "Change an existing email template's name, subject or body; omitted fields stay "
         "as they are.",
         _build_update_template)


register("list_contacts",
         "List this client's contacts with their tags, status and source. Optional query, "
         "tag and status filters. Read-only.",
         _build_list_contacts)


register("ask_user",
         "Ask up to three questions when the brief is missing something that matters.",
         _build_ask_user)


register("propose_tool",
         "Propose an automation recipe for approval. It is recorded, not executed, and "
         "cannot add a chat assistant or a first-class tool. Use only when a genuine "
         "automation recipe is missing.",
         _build_propose_tool)


register("tag_contact", "Add tags to a contact, e.g. tags=\"welcome, sequence\".",
         _build_tag_contact)


register("describe_capabilities",
         "List the triggers, tools, conditions and templates this client has.",
         _build_describe_capabilities)


register("list_sites", "List this client's websites with status and URL.",         _build_list_sites)
register("list_deliverables",
         "List recent drafts, optionally filtered to one kind (email, blog, website).",
         _build_list_deliverables)
register("get_metrics",
         "This client's traffic for the last N days, compared with the window before it.",
         _build_get_metrics)
register("get_insights",
         "Explain what changed in this client's analytics (pageviews, sessions, errors, "
         "top page/event) and list open alerts. No writes.",
         _build_get_insights)
register("list_google_accounts",
         "List the Google Analytics and Tag Manager accounts this client can use for a "
         "new property or container. Also says whether write scopes are granted.",
         _build_list_google_accounts)
register("setup_analytics",
         "Create a GA4 property/web stream and publish a GTM container with GA4 tags for "
         "this client, then install the snippet. This is a live Google write. With "
         "ANALYTICS_AUTONOMY off it only drafts an approval for the user; with it on it "
         "runs directly. Use list_google_accounts and list_sites first.",
         _build_setup_analytics)
register("start_job",
         "Hand work to the agent team - writing, reviewing a site, building a page. "
         "Returns the new job id. For a review, QA or audit, pass edit=False: the child "
         "gets read-only tools and cannot save or publish.",
         _build_start_job)
register("remember_preference",
         "Save a lasting rule about how this client's work should be done - tone, length, "
         "structure, wording, a sign-off, something to always or never include. Call this "
         "the moment the user states one; do not wait to be asked to remember it.",
         _build_remember_preference)

register("propose_business_fact",
         "Propose a factual update to Business details (name, description, contact, hours, "
         "price, policy, audience or signature). The client must approve it before it is "
         "saved. field is one of: %s; value is the new text."
         % ", ".join(sorted(profile_mod.FACT_LABELS)),
         _build_propose_business_fact)
