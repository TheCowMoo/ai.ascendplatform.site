"""The hosted form page and its two public endpoints.

A public URL is the one surface in this app anybody can reach, so these tests attack it the
way the internet will: an unpublished draft must not answer, a honeypot must swallow bots
silently, a missing required answer must be refused by the *server*, and a quiz's correct
answers must never be in the HTML.
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.pop("ALLOW_LIVE_ACTIONS", None)

import app as appmod  # noqa: E402
import db  # noqa: E402
import forms  # noqa: E402

TOKEN = str(os.getpid())
FAILED = []


def check(name, got, want=True, *ignored):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name
          + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


BOOKING = {
    "name": "Trip planner",
    "kind": "quiz",
    "pages": [{"title": "About you"}, {"title": "Sea"}, {"title": "Mountains"},
              {"title": "Done"}],
    "questions": [
        {"id": "start", "type": "radio", "label": "Which do you prefer?", "page": 0,
         "required": True, "options": ["Sea", "Mountains"],
         "logic": [{"when": {"q": "start", "op": "eq", "value": "sea"}, "goto": "sea"},
                   {"when": {"q": "start", "op": "eq", "value": "mountains"},
                    "goto": "mountains"}]},
        {"id": "sea", "type": "radio", "label": "Best sea town?", "page": 1, "required": True,
         "options": ["Lisbon", "Porto"], "score": {"points": 2, "correct": "Lisbon"},
         "logic": [{"when": {"q": "sea", "op": "is_set"}, "goto": "always"}]},
        {"id": "mountains", "type": "radio", "label": "Highest peak?", "page": 2,
         "required": True, "options": ["Mont Blanc", "Elbrus"],
         "score": {"points": 2, "correct": "Elbrus"},
         "logic": [{"when": {"q": "mountains", "op": "is_set"}, "goto": "always"}]},
        {"id": "always", "type": "text", "label": "Anything else?", "page": 3},
    ],
    "settings": {"success": "Thanks - your trips are on the way.",
                 "outcomes": [{"min": 0, "label": "try-again",
                               "message": "Have another go."},
                              {"min": 100, "label": "perfect",
                               "message": "Perfect - we will call."}]},
}


def cleanup(org):
    with db.get_connection() as conn:
        for table in ("form_responses", "forms", "contacts"):
            conn.execute("DELETE FROM %s WHERE org_id = ?" % table, (org,))


def main():
    db.init_db()
    org = 990020
    cleanup(org)
    # A real client row: on an empty database (every CI run) there was no client to act
    # as, so the console checks failed, and the preview checks were always skipped.
    with db.get_connection() as conn:
        conn.execute("DELETE FROM orgs WHERE id = ?", (org,))
        conn.execute("INSERT INTO orgs (id, name, slug) VALUES (?, ?, ?)",
                     (org, "Forms Test Client", "forms-test-client"))
    published = forms.create_form(BOOKING, org)
    published = forms.update_form(published["id"], org, {"status": "published"})
    draft = forms.create_form(dict(BOOKING, name="Draft %s" % TOKEN,
                                   slug="draft-%s" % TOKEN), org)
    slug, draft_slug = published["slug"], draft["slug"]

    client = appmod.app.test_client()

    # --- the page ------------------------------------------------------------
    resp = client.get("/f/%s" % slug)
    body = resp.get_data(as_text=True)
    check("a published form opens to anyone", resp.status_code, 200)
    check("it is served as HTML", resp.headers["Content-Type"].startswith("text/html"))
    check("the name is on the page", "Trip planner" in body)
    check("the first question is on the page", "Which do you prefer?" in body)
    check("the scoring rules are not on the page", "correct" not in body.lower())
    check("the page locks itself down",
          "default-src 'none'" in resp.headers["Content-Security-Policy"])
    # The honeypot is the input itself; the old `.hp input` selector matched nothing,
    # threw before fetch(), and made every Next/Submit click silently do nothing.
    check("the page reads the honeypot input itself",
          "document.querySelector('input.hp')" in body, True)
    check("the broken descendant selector is gone",
          "document.querySelector('.hp input')" in body, False)
    # window.history is not an array; a global `var history` makes history.push throw
    # before fetch, which is indistinguishable from a dead button.
    check("the page does not shadow the browser history object",
          "var answers = {}, history" in body, False)
    check("the page uses a separate back stack",
          "var answers = {}, backStack = []" in body, True)

    # The page's JavaScript is 6KB of untested code unless something parses it. Node is not
    # guaranteed on a server, so this check skips rather than failing when it is missing.
    import re
    import shutil
    import subprocess
    import tempfile

    script = re.search(r"<script>(.*)</script>", body, re.S)
    if shutil.which("node") and script:
        path = os.path.join(tempfile.gettempdir(), "form_page_%s.js" % TOKEN)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(script.group(1))
        result = subprocess.run(["node", "--check", path], capture_output=True, text=True)
        check("the page's JavaScript parses", result.returncode, 0)
        check("and the step and submit URLs are baked in",
              ('"step": "/api/public/forms/%s/step"' % slug) in body, True)

        # Run the real post() function with a fake honeypot. `.hp input` used to
        # dereference null here, before fetch() could send the step or submission.
        source = script.group(1)
        post_body = source.split("function post(url, done, button) {", 1)[1].split(
            "function send() {", 1)[0]
        harness = chr(10).join([
            "var answers = { email: 'a@b.test' };",
            "var err = { textContent: '' };",
            "var document = { querySelector: function (selector) {",
            "  if (selector === 'input.hp') return { value: '' };",
            "  throw new Error('unexpected selector: ' + selector);",
            "} };",
            "var fetch = function (url, options) {",
            "  console.log('URL ' + url);",
            "  console.log('BODY ' + options.body);",
            "  return Promise.resolve({ ok: true, json: function () {",
            "    return Promise.resolve({ ok: true });",
            "  } });",
            "};",
            "function post(url, done, button) {",
            post_body,
            "post('/api/public/forms/test/step', function () { console.log('DONE'); }, null);",
        ])
        harness_path = os.path.join(tempfile.gettempdir(), "form_page_post_%s.js" % TOKEN)
        with open(harness_path, "w", encoding="utf-8") as handle:
            handle.write(harness)
        posted = subprocess.run(["node", harness_path], capture_output=True, text=True)
        check("the submit handler reads the honeypot without throwing",
              posted.returncode, 0)
        check("and sends the browser's answers", '"company":""' in posted.stdout, True)
        check("to the step URL", "/api/public/forms/test/step" in posted.stdout, True)

    resp = client.get("/f/%s" % draft_slug)
    check("an unpublished form answers nobody", resp.status_code, 404)
    resp = client.get("/f/%s?preview=1" % draft_slug)
    check("a preview needs a login", resp.status_code, 404)
    resp = client.get("/f/made-up-%s" % TOKEN)
    check("an unknown slug is a 404", resp.status_code, 404)

    # --- stepping ------------------------------------------------------------
    resp = client.post("/api/public/forms/%s/step" % slug, json={"answers": {"start": "Sea"}})
    data = resp.get_json()
    check("the server sends the next page", [q["id"] for q in data["questions"]], ["sea"])
    check("progress is reported", data["progress"]["step"], 1)

    resp = client.post("/api/public/forms/%s/step" % slug,
                       json={"answers": {"start": "Mountains"}})
    check("the other branch is sent instead",
          [q["id"] for q in resp.get_json()["questions"]], ["mountains"])

    resp = client.post("/api/public/forms/%s/step" % slug,
                       json={"answers": {"start": "Sea", "sea": "Lisbon"}})
    check("answering the branch jumps past the other one",
          [q["id"] for q in resp.get_json()["questions"]], ["always"])

    # --- submitting ----------------------------------------------------------
    resp = client.post("/api/public/forms/%s" % slug, json={"answers": {"start": "Sea"}})
    check("an incomplete submission is refused by the server", resp.status_code, 400)
    check("and says which question",
          (resp.get_json() or {}).get("error"), "Best sea town? is required.")

    resp = client.post("/api/public/forms/%s" % slug,
                       json={"answers": {"start": "Sea", "sea": "Lisbon", "always": "hi"}})
    data = resp.get_json() or {}
    check("a complete submission is accepted", resp.status_code, 201, resp.status_code)
    check("a perfect quiz says so", data.get("message"), "Perfect - we will call.")
    check("the score is returned", (data.get("score") or {}).get("percent"), 100)

    rows = forms.list_responses(published["id"], org)
    check("the answer is stored", len(rows), 1)
    check("the score is stored with it", (rows[0]["score"], rows[0]["max_score"]), (2, 2))
    check("the visitor's IP is hashed, not kept", len(rows[0]["ip_hash"]), 32)
    check("no contact is invented for a quiz", rows[0]["contact_id"], None)

    resp = client.post("/api/public/forms/%s" % slug,
                       json={"answers": {"start": "Sea", "sea": "Lisbon"}, "company": "bot"})
    check("a honeypot hit is answered as if it worked", resp.status_code, 202)
    check("and nothing is stored", len(forms.list_responses(published["id"], org)), 1)

    # --- preview -------------------------------------------------------------
    resp = client.post("/api/auth/login",
                       json={"email": "admin@example.com", "password": "admin123"})
    check("the operator can log in", resp.status_code, 200)
    orgs = client.get("/api/orgs").get_json().get("orgs") or []
    mine = [o for o in orgs if o["id"] == org]
    if mine:
        client.post("/api/session/org", json={"org_id": org})
        resp = client.get("/f/%s?preview=1" % draft_slug)
        check("a logged-in owner can preview their own draft", resp.status_code, 200,
              resp.status_code)
        resp = client.post("/api/public/forms/%s?preview=1" % draft_slug,
                           json={"answers": {"start": "Mountains", "mountains": "Elbrus"}})
        check("a preview submission is accepted", resp.status_code, 201, resp.status_code)
        check("a preview is scored for real",
              (resp.get_json().get("score") or {}).get("percent"), 100)
        check("but nothing is written", len(forms.list_responses(draft["id"], org)), 0)
    else:
        print("skip preview checks: no org %s for the operator to act as" % org)

    # --- the console API -----------------------------------------------------
    api = appmod.app.test_client()
    check("the console API refuses an anonymous create",
          api.post("/api/forms", json={"name": "x"}).status_code, 401)
    check("and an anonymous list", api.get("/api/forms").status_code, 401)
    api.post("/api/auth/login",
             json={"email": "admin@example.com", "password": "admin123"})
    orgs = api.get("/api/orgs").get_json().get("orgs") or []
    check("the operator has a client to act as", bool(orgs), True)
    console_org = org        # never someone's own client: cleanup empties its forms
    api.post("/api/session/org", json={"org_id": console_org})

    made = api.post("/api/forms", json={"name": "Console form %s" % TOKEN, "kind": "survey",
                                        "questions": [{"id": "a", "type": "text",
                                                       "label": "Your name", "page": 0},
                                                      {"id": "b", "type": "email",
                                                       "label": "Email", "page": 0}]})
    check("a form can be created from the console", made.status_code, 201, made.status_code)
    console_form = (made.get_json() or {}).get("form") or {}
    check("and is a draft until published", console_form.get("status"), "draft")
    check("the list answers for this client",
          any(item["id"] == console_form.get("id")
              for item in (api.get("/api/forms").get_json() or {}).get("forms", [])), True)

    bad = api.post("/api/forms", json={"name": "Empty", "questions": []})
    check("an invalid form is refused with a sentence", bad.status_code, 400)
    check("and the reason is readable",
          "at least one question" in (bad.get_json() or {}).get("error", ""), True)

    live = api.put("/api/forms/%s" % console_form["id"], json={"status": "published"})
    check("publishing works over the API",
          (live.get_json() or {}).get("form", {}).get("status"), "published")
    check("a published form is now reachable",
          api.get("/f/%s" % console_form["slug"]).status_code, 200)

    api.post("/api/public/forms/%s" % console_form["slug"],
             json={"answers": {"a": "Ada", "b": "ada@example.test"}})
    rows = api.get("/api/forms/%s/responses" % console_form["id"]).get_json() or {}
    check("the console can read its answers", len(rows.get("responses") or []), 1)
    check("the answer text is intact",
          (rows["responses"][0]["answers"] or {}).get("b"), "ada@example.test")
    check("the attempt created a contact", bool(rows["responses"][0]["contact_id"]), True)
    csv_resp = api.get("/api/forms/%s/responses.csv" % console_form["id"])
    check("the CSV downloads", csv_resp.status_code, 200)
    check("as a CSV", csv_resp.headers["Content-Type"].startswith("text/csv"))
    check("with a column per question", "Your name" in csv_resp.get_data(as_text=True))

    # What the builder actually writes: questions with a rule, a page and a score, saved in
    # one document and read back - the round trip is the builder's whole contract.
    branched = api.put("/api/forms/%s" % console_form["id"], json={
        "kind": "quiz",
        "questions": [
            {"id": "a", "type": "radio", "label": "Sea or mountains?", "page": 0,
             "options": ["Sea", "Mountains"], "required": True,
             "logic": [{"when": {"q": "a", "op": "is_set"}, "goto": "end"}]},
            {"id": "b", "type": "text", "label": "Where?", "page": 1,
             "score": {"points": 1, "correct": "Lisbon"}},
        ]})
    check("a branched quiz saves in one document", branched.status_code, 200,
          branched.status_code)
    saved = (api.get("/api/forms/%s" % console_form["id"]).get_json() or {}).get("form") or {}
    check("the rule survived the round trip",
          (saved["questions"][0]["logic"] or [{}])[0].get("goto"), "end")
    check("the score survived", (saved["questions"][1]["score"] or {}).get("correct"),
          "Lisbon")
    check("the page numbers survived", (saved["questions"][0]["page"],
                                       saved["questions"][1]["page"]), (0, 1))
    refused = api.put("/api/forms/%s" % console_form["id"], json={
        "questions": [{"id": "a", "type": "radio", "label": "No options", "page": 0}]})
    check("a half-built question is refused on save", refused.status_code, 400)

    # A second client, so the isolation assertions actually run instead of skipping. The
    # operator can act as any client, so an org row is all it takes to be "another tenant".
    with db.get_connection() as conn:
        conn.execute("INSERT INTO orgs (name, slug) VALUES (?, ?)",
                     ("Form test client", "form-test-%s" % TOKEN))
        other_org = conn.execute("SELECT id FROM orgs WHERE slug = ?",
                                 ("form-test-%s" % TOKEN,)).fetchone()["id"]
    if other_org:
        other = appmod.app.test_client()
        other.post("/api/auth/login",
                   json={"email": "admin@example.com", "password": "admin123"})
        other.post("/api/session/org", json={"org_id": other_org})
        check("another client cannot read the form",
              other.get("/api/forms/%s" % console_form["id"]).status_code, 404)
        check("nor its answers",
              other.get("/api/forms/%s/responses" % console_form["id"]).status_code, 404)
        check("nor overwrite it",
              other.put("/api/forms/%s" % console_form["id"],
                        json={"name": "hijack"}).status_code, 404)
    else:
        print("skip cross-client checks: only one client exists")
    removed = api.delete("/api/forms/%s" % console_form["id"])
    check("deleting a form with answers archives it",
          (removed.get_json() or {}).get("archived"), True)

    # --- the trigger, end to end ---------------------------------------------
    # A submission must start a real run - but only for automations belonging to the *same
    # client as the form*, which is what the earlier version of this test got wrong: it
    # created the automation under one client and submitted a form from another, then called
    # the empty result a bug. The forwarded IP keeps the public rate limit out of the way.
    import automations as automations_service

    # Two forms, two listeners. Only the one that names *this* form may start.
    other_form = forms.create_form({
        "name": "Another form %s" % TOKEN, "kind": "form",
        "questions": [{"id": "q1", "label": "Email", "type": "email", "page": 0}],
    }, org)
    steps = [{"id": "note", "type": "notify", "title": "Log it", "next": []}]
    auto_id = automations_service.create(
        org, "React to a quiz answer", steps,
        trigger_type="event",
        trigger_config={"event": "form.submitted", "form_id": published["id"]},
        enabled=True)
    other_auto = automations_service.create(
        org, "React to a different form", steps,
        trigger_type="event",
        trigger_config={"event": "form.submitted", "form_id": other_form["id"]},
        enabled=True)
    with db.get_connection() as conn:
        conn.execute("DELETE FROM automation_runs WHERE automation_id IN (?, ?)",
                     (auto_id, other_auto))
    fired = api.post("/api/public/forms/%s" % slug,
                     json={"answers": {"start": "Sea", "sea": "Lisbon", "always": "hi"}},
                     headers={"X-Forwarded-For": "203.0.113.9"})
    check("the submission that should fire the trigger was accepted", fired.status_code, 201,
          fired.status_code)
    with db.get_connection() as conn:
        runs = conn.execute("SELECT * FROM automation_runs WHERE automation_id = ?",
                            (auto_id,)).fetchall()
        other_runs = conn.execute("SELECT * FROM automation_runs WHERE automation_id = ?",
                                  (other_auto,)).fetchall()
        conn.execute("DELETE FROM automation_runs WHERE automation_id IN (?, ?)",
                     (auto_id, other_auto))
        conn.execute("DELETE FROM automations WHERE id IN (?, ?)", (auto_id, other_auto))
        conn.execute("DELETE FROM forms WHERE id = ?", (other_form["id"],))
    check("a submission starts the automation that listens for it", len(runs) >= 1, True)
    check("a trigger scoped to another form stays quiet", len(other_runs), 0)

    # --- the browser-facing script ------------------------------------------------
    # `var history = []` is not an array in a browser: history is window.history, so
    # history.push throws before fetch. This pins the renamed back stack and the
    # optional-question completion rule that used to make Send look dead.
    optional = forms.create_form({
        "name": "Optional form %s" % TOKEN, "kind": "form",
        "questions": [{"id": "note", "type": "text", "label": "Anything else?",
                       "page": 0, "required": False}],
    }, org)
    optional = forms.update_form(optional["id"], org, {"status": "published"})
    optional_page = client.get("/f/%s" % optional["slug"]).get_data(as_text=True)
    check("the page uses a browser-safe back stack",
          "var answers = {}, backStack = [], current = null;" in optional_page, True)
    check("the page never asks history.push", "history.push(JSON" in optional_page, False)
    optional_step = client.post("/api/public/forms/%s/step" % optional["slug"],
                                json={"answers": {"note": ""}})
    check("a blank optional answer finishes the form",
          (optional_step.get_json() or {}).get("done"), True)
    optional_submit = client.post("/api/public/forms/%s" % optional["slug"],
                                  json={"answers": {"note": ""}})
    check("the optional form can be submitted", optional_submit.status_code, 201)

    cleanup(console_org)
    cleanup(other_org)
    cleanup(org)
    with db.get_connection() as conn:
        conn.execute("DELETE FROM orgs WHERE id IN (?, ?)", (other_org, org))
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nFORM PAGES OK - the public side refuses what it should and stores what it should")


if __name__ == "__main__":
    main()
