"""Per-answer suggestions: context, cache, API and AI fallback.

Run: .\\venv\\Scripts\\python.exe tests\\test_suggestions.py
"""

import asyncio
import json
import os
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="suggestions-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"
os.environ["PLATFORM_URL"] = "https://platform.test"
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ.pop("JOB_BACKEND", None)
os.environ.pop("REDIS_URL", None)

import app as appmod  # noqa: E402
import db  # noqa: E402
import jobs  # noqa: E402
import orgs as orgs_service  # noqa: E402
import recommendations  # noqa: E402
import sites as sites_service  # noqa: E402

db.init_db()
FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name
          + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def admin_id():
    with db.get_connection() as conn:
        row = conn.execute("SELECT id FROM users WHERE email = ?",
                           ("admin@example.com",)).fetchone()
    return row["id"] if row else None


def new_org(name):
    return orgs_service.create_org({"name": name})["id"]


def new_job(org_id):
    return jobs.create_job("Suggestion test", "Build the home page",
                           admin_id(), "selector", "chat", org_id=org_id)


def keys(data):
    return [item["key"] for item in data.get("recommendations") or []]


def without_ai(fn):
    original = recommendations._ai_available
    recommendations._ai_available = lambda: False
    try:
        return fn()
    finally:
        recommendations._ai_available = original


def test_turn_suggestions_include_the_current_site_and_are_cached():
    org_id = new_org("Suggestion Client")
    site = sites_service.create_site({"domain": "suggestion-current.test"},
                                     org_id=org_id)
    job_id = new_job(org_id)
    first = without_ai(lambda: recommendations.turn_suggestions(
        org_id, job_id, context={"surface": "studio", "site_id": site["id"]}))
    check("the current domain is offered", "use_site_%s" % site["id"] in keys(first),
          True)
    check("the suggestion has evidence",
          bool(first["recommendations"][0].get("evidence")), True)
    second = without_ai(lambda: recommendations.turn_suggestions(
        org_id, job_id, context={"surface": "studio", "site_id": site["id"]}))
    check("the answer keeps one cached batch",
          second["generated_at"], first["generated_at"])
    with db.get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM suggestion_turns "
                             "WHERE job_id = ?", (job_id,)).fetchone()["n"]
    check("only one row exists for the answer", count, 1)


def test_the_api_returns_the_same_contextual_suggestions():
    org_id = new_org("Suggestion API")
    site = sites_service.create_site({"domain": "suggestion-api.test"}, org_id=org_id)
    job_id = new_job(org_id)
    client = appmod.app.test_client()
    check("suggestions need a login",
          client.get("/api/suggestions?job_id=%s" % job_id).status_code, 401)
    client.post("/api/auth/login", json={"email": "admin@example.com",
                                         "password": "admin123"})
    client.post("/api/session/org", json={"org_id": org_id})
    original = recommendations._ai_available
    recommendations._ai_available = lambda: False
    try:
        response = client.get("/api/suggestions?job_id=%s&surface=studio&site_id=%s"
                              % (job_id, site["id"]))
        data = response.get_json() or {}
        check("the suggestions API answers", response.status_code, 200)
        check("it includes the current site", "use_site_%s" % site["id"] in keys(data),
              True)
        check("it never exposes a provider name", "provider" in str(data).lower(), False)
    finally:
        recommendations._ai_available = original


def test_turn_refinement_uses_only_real_candidate_keys():
    import autogen_agentchat.agents as agents_module
    import llm

    org_id = new_org("Suggestion AI")
    site = sites_service.create_site({"domain": "suggestion-ai.test"}, org_id=org_id)
    job_id = new_job(org_id)
    data = without_ai(lambda: recommendations.turn_suggestions(
        org_id, job_id, context={"surface": "studio", "site_id": site["id"]}))
    key = "use_site_%s" % site["id"]
    check("the contextual candidate exists", key in keys(data), True)
    original_agent = agents_module.AssistantAgent
    original_providers = llm.configured_providers
    original_client = llm.get_model_client

    class FakeAgent:
        def __init__(self, **kwargs):
            pass

        async def run(self, task):
            payload = {"recommendations": [
                {"key": key, "title": "Use this domain",
                 "why": "It is the domain the answer is about.",
                 "action_text": "Use this domain for this."},
                {"key": "invented", "title": "Not real",
                 "why": "no", "action_text": "no"},
            ]}
            return types.SimpleNamespace(
                messages=[types.SimpleNamespace(content=json.dumps(payload))])

    agents_module.AssistantAgent = FakeAgent
    llm.configured_providers = lambda: ["fake"]
    llm.get_model_client = lambda provider, **kwargs: object()
    try:
        result = asyncio.run(recommendations.refine_turn(job_id))
        check("turn refinement reports success", "Refreshed" in result, True)
    finally:
        agents_module.AssistantAgent = original_agent
        llm.configured_providers = original_providers
        llm.get_model_client = original_client
    after = without_ai(lambda: recommendations.turn_suggestions(
        org_id, job_id, context={"surface": "studio", "site_id": site["id"]}))
    check("the turn cache is AI-sourced", after["source"], "ai")
    check("the AI title is visible", after["recommendations"][0]["title"],
          "Use this domain")
    check("the invented key is dropped",
          "invented" in keys(after), False)


if __name__ == "__main__":
    test_turn_suggestions_include_the_current_site_and_are_cached()
    test_the_api_returns_the_same_contextual_suggestions()
    test_turn_refinement_uses_only_real_candidate_keys()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nSUGGESTIONS OK - context, cache and API")
