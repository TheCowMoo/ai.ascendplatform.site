"""Google Drive and Google Photos: connect, pick, import, isolation and the agent tools.

Run: .\\venv\\Scripts\\python.exe tests\\test_google_files.py

No network: ``google_files._open`` is replaced by a small fake Google that speaks the
token, revoke, Photos Picker and Drive endpoints and records every request. Pinned
here: the narrow scopes; one-use state; tokens encrypted and absent from every response;
client and person isolation (404); Media rules on import; Google Docs exported as PDF;
Analytics left alone; tools that see only picked files and wait for approval.
"""

import asyncio
import base64
import datetime
import io
import json
import logging
import os
import sys
import tempfile
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="google-files-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP, "test.db").replace("\\", "/")
os.environ["NOTIFICATIONS_ENABLED"] = "0"
os.environ["MEDIA_DIR"] = os.path.join(TMP, "media")
os.environ["GA4_OAUTH_CLIENT_ID"] = "ga4-client"
os.environ["GA4_OAUTH_CLIENT_SECRET"] = "ga4-secret"
os.environ["PLATFORM_URL"] = "https://platform.test"
os.environ["GOOGLE_PICKER_API_KEY"] = "browser-key-1234"
os.environ["GOOGLE_PICKER_APP_ID"] = "998877"
for name in ("ALLOW_LIVE_ACTIONS", "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET",
             "GOOGLE_OAUTH_REDIRECT_URI"):
    os.environ.pop(name, None)

from PIL import Image  # noqa: E402
from pypdf import PdfWriter  # noqa: E402

import actions  # noqa: E402
import agents  # noqa: E402
import analytics_oauth  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import google_files as gf  # noqa: E402
import jobs  # noqa: E402
import manager  # noqa: E402
import media_library  # noqa: E402
import orgs as orgs_service  # noqa: E402
import settings  # noqa: E402
import tools as tool_registry  # noqa: E402
import user_service  # noqa: E402

DRIVE_SCOPE = gf.SERVICES["drive"]["scope"]
PHOTOS_SCOPE = gf.SERVICES["photos"]["scope"]
PASSWORD = "google-files-1234"
STATE = {}
FAILED = []
LOGS = io.StringIO()


def check(name, got, want=True):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name +
          ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def png(width=40, height=30):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (90, 120, 200)).save(out, "PNG")
    return out.getvalue()


def pdf():
    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=200, height=200)
    writer.write(out)
    return out.getvalue()


class Reply:
    def __init__(self, status=200, body=b"", mime="application/json", length=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.status = status
        self.headers = {"Content-Type": mime,
                        "Content-Length": str(len(body) if length is None else length)}
        self._stream = io.BytesIO(body)

    def read(self, size=-1):
        return self._stream.read(size)

    def close(self):
        pass


class FakeGoogle:
    """Just enough Google. ``calls`` is every request as (method, url, data, headers)."""

    def __init__(self):
        self.calls = []
        self.email = "owner@gmail.test"
        self.grant = None            # override the granted scopes
        self.refresh = "refresh-SECRET"
        self.invalid = False         # refresh answers invalid_grant
        self.extra = ""              # extra scopes on a refreshed token
        self.picked = False
        self.photos = []
        self.files = {}
        self.bytes = {}

    def count(self, text, method=None):
        return len([c for c in self.calls if text in c[1] and method in (None, c[0])])

    def open(self, method, url, data=None, headers=None, timeout=0):
        self.calls.append((method, url, data, dict(headers or {})))
        path = url.split("?")[0]
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if path == analytics_oauth.TOKEN_URL:
            return self.token(dict(urllib.parse.parse_qsl(data.decode())))
        if path == gf.REVOKE_URL:
            return Reply(200, {})
        if not (headers or {}).get("Authorization", "").startswith("Bearer access-"):
            return Reply(401, {"error": {"status": "UNAUTHENTICATED"}})
        if path == gf.PHOTOS_API + "/sessions":
            self.picked = False
            return Reply(200, {"id": "sess/1", "pickerUri": "https://photos.google.com/p/x",
                               "pollingConfig": {"pollInterval": "3.5s",
                                                 "timeoutIn": "900s"}})
        if path.startswith(gf.PHOTOS_API + "/sessions/"):
            return Reply(200, {} if method == "DELETE" else {"mediaItemsSet": self.picked})
        if path == gf.PHOTOS_API + "/mediaItems":
            first = not query.get("pageToken")
            rows = self.photos[:1] if first else self.photos[1:]
            return Reply(200, {"mediaItems": rows,
                               "nextPageToken": "p2" if first and self.photos[1:] else ""})
        if path.startswith(gf.DRIVE_API + "/files/"):
            file_id = path.split("/files/")[1].split("/")[0]
            if file_id not in self.files:
                return Reply(404, {"error": {"errors": [{"reason": "notFound"}]}})
            if path.endswith("/export") or query.get("alt"):
                return self.content(file_id)
            return Reply(200, dict(self.files[file_id], id=file_id))
        if "googleusercontent.com" in path:
            return self.content(path.split("=")[0])
        raise AssertionError("unexpected call %s %s" % (method, url))

    def content(self, key):
        reply = self.bytes[key]
        return reply() if callable(reply) else Reply(200, reply, "application/octet-stream")

    def token(self, form):
        if form["grant_type"] == "refresh_token":
            if self.invalid:
                return Reply(400, {"error": "invalid_grant",
                                   "error_description": "refresh-SECRET was revoked"})
            return Reply(200, {"access_token": "access-%d" % len(self.calls),
                               "expires_in": 3600,
                               "scope": (form["scope"] + " openid " + self.extra).strip()})
        claims = base64.urlsafe_b64encode(json.dumps(
            {"aud": form["client_id"], "email": self.email}).encode()).decode().rstrip("=")
        body = {"access_token": "access-broad", "expires_in": 3600,
                "id_token": "h.%s.s" % claims, "scope": self.grant}
        if self.refresh:
            body["refresh_token"] = self.refresh
        return Reply(200, body)


GOOGLE = FakeGoogle()


def login(email):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


def setup():
    logging.getLogger().addHandler(logging.StreamHandler(LOGS))
    db.init_db()
    gf._open = GOOGLE.open
    for key in ("org", "other"):
        STATE[key] = orgs_service.create_org({
            "name": "Google Files " + key, "email": key + "@gf.test", "password": PASSWORD})
    for key, role in (("member", "member"), ("second", "client_admin")):
        orgs_service.add_org_user(STATE["org"]["id"], {
            "email": key + "@gf.test", "name": key, "password": PASSWORD, "role": role})
    for key in ("org", "other", "member", "second"):
        STATE[key + "_client"] = login(key + "@gf.test")
        with STATE[key + "_client"].session_transaction() as stored:
            STATE[key + "_uid"] = stored["user_id"]


def start(service, who="org"):
    response = STATE[who + "_client"].post("/api/google/oauth/start",
                                           json={"service": service})
    assert response.status_code == 200, response.get_data(as_text=True)
    url = response.get_json()["auth_url"]
    return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)


def finish(state, who="org", **args):
    query = urllib.parse.urlencode(dict({"code": "the-code", "state": state}, **args))
    return STATE[who + "_client"].get("/api/google/oauth/callback?" + query)


def status(who="org"):
    return STATE[who + "_client"].get("/api/google/status").get_json()


def service_of(name, who="org"):
    return [row for row in status(who)["services"] if row["service"] == name][0]


def connect(service, who="org", email=None, extra=""):
    GOOGLE.email = email or who + "@gmail.test"
    GOOGLE.grant = "%s openid email %s" % (gf.SERVICES[service]["scope"], extra)
    finish(start(service, who)["state"][0], who)
    return status(who).get("notice")


def call(method, url, who="org", **kwargs):
    return getattr(STATE[who + "_client"], method)(url, **kwargs)


def photo(key, name, mime="image/jpeg", kind="PHOTO", state="READY"):
    base = "https://lh3.googleusercontent.com/" + key
    GOOGLE.bytes[base] = png()
    meta = {"width": 40, "height": 30}
    if kind == "VIDEO":
        meta["videoMetadata"] = {"processingStatus": state}
    return {"id": key, "type": kind, "createTime": "2026-03-12T10:00:00Z",
            "mediaFile": {"baseUrl": base, "mimeType": mime, "filename": name,
                          "mediaFileMetadata": meta}}


def test_connect():
    query = start("drive")
    check("only drive.file and the address are asked for",
          query["scope"], [DRIVE_SCOPE + " openid email"])
    check("incremental, offline, with consent",
          (query["include_granted_scopes"], query["access_type"],
           "consent" in query["prompt"][0]), (["true"], ["offline"], True))
    check("the Analytics client is reused", query["client_id"], ["ga4-client"])
    check("its own callback", query["redirect_uri"],
          ["https://platform.test/api/google/oauth/callback"])
    check("photos asks for the picker scope only", start("photos")["scope"],
          [PHOTOS_SCOPE + " openid email"])
    check("an unknown service is refused", call(
        "post", "/api/google/oauth/start", json={"service": "gmail"}).status_code, 400)

    GOOGLE.grant = DRIVE_SCOPE + " openid email"
    finish("not-the-state")
    check("a wrong state connects nothing", (status()["services"][0]["connected"]), False)
    state = start("drive")["state"][0]
    finish(state, who="second")
    check("another person's session cannot finish it",
          service_of("drive", "second")["connected"], False)
    finish(state, error="access_denied", code="")
    check("cancelling says so", "cancelled" in status()["notice"]["message"])
    finish(state)
    check("the state works once", service_of("drive")["connected"], False)
    status()

    GOOGLE.grant = "openid email"
    finish(start("drive")["state"][0])
    check("an unticked box is explained", "not ticked" in status()["notice"]["message"])

    response = finish(start("drive")["state"][0]) if connect("drive") else None
    check("the callback returns to Media", response.headers["Location"], "/admin/#/app/media")
    status()
    drive = service_of("drive")
    check("connected with the account shown",
          (drive["connected"], drive["account_email"]), (True, "org@gmail.test"))
    check("the notice shows once", status()["notice"], None)
    check("photos stays separate", service_of("photos")["connected"], False)
    row = gf.connection(STATE["org"]["id"], STATE["org_uid"], "drive")
    check("the refresh token is encrypted", "SECRET" in json.dumps(row), False)
    check("...and readable by the server", gf._decrypt(row["refresh_token_enc"]),
          "refresh-SECRET")
    check("the broad sign-in token is not kept", row["access_token_enc"], "")
    check("a member cannot connect or look", [
        call("post", "/api/google/oauth/start", "member", json={"service": "drive"}).status_code,
        call("get", "/api/google/status", "member").status_code,
        call("get", "/google/drive-picker", "member").status_code], [403, 403, 403])
    check("signed out is refused",
          appmod.app.test_client().get("/api/google/status").status_code, 401)

    GOOGLE.refresh = ""
    check("a repeat consent may omit the refresh token", connect("drive")["kind"], "ok")
    check("...but never for a different account",
          connect("drive", email="else@gmail.test")["kind"], "error")
    check("the first account is kept", service_of("drive")["account_email"], "org@gmail.test")
    GOOGLE.refresh = "refresh-SECRET"


def test_photos():
    connect("photos")
    GOOGLE.photos = [photo("ph-1", "garden-party.jpg"), photo("ph-2", "IMG_2041.HEIC",
                                                             "image/heif"),
                     photo("ph-3", "clip.mov", "video/quicktime", "VIDEO", "PROCESSING")]
    check("nothing open yet", call("get", "/api/google/photos/session").get_json(),
          {"state": "none"})
    opened = call("post", "/api/google/photos/session")
    body = opened.get_json()
    check("a session opens Google's page", (opened.status_code, body["picker_uri"]),
          (201, "https://photos.google.com/p/x/autoclose"))
    check("poll at Google's pace", body["poll_seconds"], 3.5)
    check("waiting until the person is done",
          call("get", "/api/google/photos/session").get_json()["state"], "waiting")
    GOOGLE.picked = True
    ready = call("get", "/api/google/photos/session").get_json()
    check("ready with every page of picks", (ready["state"], len(ready["items"])),
          ("ready", 3))
    first, second, video = ready["items"]
    check("a draft from the name and date", (first["alt_text"], first["description"]),
          ("Garden party", "Garden party. Photo from Google Photos, taken 12 March 2026."))
    check("a camera name suggests no alt text", second["alt_text"], "")
    check("Google's address stays on the server",
          "googleusercontent" in json.dumps(ready), False)
    check("a processing video is explained", "processing" in video["blocked"])

    GOOGLE.bytes["https://lh3.googleusercontent.com/ph-1"] = lambda: Reply(
        200, png(), "image/png")
    thumb = call("get", first["thumb"])
    check("the preview is proxied", (thumb.status_code, thumb.mimetype,
                                     thumb.headers["Cache-Control"]),
          (200, "image/png", "private, no-store"))
    check("a colleague gets 404 for it", call("get", first["thumb"], "second").status_code,
          404)

    def save(item, alt="A garden party", desc="Guests on the lawn", who="org"):
        return call("post", "/api/google/photos/import", who, json={"items": [
            {"id": item["id"], "alt_text": alt, "description": desc}]}).get_json()["results"][0]

    before = GOOGLE.count("googleusercontent")
    check("alt text is required", "Alt text" in save(first, alt=" ").get("error", ""))
    check("a description is required", "Description" in save(first, desc="").get("error", ""))
    check("...and nothing is downloaded without them",
          GOOGLE.count("googleusercontent"), before)
    saved = save(first)["media"]
    check("the photo is in Media", (saved["alt_text"], saved["kind"], saved["org_id"]),
          ("A garden party", "image", STATE["org"]["id"]))
    check("downloaded with a size and a bearer token",
          [(c[1].split("=")[1], c[3]["Authorization"].startswith("Bearer access-"))
           for c in GOOGLE.calls if "ph-1=" in c[1]][-1], ("w40-h30", True))
    check("a second import returns the same media", save(first)["media"]["id"], saved["id"])
    check("a colleague cannot import it", "not in your picked" in save(
        second, who="second")["error"])
    check("a HEIC photo arrives as a web image", save(second, "Guests")["media"]["kind"],
          "image")
    check("the processing video is refused", "processing" in save(video)["error"])
    check("the session is still open for it", GOOGLE.count("/sessions/", "DELETE"), 0)
    check("discard", call("delete", "/api/google/photos/items").status_code, 200)
    check("the Google session is deleted", GOOGLE.count("/sessions/sess%2F1", "DELETE"), 1)
    check("nothing is left waiting", service_of("photos")["waiting"], 0)

    GOOGLE.photos = [photo("ph-9", "late.jpg")]
    call("post", "/api/google/photos/session")
    GOOGLE.picked = True
    item = call("get", "/api/google/photos/session").get_json()["items"][0]
    old = (datetime.datetime.now(datetime.timezone.utc)
           - datetime.timedelta(minutes=70)).strftime("%Y-%m-%d %H:%M:%S")
    with db.get_connection() as conn:
        conn.execute("UPDATE google_picked_files SET source_at = ? WHERE id = ?",
                     (old, item["id"]))
    listed = GOOGLE.count("/mediaItems")
    check("an expired address is refreshed first", "media" in save(item, "Late"))
    check("...by listing again", GOOGLE.count("/mediaItems"), listed + 1)
    check("the last import closes the session", GOOGLE.count("/sessions/", "DELETE"), 2)


def test_drive():
    GOOGLE.files = {
        "doc-1": {"name": "Price list", "mimeType": "application/vnd.google-apps.document",
                  "modifiedTime": "2026-05-01T08:00:00Z"},
        "img-1": {"name": "shop-front.png", "mimeType": "image/png", "size": "900"},
        "zip-1": {"name": "all.zip", "mimeType": "application/zip", "size": "10"},
        "big-1": {"name": "film.mp4", "mimeType": "video/mp4", "size": "99000000000"},
        "fake-1": {"name": "photo.png", "mimeType": "image/png", "size": "20"},
        "cut-1": {"name": "cut.png", "mimeType": "image/png", "size": "900"},
        "huge-1": {"name": "Book", "mimeType": "application/vnd.google-apps.document"},
        "lock-1": {"name": "x.png", "mimeType": "image/png",
                   "capabilities": {"canDownload": False}},
    }
    GOOGLE.bytes.update({
        "doc-1": pdf(), "img-1": png(), "fake-1": b"this is not a picture",
        "cut-1": lambda: Reply(200, png()[:40], "image/png", length=900),
        "huge-1": lambda: Reply(403, {"error": {"errors": [
            {"reason": "exportSizeLimitExceeded"}]}})})

    picker = call("get", "/api/google/drive/picker").get_json()
    check("the browser gets a short-lived token, the key and the project",
          (picker["access_token"].startswith("access-"), picker["developer_key"],
           picker["app_id"]), (True, "browser-key-1234", "998877"))
    check("the token was asked to carry drive.file only", [
        dict(urllib.parse.parse_qsl(c[2].decode())).get("scope") for c in GOOGLE.calls
        if c[1] == analytics_oauth.TOKEN_URL][-1], DRIVE_SCOPE)
    GOOGLE.extra = analytics_oauth.SCOPE_ANALYTICS_EDIT
    broad = call("get", "/api/google/drive/picker")
    check("a token that can do more never reaches the browser",
          (broad.status_code, "access-" in broad.get_data(as_text=True)), (400, False))
    GOOGLE.extra = ""
    page = call("get", "/google/drive-picker")
    policy = page.headers["Content-Security-Policy"]
    check("the picker page has its own policy",
          ("https://apis.google.com" in policy, "unsafe-eval" in policy,
           "frame-ancestors 'none'" in policy), (True, False, True))
    check("...and the console's is unchanged", "google" in appmod.CONSOLE_CSP, False)

    def pick(ids, who="org"):
        return call("post", "/api/google/drive/files", who, json={"file_ids": ids})

    check("a strange id is refused", [pick(ids).status_code for ids in
                                      (["../about"], [], "doc-1", ["a" * 5] * 21)],
          [400] * 4)
    result = pick(["doc-1", "img-1", "zip-1", "big-1", "fake-1", "cut-1", "huge-1",
                   "lock-1", "gone-1"]).get_json()
    by_name = {item["name"]: item for item in result["items"]}
    check("unreadable files are reported, the rest kept",
          (len(result["items"]), len(result["errors"])), (7, 2))
    check("a Google Doc becomes a PDF name", "Price list.pdf" in by_name)
    check("a zip is refused before downloading", "not supported" in by_name["all.zip"]["blocked"])
    check("so is a film over the limit", "larger than" in by_name["film.mp4"]["blocked"])
    check("a colleague sees none of it", (
        call("get", "/api/google/drive/items", "second").get_json()["items"],
        pick(["img-1"], "second").status_code), ([], 400))

    def save(name):
        return call("post", "/api/google/drive/import", json={"items": [
            {"id": by_name[name]["id"], "alt_text": "Alt", "description": "Desc"}]}
                    ).get_json()["results"][0]

    doc = save("Price list.pdf")["media"]
    check("the Doc is a PDF in Media", (doc["kind"], doc["original_name"], doc["pages"]),
          ("document", "Price list.pdf", 1))
    check("it was exported, not downloaded",
          GOOGLE.count("doc-1/export?mimeType=application%2Fpdf"), 1)
    check("a normal file is downloaded as it is", save("shop-front.png")["media"]["mime"],
          "image/png")
    check("...through alt=media", GOOGLE.count("img-1?alt=media"), 1)
    count = len(media_library.list_media(STATE["org"]["id"]))
    for name, text in (("all.zip", "not supported"), ("film.mp4", "larger than"),
                       ("photo.png", "Only PNG"), ("cut.png", "interrupted"),
                       ("Book.pdf", "10 MB")):
        check("%s is refused" % name, text in save(name).get("error", ""))
    check("no refused file was saved", len(media_library.list_media(STATE["org"]["id"])),
          count)
    check("...or left on disk", len(os.listdir(os.path.join(
        os.environ["MEDIA_DIR"], str(STATE["org"]["id"])))),
        sum(2 if row["thumb_filename"] else 1
            for row in media_library.list_media(STATE["org"]["id"])))
    settings.set_value("MEDIA_MAX_BYTES", "1024")
    GOOGLE.files["sly-1"] = {"name": "sly.png", "mimeType": "image/png"}
    GOOGLE.bytes["sly-1"] = b"\x89PNG" + b"0" * 5000
    by_name["sly"] = pick(["sly-1"]).get_json()["items"][0]
    check("the limit also holds when Google hides the size", "larger than" in save("sly")["error"])
    settings.clear_value("MEDIA_MAX_BYTES")


def test_isolation():
    connect("drive", "other")
    mine = gf.items(STATE["org"]["id"], STATE["org_uid"], "drive")[0]["id"]
    other = call("post", "/api/google/drive/import", "other", json={"items": [
        {"id": mine, "alt_text": "a", "description": "d"}]}).get_json()["results"][0]
    check("another client cannot import my pick", "not in your picked" in other["error"])
    check("...and sees an empty list",
          call("get", "/api/google/drive/items", "other").get_json()["items"], [])
    check("an org in the request is ignored", call(
        "get", "/api/google/status?org_id=%d" % STATE["org"]["id"], "other"
    ).get_json()["services"][0]["account_email"], "other@gmail.test")
    owner = appmod.app.test_client()
    owner.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin123"})
    check("the operator must pick a client first",
          owner.get("/api/google/status").status_code, 400)


def run(name, job_id, **args):
    from autogen_core import CancellationToken

    tool = tool_registry.resolve([name], job_id=job_id)[0]
    return str(asyncio.run(tool.run_json(args, CancellationToken())))


def job(user, org=None):
    return jobs.create_job("t", "p", requester_id=STATE[user + "_uid"],
                           org_id=(org or STATE["org"])["id"])


def test_tools():
    mine = job("org")
    text = run("list_google_drive_files", mine)
    check("the list has Media URLs and HTML", "https://platform.test/media/" in text
          and "Price list.pdf" in text and "<img" in text)
    check("...and the waiting picks", "file_id" in text and "film.mp4" in text)
    theirs = run("list_google_drive_files", job("member"))
    check("a member's job sees Media but not my waiting picks",
          ("Price list.pdf" in theirs, "film.mp4" in theirs), (True, False))
    check("another client's job sees nothing", "No Google Drive files" in run(
        "list_google_drive_files", job("other", STATE["other"])))

    call("post", "/api/google/drive/files", json={"file_ids": ["img-1"]})
    GOOGLE.files["new-1"] = {"name": "team-photo.png", "mimeType": "image/png"}
    GOOGLE.bytes["new-1"] = png()
    new = call("post", "/api/google/drive/files",
               json={"file_ids": ["new-1"]}).get_json()["items"][0]["id"]
    args = dict(file_id=new, alt_text="Our team", description="The team outside")
    check("a member's job cannot import", "Only a client admin" in run(
        "import_from_google_drive", job("member"), **args))
    check("a colleague's job cannot use my pick", "not in your picked" in run(
        "import_from_google_drive", job("second"), **args))
    check("alt text is required from agents too", "Alt text is required" in run(
        "import_from_google_drive", mine, file_id=new, description="x"))
    downloads = GOOGLE.count("new-1?alt=media")
    check("dry-run is the default", "[dry-run]" in run("import_from_google_drive", mine, **args))
    check("...and downloads nothing", GOOGLE.count("new-1?alt=media"), downloads)

    asked, decide = [], {"allowed": False, "dry_run": False, "reason": "denied by operator",
                         "approval_id": None}
    original = actions.gate
    actions.gate = lambda tool, summary, *a, **k: asked.append(summary) or dict(decide)
    try:
        check("a refusal is respected", "denied" in run("import_from_google_drive", mine, **args))
        check("the approver sees the alt text", "Our team" in asked[0])
        decide["allowed"] = True
        done = run("import_from_google_drive", mine, **args)
        check("approved: URL and HTML come back", "Added to Media" in done and "<img" in done)
        before = len(asked)
        check("a second ask returns the saved one", "Already in Media" in run(
            "import_from_google_drive", mine, **args) and len(asked) == before)
        GOOGLE.photos = [photo("ph-20", "cake.jpg")]
        call("post", "/api/google/photos/session")
        GOOGLE.picked = True
        call("get", "/api/google/photos/session")
        listing = run("import_from_google_photos", mine)
        check("without an id it lists the picks", "cake.jpg" in listing)
        photo_id = int(listing.split("file_id ")[1].split(":")[0])
        check("a photo can be added", "Added to Media" in run(
            "import_from_google_photos", mine, file_id=photo_id, alt_text="Cake",
            description="Birthday cake"))
    finally:
        actions.gate = original

    names = {"list_google_drive_files", "import_from_google_drive",
             "import_from_google_photos"}
    roster = {row["name"]: set(row["tools"]) for row in agents.DEFAULT_ROSTER}
    check("Copywriter, Operator and the Manager have them",
          [names <= tools for tools in (roster["Copywriter"], roster["Operator"],
                                        set(manager.GRANTED))], [True] * 3)
    check("a read-only job keeps the list only", names & tool_registry.READ_ONLY_TOOLS,
          {"list_google_drive_files"})


def test_reconnect_and_disconnect():
    org = STATE["org"]["id"]
    with db.get_connection() as conn:
        conn.execute("UPDATE google_connections SET access_token_enc = ''")
    GOOGLE.invalid = True
    response = call("get", "/api/google/drive/picker")
    check("a withdrawn grant asks to reconnect",
          (response.status_code, response.get_json()["reconnect"]), (400, True))
    check("the status shows it", service_of("drive")["needs_reconnect"])
    GOOGLE.invalid = False
    check("reconnecting clears it", (connect("drive")["kind"],
                                     service_of("drive")["needs_reconnect"]), ("ok", False))

    media = len(media_library.list_media(org))
    revokes = GOOGLE.count("revoke")
    off = call("post", "/api/google/drive/disconnect").get_json()
    check("Photos still uses the account, so Google is not told to revoke",
          (off["revoked"], GOOGLE.count("revoke")), (False, revokes))
    check("Photos still works", service_of("photos")["connected"])
    off = call("post", "/api/google/photos/disconnect").get_json()
    check("the last one revokes the grant", (off["revoked"], GOOGLE.count("revoke")),
          (True, revokes + 1))
    check("the tokens are gone", gf.connection(org, STATE["org_uid"], "photos"), None)
    check("Media is kept", len(media_library.list_media(org)), media)
    check("again is a 404", call("post", "/api/google/drive/disconnect").status_code, 404)

    connect("drive", extra=analytics_oauth.SCOPE_ANALYTICS_READONLY)
    check("a grant that Analytics also uses is not revoked",
          call("post", "/api/google/drive/disconnect").get_json()["revoked"], False)
    analytics_oauth.save_connection(org, {"access_token": "ga-a", "refresh_token": "ga-r",
                                          "scope": analytics_oauth.SCOPE}, "client")
    connect("drive")
    check("nor when this client has Analytics connected",
          call("post", "/api/google/drive/disconnect").get_json()["revoked"], False)
    check("Analytics is untouched",
          analytics_oauth.get_connection(org)["refresh_token"], "ga-r")


def test_cleanup():
    org = STATE["org"]["id"]
    connect("drive", "second")
    uid = STATE["second_uid"]
    user_service.update_user(uid, {"role": "member"}, 1, True, None)
    check("losing the admin role drops the connection", gf.connection(org, uid, "drive"), None)
    user_service.update_user(uid, {"role": "client_admin"}, 1, True, None)
    connect("photos", "second")
    user_service.delete_user(uid, 1, True, None)
    check("so does deleting the person", gf.connection(org, uid, "photos"), None)
    with db.get_connection() as conn:
        conn.execute("DELETE FROM users WHERE org_id = ?", (STATE["other"]["id"],))
    orgs_service.delete_org(STATE["other"]["id"])
    with db.get_connection() as conn:
        left = conn.execute("SELECT COUNT(*) FROM google_connections WHERE org_id = ?",
                            (STATE["other"]["id"],)).fetchone()[0]
    check("and deleting the client", left, 0)


def test_settings_and_secrets():
    groups = {group["id"]: group for group in settings.all_for_ui()}
    fields = {field["key"]: field for field in groups["google_files"]["fields"]}
    check("the exact redirect URI is shown", fields["GOOGLE_OAUTH_REDIRECT_URI"]["effective"],
          "https://platform.test/api/google/oauth/callback")
    check("the key is write-only", ("value" in fields["GOOGLE_PICKER_API_KEY"],
                                    fields["GOOGLE_PICKER_API_KEY"]["source"]),
          (False, "environment"))
    check("clients never see the group", "google_files" in [
        group["id"] for group in settings.all_for_ui(STATE["org"]["id"])], False)
    settings.set_value("GOOGLE_OAUTH_CLIENT_ID", "own-client")
    check("a separate client needs its own secret", gf.missing_config(),
          ["GOOGLE_OAUTH_CLIENT_SECRET"])
    settings.set_value("GOOGLE_OAUTH_CLIENT_SECRET", "own-secret")
    check("...and is then used", start("drive")["client_id"], ["own-client"])
    check("Analytics keeps its client", "client_id=ga4-client" in
          analytics_oauth.authorization_url("s"))
    check("no token or secret was logged", [word for word in (
        "SECRET", "access-", "the-code", "ga4-secret", "own-secret")
        if word in LOGS.getvalue()], [])
    check("only Google hosts get a token", [gf._google_host(url) for url in (
        "https://lh3.googleusercontent.com/x", "http://www.googleapis.com/x",
        "https://evilgoogle.com/x", "https://google.com.evil.test/x",
        "https://google.com@evil.test/x")], [True, False, False, False, False])


def main():
    setup()
    test_connect()
    test_photos()
    test_drive()
    test_isolation()
    test_tools()
    test_reconnect_and_disconnect()
    test_cleanup()
    test_settings_and_secrets()
    if FAILED:
        print("\n%d FAILED: %s" % (len(FAILED), FAILED))
        raise SystemExit(1)
    print("\nGOOGLE FILES OK - Drive and Photos are narrow, scoped and follow Media's rules")


if __name__ == "__main__":
    main()
