"""Guided workspace setup: profile completion, logo upload and tenant scope.

Run: .\\venv\\Scripts\\python.exe tests\\test_onboarding_setup.py
"""

import io
import os
import sys
import tempfile
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="setup-test-"), "test.db").replace("\\", "/")
os.environ["MEDIA_DIR"] = tempfile.mkdtemp(prefix="setup-media-")
os.environ["NOTIFICATIONS_ENABLED"] = "0"
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ.pop("JOB_BACKEND", None)
os.environ.pop("REDIS_URL", None)

from PIL import Image  # noqa: E402

import app as appmod  # noqa: E402

FAILED = []
TOKEN = uuid.uuid4().hex[:8]


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name +
          ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def login(email, password):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login",
                           json={"email": email, "password": password})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


def owner_login():
    return login("admin@example.com", "admin123")


def create_client(owner, label):
    email = "%s-%s@example.test" % (label, TOKEN)
    response = owner.post("/api/orgs", json={
        "name": "%s %s" % (label.title(), TOKEN),
        "email": email,
        "password": "secret123",
        "contact_name": label.title(),
    })
    assert response.status_code == 201, response.get_data(as_text=True)
    return response.get_json()["org"], email




def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 16), (40, 90, 180)).save(buffer, "PNG")
    return buffer.getvalue()


def upload_logo(client):
    return client.post(
        "/api/media",
        data={"file": (io.BytesIO(png_bytes()), "logo.png"),
              "alt_text": "Acme logo", "description": "The business logo"},
        content_type="multipart/form-data",
    )


def test_setup_contract():
    owner = owner_login()
    org, email = create_client(owner, "setup")
    client = login(email, "secret123")

    # A new client has a blank profile and the wizard is offered to its admin.
    first = client.get("/api/onboarding")
    check("a client admin can read setup state", first.status_code, 200)
    payload = first.get_json()
    check("a new client needs setup", payload["setup"]["needs_setup"], True)
    check("setup auto-opens for a new admin", payload["setup"]["auto_open"], True)
    check("the client admin can edit", payload["setup"]["can_edit"], True)
    check("name is required", payload["setup"]["missing_required"], ["name", "description"])

    # The owner has no acting client yet: onboarding must not target org 0.
    check("owner setup without a client is refused",
          owner.get("/api/onboarding").status_code, 403)

    # Completion is rejected until the profile has the two required facts.
    blocked = client.post("/api/onboarding/complete", json={})
    check("completion requires the profile facts", blocked.status_code, 400)
    check("the refusal names the fields",
          blocked.get_json().get("missing_required"), ["name", "description"])

    # Save the profile; the generated knowledge preview is the same text the AI gets.
    saved = client.put("/api/profile", json={
        "name": "Acme Setup Ltd",
        "description": "We help small teams launch useful websites.",
        "industry": "Web services",
        "website": "https://acme.test",
        "target_audience": "Small business owners",
        "tone_of_voice": "Clear and friendly",
        "services": [{"name": "Website build", "price": "£999",
                      "description": "A launch-ready site"}],
        "faq": [{"q": "Do you host?", "a": "Yes, on your own domain."}],
    })
    check("profile facts save", saved.status_code, 200)
    check("the profile keeps the client scope",
          saved.get_json()["profile"]["org_id"], org["id"])
    knowledge = client.get("/api/profile/knowledge").get_json()["knowledge"]
    check("the knowledge preview includes the business", "Acme Setup Ltd" in knowledge, True)
    check("the knowledge preview includes an offering", "Website build" in knowledge, True)

    # Media-backed logos are stored as a relative path, not as an external URL.
    logo = upload_logo(client)
    check("a logo image uploads", logo.status_code, 201)
    item = logo.get_json()["media"]
    check("the logo lives under /media/", item["path"].startswith("/media/"), True)
    with_logo = client.put("/api/profile", json={"logo_url": item["path"]})
    check("the media path is accepted as the logo", with_logo.status_code, 200)
    check("the logo path survives", with_logo.get_json()["profile"]["logo_url"],
          item["path"])
    bad = client.put("/api/profile", json={"logo_url": "javascript:alert(1)"})
    check("an unsafe logo scheme is refused", bad.status_code, 400)

    # A chatbot with no logo inherits the profile's uploaded logo.
    bot = client.post("/api/bots", json={"name": "Setup Bot " + TOKEN})
    check("the client can create a bot", bot.status_code, 201)
    bot_id = bot.get_json()["bot"]["id"]
    public = client.get("/api/bots/%s/public" % bot_id).get_json()
    check("the public bot inherits the profile logo",
          public["logo_url"].endswith(item["path"]), True)
    check("the public logo is absolute for an embedded widget",
          public["logo_url"].startswith("http"), True)

    # Complete once, then prove the timestamp is stable and auto-open stops.
    complete = client.post("/api/onboarding/complete", json={})
    check("setup completes", complete.status_code, 200)
    first_at = complete.get_json()["setup"]["completed_at"]
    check("completion has a timestamp", bool(first_at), True)
    check("completion is reflected in state",
          client.get("/api/onboarding").get_json()["setup"]["auto_open"], False)
    again = client.post("/api/onboarding/complete", json={})
    check("the first completion timestamp wins",
          again.get_json()["setup"]["completed_at"], first_at)

    # Members can read the shared state but cannot change the setup.
    member_email = "member-%s@example.test" % TOKEN
    member = owner.post("/api/orgs/%d/users" % org["id"], json={
        "email": member_email, "password": "secret123",
        "name": "Setup Member", "role": "member",
    })
    check("a member is created", member.status_code, 201)
    member_client = login(member_email, "secret123")
    member_state = member_client.get("/api/onboarding")
    check("a member can read setup", member_state.status_code, 200)
    check("a member cannot edit setup",
          member_state.get_json()["setup"]["can_edit"], False)
    check("a member cannot complete setup",
          member_client.post("/api/onboarding/complete", json={}).status_code, 403)
    check("a member cannot edit the profile",
          member_client.put("/api/profile", json={"name": "Nope"}).status_code, 403)

    return owner, org, client



def test_owner_shortcut_targets_the_selected_client(owner, org, client):
    # The owner acting as this client edits this client's profile, not org 0.
    picked = owner.post("/api/session/org", json={"org_id": org["id"]})
    check("the owner can pick the client", picked.status_code, 200)
    owner_profile = owner.get("/api/profile")
    check("the owner reads the selected client's profile", owner_profile.status_code, 200)
    check("the owner profile is the client's",
          owner_profile.get_json()["profile"]["org_id"], org["id"])
    check("the owner sees the setup as editable",
          owner.get("/api/onboarding").get_json()["setup"]["can_edit"], True)
    changed = owner.put("/api/profile", json={"tagline": "Changed by the agency"})
    check("the owner can update the selected client", changed.status_code, 200)
    check("the client sees the agency edit",
          client.get("/api/profile").get_json()["profile"]["tagline"],
          "Changed by the agency")

    # Clearing the acting client restores the platform profile, not a client's.
    owner.post("/api/session/org", json={"org_id": None})
    platform = owner.get("/api/profile").get_json()["profile"]
    check("the platform profile is org 0", platform["org_id"], 0)
    check("the platform profile is not the client's",
          platform["name"] != "Acme Setup Ltd", True)


def test_dismiss_leaves_setup_available():
    owner = owner_login()
    org, email = create_client(owner, "dismiss")
    client = login(email, "secret123")
    dismissed = client.post("/api/onboarding/dismiss", json={})
    check("a client can dismiss setup", dismissed.status_code, 200)
    check("dismissal has a timestamp",
          bool(dismissed.get_json()["setup"]["dismissed_at"]), True)
    state = client.get("/api/onboarding").get_json()["setup"]
    check("dismissal stops auto-opening", state["auto_open"], False)
    check("the dashboard still knows setup is unfinished", state["needs_setup"], True)


if __name__ == "__main__":
    owner, org, client = test_setup_contract()
    test_owner_shortcut_targets_the_selected_client(owner, org, client)
    test_dismiss_leaves_setup_available()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nONBOARDING SETUP OK - client profile, logo, roles and owner shortcut")



