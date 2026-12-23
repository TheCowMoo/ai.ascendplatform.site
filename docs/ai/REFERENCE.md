# AI Reference — AscendPlatform

This is the current-state map. For how to start work, read `AGENTS.md` first. For task
procedures, use `RECIPES.md`. For the generated inventory, use `INDEX.md`.

## Product in one page

AscendPlatform is an agency-managed AI growth platform. The agency operates it and each
client gets an isolated workspace. The product combines:

- Business Profile -> AI knowledge base and tone
- AI Studio and background agent jobs
- Websites, landing pages, blogs, emails and media
- Forms, contacts, conversations and chatbots
- Analytics, hosting, credits and approvals
- A private agency console for onboarding, support and infrastructure

## Two surfaces

| Surface | Route prefix | Audience | Rule |
|---|---|---|---|
| Client Workspace | `#/app/*` | client_admin / member | Never show agency-only data or controls |
| Platform Console | `#/platform/*` | owner only | Router redirects clients to their workspace |

Roles: `owner` (agency), `client_admin` (workspace admin), `member` (read/use). A user is
attached to one `org_id`; an owner is attached to none and can act as a client through
the workspace switcher (`POST /api/session/org`).

## Runtime

```text
browser -> Caddy (TLS)
          -> ASGI: FastAPI (SSE/providers) + Flask via a2wsgi
             -> PostgreSQL through SQLAlchemy Core / db.Connection
             -> Redis + arq worker when JOB_BACKEND=redis
             -> Caddy admin API / SSH hosts for site provisioning
             -> external providers (LLMs, Pexels, Meta, GHL, Google, SMTP)
```

Entrypoints:

- `asgi.py` — production ASGI app; FastAPI owns `/api/jobs/<id>/stream` and
  `/api/providers`, then mounts Flask at `/`.
- `app.py` — almost all HTTP routes, auth, tenancy, operations and admin API.
- `worker.py` — arq task registration; `runner_loop.py` / `jobs.py` for local execution.
- `alembic/` + `db.metadata` — schema and migrations.

Startup order: `alembic upgrade head` in the app container; `db.init_db()`
(`metadata.create_all`) wherever `db` is imported. Migrations must use
`checkfirst=True` because either path can create tables first.

## Request flow

1. Browser calls `/api/*` with the signed session cookie.
2. Flask decorator (`login_required`, `client_admin_required`, `owner_required`) calls
   `_session_account()`, which reloads the user row.
3. `current_org()` reads only the session; it never trusts a request `org_id`.
4. Service modules query through `db.get_connection()` and enforce `can_access_org()`.
5. Side effects go through policy/approval or a scoped external client.
6. Errors are raised as named service errors and mapped to 400/403/404; cross-tenant
   resources normally answer 404.

## Domain modules

The generated `INDEX.md` has the full route/settings/table inventory. This is the map by
responsibility:

### Identity and tenancy

- `orgs.py` — clients (tenants), plans, status, first admin, and the org-level
  `setup_completed_at` / `setup_dismissed_at` flags for guided onboarding.
- `profile.py` — the Business Profile and the AI knowledge/brief it generates;
  `setup_missing()` is the shared definition of required vs recommended setup facts.
- `user_service.py` — users, roles, status, password, last-owner/last-admin guards,
  `user_events`. Sign-in has a per-IP and per-(IP, email) failure throttle and pays the
  password-hash cost even for an unknown address, so response time is not an
  account-enumeration oracle.
- `invites.py` — hashed single-use invitations.
- `password_resets.py` — hashed, expiring reset tokens and email; the request route
  is also capped per caller address, on top of the per-account throttle.
- `settings.py` — platform/client settings catalogue and resolution.

### Client setup and business knowledge

`GET /api/onboarding` returns the selected client's profile, setup state, required and
recommended gaps, and whether the caller may edit it. `POST /api/onboarding/complete`
requires the business name and description and records the first completion timestamp;
`POST /api/onboarding/dismiss` stops the wizard auto-opening without claiming completion.
The state is on `orgs`, so every admin at one client shares it; `users.onboarded_at` remains
the per-account spoken-welcome flag. New clients start with no setup timestamp, while
migration `0046_client_setup` backfills existing clients as complete.

The wizard writes the existing `business_profiles` row. Those facts feed
`profile.build_knowledge()` and the compact agent brief; there is no separate onboarding
knowledge store. The logo picker uploads through `POST /api/media` and stores the returned
`/media/...` path in `logo_url`, so the widget can inherit it. `GET /api/bots/<id>/public`
converts that stored path to an absolute URL for an embedded widget, while the admin
preview can keep using the relative path. `profile_org()` follows an
operator's acting client when one is selected, and falls back to the platform profile
(org 0) only when the operator has no client selected. Members may read setup state but
cannot edit or complete it.


### AI and jobs

- `agents.py` — roster, team construction, execution.
- `llm.py` — provider clients, live provider probes and usage capture.
- `model_compat.py` — default model names, retired-name replacements and the request
  rules of newer models. Change a default or handle a provider change here only.
- `jobs.py` — job rows/events, task registry, local/redis submission. Event appends
  are serialised per job (PostgreSQL advisory lock) so concurrent writers cannot
  produce the same `seq`; `cancel_job` reports whether it actually changed a job.
- `worker.py`, `scheduler.py` — background execution and scheduled work. The
  coordinator tick runs due automations, delayed wakes, alert evaluation, weekly
  reviews, DNS re-checks and the monthly credit grant. It is independent of
  `SITE_LOG_SYNC_HOURS`, takes a PostgreSQL advisory lock so only one uvicorn worker
  performs a tick, and `SCHEDULER_ENABLED=0` disables all of it. Every due/wake/grant
  claim is atomic, so two workers cannot start or grant the same thing twice.
- `automations.py` — validated step graphs, event/schedule/manual triggers, parked
  approval gates, delayed wakes. A proposal carries its own trigger; approving it saves
  and enables the automation. Form triggers are scoped by `form_id`.
- `manager.py`, `assistant_sessions.py`, `studio.py` — manager chat, Studio state and
  assistant sessions.
- `recommendations.py` — deterministic, evidence-backed next steps from tenant-scoped
  signals (site/form/CRM/chat/analytics/content), a 12-hour cached batch, a manual
  refresh, and an optional `recommendations` job that lets the model rank/reword only
  real candidates. The deterministic batch is the fallback, so a dashboard still works
  with no provider. A manual refresh is coalesced for one minute per client, and an
  open refinement job is not duplicated. `GET /api/recommendations` and the
  refresh/dismiss/done routes are login-scoped; the batch is shared by all users of the
  client, and member responses exclude `audience=admin` cards. A completed assistant
  answer has a separate per-turn batch (`suggestion_turns`) so the chips can reflect the
  current answer and site/draft; it is cached by job id and refined by the lightweight
  `suggestions` job.
- `voice.py` — browser-direct Live voice. The read-only `list_domains` and `suggest_next`
  tools return only the signed-in client's sites and evidence-backed actions; the voice
  client turns both into clickable choices, and the model never supplies a tenant id or a
  domain from memory.
- `tools/` — agent tools; every side-effecting tool must respect policy and approvals.
  An agent-initiated `publish_page`/`publish_site` asks for the same approval card as
  the Publish button; the button and an explicit voice "yes" record the operator's
  decision instead of waiting, which is why they pass `preapproved`.
  `list_automations`, `propose_automation`, `apply_automation` let the manager build and
  turn on an automation after one user approval. `fetch_page` returns a structured page
  check, `fetch_page_html` returns capped raw HTML from an allowed client domain, and
  `read_deliverable` returns a draft's source only when the job's `org_id` owns it. The
  last two are read-only and in the roster for markup inspection; neither can write.
  Marketing tools are split by surface: `tools/forms.py` reads/updates forms and form
  responses; `tools/chat.py` lists/creates/updates chat assistants and attaches one to a
  site; `tools/manager.py` lists contacts and reads/updates email templates; and
  `tools/recommendations.py` exposes the read-only `recommend_next_steps` tool so a
  Manager question uses the same cached evidence instead of inventing ideas. The shared
  `tools/access.py` gate keeps client-admin writes aligned with the console screens, and
  every tool takes its org from the job row.

### Content and website

- `deliverables.py` — blog/funnel/email/website/proposal/asset records.
- `builds.py`, `build_service.py`, `build_guides.py` — guided build sessions.
- `site_builder.py`, `sites.py`, `provisioner.py`, `versions.py` — site records, page
  snapshots, DNS/vhost/provisioning. `domain_rules.py` is the one hostname rule used by
  the UI, `sites.create_site`/`update_site` and the agent tools; a new entry point must
  call it rather than trusting a dotted string. A site may only link a chat assistant
  owned by the same org; `widget_embed.py` injects that bot's `<script>` before
  `</body>` when provisioning, publishing or writing an index page. `POST
  /api/sites/<id>/widget` is the queue-independent repair: it injects the linked bot
  into the stored/live page and writes `index.html` directly, with the same approval
  gate in live mode.
- `google_business.py` — the client's Google Business Profile (Search and Maps listing):
  link a location the client's own grant manages (the agency grant is owner-only),
  sync reviews/details/28-day performance (`google_listing_sync` job, queued by the
  scheduler every 6 hours), AI review-reply drafts (billed like any model call), replies,
  posts, hours/description/phone/website edits, nearby comparison (Places API, platform
  key) and a map embed. Routes in `routes/google_listing.py`; public changes need live
  actions and a client admin. Agent tools in `tools/google_listing.py` (writes go through
  `actions.gate`; read tools are in `READ_ONLY_TOOLS`). UI in `admin/views/google.js`.
- `search_presence.py` — Search Console (link a property the client's own grant sees;
  28-day totals, top searches/pages, close-to-page-one opportunities, slipping searches,
  URL inspection, sitemap submission), PageSpeed Insights checks with history, and the
  after-publish hook called from `deliverables.publish_deliverable` (sitemap.xml,
  robots.txt only if missing, IndexNow key + ping, Search Console sitemap) that runs in
  a background thread and never fails a publish. Daily `search_presence_sync` job.
  Routes in `routes/search_presence.py`, tools in `tools/search_presence.py`, UI in
  `admin/views/seo.js`; recommendation rules `search_page_one`, `speed_up_site`,
  `link_search_console`.
- Sample data on empty pages: Analytics (`sampleAnalytics` in `admin/admin.js`) and
  Google search (`sampleSearch`, `sampleIndex`, `sampleSpeed` in `admin/views/seo.js`)
  draw a preview only while nothing is collected. It always sits inside the labelled
  `sampleBlock` and lives only in the browser, so the AI never reads it. Real data
  replaces it (a real speed check removes it at once). `tests/test_sample_data.py` pins
  this. When website logs have real visits but no Google Analytics report exists,
  `sampleReports` previews only the Google Analytics parts below the real numbers.
- Ideas from the numbers: `recommendations.stat_ideas` turns a client's own statistics
  into content ideas that each name their number. The sources are Search Console
  opportunities and slipping searches, the most visited page, a drop in visits and a
  slow page. They are served by `GET /api/ideas/stats` (`routes/ideas.py`, session
  client only). `ideasPanel` in `admin/admin.js` shows them in Studio's welcome, where a
  click fills the composer, and on Analytics. With nothing collected
  (`has_data: False`) Analytics and Google search show the labelled `SAMPLE_IDEAS`
  instead; those live only in the browser. A client's Create page shows real ideas only,
  so the composer stays above the fold (the operator's Studio still shows the sample). `tests/test_stat_ideas.py` pins this.
- Versions to choose from (A/B/C): `deliverables.variant_group`/`variant_label`
  (migration 0052). The first draft names the group `d<id>`. `save_deliverable(...,
  variant, variant_of)` adds a version and never writes into another client's draft.
  `deliverables.keep_variant` copies the kept version onto the first draft, so its id,
  slug, site and history survive, then deletes the rest. Routes are
  `GET /api/deliverables/<id>/variants` and `POST /api/deliverables/<id>/keep`
  (client-admin) in `routes/variants.py`. Studio shows the `studio-variants` switcher and
  a "Try other versions" button. Social posts: a plan item with `variants` becomes 2-3
  rows sharing `social_posts.variant_group`. `social_planner.approve` refuses two
  versions of one slot and keeps the approved one. `POST /api/social/posts/<id>/keep`.
  `tests/test_variants_media.py` pins this.
- AI media: `tools/media.py` `generate_image` (with an aspect) and `generate_video` (Gemini Omni,
  polled in a thread) save into the client's Images through
  `media_library.create_media_from_bytes` (same sniffing, cap and alt text as uploads),
  return a `media_id` and URL, are dry-run by default and are metered with
  `usage.record_image`/`record_video` (`rates.KINDS` includes `video`, per second).
- `social_mockup.py` — the one renderer for social post previews: each post drawn as it
  looks on its network (Facebook, Instagram, LinkedIn, X/Threads/Bluesky, TikTok, Google
  Business, Pinterest, YouTube), static escaped HTML/CSS with no script. `document()` is
  what `save_social_plan` puts on Studio's canvas (an `asset` draft with slug
  `social-plan-<id>`, redrawn on edits). `card()` plus `CSS` is what `/api/social` sends
  to the Social posts page.
- `social_planner.py` — the social calendar: AI-planned drafts (one row per network,
  caption limits, local time in `SOCIAL_TIMEZONE` stored as UTC, Media images as public
  https links), approval, scheduling through the client's own GoHighLevel Social Planner
  (`platform_mail.api_call`; never the platform location), cancel (delete remotely) and
  `sync` (`/posts/list`). `public_error` hides the provider from clients. Job
  `social_sync`, queued by `scheduler.queue_social_sync`. Routes in `routes/social.py`
  (reads for everyone; changes client-admin; schedule/cancel need live actions and are
  recorded as approvals), tools in `tools/social.py` (plan/edit inherit the job's role;
  schedule/cancel use `actions.gate`), UI in `admin/views/social.js` (Create > Social
  posts).
- `client_crm.py` — the shared way into one client's own GoHighLevel sub-account for
  the five modules below (`api` adds a scope hint on 401/403, `public_error` hides the
  provider from clients, `ensure_remote_contact` upserts and remembers the remote id).
  `lead_followup.py` (new leads -> the chosen workflow, hooked in
  `contacts.create_contact`), `booking.py` (the widget offers and books calendar times;
  hooked in `app.generate_reply`; table `appointments`), `customer_messages.py` (texts
  and WhatsApp, live), `reviews_hub.py` (reviews from every connected site, replies for
  Google/Facebook), `ad_results.py` (ad totals on one scale). Routes:
  `routes/customers.py`, `routes/reviews.py`, `routes/ads.py` (reads for everyone,
  sends client-admin + live actions + approval record) and
  `routes/client_connection.py` (owner only: pickers and activity for the client's
  Settings card). UI: `admin/views/messages.js`, `reviews.js`, `ads.js`. See
  `docs/operations.md` for scopes.
- `site_logs.py`, `analytics.py`, `ga4.py`, `analytics_oauth.py` — traffic sources.
  `analytics_oauth.py` is the unified Google grant (client or agency, encrypted tokens);
  `ga4_admin.py` discovers properties/accounts and creates properties/streams/key
  events/audiences, plus the Google account-provisioning ticket; `gtm_admin.py` discovers
  containers and creates/publishes GA4 tags; `analytics_setup.py` orchestrates the
  idempotent setup and reuses an existing property/container; `analytics_consent.py`
  records the versioned, revocable one-click waiver. `tag_install.py` injects the GTM
  snippet at publish time and into already-live pages. `bigquery.py` reads the GA4 export
  into daily aggregate
  `bq_events`, `bq_pages` and `bq_acquisition` facts. `analytics_alerts.py` produces
  explainable period-over-period insights, per-client alert rules and the alert inbox; a
  scheduled `analytics_alerts` job evaluates it; the scheduler also runs the 180-day
  audit/alert housekeeping. The Manager's `setup_analytics` tool either drafts an approval
  or runs the setup when the client's `ANALYTICS_AUTONOMY` setting is on. `ga4.py` writes
  curated daily reports into `analytics_facts` plus the legacy `metrics_daily` series.

### CRM and communication

- `contacts.py`, `contact_sync.py`, `workspace_sync.py`, `opportunity_sync.py`.
- `forms.py`, `forms_engine.py`, `forms_page.py` — forms/surveys/quizzes. The form
  builder exposes description, accent, button label, success text and CRM mapping;
  `tools/forms.py` gives the Manager the same surface with an id-preservation rule when
  answers exist.
- `bots.py`, `widget_embed.py` — tenant-scoped chat assistant records and the public
  widget injection used by provisioning and publishing. `tools/chat.py` is the agent
  surface; channel tokens, webhooks and provider keys never reach it.
- `meta.py` (Messenger/Instagram/WhatsApp), `platform_mail.py`, `notifications.py`.
- `activity.py` + `routes/activity.py` — the client activity feed. It is *derived* from
  existing rows (contacts, form answers, first message per chatbot conversation, AI
  drafts, publishes, scheduled-email results, analytics alerts), scoped by
  `current_org()`; there is no events table to keep in step. `GET /api/activity` feeds
  the console bell and the dashboard's Recent activity card, `POST /api/activity/seen`
  sets `users.notifications_seen_at`, `PUT /api/activity/digest` toggles
  `users.weekly_digest`, and `GET /api/activity/summary` gives this-week/last-week
  counts for the dashboard trend lines. `send_digests()` runs on the scheduler tick:
  a user's first pass only starts `digest_sent_at`, then one summary email per 7 days,
  claimed with a conditional UPDATE, skipped for a quiet week (migration 0048).

### Billing and operations

- `usage.py`, `rates.py` — token/voice/image usage, credits, rate card.
- `servers.py`, `actions.py` — SSH fleet and approval gate.
- `bugs.py` — private agency issue tracker.
- `media_library.py` — uploaded media with validation and thumbnails.
- `google_files.py` — Google Drive (`drive.file` + browser Picker) and Google Photos
  (Photos Picker API) into Media. `google_connections` is per person, per client, per
  service, encrypted, and separate from `oauth_connections`; `google_picked_files` holds
  only picked files. Imports go through `media_library.create_media`. Access tokens are
  refreshed with the one narrow scope, and `drive_picker()` refuses to hand the browser a
  token that carries more. Revoking at Google ends the whole project grant, so
  `_grant_is_shared()` skips it when Analytics may use the same account. Routes in
  `routes/google_files.py`; `/google/drive-picker` is its own page with its own CSP,
  because the console's policy refuses Google's script. UI in
  `admin/views/google_files.js`, tools in `tools/google_files.py` (imports are gated).

## Data model groups

- **Tenants:** `orgs`, `users`, `user_events`, `client_settings`. `users` carries the
  per-account onboarding and versioned Studio-tour completion flags; `orgs` carries the
  client-wide setup completion/dismissal timestamps.
- **AI/runtime:** `agents`, `jobs`, `job_events`, `job_artifacts`, `assistant_sessions`,
  `assistant_messages`, `voice_sessions`, `agent_tools`, `automations`,
  `automation_runs`, `automation_proposals`, `recommendation_batches`,
  `suggestion_turns`.
- **Content:** `deliverables`, `deliverable_versions`, `site_versions`, `media`,
  `build_sessions`, `business_profiles`.
- **Hosting:** `sites`, `ssh_hosts`, `action_approvals`. Hot-path indexes are
  declared in `db.py` and mirrored by migration `0043_hot_indexes` (`jobs`,
  `deliverables`, `sites`, `automation_runs`).
- **CRM/forms:** `contacts`, `contact_sync_state`, `ghl_object_links`, `forms`,
  `form_responses`.
- **Analytics:** `data_sources`, `oauth_connections`, `analytics_properties`,
  `tag_containers`, `analytics_facts`, `analytics_actions`, `analytics_consents`,
  `analytics_alert_rules`, `analytics_alerts`, `metrics_daily`, `sync_runs`.
- **Google listing:** `google_listings` (one per client: the Google location, the grant
  that manages it, cached details and numbers) and `google_reviews` (mirrored reviews,
  public reply and unsent draft).
- **Search:** `search_console_sites` (one per client: the Search Console property, the
  grant and the cached 28-day numbers) and `page_speed_checks` (PageSpeed history).
- **Social:** `social_plans` (a planned batch: title, goal, date range) and
  `social_posts` (one post per network: caption, media JSON, UTC time, status
  draft/approved/scheduled/published/failed/cancelled, remote post id and preview link).
- **Billing:** `usage_events`, `credit_ledger`, `credit_balances`, `rate_card`,
  `usage_reconciliations`.
- **Platform:** `settings`, `settings_events`, `mail_senders`, `invites`, `password_resets`,
  `bugs`, `bug_events`.

Queries use `?` placeholders through `db.Connection`; do not introduce an ORM. A new
table must be added to `db.metadata`, a migration, `test_db_dialect` and the migration
chain.

## Settings and secrets

`settings.py` is the source of truth. Resolution is client override (only client-scope
fields) -> panel -> environment -> default. `all_for_ui(org_id)` hides platform groups
from clients entirely.

### Public surfaces

`/api/chat`, `/api/public/*`, `/api/auth/*` and `/api/invites/accept` are capped at
256 KB per request; the widget rejects a turn or history entry over 4,000 characters
and is rate-limited per caller. `_client_ip()` trusts `X-Real-IP` (Caddy overwrites it
with `{remote_host}`) and never the first `X-Forwarded-For` value. `MAX_REQUEST_BYTES`
is the larger global ceiling that media uploads need.

- The widget builds model context only from turns stored for its `conversation_id`
  (`load_history`); a posted `history` is validated for old widgets but never used, so a
  visitor cannot forge assistant turns. It calls `usage.guard()` before the model, so
  `USAGE_ENFORCE=hard` refuses it at zero credits like any agent run.
- Rate limits (`_rate_ok`) use a Redis fixed-window counter shared by both workers when
  `JOB_BACKEND=redis`, and fall back to per-process memory if Redis is unreachable.
- CORS is limited to `/api/chat`, `/api/bots/<id>/public`, `/api/public/*` and
  `/widget.js`, without credentials. The console API sends no CORS headers.
- `/artifacts/*` never serves the uploaded-media folder; media goes through `/media/`,
  which checks the row, forces `nosniff` and downloads documents.
- The console sends `CONSOLE_CSP` (`script-src 'self'`, no inline/eval, `object-src
  'none'`, `base-uri`/`form-action`/`frame-ancestors 'self'`). Draft previews are
  `srcdoc` iframes that inherit it; every one must stay `sandbox=""` (scripts never run
  there), and img/style/font sources stay open for their CDN assets. Do not add inline
  `<script>`, `on*=` attributes or `eval` to the console; `test_public_limits` pins this.
- Widget replies fall back DeepSeek -> Gemini -> Claude (OpenAI-compatible endpoints,
  `widget_completion`); usage is billed to the provider that answered.
- Email deliverables with `status=scheduled`, `send_at` (UTC) and `recipients` (max 50)
  are sent by `email_schedule.py`: a one-minute scheduler loop claims each once and
  queues a `scheduled_email` job that sends through the normal `send_email` tool and
  approval gate (dry-run -> back to draft; failure -> failed with `send_result`).
- `observability.py` reports errors to Sentry only when `SENTRY_DSN` is set, scrubbing
  cookies, bodies, credential headers and secret-looking variables.

`/api/health` is a liveness probe only (`status`, `brand`). It does not expose counts,
the job backend or the database engine. FastAPI's `/api/docs` and
`/api/openapi.json` are off unless `API_DOCS=1`; the schema describes every route and
parameter and needs no session.

- Platform scope: model/provider keys, Pexels, safety/actions, platform email/GHL,
  OAuth client credentials, hosting, usage policy, infrastructure.
- Client scope: the client-visible SMTP group (`Send email from your own address`) and
  `ANALYTICS_AUTONOMY` / `ANALYTICS_ALERTS_ENABLED`. `GHL_CLIENT_*` is a
  agency-only per-client integration: the operator edits it on the client's Settings tab
  (`managed_groups` in `GET /api/settings?org_id=N`, owner only), and it must never
  appear in a client panel or write.
- Structural, `.env` only: `DATABASE_URL`, `SECRET_KEY`, `JOB_BACKEND`, `REDIS_URL`,
  `SITE_ROOT`, `CADDYFILE`, `ARTIFACTS_DIR`, `HOST`/`PORT`, bootstrap admin values.

Secrets are never returned by settings APIs; write-only fields never pre-fill. Never put
a secret, token or provider key into a URL, log line or client-facing error.

## Frontend

`admin/admin.js` is a no-build SPA:

- Phones (360-390px wide) are a supported screen. The shared rules are in the "Phones"
  block at the end of `admin/admin.css`:
  - Form fields are 16px, so an iPhone does not zoom in.
  - `table.table` becomes one card per row. `stackTables()` in `admin.js` labels every
    cell from its column header through a MutationObserver, so a new table needs no
    extra code; add `no-stack` to opt out.
  - Auto-fill grids use `minmax(min(Npx, 100%), 1fr)`.
  - Popups scroll inside `.modal-backdrop`.
  - Buttons wrap, and number tiles sit two to a row.
  - `tests/test_mobile_layout.py` pins these.
- `AREAS.app` and `AREAS.platform` define nav groups and leaves. Everyone gets the
  grouped workspace nav (Studio, Home, Website, Content, Leads, Account; the active group
  open). Website is one destination: a client's old `#/app/domains` list link redirects
  to `#/app/sites`, and a domain's setup screen (`#/app/domains/<id>`) opens from Website,
  shows only that domain, and keeps Website highlighted. The fleet DNS audit and the
  second add-domain form on that screen are operator-only.
- Client language rules: no raw storage values (status enums, kind names, ids, UTC
  stamps) on client screens. Use `kindLabel`, `friendlySiteStatus`, `friendlyEvidence`
  and `shortTime`/`fmtDate`; operator-only detail is gated on `isOwner(state.user)`.
  Forms use `FORM_KINDS`/`QUESTION_TYPES` for plain names and `labelled()` for fields.
- Accessibility: every field needs a label. Prefer `labelled()` or `formModal`;
  `linkLabels()` (run by a MutationObserver) ties any remaining preceding `<label>` to
  its field and falls back to the placeholder as the accessible name. Secondary text
  uses `--ink-400`/`--ink-3` (`#646b78`, >=4.8:1 on every surface). Sidebar rows must
  not shrink (`flex-shrink: 0`); on phones the nav is an accordion with 40-44px rows.
- Scheduling an email uses `scheduleEmailModal` (send time + recipients only; saving
  sets `status=scheduled`, "Cancel scheduled send" returns it to draft), not the full
  edit form.
- A chatbot with no `brand_color` inherits the Business details brand colour. The
  editor shows that colour without saving it; `PUT /api/bots/<id>` treats an explicit
  `""` as "inherit" and an absent key as "keep" (`test_bot_brand_color`).
- Client Team adds people by invitation only; "+ Add person" (setting someone's
  password) is the operator's support path.
- Media uploads pre-fill alt text from the file name; "Suggest with AI"
  (`POST /api/media/suggest-text`, `routes/media_ai.py` -> `media_describe.py`) sends a
  downscaled JPEG to the first configured vision provider under the credit guard and
  falls back to the file name. Nothing is stored by the suggestion.
- `/api/deliverables` and `/api/sites` accept `summary=1`: list metadata only, without
  the document/page HTML. Dashboards and pickers use it; the editor and preview fetch
  the one row they open from `/api/deliverables/<id>` or `/api/sites/<id>`.
- Hash routes map to a `view*` function; preserve old hashes when relabeling.
- `#/app/setup` is the guided Business Profile wizard. It has no sidebar leaf; the
  dashboard's “Finish setup” card and Platform → Clients → “Set up workspace” open it.
  Each step saves through `/api/profile`, so leaving halfway is resumable.
- Shared helpers: `el`, `api`, `formModal`, `toast`, `empty-state`, badges. The logo
  picker is the one upload path used by both setup and Business details; it calls the
  Media API and stores the returned relative path.
- The form builder exposes accent colour and submit-label settings; the site editor
  offers a dropdown of the client's chat assistants instead of a raw bot id.
- The dashboard renders an evidence-backed **Recommended next steps** card when the user
  has a client selected; the Studio and floating Assistant also keep a persistent
  suggestion bar with the client's domains and recommendation chips. A Studio chip only
  inserts text into the composer. Dashboard **Ask AI** starts a normal Manager turn with
  that action; outward changes still go through the existing approval gates. After each
  completed answer the Studio and floating assistant refresh their chips through
  `/api/suggestions`, using the answer, screen and workspace signals; the deterministic
  chips appear first and the AI wording replaces them when the `suggestions` job finishes.
- The site editor has a **Refresh chat button** action for sites whose linked assistant
  is missing from the live page; it calls the direct widget repair instead of waiting
  for a queued provisioning run.
- Client dashboard: four week-on-week stat cards (`trendLine`), recommendations with one
  primary action and a row menu ("Show me where", "Not now"), a Getting started card that
  lists only unfinished steps not already covered by a recommendation key
  (`CHECKLIST_COVERED_BY`) and hides once all are done, and Recent activity.
- The bell (`activityBell`) sits in the sidebar workspace row and the phone top bar; one
  cached `loadActivity()` serves both and refreshes every two minutes while visible.
  Feed rows use `feed-*` classes (`activity-*` belongs to the Studio job strip).
- Client wording: Analytics alerts are "Tell me when…" with Visits / Page views / Website
  errors; "Check now" is operator-only. The client Credits page says what is left and
  what happens next (`clientCreditSummary`); plan and enforcement names are operator-only.
  The Studio's starter chips use the business name and month (`starterIdeas`), and an
  empty canvas lists recent work to reopen. Setup's review step shows a readable summary
  with the raw knowledge text behind a disclosure.
- `[hidden] { display: none !important; }` is global: the attribute always hides, even on
  a `.btn` or a pane that sets `display`. On phones (<=720px) `table.table` scrolls inside
  its card, so no client page is wider than the screen.
- Tours (`runTour`): steps are data with `hash`, an optional `target` and `activate`
  (selector or list; the first *visible* match wins, so a step names the desktop control
  and its phone fallback). A page stop with no target points at its sidebar link. The
  highlight is a `.tour-spot` box whose shadow dims the page, so it works across stacking
  contexts; the card is placed beside the target on desktop and as a top/bottom sheet on
  phones, re-placed on scroll, resize and re-render. `tourStepAllowed` drops pages the
  person cannot open (a member skips Forms and Settings). Voice is offered only when
  `/api/voice/status` says it is available. The Studio's phone Chat/Live/Preview switch sits
  above the chat (grid area `tabs`), not inside the canvas.
- **Simple mode (every non-owner).** `render()` toggles `body.simple-ui` (larger type and
  controls, sentence-case labels). Clients get `AREAS.app.clientNav`: five places (Home,
  Create, My website, My customers, Settings), each with `covers` (routes that light it
  up) and `tabs` drawn by `clientSectionTabs` above the view. The operator keeps the
  grouped `AREAS.app.nav`. `tests/nav_groups.mjs` checks every client route belongs to
  exactly one place and admin-only tabs stay admin-only.
- Simple-mode rules: one primary action per row (`Open` plus a `rowMenu`), plain status
  words (`plainStatus`), one way to create (the Create page; no blank drafts or inline
  composers for clients), one "Your next step" on the dashboard with the rest behind
  "See all suggestions", advanced controls inside `moreOptions(...)` (form look and
  contact mapping, chatbot personality/webhook/picture, client settings groups, alert
  rules once alerts are on). The Create page (`viewStudio` with `simple`) starts with
  starter cards, hides the canvas until there is something on it (`syncCanvas`), and
  keeps past chats behind History. The floating button reads "Ask for help".
- `askAgency(topic, ...)` posts to `POST /api/help/request` (`routes/help.py`): a bug
  tracker item tagged with `current_org()`, title from a fixed topic list, five a day per
  client, best-effort email to agency owners. Offered on domain setup, the site card,
  Email settings and the help sheet.
- Narrated tour: `admin/walkthrough.js` (loaded before `admin.js`) holds the 18-line
  script and its player, `window.AscendWalkthrough.start()`, offered on the client Home
  and in the help sheet. Each line opens a page, waits for its target, highlights it and
  speaks; the next line starts when the voice ends, so there are no hand-set timings.
  Voice is `admin/walkthrough/<id>.mp3` when `01-welcome.mp3` exists (ElevenLabs
  recordings, see `docs/walkthrough-voiceover.md`), else browser speechSynthesis, else
  captions only. `tests/walkthrough.mjs` checks every page, anchor and file name, and
  that the voice-over sheet matches the script word for word.
- `admin/admin.css` holds the design tokens and component patterns.
- `admin/index.html` holds the static shell and icon sprite.
- JS role gates must mirror server gates; hidden UI is not a security boundary.
- Tests: `tests/nav_groups.mjs`, `tests/audit_ui.py`, plus JS harnesses in preflight.

## Testing and preflight

- Tests are direct Python scripts with their own `main()`, not pytest.
- Each suite must be re-runnable; use per-run suffixes and clean up fixtures.
- `tests/preflight.py` is the release gate: imports, compose/Caddy/deploy checks, JS
  parsing/harnesses, migrations, fast suites and the AI index check.
- Add new fast suites to `FAST_SUITES`; add JS harnesses to `check_js()`.
- Marketing/tool coverage is pinned by `test_marketing_tools`, `test_chat_tools` and
  `test_site_tool_scope`; the last one covers cross-tenant site reads and writes.
  `test_recommendations` pins deterministic evidence, the 12-hour cache/fingerprint,
  tenant isolation, dismiss/done and the AI-output validator. `test_suggestions` pins
  the per-answer context, the one-row-per-job cache, the API and AI key validation.
- Run `tests/preflight.py` before claiming completion.

## Deployment and operations

- `docker-compose.yml` + `Dockerfile` define the stack; Caddy is the only public edge.
- `deploy.sh` rebuilds, recreates, checks public health and rolls back on failure.
- `deploy/backup.sh` / `deploy/restore.sh` are the encrypted backup and fail-closed restore
  path. `docs/operations.md` is the agency runbook.
- Background sweeps are single-owner across the two uvicorn workers via PostgreSQL
  advisory locks. The per-process `_started` flag is not enough on its own; do not
  remove the lock wrapper when adding a new sweep.
- `ALLOW_LIVE_ACTIONS` is blank by default. Live actions still require approval.

## Known high-risk areas

- Cross-tenant access: check every new route and service with `can_access_org()`.
- Client role visibility: members must not receive admin-only data or actions.
- Background jobs: create and submit; do not leave `queued` forever.
- Settings: platform secrets must not leak into client payloads.
- Migrations: fresh `create_all` and Alembic upgrade paths must both work.
- External integrations: network calls must be testable via injected/fake transports.
- UI files are large; search for the view/component before editing.

## Source-of-truth hierarchy

1. `AGENTS.md` — agent rules.
2. This file + `RECIPES.md` — current architecture/procedures.
3. `docs/ai/INDEX.md` — generated inventory.
4. Source + tests — final truth.
5. `CONTEXT.md` / `SYSTEM_PLAN.md` — history and rationale; search, do not read whole.
