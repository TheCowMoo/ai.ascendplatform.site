# Operations runbook — first paying clients

This is the operator's checklist for the agency-managed pilot. It assumes the Compose
stack in this repository and a Linux VPS with Docker.

## Daily backups

Set a long, random passphrase in a root-only file (for example
`/etc/ascendplatform-backup.pass`, mode 600), not in cron or the repository. The archive
contains the Postgres dump, `artifacts/` (media), `sites/`, `sites-conf/`, `data/` when
present, `Caddyfile`, `.env` and `.secret_key` when present. It is encrypted with AES-256
before being written.

```bash
cd /opt/ascendplatform
BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass \
  BACKUP_DIR=/var/backups/ascendplatform bash ./deploy/backup.sh
```

Suggested root cron entry:

```cron
15 2 * * * cd /opt/ascendplatform && BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass BACKUP_DIR=/var/backups/ascendplatform bash ./deploy/backup.sh >>/var/log/ascend-backup.log 2>&1
```

The script keeps 30 days by default (`BACKUP_RETENTION_DAYS`).

### Off-site copy

Install [rclone](https://rclone.org), run `rclone config` once as root to create a remote
(S3, Backblaze B2, Google Drive, SFTP…), and add `BACKUP_REMOTE` to the cron line, for
example `BACKUP_REMOTE=b2:ascend-backups/prod`. After each backup the script copies the
encrypted archive and its `.sha256`, checks the remote size matches, and applies the
same retention off-site. It refuses to copy an unencrypted archive. A failed copy exits
non-zero (6 = rclone missing, 7 = copy failed) and keeps the local file.

### Nightly restore check

`deploy/verify-backup.sh` proves the newest backup is usable without touching the live
database: checksum, decryption, required contents (`db.dump`, `artifacts`, `sites`,
`Caddyfile`), and `pg_restore --list` reading the dump inside the `db` container. It
also fails when the newest backup is older than `BACKUP_MAX_AGE_HOURS` (default 30), so
a backup cron that silently stopped is caught.

```cron
45 2 * * * cd /opt/ascendplatform && BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass BACKUP_DIR=/var/backups/ascendplatform bash ./deploy/verify-backup.sh >>/var/log/ascend-backup.log 2>&1
```

Alert on a non-zero exit (or on `VERIFY FAILED` in the log). The nightly check is not a
full restore; still run the restore drill below before the first client and then
quarterly.

## Error tracking

Set `SENTRY_DSN` in `.env` (and optionally `SENTRY_ENVIRONMENT`,
`SENTRY_TRACES_SAMPLE_RATE`) to report unhandled errors from the app, the ASGI bridge
and the worker, plus unexpected job failures, tagged with the release commit. It is off
when unset. `observability.py` strips cookies, request bodies, query strings, credential
headers, user IP/email and secret-looking variables before anything is sent.

## Restore drill

Do this on a staging copy first. It stops the writers, restores Postgres and the client
files, then waits for the public health endpoint.

```bash
cd /opt/ascendplatform
RESTORE_CONFIRM=yes BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass \
  bash ./deploy/restore.sh /var/backups/ascendplatform/ascendplatform-YYYY...tar.gz.enc
```

If the script reports a failure, the stack is intentionally left stopped. Read
`docker compose logs --tail=100 app worker db caddy` and fix the cause before starting
writers again. Do not accept new work until a restored client can sign in and load one
of their pages.

## What to alert on

At minimum, monitor these from outside the VPS:

- `https://<ADMIN_DOMAIN>/api/health` answers 200.
- `/admin/` answers 200 and its `data-build` changes after a deploy.
- TLS certificate expiry is more than 14 days away.
- The `db` and `redis` containers are running; the worker is processing jobs.
- Disk usage stays below 80% (media and backups grow).
- A scheduled backup file exists for the current day and its checksum verifies.

The app's `/api/health` is intentionally public but only reports counts and the
configured backend. Keep provider keys, client data and queue details on the operator
side.

## Suspension and recovery

A client's `status` is now enforced at login and on every authenticated request. To
pause a client:

1. Platform → Clients → set status to `suspended`.
2. Existing browser sessions receive a 403 on their next request and are cleared.
3. The client's login is refused until status is set back to `active`; public chatbots,
   Meta replies and hosted forms also stop. Published websites remain live until removed.

The platform owner is never blocked, so support can still inspect the account. A client
can use **Forgot password?** on the sign-in page. The link is single-use, expires in 60
minutes and is sent through the platform's GoHighLevel sender. If platform email is not
configured, the request still receives the generic success message and support can reset
the password from the client's Team page. Keep that support path in the onboarding email.

## Working on one client

Open **Platform -> Clients** and choose a client. The page keeps the client in context
and is split into six tabs:

- **Overview** shows plan, status, the primary admin, notes, and the important counts:
  logins, websites, open support issues and available credits. The quick actions add a
  login, report an internal issue or add credits.
- **Team** lists the client's logins with role, status and last sign-in. Add a login or
  send an invitation; reset a password, enable/disable or remove a person. A person
  edited here cannot be moved to another client or made an agency owner.
- **Websites** shows that client's domains, DNS address, SSL state and live link.
  Destructive domain removal stays in **Platform -> Domains**.
- **Usage** shows the client's balance, allowance, month-to-date spend and recent
  activity. **Add credits** is the same operation as Platform -> Usage.
- **Support** is the internal bug list filtered to this client. Reporting here keeps the
  issue attached to the client; the client never sees it.
- **Settings** edits the client profile, manages the client's own email-sending details
  (SMTP), tests the connection and exposes the permanent-delete action. **GoHighLevel
  connection** saves that client's own token, location ID and From address, which
  scheduled posts and contact sync need. Saving them also moves the client's email from
  SMTP to GoHighLevel, so fill in a From address verified in that sub-account. **Test
  connection** also checks the social scopes and lists the connected social accounts.
  Only the agency sees it. The group of the same fields in Platform settings is shared
  by every client without their own values; do not put one client's token there.

**Open workspace** switches the operator's acting client and opens that client's
dashboard. Use the workspace switcher under the logo to return to the all-client view.
The owner-only domain API accepts `?org_id=N`; leaving it off returns every client's
domains.

## People and Team

**Platform -> People** is the agency-wide directory. Add an agency owner (no client),
a client admin or a member; filter by client, role or status; edit, move, reset a
password, disable/enable or remove. **Workspace -> Account -> Team** is the same table
for a client admin, permanently scoped to their own workspace. A member cannot open it.

A new client gets its first `client_admin` when it is created under Platform -> Clients.
A client admin can add teammates or invite them from Team; invitations create only
client admins/members, never an agency owner. If platform email is not configured, the
invitation is still created and the one-time link is shown so it can be copied by hand.

Per-user `suspended` status is separate from the client's own status: suspending one
person clears their existing session on the next request and blocks their next login
without pausing the whole workspace. Re-enable them from the same row; they sign in
again. The last active owner and the last active client admin cannot be removed,
disabled or demoted, so a workspace is never left with nobody able to administer it.
Every change is visible in `user_events` for support and audit.

## Internal bug tracker

Platform -> **Bug tracker** is the agency's private issue list; client admins and members
cannot see it. Report a bug with a title, description, priority, optional affected client,
optional agency assignee and the page or screen where it happened. Open a row to change
its status/priority/assignee or add a comment. Every change and comment is kept in the
activity timeline; use **Closed** instead of deleting a bug so its history survives.
Bugs never create a client-facing notification.

## Publishing pages and subpages

A website can be one page or a multi-page site. The website build asks how many pages
are needed; choosing a few creates Home plus the selected About/Services/Contact/Blog
pages, and **Publish site** writes them together under one approval.

When adding a page later, create a new page with a distinct URL name (for example
`about`) and choose **Subpage** in Publish. The target is independent of the draft slug,
so even a draft whose slug is `home` can be published to `/about.html` without replacing
the live front page. Use the home-page choice only when the page really is the new root;
the server still asks for confirmation before replacing a different live page.

## First login and the Studio walkthrough

A new account gets a short spoken welcome, with the same words in a text card when voice
is not configured or unavailable. Closing it opens the four-step Studio walkthrough:

1. Start with a plain request in the composer.
2. Name the page with **Working on**, **Choose** or **Create something**.
3. Watch the **Live job** pane and answer the team's questions.
4. Review the result in **Preview**.

The walkthrough is versioned per account (`users.studio_tour_at` and
`users.studio_tour_version`), so it survives a new browser and a future copy change can
re-arm it. Skipping counts as seen; **How Studio works** in the Studio header replays it.
The completion card offers **Show me the rest**, which runs the wider tour without
repeating the Studio steps. The welcome and walkthrough do not depend on a working
microphone.

In the Client Workspace, client admins and members see **Studio** plus a single **More**
disclosure. It opens the existing Home, Website, Content, Leads and Account groups only
when asked, with the current page highlighted. The platform owner keeps the full grouped
workspace nav for cross-client work.


## Google Drive and Google Photos

A client admin connects their own Google account under Create -> Images and brings files
into Media. Drive and Photos are separate connections, and neither touches the Analytics
one. A connection belongs to one person in one client: a colleague connects their own.

### Google Cloud setup

Do this in the project that owns the OAuth client (the Analytics one, unless you set a
separate `GOOGLE_OAUTH_CLIENT_ID`).

1. **APIs & Services -> Library**: enable **Google Drive API**, **Google Picker API** and
   **Google Photos Picker API**.
2. **OAuth consent screen -> Data access**: add these scopes, and no broader ones:

   ```text
   https://www.googleapis.com/auth/drive.file
   https://www.googleapis.com/auth/photospicker.mediaitems.readonly
   openid
   https://www.googleapis.com/auth/userinfo.email
   ```

   While the app is in *Testing*, add each person as a test user. Google also ends their
   access after seven days, and Media then shows **Reconnect**. Publish the app, and
   complete any verification Google asks for, before clients use it.
3. **Credentials -> your OAuth web client -> Authorized redirect URIs**: add the URI shown
   in Platform settings -> Google Drive & Photos, normally:

   ```text
   https://<ADMIN_DOMAIN>/api/google/oauth/callback
   ```

4. **Credentials -> Create credentials -> API key**. Restrict it to the **Google Picker
   API** and to these websites:

   ```text
   https://<ADMIN_DOMAIN>/*
   https://docs.google.com/*
   ```

   Google's picker window runs on `docs.google.com`. With only the platform domain listed,
   it answers "The API developer key is invalid".
5. In Platform settings -> **Google Drive & Photos**, save the API key and the **project
   number** (Cloud Console -> Dashboard; the number, not the name).

`OAUTH_TOKEN_KEY` (or `SECRET_KEY`) must be set and stable: tokens are encrypted with it.

### How it behaves

- Photos opens a Google tab. The links Google hands back last an hour, so picks have to
  be added, or picked again, within that time. Up to 50 items at once.
- Drive opens a picker window. Google Docs, Sheets and Slides are saved as PDF; Google
  limits that export to 10 MB. Up to 20 files at once.
- Media's own rules apply: allowed types, `MEDIA_MAX_BYTES`, alt text and a description.
- Agents see only picked files. An agent import follows `ALLOW_LIVE_ACTIONS` and approvals.
- **Disconnect** deletes our tokens and keeps imported media. Google can only revoke an
  account's access to the whole project, so we leave Google's side in place when Analytics
  or the other service may use the same account. The person can remove it at
  <https://myaccount.google.com/permissions>.
- If someone uses one Google account for Analytics and for Drive, Google may return a
  token that also carries Analytics permissions. That token is never given to the browser,
  and the Drive picker says so. Fix it with a separate OAuth client from **another Google
  Cloud project**, with its own consent screen, API key and project number, saved as
  `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`. People who were already
  connected then have to connect again.

## Analytics sources

Analytics is workspace-scoped. A client admin can connect a Google Analytics 4
property from Workspace → Analytics → Traffic sources; a member sees the numbers and
source labels read-only. The operator can do the same for any client from Platform →
Data sources, or while acting as that client.

The recommended path is Google OAuth. Create a **Web application** OAuth client in
Google Cloud and enable the **Analytics Admin API**, **Analytics Data API**, **Tag
Manager API** and, if you use the export, **BigQuery API**. Register both redirect URIs
under Platform → Analytics:

```text
https://<ADMIN_DOMAIN>/api/analytics/oauth/google/callback
https://<ADMIN_DOMAIN>/api/analytics/google/account-ticket/callback
```

Add all six Analytics and Tag Manager scopes to the OAuth consent screen:
`analytics.readonly`, `analytics.edit`, `tagmanager.readonly`,
`tagmanager.edit.containers`, `tagmanager.edit.containerversions` and
`tagmanager.publish`. Add `bigquery.readonly` too if you will use the BigQuery export.
The first connection asks for read access only. **Grant Google setup access** on the
Google connection card asks for the write and BigQuery scopes again. Google shows the new
permissions, and the existing refresh token is replaced with the broader grant.

Set `GA4_OAUTH_CLIENT_ID`, `GA4_OAUTH_CLIENT_SECRET`, `GA4_OAUTH_REDIRECT_URI` and
`GA4_ACCOUNT_TICKET_REDIRECT_URI` (or a stable `PLATFORM_URL` that derives both). Set a
stable `OAUTH_TOKEN_KEY` (or `SECRET_KEY`) in the production environment before
connecting: tokens are Fernet-encrypted with it, and changing it makes every stored grant
unreadable. The client enters their numeric property ID and clicks **Connect with
Google**; the callback stores the refresh token for that client only. Existing
service-account sources remain supported through `GA4_SERVICE_ACCOUNT_KEY_PATH`. The
daily scheduler refreshes GA4 sources; the per-source **Refresh** action is for a client
admin or the operator. Site logs are platform infrastructure and are refreshed by the
operator's global sync, not by a client.

### Google listing (Business Profile)

**My website > Google listing** (`#/app/google`) links a client to its Google Business
Profile: reviews and AI-drafted replies, posts and offers, opening hours, description,
phone and website, and the last 28 days of views, calls, direction requests and website
clicks. It uses the same Google OAuth client as Analytics with one more scope,
`https://www.googleapis.com/auth/business.manage`, asked for by **Connect Google** on
that page. Add the scope to the OAuth consent screen.

Before anything works, Google must approve the Cloud project for the Business Profile
APIs: submit Google's *Business Profile API access request* with the project number.
Until then every call is refused with a quota of zero, and the page says so. After
approval, enable **My Business Account Management API**, **My Business Business
Information API**, **Business Profile Performance API** and **Google My Business API**
(reviews and posts) in the same project.

- The client signs in with a Google account that is an Owner or Manager of the listing.
  The platform owner can instead use the agency's Google grant (it sees every listing
  the agency manages, so it is never offered to a client).
- Replies, posts and listing changes are public: they need `ALLOW_LIVE_ACTIONS=1`, a
  client admin, and are recorded as approved actions. AI tools go through the approval
  gate, and in dry-run the AI saves a review reply as a draft instead of posting.
- The scheduler queues a `google_listing_sync` job per linked listing every 6 hours;
  new reviews appear in the client's activity feed.
- `GOOGLE_PLACES_API_KEY` (server-side, Places API (New)) enables **Compare with nearby
  businesses**. `GOOGLE_MAPS_EMBED_KEY` is optional; without it the map snippet uses
  Google's keyless embed.

### Google search (Search Console, speed, IndexNow)

**Home > Google search** (`#/app/seo`) shows how a client is found on Google and how
fast their pages are.

- **Search Console** uses the same Google OAuth client with the scope
  `https://www.googleapis.com/auth/webmasters` (add it to the consent screen and enable
  the **Google Search Console API**). The client signs in with an account that is an
  Owner or Full user of the website in Search Console and picks the property. The page
  shows 28 days of clicks, impressions, position and click rate, top searches, searches
  close to page one (with a "Write a page for this" button) and searches losing clicks,
  plus a "Is this page on Google?" check (URL Inspection). The agency grant is
  owner-only, as on the Google listing page.
- **PageSpeed Insights** (enable the API; `GOOGLE_PAGESPEED_API_KEY` is optional and
  raises the quota) scores each live site's home page weekly and on demand. The page
  only checks the client's own domains; the AI may check any address.
- **After a live publish** (`INDEXNOW_ENABLED`, default on) a background thread writes
  `sitemap.xml`, writes `robots.txt` only when the site has none, writes the IndexNow key
  file, pings IndexNow (Bing, Yandex and others) and submits the sitemap to Search
  Console when the linked property covers the domain. Failures are logged as
  `search_ping` actions and never fail the publish.
- The scheduler queues one `search_presence_sync` job per client per day (clients with
  Search Console linked or a live site). Close-to-page-one searches and a speed score
  under 50 become dashboard recommendations.

### Social posts (AI planning, scheduling through the client's sub-account)

**Create > Social posts** (`#/app/social`) is the AI team's social calendar.

- The AI plans with `list_social_accounts` and `social_calendar`, then saves drafts with
  `save_social_plan`: one row per network (a caption written for that network, a time
  in the client's `SOCIAL_TIMEZONE`, images from their Media or https links). Saving
  never publishes.
- A client admin reviews, edits and presses **Approve and schedule**. That needs live
  actions, is recorded in `action_approvals`, and sends one
  `POST /social-media-posting/{locationId}/posts` per post (`status: scheduled`,
  `scheduleDate` in UTC) to the client's **own** GoHighLevel sub-account
  (`GHL_CLIENT_API_TOKEN` / `GHL_CLIENT_LOCATION_ID`). The platform location is never
  used for a client's posts. The AI's `schedule_social_posts` and `cancel_social_post`
  go through `actions.gate` instead.
- The private integration token needs the scopes `socialplanner/account.readonly`,
  `socialplanner/post.readonly` and `socialplanner/post.write`, plus `users.readonly`.
  The social accounts themselves (Facebook, Instagram, LinkedIn, Google Business,
  TikTok...) are connected inside the sub-account's Social Planner.
  `GHL_CLIENT_SOCIAL_ENABLED` turns scheduling off per client.
- GoHighLevel refuses a post without a `userId`. Every post is sent with
  `GHL_CLIENT_SOCIAL_USER_ID` as `userId`/`createdBy`. When that setting is blank, the
  sub-account's first admin (or first user) is looked up through `/users/` and saved into
  it. If the token lacks `users.readonly`, nothing is sent: the owner sees which setting
  or scope to fix, and the client sees a plain sentence.
- A post whose network has no connected (or an expired) account, or that needs an image
  (Instagram, TikTok, YouTube, Pinterest) and has none, fails on its own with a sentence
  that says what to fix; the rest still go. Images from Media need `PLATFORM_URL` to be
  a public https address.
- The scheduler queues a `social_sync` job every 3 hours per client with due scheduled
  posts; it reads `/posts/list` back and marks posts published, failed or cancelled.
  Clients never see the provider name; provider errors are shown to the owner only.
- Versions: when a client asks for options, the AI can write 2-3 versions of one post
  (`variants` on a plan item). They share a time slot; the Social posts page shows them
  side by side. Approving or keeping one deletes the others, and "Approve and schedule
  all" skips slots that still have versions to choose from.

### Follow-up, booking, messages, reviews and ads (the client's sub-account)

All five use the client's **own** GoHighLevel token and location, saved on Platform ->
Clients -> the client -> Settings. Clients never see the provider's name; a refused call
looks "not set up" to them and names the missing scope to the owner. **Test connection**
on that card prints one line per feature.

| Feature | Where the client sees it | Set by the agency | Token scopes |
|---|---|---|---|
| Lead follow-up | nowhere (it just happens) | `GHL_CLIENT_LEAD_WORKFLOW_ID` (picker) | `workflows.readonly`, `contacts.write` |
| Chatbot booking | the website chatbot; My customers -> Messages | `GHL_CLIENT_BOOKING_CALENDAR_ID` (picker) | `calendars.readonly`, `calendars/events.write`, `contacts.write` |
| Texts and WhatsApp | My customers -> Messages | `GHL_CLIENT_MESSAGES_ENABLED` (on by default) | `conversations.readonly`, `conversations/message.readonly`, `conversations/message.write` |
| Reviews | My customers -> Reviews | nothing | `reputation/reviews.readonly`, `reputation/integrations.readonly`, `reputation/reviews.write` |
| Ad results | Home -> Ads | nothing | `adPublishing.readonly` |

- **Lead follow-up** (`lead_followup.py`): a contact created by a form, the chatbot or
  a webhook (`contacts.create_contact`, sources `form`/`widget`/`webhook`) is upserted
  into the sub-account and added to the chosen workflow on a background thread. Once
  per contact; the outcome is a `ghl_object_links` row (`object_kind = lead_followup`)
  and the card lists the latest ones, failures included. Needs live actions. A draft
  workflow fails the test because GoHighLevel would not run it.
- **Chatbot booking** (`booking.py`): with a calendar chosen and live actions on, the
  widget's system prompt carries the open times for the next 7 days (cached 3 minutes).
  The model asks for a booking with a `BOOK_APPOINTMENT:` line; the server re-reads the
  calendar, refuses any time it does not offer, books once per conversation, saves an
  `appointments` row (migration `0055`), creates the contact and words the confirmation
  itself. Times use the client's `SOCIAL_TIMEZONE`.
- **Messages** (`customer_messages.py`, `routes/customers.py`): read live, nothing is
  stored. A conversation outside the client's location is a 404. Sending is client-admin
  only, needs live actions and is recorded as a `customer_message` approval. SMS needs a
  phone number on the sub-account and WhatsApp needs its WhatsApp connection.
- **Reviews** (`reviews_hub.py`, `routes/reviews.py`): the v3 reputation endpoints.
  Google reviews are left to the Google listing page when that listing is linked in
  Ascend. Replies work for Google and Facebook only, are client-admin only, need live
  actions and are recorded as a `review_reply` approval.
- **Ad results** (`ad_results.py`, `routes/ads.py`): Facebook and Instagram, Google and
  LinkedIn totals for 7, 28 or 90 days, cached 10 minutes. Facebook and Google have two
  sources in GoHighLevel (the integration and Ad Manager); the fuller one is used, never
  both, so a campaign is not counted twice.

### AI images and video

- `generate_image` (the `GEMINI_IMAGE_MODEL`) and `generate_video` (Gemini Omni,
  `GEMINI_VIDEO_MODEL`, default `gemini-omni-1.2-flash`) save into the client's
  Images with alt text and the prompt as the description. They can then be used on social
  posts (`media_ids`), pages and emails. Both need `GEMINI_API_KEY` and live actions;
  in dry-run nothing is generated (it costs money).
- A clip takes one to five minutes; `VIDEO_TIMEOUT_SECONDS` (default 420) caps the
  wait. Usage is metered per image (`image` rate) and per second of video (the
  price of the default models is built in; the real length of each clip is counted).
- Media links in posts and emails need `PLATFORM_URL` to be a public https address.

### AI model names

Defaults live in `model_compat.py`: `deepseek-flash`, `claude-sonnet-5-6`,
`gemini-3.8-flash`, `gemini-3.1-flash-lite-image` and `gemini-omni-1.2-flash`. A retired
name saved in Settings, `.env` or on an agent (`deepseek-chat`, `claude-sonnet-4-5`,
`veo-*`, `gemini-omni-1.1-flash`) is replaced when the call is made, so nothing has to be edited by hand. Gemini
2.5 names are left alone because Google still serves accounts that used them before; with
a newer Google account, change them in Settings -> AI providers.

After a model change, open **Usage -> rate card**. The models the app ships with have
their published price built in; any other name needs a row, and until it has one its calls
are recorded as unpriced and clients are not charged for them.

### One-click Google setup

The Google connection card is the persistent setup view. It shows whether the grant is
read-only or setup-capable, whether BigQuery is available, which Analytics and Tag
Manager accounts Google can see, whether a BigQuery export is already linked, and whether
full setup automation is on. **Set up everything** is idempotent: it creates the GA4
property and web stream only when none exists, reuses the stored property and stream on
later clicks, creates the GTM container only when one is missing, installs the snippet on
the selected live site, and records every write in `analytics_actions`. The optional
audience is a single event filter wrapped in the GA4-required `andGroup` → `orGroup`
shape; if Google rejects the audience, the property, stream and container are still
kept and the failure is reported as a retryable note.

**Connect Google & set up** is the one-flow path. If consent, live actions and write
scopes are already present, the OAuth return starts the same idempotent setup
automatically and then syncs the first reports. If a prerequisite is missing, the
console opens the consent or Google account step and resumes automatically after it is
resolved. A separate **Connect read-only** action never writes.

Before the first write, the client admin must open **Grant full setup automation** and
tick the versioned consent. The consent states that setup is recurring, that Google's
terms and OAuth verification remain the client's responsibility, that privacy/cookie
notices and any Google Cloud/BigQuery charges are theirs, and that revocation stops
future actions but does not undo resources already created. Granting it also turns
`ANALYTICS_AUTONOMY` on for that workspace; **Stop automation** revokes the consent and
turns it off. A consent-version bump requires a fresh grant. The operator's
`ALLOW_LIVE_ACTIONS` switch remains a separate hard stop and cannot be waived by a client.

The **Test connection** button for AI providers now makes one minimal authenticated
request per configured provider. A present-but-revoked key therefore fails with
"rejected the API key" instead of looking healthy until a paid team job fails. A 402
response means the provider accepted the key but has no remaining credit; top up that
provider or switch the affected agent, then retry. This probe bypasses the metered
wrapper, but a provider with no remaining balance can still reject the request.

If Google exposes no Analytics account, **Create Analytics account** calls
`accounts:provisionAccountTicket` and sends the browser to Google's account form. Google
requires the person to accept its own Analytics terms there. The callback returns to
Analytics, which refreshes the account list. If Google changes that browser route, the
same helper offers **Open Google Analytics** and **I created it — refresh**. Google does
not let an app create a Tag Manager account or a Google Cloud project: those remain
explicit links to Tag Manager and Google Cloud, and setup will reuse what the person
creates. The AI can also run the setup through `setup_analytics`; with
`ANALYTICS_AUTONOMY` off it drafts an approval, and with it on it writes directly, still
behind `ALLOW_LIVE_ACTIONS`, the three-per-hour-per-client setup limit and the audit
trail.

### BigQuery export

The BigQuery path uses the GA4 event export, not the Data API. In Google Cloud, enable
the BigQuery API, add `bigquery.readonly` to the OAuth consent screen, and give the
Google user **BigQuery Job User** plus read access to the export dataset. Then:

1. Click **Enable BigQuery** on the GA4 source in Analytics and approve the consent.
2. Click **Link BigQuery**, enter the Google Cloud project ID and dataset location, and
   choose daily (and optionally streaming) export. The dataset is created by GA4 as
   `analytics_<property_id>`; it is not user-named.
3. GA4 can take up to 24 hours to create the first table. Click **Sync BigQuery** after
   that; it reads the last 7 or 30 days into daily aggregate facts.

Only aggregates are stored (`bq_events`, `bq_pages`, `bq_acquisition`): event counts, page
paths, source/medium, sessions and distinct-user counts. Raw event rows and
`user_pseudo_id` are never written to the platform database. The page query strips the
scheme, host, query string and fragment from `page_location` before storing the path.

Each BigQuery query is capped at 2 GB billed bytes, 10,000 result rows and a 60-second
job timeout. BigQuery normally bills the Google Cloud project for bytes scanned; streaming
export has additional cost. A service-account GA4 source can query the export if its key
has BigQuery access; OAuth sources use the `bigquery.readonly` grant. Linking a project is
a live write and still requires `ALLOW_LIVE_ACTIONS`; syncing is read-only. A client can
link at most twice in ten minutes; a human GA4 setup is capped at three attempts per hour.

### Voice troubleshooting

Voice is a browser-to-Google WebSocket, not a platform WebSocket. If **Talk** closes with
code `1006`, run **Settings → Voice → Test** first: it mints a token with the same
`bidiGenerateContentSetup`, opens the exact v1beta constrained socket server-side and
reports Google's answer. A failing test means the Gemini key, Live model or API version
needs fixing; a passing test points at the browser's network or proxy. A client who sees
the generic voice error should ask the agency to run that test.

### Intelligence and alerts

Analytics shows **What changed**: pageviews, sessions and errors against the previous
window, plus the top page and the busiest GA4/BigQuery event. Every insight names the
metric and both windows; there is no opaque score.

The first evaluation creates three in-app defaults: pageviews falling 30%, sessions
falling 30% and errors spiking 100%. Rules are per client and can be added, deleted or
changed from the same panel. One alert is stored per rule per ISO week, so a daily run does
not repeat the same warning. **Run now** evaluates immediately; the scheduler also queues
one `analytics_alerts` job per client at most every 20 hours, on the hourly verifier tick.
If `SITE_VERIFY_MINUTES=0` and the sync loop is off, use **Run now** or re-enable a tick.

Email is off for the defaults. Turn on **Email client admins** for a rule only after client
mail and `NOTIFICATIONS_ENABLED` are configured; delivery goes through
`notifications.notify_org`. Email is skipped while `ALLOW_LIVE_ACTIONS` is off, but the
in-app alert is still stored. Alerts can be marked read or resolved; they never modify a
site or a Google account.

`ANALYTICS_ALERTS_ENABLED` in Settings (default on) is the client-level opt-out: turning it
off stops default/rule evaluation and scheduled runs without deleting the rules. A client
can have at most 50 rules, and one malformed rule cannot stop the others. The scheduler
prunes `analytics_actions` and handled `analytics_alerts` older than 180 days once a day;
open alerts are kept until handled.

All source reads and writes are scoped to the acting workspace. A source update with an
id from another workspace must return 404.

## Contact mirror

The Contacts page has **Sync with AscendPlatform** for a client admin or the operator.
It is a two-way contact mirror: shared fields merge against the last snapshot, and a
conflict where both sides changed the same field is resolved by the newer timestamp
(ties go to AscendPlatform) and listed in the result. Form answers travel outbound as
AscendPlatform activity. The upstream provider is never named in client-facing copy.

The run is a `contact_sync` job. If the workspace has no upstream credentials, the
button returns a plain-language setup message instead of starting a job. A remote
deletion is reported and retained locally; it is not a local delete.

## Workspace object mirror

The same **Sync with AscendPlatform** action also mirrors forms, form responses, content
drafts, sites and automations as records of a GHL custom object named **AscendPlatform
item**. The schema and its fields are created on the first run. `ghl_object_links`
remembers each local row's remote record, and an unchanged record is skipped. This is an
outbound mirror; editing one of those records in GHL does not change the source document.
If the client's token cannot create object schemas, contacts still sync and the result
shows a workspace warning. The native GHL forms/funnels/workflows APIs are read-only, so
the custom object is the supported visible mirror.

## Opportunities

When the client's GHL token can write opportunities, the mirror creates one opportunity
per contact that has a remote contact id. Configure `GHL_CLIENT_OPPORTUNITY_PIPELINE_ID`
and `GHL_CLIENT_OPPORTUNITY_STAGE_ID` in the hidden Client email settings group; when
blank, the first usable pipeline and stage are used. The `GHL_CLIENT_OPPORTUNITIES` switch
turns this off. Customer contacts map to won, archived to lost, and the rest to open. This
is still outbound from AscendPlatform; GHL opportunity edits are not written back to the
contact. Appointments have no Ascend-side source yet, so none are invented.

## Notifications

Form submissions now queue a “New lead” email to the client's `client_admin` users.
Automation `notify` steps send through the same channel. Configure the platform's
GoHighLevel credentials under Platform → Platform email, or the client's own credentials
under their Email settings. If mail is not configured, the lead is still saved and the
form submission still succeeds; the notification is best-effort by design. The
`NOTIFICATIONS_ENABLED` setting (default on) is the switch for a test or maintenance
window.

## Deploy guardrails

- Run `./venv/Scripts/python.exe tests/preflight.py` before pushing (Linux:
  `.venv/bin/python tests/preflight.py`). It runs the fast suites and JS parsers.
- `./deploy.sh` rebuilds, recreates, waits for the public health URL, and rolls back on
  failure. It does not replace a restore drill.
- Keep `ALLOW_LIVE_ACTIONS` unset until the approval flow has been exercised with a
  test site. In live mode every write still needs an approval.
- Keep `/api/health` behind the public domain only; do not expose port 8000 directly.
