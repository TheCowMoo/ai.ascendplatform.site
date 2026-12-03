"""Google search page (#/app/seo): Search Console, speed checks and search-engine pings.

Scope comes from the signed session. Anyone in the workspace can read the numbers and
check whether a page is on Google; connecting, linking and resubmitting are client-admin
only. A speed check from this page is limited to the client's own sites, so the platform
is not a free PageSpeed proxy. The agency Google grant is offered to the owner only.
"""

import time
import urllib.parse

from flask import Blueprint, jsonify, request, session

import actions
import analytics_oauth
import search_presence as sp
import sites as sites_service
from db import PLATFORM_ORG
from web_auth import client_admin_required, current_org, is_owner, login_required

bp = Blueprint("search_presence", __name__)


def _org():
    org = current_org()
    if org is None:
        return None, (jsonify({"error": "Pick a client in the workspace switcher first."}),
                      400)
    return org, None


def _fail(exc):
    return jsonify({"error": str(exc)}), 400


def _client_sites(org):
    return sites_service.list_sites(org, include_content=False)


@bp.route("/api/search", methods=["GET"])
@login_required
def search_state():
    org, problem = _org()
    if problem:
        return problem
    sites = [{"id": s["id"], "domain": s["domain"], "status": s.get("status") or ""}
             for s in _client_sites(org)]
    data = sp.overview(org)
    data.update({
        "connection": sp.connection_status(org, owner=is_owner()),
        "oauth_ready": analytics_oauth.configured(),
        "sites": sites,
        "live": not actions.is_dry_run(),
    })
    return jsonify(data)


@bp.route("/api/search/connect", methods=["POST"])
@client_admin_required
def search_connect():
    data = request.get_json(silent=True) or {}
    scope = "agency" if data.get("agency") else "client"
    if scope == "agency":
        if not is_owner():
            return jsonify({"error": "Only the platform owner can connect the agency "
                                     "Google account."}), 403
        org = PLATFORM_ORG
    else:
        org, problem = _org()
        if problem:
            return problem
    if not analytics_oauth.configured():
        return jsonify({"error": "Google sign-in is not set up for this platform yet. "
                                 "An Ascend specialist can set it up."}), 400
    state = analytics_oauth.new_state()
    session["ga4_oauth"] = {
        "state": state, "org_id": org, "connection_scope": scope, "external_id": "",
        "label": "", "source_id": None, "write": False, "bigquery": False,
        "search": True, "return_to": "seo", "auto_setup": False,
        "created_at": time.time(),
    }
    try:
        url = analytics_oauth.authorization_url(state, search=True)
    except analytics_oauth.OAuthError as exc:
        session.pop("ga4_oauth", None)
        return jsonify({"error": str(exc)}), 400
    return jsonify({"auth_url": url})


@bp.route("/api/search/properties", methods=["GET"])
@client_admin_required
def search_properties():
    org, problem = _org()
    if problem:
        return problem
    try:
        found = sp.available_properties(org, owner=is_owner())
    except sp.SearchError as exc:
        return _fail(exc)
    # The client's own domains first: that is almost always the right choice.
    domains = [s["domain"] for s in _client_sites(org)]
    for prop in found:
        prop["matches_site"] = any(sp.covers_domain(prop["site_url"], d) for d in domains)
    found.sort(key=lambda p: not p["matches_site"])
    return jsonify({"properties": found})


@bp.route("/api/search/link", methods=["POST"])
@client_admin_required
def search_link():
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    try:
        sp.link_site(org, data.get("site_url"), data.get("connection_id"), owner=is_owner())
    except sp.SearchError as exc:
        return _fail(exc)
    warning = ""
    try:
        sp.sync(org)
    except sp.SearchError as exc:
        warning = str(exc)
    return jsonify({"overview": sp.overview(org), "warning": warning})


@bp.route("/api/search", methods=["DELETE"])
@client_admin_required
def search_unlink():
    org, problem = _org()
    if problem:
        return problem
    return jsonify({"removed": sp.unlink_site(org)})


@bp.route("/api/search/sync", methods=["POST"])
@client_admin_required
def search_sync():
    org, problem = _org()
    if problem:
        return problem
    try:
        sp.sync(org)
    except sp.SearchError as exc:
        return _fail(exc)
    return jsonify({"overview": sp.overview(org)})


@bp.route("/api/search/inspect", methods=["POST"])
@login_required
def search_inspect():
    org, problem = _org()
    if problem:
        return problem
    try:
        return jsonify(sp.inspect_url(org, (request.get_json(silent=True) or {}).get("url")))
    except sp.SearchError as exc:
        return _fail(exc)


@bp.route("/api/search/speed", methods=["POST"])
@login_required
def search_speed():
    org, problem = _org()
    if problem:
        return problem
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    domains = {s["domain"].lower() for s in _client_sites(org)}
    if host not in domains and not any(host == "www." + d for d in domains):
        return jsonify({"error": "Check a page on one of your own websites."}), 400
    try:
        return jsonify({"check": sp.check_speed(org, url, data.get("strategy") or "mobile")})
    except sp.SearchError as exc:
        return _fail(exc)


@bp.route("/api/search/submit", methods=["POST"])
@client_admin_required
def search_submit():
    """Re-send the sitemap to search engines for one of the client's live sites."""
    org, problem = _org()
    if problem:
        return problem
    if actions.is_dry_run():
        return jsonify({"error": "Live actions are off, so nothing is sent to search "
                                 "engines." if is_owner() else
                        "Telling search engines is switched off for this workspace right "
                        "now. An Ascend specialist can switch it on."}), 409
    try:
        site_id = int((request.get_json(silent=True) or {}).get("site_id") or 0)
    except (TypeError, ValueError):
        site_id = 0
    site = sites_service.get_site(site_id)
    if not site or site.get("org_id") != org:
        return jsonify({"error": "That website was not found."}), 404
    if site.get("status") != "live":
        return jsonify({"error": "That website is not live yet."}), 400
    done = sp.after_publish(site, "")
    if done.get("skipped"):
        return jsonify({"error": "Telling search engines is turned off in Platform "
                                 "settings."}), 409
    return jsonify({"done": done})


def register(app):
    app.register_blueprint(bp)
