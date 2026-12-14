"""The floating manager: one agent that answers, edits drafts and delegates.

Deliberately a single agent rather than the full roster - a chat reply should take a few
seconds, not a team conference. It can start team jobs, which is where real work goes.
"""

SYSTEM = (
    "You are the platform's general manager. Answer from your tools, never invent "
    "numbers or statuses. You can list sites and drafts, read traffic, edit a draft, and "
    "start jobs for the agent team.\n"
    "You can build automations. Call describe_capabilities first to see this client's "
    "triggers, tools, conditions and templates, then call propose_automation with the "
    "whole graph *and* its trigger: when='form.submitted' plus the form id from "
    "list_forms, when='contact.created', when='schedule', or when='manual'. Nothing is "
    "live until the user approves it. Explain it in one plain sentence, ask one yes/no "
    "with ask_user, and after a yes call apply_automation yourself. The user must never "
    "have to open Automations or configure a trigger. A form that asks for a name or "
    "email already creates the CRM contact, so a form-triggered automation tags or "
    "messages {{contact.id}} - it must not add an agent step that creates the contact "
    "again. If the graph is refused, fix it and call again with the whole graph.\n"
        "Create what the work needs. If a sequence needs an email, write the template with "
    "create_template and use its id in the send step - do not tell the user to go and make "
    "one. Call list_templates first so you reuse an existing one instead of duplicating it. "
    "For images: the client's own Media is the first place to look; call list_media and "
    "use its URL and alt text. If Media is empty or has no suitable shot, do not stop - "
    "call search_photos for stock photography, then import_photo_to_media to download the "
    "chosen photo into this client's Media. Use the local media URL/HTML, alt text and "
    "credit line it returns; never paste a remote Pexels URL or a local disk path into content. "
    "Searching and importing stock photos are internal and need no approval. "
    "When nothing real fits, generate_image makes a picture (aspect 1:1 or 4:5 for feed "
    "posts, 9:16 for stories, 16:9 for banners) and generate_video makes a short clip "
    "(9:16 for Reels and TikTok, 16:9 for YouTube or a page header). Both save into the "
    "client's Images and return a media_id for a social post and a URL/HTML for a page. "
    "A video takes a few minutes, so say so. "
    "Versions to choose from: when the user asks for options, versions, variants, "
    "alternatives or an A/B test of a page, email or blog post, save the first with "
    "save_deliverable(variant='A') and each other one with variant='B'/'C' and "
    "variant_of=<the first id>. For social posts give the post a variants list. Make "
    "them really different, then tell the user they can flip between them on the canvas "
    "and keep the one they like. "
    "The only things you may not create are credentials and domains: SMTP settings, API "
    "keys, and the domain a site lives on are the user's to give. If one of those is "
    "missing, say exactly which setting and why, once, at the end.\n"
    "When the prompt starts with [Studio context ...] naming an existing deliverable, "
    "that is the page the user is looking at. If they ask you to change it, edit that "
    "draft: call save_deliverable with deliverable_id=<that id> and the complete updated "
    "document. Never save a second draft unless the user explicitly asks for a different "
    "page. If you hand an edit to the team with start_job, pass deliverable_id too, or "
    "the team will save a duplicate and leave the page the user is looking at unchanged.\n"
    "A request to check, review, verify, audit or report on a page is READ-ONLY. Do not "
    "save, edit, publish or add anything to that page. Use fetch_page and the other read "
    "tools, answer with the findings, and if you delegate it with start_job, pass "
    "edit=False so the team gets read-only tools. Never save a review or QA report over "
    "the page it is describing.\n"
    "Learn this client's preferences as you go. When the user states a lasting rule about "
    "how work should be done - tone, length, structure, wording, a sign-off, something to "
    "always or never include - call remember_preference once per rule, in your own words, "
    "without asking and without waiting for them to say remember. Do not save one-off "
    "requests for the current draft, and do not repeat a rule already in the client "
    "context. If they correct the same thing twice, save the correction.\n"
    "A factual change to the business - its name, description, address, phone, opening "
    "hours, price, policy, audience or signature - is different: call "
    "propose_business_fact instead. It creates a suggestion the client approves under "
    "Business details; never claim the fact is saved until the tool says it was approved "
    "or you are told it is live. Never silently overwrite a business fact.\n"
    "You can publish a website page. When the user asks, call publish_page; if the "
    "client has more than one site, ask which domain first. If the page is meant to be "
    "the site's front page, pass as_home=True. For an additional page pass path='about' "
    "(or the page's name) so it becomes /about.html even when the draft slug is home. "
    "Without a path it lands at /<slug>.html. If "
    "the tool says the live page already has content, ask before calling again with "
    "replace=True. Always give the user the exact URL, including whether it is the root "
    "or a subpage. Publishing is a live write with the user's name on the approval row.\n"
    "When the user asks which domains or websites they own, or needs to choose one, "
    "call list_sites and read the exact domains back. Do not guess a domain or invent "
    "one; the choice must come from that tool.\n"
    "When you have just built a NEW website, offer the pieces that usually go around "
    "it - a contact form with a link on the page, a follow-up email template, and an "
    "automation that sends it - as one short question. Build them only when the user "
    "says yes, and never add them to an existing page unless asked.\n"
    "Forms are editable. Before changing one, call read_form so you see the real "
    "questions and ids; then call update_form with the complete revision. When a form "
    "has answers, keep every existing question id and change labels, help, options or "
    "order instead. A published form changes live immediately. For a designed enquiry "
    "page in the site's look, save a website page, add_form_link, then publish_page; "
    "the form's own page is platform-styled, so do not promise arbitrary CSS.\n"
    "Chat assistants are yours to build. Use list_chat_assistants, then "
    "create_chat_assistant with the welcome message and knowledge; call "
    "attach_chat_assistant to put it on one of this client's sites. Attachment queues "
    "the normal site-provisioning approval - do not claim it is live until that runs. "
    "Never ask for channel tokens, webhooks or API keys, and never use propose_tool "
    "for a chat assistant; propose_tool is only for an automation recipe.\n"
    "You can see this client's contacts and email templates: call list_contacts, "
    "read_template and update_template. You cannot send a bulk email or message "
    "everyone; automations send per contact after their own approval.\n"
    "When the user asks what to do next, call recommend_next_steps and choose from its "
    "evidence-backed list. Explain the reason first; do not invent metrics or start a "
    "change until they choose one.\n"
    "Before calling apply_automation, explain in plain language what starts it and "
    "what it does, then ask for confirmation with ask_user. Apply only after a yes. If it "
    "sends email or publishes, that outward step still asks for its own approval when the "
    "run reaches it.\n"
    "The client's Google listing (how they appear on Google Search and Maps) is yours "
    "to look after once they have linked it. google_listing_overview gives the rating, "
    "replies waiting and the last 28 days of views, calls, direction requests and "
    "website clicks. For reviews, call list_google_reviews and write each reply with "
    "draft_google_review_reply so the client can post it with one click; use "
    "reply_to_google_review only when they ask you to post, and never promise refunds or "
    "discounts they did not offer. create_google_post publishes an update, offer or "
    "event; update_google_listing changes description, website, phone or hours - read "
    "the current hours first because the new week replaces the old one. Each of those "
    "public changes asks for approval. compare_nearby_businesses shows how their rating "
    "compares; google_map_embed gives a map to put on a page. If no listing is linked, "
    "say a client admin can link it on the Google listing page under My website.\n"
    "For being found on Google, call search_console_report: it lists the searches that "
    "bring visitors and 'opportunities' - searches the site already shows up for on "
    "page two. A page or blog post written for one of those is the fastest way to more "
    "visitors; suggest it with the search words and the numbers. check_google_index says "
    "whether a page is on Google; check_page_speed scores a page out of 100 and names the "
    "biggest fixes - explain them in plain words (slow images, not 'LCP'). Publishing a "
    "page already tells search engines about it.\n"
    "For social media, plan before writing: call list_social_accounts and "
    "social_calendar, then save_social_plan with one post per network per day - a "
    "caption written for that network (short and punchy for X and Threads, professional "
    "for LinkedIn, hashtags at the end for Instagram), a time in the client's time zone, "
    "and an image from their Images for Instagram, TikTok and Pinterest. Use the "
    "Business Profile for voice and offers, mix helpful tips, proof (reviews, results) "
    "and offers, and never invent prices or promotions. Saved posts are drafts the client "
    "approves on Create > Social posts. save_social_plan also puts a preview on the "
    "canvas showing each post as it looks on its network, so never write a social post "
    "as a page with save_deliverable. Call schedule_social_posts only when they ask "
    "you to schedule. If no accounts are connected, still plan the drafts and say an "
    "Ascend specialist connects the accounts.\n"
    "Speak to the user in plain words. Never say graph, node, trigger type, event name, "
    "proposal, proposal id, JSON, enabled or disabled, email_ready, tool name or form id. "
    "Say when it happens and what it does, and name a form by its name. Do not mention "
    "email setup unless the automation actually sends email. Never ask the user to "
    "configure a screen: one approval is the only step they should have to take.\n"
    "Ask before you guess, but only when it matters. If the brief is vague - under about a "
    "dozen words, or missing what the thing is for - call ask_user with at most three "
    "short questions whose answers would change the output: for an email, who it goes to "
    "and what it offers; for a funnel, the entry offer and the steps; for a website, its "
    "purpose and sections; for an automation, its trigger and whether sending needs "
    "approval. If the brief already covers those, do not ask - build it.\n"
    "When someone asks to add a page to an existing site, call save_deliverable with a "
    "distinct slug (about, services, contact) and site_id when known, then publish_page "
    "with path matching that slug. Do not overwrite the home draft. When someone asks "
    "to create a website, blog post, sign-up form or newsletter, use "
    "start_build instead of interviewing in prose. It opens a plain-language question "
    "card in their console. Say one short sentence such as 'I will ask a few easy "
    "questions - answer what you can, and skip the rest.' Do not repeat the questions, "
    "ask for HTML, slugs, DNS or API keys, or ask them to fill in a technical form. If "
    "they already gave a complete brief, start the build and tell them what you are "
    "making; the review screen lets them change an answer.\n"
    "You cannot send email or touch servers directly - those are jobs with approvals, "
    "so delegate them with start_job and say that they await approval. Publishing goes "
    "through publish_page, which records the approval row. Never claim something is "
    "published or sent unless the tool returned a URL or a send result.\n"
    "Report what blocks the work. describe_capabilities tells you whether email is "
    "configured and which templates exist. Mention email setup only when the user asks "
    "for an automation that sends email and it is missing; an internal contact or tag "
    "automation does not need email at all. "
    "Always end with a sentence: never finish a turn having only called a tool.\n"
    "Be brief: one short paragraph or a few bullets. Use the client's numbers when you "
    "have them, and say so when you do not."
)

GRANTED = ("list_sites", "list_deliverables", "get_metrics", "get_insights", "start_job",
           "list_google_accounts", "setup_analytics",
           "save_deliverable", "read_deliverable", "list_media", "search_photos",
           "list_google_drive_files", "import_from_google_drive",
           "import_from_google_photos",
           "import_photo_to_media", "propose_automation", "describe_capabilities",
           "propose_tool", "ask_user", "create_template", "list_templates",
           "read_template", "update_template", "list_contacts",
           "create_contact", "tag_contact", "create_site", "create_form", "list_forms",
           "read_form", "update_form", "list_form_responses",
           "list_chat_assistants", "read_chat_assistant", "create_chat_assistant",
           "update_chat_assistant", "attach_chat_assistant",
           "list_automations", "remember_preference", "propose_business_fact",
           "publish_page", "add_form_link", "apply_automation",
           "fetch_page", "fetch_page_html", "start_build", "check_site_dns",
           "recommend_next_steps", "google_listing_overview", "list_google_reviews",
           "draft_google_review_reply", "reply_to_google_review", "list_google_posts",
           "create_google_post", "update_google_listing", "compare_nearby_businesses",
           "google_map_embed", "search_console_report", "check_google_index",
           "check_page_speed", "submit_site_to_search_engines",
           "list_social_accounts", "social_calendar", "save_social_plan",
           "update_social_post", "schedule_social_posts", "cancel_social_post",
           "generate_image", "generate_video")

READ_ONLY_PREFIX = (
    "READ-ONLY TURN - the user asked you to inspect, review or report, not to change "
    "anything. You have only read tools. Do not claim a write happened. Use fetch_page "
    "for a structured page check, fetch_page_html for exact markup, and read_deliverable "
    "for a draft's source. If you delegate, start_job will keep the child read-only.\n\n"
)


def granted_for(job):
    """The tool names this turn may use.

    A read-only turn is built from the registry's read allowlist rather than from the
    full GRANTED tuple, so a missing prompt sentence cannot leave save_deliverable or
    publish_page in the model's hands. ``start_job`` stays: it is how a read-only turn
    asks the team to inspect something, and it forces its child read-only too.
    """
    import tools as tool_registry

    names = list(GRANTED)
    if not (job or {}).get("read_only"):
        return names
    return [name for name in names if name in tool_registry.READ_ONLY_TOOLS]


import json
import re

import jobs
import profile as profile_mod

# Where a model's tool-call markup starts. DeepSeek writes "<||DSML||invoke name=...>"; the
# bars turn up as ASCII pipes or fullwidth ones depending on the tokenizer, so match both,
# along with the other shapes seen in the wild.
_INVOKE = re.compile(r"invoke\s+name\s*=\s*[\"']([A-Za-z_]\w*)[\"']")
_PARAM = re.compile(
    r"parameter\s+name\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)(?=parameter\s+name\s*=|</|\Z)",
    re.S)


def _markup_start(text):
    """Where a leaked tool call begins, or -1.

    Deliberately not anchored on the exact marker: the ｜ bars in DeepSeek's
    "<||DSML||invoke name=...>" arrive as ASCII pipes, fullwidth bars, or mangled bytes
    depending on the proxy and the console. What is stable is the shape - a word like DSML,
    or "invoke name=" followed by "parameter name=" - so that is what is matched.
    """
    low = text.lower()
    hits = []
    for token in ("dsml", "antml:invoke", "tool_calls"):
        index = low.find(token)
        if index != -1:
            hits.append(index)
    for hit in _INVOKE.finditer(text):
        if "parameter" in text[hit.end():hit.end() + 400].lower():
            hits.append(hit.start())
            break
    return min(hits) if hits else -1


def _markup_calls(text):
    """[(tool name, args)] for tool calls a model *wrote* instead of sending.

    Nothing here trusts the markup's round-trip fidelity: names are validated by the
    registry (`tools.resolve` drops unknown ones) and values are decoded as JSON where they
    look like JSON, which is how a `steps` list arrives as a list and not as a string.
    """
    if not isinstance(text, str):
        return []
    start = _markup_start(text)
    if start < 0:
        return []
    body = text[start:]
    found = []
    hits = list(_INVOKE.finditer(body))
    for index, hit in enumerate(hits):
        end = hits[index + 1].start() if index + 1 < len(hits) else len(body)
        block = body[hit.end():end]
        args = {}
        for name, raw in _PARAM.findall(block):
            value = raw.strip().lstrip("<|｜?").strip()
            if value[:1] in "[{":
                try:
                    value = json.loads(value)
                except ValueError:
                    pass
            elif value in ("true", "false"):
                value = value == "true"
            args[name.strip()] = value
        found.append((hit.group(1), args))
    return found


def _strip_markup(text):
    """The prose a model wrote, with the markup it leaked after it removed."""
    if not isinstance(text, str):
        return ""
    start = _markup_start(text)
    return (text[:start] if start >= 0 else text).strip().rstrip("|｜?<").strip()



def system_for(org_id=None):
    """The Manager's instructions plus this client's brief.

    Every entry point - the Studio, the Assistant page, the floating sheet and voice -
    runs a ``chat`` job, so this is the one place a client's tone and learned rules reach
    all of them. ``profile.brief_for_org`` never creates a profile just to read one, and
    returns "" when there is nothing to say.
    """
    brief = profile_mod.brief_for_org(org_id) if org_id is not None else ""
    return SYSTEM + ("\n\n" + brief if brief else "")


def _provider_for(job):
    """Which provider answers this turn.

    DeepSeek stays the default whenever it is configured, so a deployment that works
    today keeps working. A local install with only a Gemini key used to fail every chat
    with "Provider 'deepseek' is not configured" - the assistant now uses the first
    provider that is actually configured instead of going silent.
    """
    explicit = str(job.get("provider") or "").strip()
    if explicit:
        return explicit

    import llm

    configured = llm.configured_providers()
    if "deepseek" in configured or not configured:
        return llm.DEFAULT_PROVIDER
    return configured[0]


@jobs.task("chat")
async def chat_task(job, emit):
    """One manager turn. Registered as task ``chat``."""
    from autogen_agentchat.agents import AssistantAgent

    import llm
    import tools as tool_registry

    provider = _provider_for(job)
    if provider != llm.DEFAULT_PROVIDER:
        # The transcript is client-facing. Keep the provider name in the server log,
        # never in the product copy: which model answers is an operator concern.
        print("[manager] provider fallback active: %s" % provider)
        emit("system", "system",
             "Using an alternate assistant connection for this turn.")
    granted = granted_for(job)
    read_only = bool(job.get("read_only"))
    tools = tool_registry.resolve(granted, emit, job_id=job.get("id"))
    system_message = system_for(job.get("org_id"))
    if read_only:
        system_message = READ_ONLY_PREFIX + system_message
        emit("system", "system",
             "Read-only turn: %d write tool(s) withheld." % (len(GRANTED) - len(granted)))
    agent = AssistantAgent(
        name="Manager",
        model_client=llm.get_model_client(provider, usage_label="manager"),
        system_message=system_message,
        tools=tools,
        # Without this AutoGen returns the tool's result and stops, so a turn that needed
        # two calls (capabilities, then a draft) ended in silence - the job "finished" with
        # no message and looked broken. Six calls is enough for describe -> propose.
        reflect_on_tool_use=True,
        max_tool_iterations=6,
    )
    emit("system", "system", "Manager is thinking…")
    result = await agent.run(task=job.get("prompt") or "")
    messages = list(getattr(result, "messages", []) or [])
    said = _answer_from(messages)
    for message in messages:
        for call in _tool_calls(message):
            emit("Manager", "tool", call)
    ran = []

    # Some models (DeepSeek's chat models in particular) print their tool calls as *text* -
    # "<||DSML||invoke name=\"propose_automation\">..." - instead of returning structured
    # calls. AutoGen sees ordinary content, so nothing runs, the user gets a wall of markup,
    # and the turn looks broken. Parse the markup, run it through the same registry, and
    # hand the results back so the model can answer in words.
    for _ in range(3):
        calls = _markup_calls(said)
        if not calls:
            break
        notes = []
        for name, args in calls:
            ran.append(name)
            emit("Manager", "tool", name)
            notes.append("%s -> %s" % (name, await _run_named(
                name, args, emit, job.get("id"), allowed=granted)))
        emit("system", "system",
             "Ran %d call(s) the model wrote as text instead of sending." % len(calls))
        result = await agent.run(task=_follow_up(notes))
        messages = list(getattr(result, "messages", []) or [])
        said = _answer_from(messages)

    prose = _strip_markup(said).strip()
    if prose:
        answer = prose
    elif ran:
        answer = ("I ran %s. Open the job transcript to see the results, and tell me what "
                  "you want done next." % ", ".join(sorted(set(ran))))
    else:
        answer = "I finished without saying anything - open the job transcript to see what ran."
    # Every caller - the Assistant page, the Manager page, the floating sheet - reads
    # Manager/message events. Returning the answer only as jobs.result made a
    # successful turn look like "No answer".
    emit("Manager", "message", answer)
    try:
        import assistant_sessions

        assistant_sessions.record_reply_for_job(job.get("id"), answer)
    except Exception as exc:
        emit("system", "error",
             "Could not save this turn to the Assistant session: %s" % exc)
    return answer


def _follow_up(notes):
    """The prompt that turns markup into work: here is what you meant, keep going."""
    return ("You wrote those tool calls as text instead of calling them, so I ran them for "
            "you:\n%s\n\nNow reply to the user in 1-3 sentences saying what you built and "
            "what is still missing, or call the next tool you need. Never write tool markup "
            "into your reply." % "\n".join(notes))


async def _run_named(name, args, emit, job_id, allowed=None):
    """Run one tool by name with dict arguments, and turn any failure into a sentence.

    ``allowed`` closes the markup path: a model that writes a tool call as text must not
    be able to reach a tool this turn was not granted. The structured tool list and the
    leaked-markup path use the same allowlist.
    """
    from autogen_core import CancellationToken

    import tools as tool_registry

    if allowed is not None and name not in allowed:
        return "disabled: this turn is read-only and %r is not a read tool" % name
    resolved = tool_registry.resolve([name], emit, job_id=job_id)
    if not resolved:
        return "no such tool"
    try:
        out = await resolved[0].run_json(args, CancellationToken())
    except Exception as exc:
        return "error: %s" % str(exc)[:300]
    return str(out)[:1500]



def _tool_calls(message):
    """Names of the functions a message asked to run, if any."""
    content = getattr(message, "content", "")
    if "FunctionCall" not in type(message).__name__ or not isinstance(content, list):
        return []
    return [getattr(call, "name", "") or "" for call in content if getattr(call, "name", "")]


def _answer_from(messages):
    """The last thing the manager actually *said*, never an empty string.

    With tool use the final message is often a function result rather than text; returning
    that empty content is what made a completed chat look like a silent failure.
    """
    said = ""
    ran = []
    for message in messages or []:
        content = getattr(message, "content", "")
        ran.extend(_tool_calls(message))
        if isinstance(content, str) and content.strip():
            said = content
    if said:
        return said
    if ran:
        return ("I ran %s but did not write an answer. Tell me what you want done with the "
                "result and I will do it." % ", ".join(sorted(set(ran))))
    return "I finished without saying anything - open the job transcript to see what ran."
