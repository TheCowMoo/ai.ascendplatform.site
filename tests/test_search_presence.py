"""Google search page: Search Console, PageSpeed and IndexNow.

Run: .\\venv\\Scripts\\python.exe tests\\test_search_presence.py

No network: ``search_presence._transport`` and the OAuth token transport are fakes, and
the after-publish writes go to an in-memory target. Pinned here: a client only picks
Search Console sites its own grant can see; members read but cannot link; speed checks
from the page are limited to the client's own sites; nothing is sent to search engines
in dry-run; the after-publish work writes a sitemap, keeps an existing robots.txt, pings
IndexNow and submits the sitemap to Google; recommendations turn "close to page one"
searches into a next step.
"""

import asyncio
import datetime
import json
import os
import sys
import tempfile
import urllib.parse
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="search-presence-"), "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ["GA4_OAUTH_CLIENT_ID"] = "test-google-client"
os.environ["GA4_OAUTH_CLIENT_SECRET"] = "test-google-secret"
os.environ["GA4_OAUTH_REDIRECT_URI"] = "https://platform.test/api/analytics/oauth/google/callback"
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ.pop("GOOGLE_PAGESPEED_API_KEY", None)

import analytics_oauth  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import jobs  # noqa: E402
import orgs as orgs_service  # noqa: E402
import provisioner  # noqa: E402
import recommendations  # noqa: E402
import scheduler  # noqa: E402
import search_presence as sp  # noqa: E402
from tools import search_presence as tools_sp  # noqa: E402

TAG = uuid.uuid4().hex[:8]
ORG_NAME = "Search Client %s" % TAG
ORG_EMAIL = "search-%s@example.test" % TAG
OTHER_NAME = "Search Other %s" % TAG
OTHER_EMAIL = "search-other-%s@example.test" % TAG
MEMBER_EMAIL = "search-member-%s@example.test" % TAG
PASSWORD = "search-pass-1234"
DOMAIN = "bloom-%s.test" % TAG
PROPERTY = "sc-domain:" + DOMAIN
STATE = {}
FAILED = []
CALLS = []
SCOPE = analytics_oauth.SCOPE_SEARCH_CONSOLE


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def login(email, password):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------
QUERIES_NOW = [
    {"keys": ["sourdough austin"], "clicks": 40, "impressions": 900, "position": 3.2},
    {"keys": ["gluten free bakery"], "clicks": 2, "impressions": 400, "position": 11.4},
    {"keys": ["birthday cakes"], "clicks": 1, "impressions": 15, "position": 12.0},
    {"keys": ["croissants"], "clicks": 3, "impressions": 80, "position": 6.0},
]
QUERIES_BEFORE = [
    {"keys": ["sourdough austin"], "clicks": 38, "impressions": 850, "position": 3.5},
    {"keys": ["croissants"], "clicks": 20, "impressions": 90, "position": 4.0},
]
PSI = {"lighthouseResult": {
    "categories": {"performance": {"score": 0.42}, "seo": {"score": 0.92},
                   "accessibility": {"score": 0.88}, "best-practices": {"score": 1}},
    "audits": {
        "largest-contentful-paint": {"numericValue": 5234.5},
        "cumulative-layout-shift": {"numericValue": 0.12345},
        "total-blocking-time": {"numericValue": 310},
        "uses-optimized-images": {"title": "Efficiently encode images", "score": 0.2,
                                  "displayValue": "Potential savings of 1.2 MB",
                                  "details": {"type": "opportunity",
                                              "overallSavingsMs": 1800}},
        "render-blocking": {"title": "Eliminate render-blocking resources", "score": 0.5,
                            "details": {"type": "opportunity", "overallSavingsMs": 600}},
        "fine": {"title": "Already fine", "score": 1, "details": {"type": "opportunity"}},
    }}}


def fake(url, headers=None, method="GET", payload=None, timeout=30):
    headers = headers or {}
    CALLS.append({"url": url, "method": method, "payload": payload,
                  "auth": headers.get("Authorization", "")})
    if STATE.get("force"):
        return STATE["force"]
    if url == sp.SC_BASE + "/sites":
        agency = headers.get("Authorization") == "Bearer tok-agency"
        entries = [{"siteUrl": "https://agency-only.test/", "permissionLevel": "siteOwner"}] \
            if agency else [
                {"siteUrl": "https://other-site.test/", "permissionLevel": "siteFullUser"},
                {"siteUrl": PROPERTY, "permissionLevel": "siteOwner"},
                {"siteUrl": "https://unverified.test/",
                 "permissionLevel": "siteUnverifiedUser"}]
        return 200, json.dumps({"siteEntry": entries})
    if "/searchAnalytics/query" in url:
        dims = (payload or {}).get("dimensions") or []
        recent = payload["startDate"] >= STATE.get("split", "0000")
        if not dims:
            row = {"clicks": 46 if recent else 58, "impressions": 1395 if recent else 940,
                   "ctr": 0.033, "position": 6.1 if recent else 5.0}
            return 200, json.dumps({"rows": [row]})
        if dims == ["page"]:
            return 200, json.dumps({"rows": [{"keys": ["https://%s/" % DOMAIN],
                                              "clicks": 40, "impressions": 900,
                                              "position": 3.1}]})
        return 200, json.dumps({"rows": QUERIES_NOW if recent else QUERIES_BEFORE})
    if url == sp.INSPECT_URL:
        on = payload["inspectionUrl"].endswith("/")
        return 200, json.dumps({"inspectionResult": {"indexStatusResult": {
            "verdict": "PASS" if on else "NEUTRAL",
            "coverageState": "Submitted and indexed" if on
            else "Discovered - currently not indexed",
            "lastCrawlTime": "2026-11-28T10:00:00Z"}}})
    if url.startswith(sp.PSI_URL):
        return 200, json.dumps(PSI)
    if url == sp.INDEXNOW_URL:
        return 202, ""
    if "/sitemaps/" in url and method == "PUT":
        return 204, ""
    return 404, "{}"


class MemoryTarget:
    def __init__(self, files=None):
        self.files = dict(files or {})

    def read_file(self, path, limit=200000):
        return self.files.get(path, "")

    def write_file(self, path, content, job_id=None, emit=None, summary=None,
                   preapproved=False):
        self.files[path] = content
        return {"ok": True, "dry_run": False, "output": "wrote"}


def token(access, scopes):
    return {"access_token": access, "refresh_token": "r-" + access, "expires_in": 3600,
            "scope": " ".join(scopes)}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def cleanup():
    names = (ORG_NAME, OTHER_NAME)
    with db.get_connection() as conn:
        for table in ("search_console_sites", "page_speed_checks", "oauth_connections",
                      "jobs", "sites", "deliverables", "analytics_actions"):
            conn.execute("DELETE FROM %s WHERE org_id IN (SELECT id FROM orgs WHERE name "
                         "IN (?, ?))" % table, names)
        conn.execute("DELETE FROM oauth_connections WHERE org_id = 0")
        conn.execute("DELETE FROM users WHERE org_id IN (SELECT id FROM orgs WHERE name "
                     "IN (?, ?))", names)
        conn.execute("DELETE FROM orgs WHERE name IN (?, ?)", names)


def setup():
    cleanup()
    db.init_db()
    STATE["org"] = orgs_service.create_org({"name": ORG_NAME, "email": ORG_EMAIL,
                                            "password": PASSWORD})
    STATE["other"] = orgs_service.create_org({"name": OTHER_NAME, "email": OTHER_EMAIL,
                                              "password": PASSWORD})
    orgs_service.add_org_user(STATE["org"]["id"], {
        "email": MEMBER_EMAIL, "name": "Member", "password": PASSWORD, "role": "member"})
    STATE["client"] = login(ORG_EMAIL, PASSWORD)
    STATE["member"] = login(MEMBER_EMAIL, PASSWORD)
    STATE["rival"] = login(OTHER_EMAIL, PASSWORD)
    org = STATE["org"]["id"]
    with db.get_connection() as conn:
        for key, email in (("admin_id", ORG_EMAIL), ("member_id", MEMBER_EMAIL)):
            STATE[key] = conn.execute("SELECT id FROM users WHERE email = ?",
                                      (email,)).fetchone()["id"]
        cur = conn.execute("INSERT INTO sites (org_id, domain, status) VALUES (?, ?, 'live')",
                           (org, DOMAIN))
        STATE["site_id"] = cur.lastrowid
        conn.execute(
            "INSERT INTO deliverables (org_id, kind, title, status, url, site_id, slug) "
            "VALUES (?, 'website', 'About', 'published', ?, ?, 'about')",
            (org, "https://%s/about.html" % DOMAIN, STATE["site_id"]))
    sp._transport = fake
    sp.RUN_INLINE = True
    end = datetime.date.today() - datetime.timedelta(days=sp.LAG_DAYS)
    STATE["split"] = (end - datetime.timedelta(days=sp.DAYS - 1)).isoformat()
    STATE["submitted"] = []
    jobs.submit = lambda job_id: STATE["submitted"].append(job_id)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_connect():
    check("members cannot connect", STATE["member"].post("/api/search/connect",
                                                         json={}).status_code, 403)
    response = STATE["client"].post("/api/search/connect", json={})
    query = urllib.parse.parse_qs(urllib.parse.urlparse(response.get_json()["auth_url"]).query)
    check("consent asks for Search Console", SCOPE in query["scope"][0], True)
    original = analytics_oauth._transport
    try:
        analytics_oauth._transport = lambda *a, **k: (200, json.dumps(
            token("tok-client", analytics_oauth.READ_SCOPES + (SCOPE,))))
        back = STATE["client"].get("/api/analytics/oauth/google/callback?state=%s&code=x"
                                   % query["state"][0])
        check("consent returns to the Google search page",
              back.headers.get("Location", "").endswith("#/app/seo/oauth-ok"), True)
    finally:
        analytics_oauth._transport = original
    analytics_oauth.save_connection(0, token("tok-agency", (SCOPE,)),
                                    connection_scope="agency")


def test_properties_and_link():
    props = STATE["client"].get("/api/search/properties").get_json()["properties"]
    urls = [p["site_url"] for p in props]
    check("the client's own website is offered first", urls[0], PROPERTY)
    check("it is marked as their website", props[0]["matches_site"], True)
    check("unverified sites are left out", "https://unverified.test/" in urls, False)
    check("the agency's sites stay hidden", "https://agency-only.test/" in urls, False)
    check("members cannot list properties",
          STATE["member"].get("/api/search/properties").status_code, 403)
    conn_id = props[0]["connection_id"]
    agency_id = analytics_oauth.get_agency_connection()["id"]
    check("a client cannot link through the agency grant", STATE["client"].post(
        "/api/search/link", json={"site_url": "https://agency-only.test/",
                                  "connection_id": agency_id}).status_code, 400)
    check("a site the grant cannot see is refused", STATE["client"].post(
        "/api/search/link", json={"site_url": "https://nope.test/",
                                  "connection_id": conn_id}).status_code, 400)
    response = STATE["client"].post("/api/search/link", json={
        "site_url": PROPERTY, "connection_id": conn_id})
    check("linking works", response.status_code, 200)
    sc = response.get_json()["overview"]["search_console"]
    check("totals synced", (sc["totals"]["clicks"], sc["previous"]["clicks"]), (46, 58))
    check("click rate is a percentage", sc["totals"]["ctr"], 3.3)
    check("close to page one: seen often, position 7.5-20",
          [r["query"] for r in sc["opportunities"]], ["gluten free bakery"])
    check("a search that lost most of its clicks is flagged",
          [r["query"] for r in sc["slipping"]], ["croissants"])
    check("top searches are ordered by visits", sc["top_queries"][0]["query"],
          "sourdough austin")
    check("Search Console was asked for final data",
          [c for c in CALLS if "/searchAnalytics/" in c["url"]][0]["payload"]["dataState"],
          "final")
    check("no tokens reach the page", "tok-client" in response.get_data(as_text=True), False)
    check("members can read the numbers",
          STATE["member"].get("/api/search").get_json()["search_console"]["site_url"],
          PROPERTY)
    check("another client sees nothing",
          STATE["rival"].get("/api/search").get_json()["search_console"], None)
    check("members cannot link", STATE["member"].post("/api/search/link", json={
        "site_url": PROPERTY, "connection_id": conn_id}).status_code, 403)


def test_inspect():
    off_site = STATE["member"].post("/api/search/inspect",
                                    json={"url": "https://elsewhere.test/"})
    check("only pages on the linked website", off_site.status_code, 400)
    yes = STATE["member"].post("/api/search/inspect",
                               json={"url": "https://%s/" % DOMAIN}).get_json()
    check("an indexed page says so", (yes["on_google"], yes["summary"]),
          (True, "This page is on Google."))
    no = STATE["member"].post("/api/search/inspect",
                              json={"url": "https://www.%s/new" % DOMAIN}).get_json()
    check("a page not on Google gives the reason", no["summary"],
          "This page is not on Google yet (Discovered - currently not indexed).")


def test_speed():
    foreign = STATE["member"].post("/api/search/speed", json={"url": "https://cnn.com/"})
    check("the page only checks the client's own sites", foreign.status_code, 400)
    CALLS.clear()
    url = "https://%s/" % DOMAIN
    first = STATE["member"].post("/api/search/speed", json={"url": url}).get_json()["check"]
    check("scores out of 100", (first["performance"], first["seo"], first["accessibility"],
                                first["best_practices"]), (42, 92, 88, 100))
    check("loading numbers", (first["lcp_ms"], first["cls"], first["tbt_ms"]),
          (5234, 0.123, 310))
    check("the biggest fix comes first", [i["title"] for i in first["issues"]],
          ["Efficiently encode images", "Eliminate render-blocking resources"])
    STATE["member"].post("/api/search/speed", json={"url": url})
    check("a repeat within minutes reuses the result",
          len([c for c in CALLS if c["url"].startswith(sp.PSI_URL)]), 1)
    psi_query = urllib.parse.parse_qs(urllib.parse.urlparse(CALLS[0]["url"]).query)
    check("all four categories are requested", sorted(psi_query["category"]),
          ["ACCESSIBILITY", "BEST_PRACTICES", "PERFORMANCE", "SEO"])
    STATE["force"] = (429, json.dumps({"error": {"status": "RESOURCE_EXHAUSTED"}}))
    try:
        limited = STATE["member"].post("/api/search/speed",
                                       json={"url": url + "menu", "strategy": "desktop"})
        check("a quota error suggests a key", "PageSpeed API key" in
              limited.get_json()["error"], True)
    finally:
        STATE.pop("force", None)
    latest = sp.latest_checks(STATE["org"]["id"])
    check("failed checks are not shown as results", [c["url"] for c in latest], [url])


def test_after_publish():
    org = STATE["org"]["id"]
    site = {"id": STATE["site_id"], "org_id": org, "domain": DOMAIN, "status": "live"}
    original = provisioner.target_docroot
    target = MemoryTarget()
    provisioner.target_docroot = lambda s: (target, "/srv/" + DOMAIN)
    try:
        check("dry-run sends nothing", sp.after_publish(site, "https://%s/about.html"
                                                        % DOMAIN), {"skipped": True})
        os.environ["ALLOW_LIVE_ACTIONS"] = "1"
        CALLS.clear()
        done = sp.after_publish(site, "https://%s/about.html" % DOMAIN)
        check("everything was sent", done, {"sitemap": True, "robots": True,
                                            "indexnow": True, "google": True})
        sitemap = target.files["/srv/%s/sitemap.xml" % DOMAIN]
        check("the sitemap lists the home page and published pages",
              ("<loc>https://%s/</loc>" % DOMAIN in sitemap,
               "<loc>https://%s/about.html</loc>" % DOMAIN in sitemap), (True, True))
        key = sp.indexnow_key(DOMAIN)
        check("the IndexNow key file is served", target.files["/srv/%s/%s.txt"
                                                              % (DOMAIN, key)], key)
        check("robots.txt points at the sitemap",
              "Sitemap: https://%s/sitemap.xml" % DOMAIN
              in target.files["/srv/%s/robots.txt" % DOMAIN], True)
        ping = [c for c in CALLS if c["url"] == sp.INDEXNOW_URL][0]["payload"]
        check("IndexNow hears about the page", (ping["host"], ping["urlList"][0]),
              (DOMAIN, "https://%s/about.html" % DOMAIN))
        put = [c for c in CALLS if c["method"] == "PUT"][0]["url"]
        check("the sitemap is submitted to Search Console",
              put.endswith("/sitemaps/" + urllib.parse.quote(
                  "https://%s/sitemap.xml" % DOMAIN, safe="")), True)

        custom = "User-agent: *\nDisallow: /private\n"
        target.files["/srv/%s/robots.txt" % DOMAIN] = custom
        sp.after_publish(site, "")
        check("an existing robots.txt is never overwritten",
              target.files["/srv/%s/robots.txt" % DOMAIN], custom)
        STATE["force"] = (500, "boom")
        check("a search-engine failure never raises",
              sp.after_publish(site, "")["indexnow"], False)
        STATE.pop("force", None)

        check("members cannot re-send", STATE["member"].post(
            "/api/search/submit", json={"site_id": STATE["site_id"]}).status_code, 403)
        check("another client's site is a 404", STATE["rival"].post(
            "/api/search/submit", json={"site_id": STATE["site_id"]}).status_code, 404)
        sent = STATE["client"].post("/api/search/submit", json={"site_id": STATE["site_id"]})
        check("a client admin can re-send when live", sent.get_json()["done"]["indexnow"],
              True)
    finally:
        os.environ.pop("ALLOW_LIVE_ACTIONS", None)
        provisioner.target_docroot = original
    off = STATE["client"].post("/api/search/submit", json={"site_id": STATE["site_id"]})
    check("re-sending waits for live actions", off.status_code, 409)
    source = open(os.path.join(ROOT, "deliverables.py"), encoding="utf-8").read()
    check("a live publish starts the search work",
          "search_presence.after_publish_async(site, url)" in source, True)


def test_tools_and_recommendations():
    org = STATE["org"]["id"]
    admin_job = jobs.create_job("t", "p", STATE["admin_id"], "selector", "chat", org_id=org)
    member_job = jobs.create_job("t", "p", STATE["member_id"], "selector", "chat",
                                 org_id=org)
    report = json.loads(asyncio.run(tools_sp._build_report(None, member_job)()))
    check("the AI reads the search report", report["opportunities"][0]["query"],
          "gluten free bakery")
    said = asyncio.run(tools_sp._build_submit(None, member_job)())
    check("a member's AI cannot re-send", said.startswith("Only a client admin"), True)
    said = asyncio.run(tools_sp._build_submit(None, admin_job)())
    check("an admin's AI re-send is dry-run by default", said.startswith("[dry-run]"), True)
    other_job = jobs.create_job("t", "p", None, "selector", "chat",
                                org_id=STATE["other"]["id"])
    said = asyncio.run(tools_sp._build_report(None, other_job)())
    check("another client's AI sees no report", said.startswith("Search Console is not"),
          True)
    import tools
    check("the speed check is a read tool", "check_page_speed" in tools.READ_ONLY_TOOLS, True)
    check("re-sending is not a read tool",
          "submit_site_to_search_engines" in tools.READ_ONLY_TOOLS, False)

    facts = recommendations.signals(org)
    cards = {card["key"]: card for card in recommendations.candidates(facts)}
    check("a close-to-page-one search becomes a next step", "search_page_one" in cards, True)
    check("the step names the search", "gluten free bakery" in
          cards["search_page_one"]["action_text"], True)
    check("a slow site becomes a next step for admins",
          cards.get("speed_up_site", {}).get("audience"), "admin")
    rival_cards = {c["key"] for c in recommendations.candidates(
        recommendations.signals(STATE["other"]["id"]))}
    check("another client gets none of it", "search_page_one" in rival_cards, False)


def test_scheduler_and_unlink():
    STATE["submitted"].clear()
    first = scheduler.queue_search_presence()
    second = scheduler.queue_search_presence()
    check("one daily refresh per client", (first >= 1, second), (True, 0))
    notes = sp.run_daily(STATE["org"]["id"])
    check("the daily run refreshes search and skips a fresh speed check",
          [n.split(":")[0] for n in notes], ["search"])
    check("members cannot unlink", STATE["member"].delete("/api/search").status_code, 403)
    check("a client admin can unlink",
          STATE["client"].delete("/api/search").get_json()["removed"], True)
    STATE["force"] = (403, json.dumps({"error": {"errors": [
        {"reason": "accessNotConfigured"}], "message": "Search Console API has not been "
        "used in project 1 before or it is disabled."}}))
    try:
        message = sp.refusal_message(*STATE["force"])
        check("a disabled API names the fix", "switched off" in message, True)
    finally:
        STATE.pop("force", None)


def main():
    setup()
    try:
        test_connect()
        test_properties_and_link()
        test_inspect()
        test_speed()
        test_after_publish()
        test_tools_and_recommendations()
        test_scheduler_and_unlink()
    finally:
        cleanup()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nSEARCH PRESENCE OK - Search Console, speed, IndexNow, tools, next steps")


if __name__ == "__main__":
    main()
