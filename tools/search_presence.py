"""Search tools: how the client is found on Google, and how fast its pages are.

The client comes from the job row. The report, the index check and the speed check only
read (a speed check stores its result, like a cache). Telling search engines about pages
is an outward action, so it is client-admin only and goes through ``actions.gate``.
"""

import asyncio
import json

import actions
import search_presence as sp
from tools import access, register


def _org(job_id):
    return access.context(job_id)["org_id"]


def _build_report(emit, job_id=None):
    async def search_console_report() -> str:
        """How people find the client on Google over the last 28 days: clicks,
        impressions, average position, top searches and pages, searches close to page
        one (best topics for a new page or post) and searches that lost clicks."""
        org_id = _org(job_id)
        if org_id is None:
            return "Pick a client first."
        row = sp.get_site(org_id)
        if not row:
            return ("Search Console is not linked for this client. A client admin can link "
                    "it on Home > Google search.")
        if not row.get("metrics"):
            return "Search Console is linked but has not synced yet: %s" % (
                row.get("last_error") or "try again in a few minutes.")
        data = dict(row["metrics"], site=row["site_url"], synced_at=row["synced_at"])
        return json.dumps(data, indent=1)

    return search_console_report


def _build_inspect(emit, job_id=None):
    async def check_google_index(url: str) -> str:
        """Is this page of the client's website on Google? Give the full address."""
        org_id = _org(job_id)
        if org_id is None:
            return "Pick a client first."
        try:
            return json.dumps(await asyncio.to_thread(sp.inspect_url, org_id, url), indent=1)
        except sp.SearchError as exc:
            return str(exc)

    return check_google_index


def _build_speed(emit, job_id=None):
    async def check_page_speed(url: str, strategy: str = "mobile") -> str:
        """Run Google PageSpeed on a page: speed, SEO, accessibility and best-practice
        scores out of 100, loading times and the biggest fixes. Takes up to a minute."""
        org_id = _org(job_id)
        if org_id is None:
            return "Pick a client first."
        try:
            check = await asyncio.to_thread(sp.check_speed, org_id, url, strategy)
        except sp.SearchError as exc:
            return "Speed check failed: %s" % exc
        return json.dumps({key: check.get(key) for key in (
            "url", "strategy", "performance", "seo", "accessibility", "best_practices",
            "lcp_ms", "cls", "tbt_ms", "issues")}, indent=1)

    return check_page_speed


def _build_submit(emit, job_id=None):
    async def submit_site_to_search_engines(domain: str = "") -> str:
        """Re-send a live site's sitemap to Google and other search engines (IndexNow).
        Publishing a page already does this; use it after bulk changes. Needs approval."""
        ctx, error = access.manage_context(job_id, "tell search engines about pages")
        if error:
            return error
        import sites as sites_service

        live = [s for s in sites_service.list_sites(ctx["org_id"], include_content=False)
                if s.get("status") == "live"]
        if domain:
            live = [s for s in live if s["domain"].lower() == domain.strip().lower()]
        if not live:
            return "There is no live website %sfor this client." % (
                "called %s " % domain if domain else "")
        if len(live) > 1:
            return "Which site? %s" % ", ".join(s["domain"] for s in live)
        site = live[0]
        decision = await asyncio.to_thread(
            actions.gate, "search_submit",
            "send %s's sitemap to search engines" % site["domain"],
            {"site_id": site["id"]}, job_id, emit)
        if not decision["allowed"]:
            return "Not sent: %s" % decision["reason"]
        if decision["dry_run"]:
            return "[dry-run] Would send %s's sitemap to search engines." % site["domain"]
        done = await asyncio.to_thread(sp.after_publish, site, "")
        if done.get("skipped"):
            return "Telling search engines is turned off for this platform."
        return "Sent %s to search engines: %s." % (site["domain"], ", ".join(
            name for name, ok in done.items() if ok) or "nothing was accepted")

    return submit_site_to_search_engines


register("search_console_report",
         "How the client is found on Google: clicks, searches, positions, searches close "
         "to page one and searches losing clicks (last 28 days).", _build_report)
register("check_google_index",
         "Check whether one page of the client's website is on Google.", _build_inspect)
register("check_page_speed",
         "Run Google PageSpeed on a page: speed, SEO and accessibility scores and the "
         "biggest fixes.", _build_speed)
register("submit_site_to_search_engines",
         "Re-send a live site's sitemap to Google and other search engines (needs "
         "approval).", _build_submit)
