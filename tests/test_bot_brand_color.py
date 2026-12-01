"""A chatbot's brand colour can inherit, be set, and be cleared back to inheriting.

Run: .\\venv\\Scripts\\python.exe tests\\test_bot_brand_color.py

The editor used to save #000000 for a bot with no colour of its own (an empty colour
input reads as black), and the API ignored an explicit empty value, so a bot could
never return to the business brand colour.
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="bot-brand-"), "test.db").replace("\\", "/")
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


def main():
    suffix = os.urandom(3).hex()
    orgs_service.create_org({"name": "Brand %s" % suffix,
                             "email": "brand-%s@example.com" % suffix,
                             "password": "Brand123!"})
    client = appmod.app.test_client()
    assert client.post("/api/auth/login", json={
        "email": "brand-%s@example.com" % suffix, "password": "Brand123!"}).status_code == 200
    created = client.post("/api/bots", json={"name": "Helper"})
    check("a bot is created", created.status_code in (200, 201), True)
    bot = (created.get_json() or {}).get("bot") or created.get_json() or {}
    bot_id = bot.get("id")

    def stored():
        with db.get_connection() as conn:
            return conn.execute("SELECT brand_color FROM bots WHERE id = ?",
                                (bot_id,)).fetchone()["brand_color"] or ""

    resp = client.put("/api/bots/%s" % bot_id, json={"name": "Helper", "brand_color": "#ff8800"})
    check("a colour can be set", (resp.status_code, stored()), (200, "#ff8800"))
    resp = client.put("/api/bots/%s" % bot_id, json={"name": "Helper renamed"})
    check("leaving the key out keeps the colour", stored(), "#ff8800")
    resp = client.put("/api/bots/%s" % bot_id, json={"name": "Helper", "brand_color": ""})
    check("an explicit empty colour clears it (inherit again)", (resp.status_code, stored()),
          (200, ""))
    resp = client.put("/api/bots/%s" % bot_id, json={"name": "Helper", "brand_color": "red"})
    check("a non-hex colour is refused", resp.status_code, 400)
    check("and nothing was stored", stored(), "")

    js = open(os.path.join(ROOT, "admin", "admin.js"), encoding="utf-8").read()
    check("the editor only sends a colour someone picked",
          "brand_color: colorSet ? color.value : ''" in js, True)

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nBOT BRAND COLOUR OK - inherit, set, keep, clear, validate")


if __name__ == "__main__":
    main()
