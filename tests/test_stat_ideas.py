"""Ideas from the numbers: content ideas built from a client's own statistics.

Pinned here: each idea names the number behind it (Search Console opportunities and
slipping searches, the most visited page, a drop in visits, a slow page); an empty
workspace says ``has_data: False`` so the browser shows its labelled samples; the route
reads only the session's client; and no sample text ever comes from the server.
"""

import datetime
import json
import os
import sys
import tempfile
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="stat-ideas-"), "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ["SCHEDULER_ENABLED"] = "0"

import analytics  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import orgs as orgs_service  # noqa: E402
import recommendations  # noqa: E402

TAG = uuid.uuid4().hex[:8]
PASSWORD = "ideas-pass-1234"
FAILED = []


def check(name, got, want):
    ok = got == want
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    if not ok:
        print("     got %r, want %r" % (got, want))
        FAILED.append(name)


def day(offset):
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(days=offset)).strftime("%Y-%m-%d")


def login(email):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


def main():
    db.init_db()
    busy_email = "ideas-%s@example.test" % TAG
    empty_email = "ideas-empty-%s@example.test" % TAG
    busy = orgs_service.create_org({"name": "Ideas Busy %s" % TAG, "email": busy_email,
                                    "password": PASSWORD})["id"]
    empty = orgs_service.create_org({"name": "Ideas Empty %s" % TAG, "email": empty_email,
                                     "password": PASSWORD})["id"]

    nothing = recommendations.stat_ideas(empty)
    check("an empty workspace has no data and no ideas", nothing,
          {"ideas": [], "has_data": False})

    metrics = {"totals": {"clicks": 40, "impressions": 900},
               "opportunities": [{"query": "emergency plumber", "impressions": 640,
                                  "position": 12.3, "clicks": 4}],
               "slipping": [{"query": "boiler repair", "clicks_before": 30,
                             "clicks_now": 9}]}
    with db.get_connection() as conn:
        conn.execute("INSERT INTO search_console_sites (org_id, site_url, metrics_json) "
                     "VALUES (?, ?, ?)", (busy, "https://busy.test/", json.dumps(metrics)))
        conn.execute("INSERT INTO page_speed_checks (org_id, url, strategy, performance) "
                     "VALUES (?, ?, 'mobile', 41)", (busy, "https://busy.test/"))
    points = []
    for offset in range(1, 7):        # this week: 10 visits a day
        points += [("sessions", "", day(offset), 10), ("pageviews", "", day(offset), 30)]
    for offset in range(8, 14):       # the week before: 20 a day
        points += [("sessions", "", day(offset), 20), ("pageviews", "", day(offset), 50)]
    points += [("page", "/", day(1), 90), ("page", "/pricing", day(1), 44)]
    analytics.record_metrics(busy, "caddy", points)

    found = recommendations.stat_ideas(busy, limit=10)
    keys = [idea["key"] for idea in found["ideas"]]
    check("a workspace with numbers says so", found["has_data"], True)
    check("ideas come from every source",
          keys, ["search:emergency plumber", "slipping:boiler repair", "page:/pricing",
                 "visits_down", "speed:https://busy.test/"])
    by_key = {idea["key"]: idea for idea in found["ideas"]}
    check("a search idea names its numbers",
          ("640 times" in by_key["search:emergency plumber"]["why"],
           "12.3" in by_key["search:emergency plumber"]["why"]), (True, True))
    check("and asks the AI to write for that search",
          "emergency plumber" in by_key["search:emergency plumber"]["prompt"], True)
    check("a slipping search names the drop",
          "from 30 to 9" in by_key["slipping:boiler repair"]["why"], True)
    check("the home page is not suggested as a follow-up topic",
          "page:/" in keys, False)
    check("a drop in visits names both weeks",
          "from 120 to 60" in by_key["visits_down"]["why"], True)
    check("a slow page names its score", "41 out of 100" in
          by_key["speed:https://busy.test/"]["why"], True)
    check("the default is a short list", len(recommendations.stat_ideas(busy)["ideas"]), 4)

    data = login(busy_email).get("/api/ideas/stats").get_json()
    check("the route serves the session's client", data["has_data"], True)
    other = login(empty_email).get("/api/ideas/stats").get_json()
    check("another client sees none of it", other, {"ideas": [], "has_data": False})
    check("the route needs a login",
          appmod.app.test_client().get("/api/ideas/stats").status_code in (401, 403), True)

    source = open(os.path.join(ROOT, "recommendations.py"), encoding="utf-8").read()
    check("sample ideas never come from the server",
          ("services near me" in source, "Turn Facebook visitors" in source),
          (False, False))

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nSTAT IDEAS OK - ideas name their numbers, empty means sample, tenant-scoped")


if __name__ == "__main__":
    main()
