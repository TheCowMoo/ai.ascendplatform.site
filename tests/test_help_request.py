"""\"Ask an Ascend specialist\" and the simple client screens around it.

Run: .\\venv\\Scripts\\python.exe tests\\test_help_request.py

Pins: a request lands in the agency's tracker tagged with the signed-in client (never a
client named in the request), the title comes from a fixed topic list, a client is
limited to five a day, and the client console keeps its simple-mode contract.
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="help-request-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"

import app as appmod  # noqa: E402
import db  # noqa: E402
import orgs as orgs_service  # noqa: E402

db.init_db()
FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def make_org(tag):
    suffix = os.urandom(3).hex()
    email = "%s-%s@example.com" % (tag, suffix)
    orgs_service.create_org({"name": "%s %s" % (tag.title(), suffix), "email": email,
                             "password": "Helping123!"})
    with db.get_connection() as conn:
        row = conn.execute("SELECT org_id FROM users WHERE email = ?", (email,)).fetchone()
    return row["org_id"], email


def bugs_for(org_id):
    with db.get_connection() as conn:
        return conn.execute("SELECT title, description, org_id FROM bugs WHERE org_id = ? "
                            "ORDER BY id", (org_id,)).fetchall()


def main():
    org_a, email_a = make_org("alpha")
    org_b, _email_b = make_org("beta")
    client = appmod.app.test_client()
    check("signed out is refused",
          client.post("/api/help/request", json={"topic": "domain"}).status_code, 401)
    assert client.post("/api/auth/login", json={"email": email_a,
                                                 "password": "Helping123!"}).status_code == 200

    resp = client.post("/api/help/request", json={
        "topic": "domain", "message": "Please connect bakery.test", "org_id": org_b,
        "page": "#/app/sites"})
    check("a request is accepted", resp.status_code, 201)
    rows = bugs_for(org_a)
    check("it lands in the tracker under the signed-in client", len(rows), 1)
    check("an org_id in the request is ignored", len(bugs_for(org_b)), 0)
    check("the title comes from the topic list", rows[0]["title"],
          "Help request: Connect my domain")
    check("the message is kept", "Please connect bakery.test" in rows[0]["description"], True)

    client.post("/api/help/request", json={"topic": "<script>", "message": "x"})
    check("an unknown topic becomes Something else", bugs_for(org_a)[-1]["title"],
          "Help request: Something else")
    for _ in range(3):
        client.post("/api/help/request", json={"topic": "other"})
    check("five a day are allowed", len(bugs_for(org_a)), 5)
    check("the sixth is refused", client.post("/api/help/request",
                                               json={"topic": "other"}).status_code, 429)

    js = open(os.path.join(ROOT, "admin", "admin.js"), encoding="utf-8").read()
    check("the console sends requests", "'/api/help/request'" in js, True)
    check("domain setup offers a specialist", "Ask an Ascend specialist to do this" in js, True)
    check("client screens never say agency", "Ask my agency" in js, False)
    check("clients get simple mode", "classList.toggle('simple-ui'" in js, True)
    check("the help button says what it does", "'Ask for help'" in js, True)
    check("the dashboard shows one next step", "'See all suggestions ('" in js, True)
    check("advanced controls fold away", "function moreOptions(" in js, True)
    check("clients see plain status words", "function plainStatus(" in js, True)
    check("the Create page starts with picture cards", "'starter-cards'" in js, True)

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nHELP REQUEST OK - tenant-tagged, fixed topics, daily limit, simple mode")


if __name__ == "__main__":
    main()
