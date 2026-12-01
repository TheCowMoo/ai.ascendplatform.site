"""Media alt-text suggestions: filename labels, the AI path and its boundaries.

Run: .\\venv\\Scripts\\python.exe tests\\test_media_describe.py
"""

import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="media-describe-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"

import app as appmod  # noqa: E402
import db  # noqa: E402
import media_describe  # noqa: E402
import orgs as orgs_service  # noqa: E402
import user_service  # noqa: E402

db.init_db()
FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def png_bytes(size=(1600, 900)):
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(out, "PNG")
    return out.getvalue()


class _Msg:
    def __init__(self, text):
        self.content = text


class _Choice:
    def __init__(self, text):
        self.message = _Msg(text)


class _Resp:
    def __init__(self, text):
        self.choices = [_Choice(text)]
        self.usage = None
        self.model = "fake-vision"


class FakeVision:
    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.seen = reply, fail, []
        self.chat = self
        self.completions = self

    def create(self, model=None, messages=None, **kw):
        self.seen.append(messages)
        if self.fail:
            raise ConnectionError("down")
        return _Resp(self.reply)


def test_filename_labels():
    check("words from a file name", media_describe.from_filename("christmas-cake_2025.jpg"),
          "Christmas cake 2025")
    check("camelCase is split", media_describe.from_filename("ourBakeryFront.png"),
          "Our bakery front")
    check("camera names give nothing", media_describe.from_filename("IMG_1234.JPG"), "")
    check("screenshots give nothing", media_describe.from_filename("Screenshot 2026.png"), "")


def test_ai_suggestion_and_fallback():
    good = FakeVision('```json\n{"alt": "Sourdough loaf on a board", '
                      '"description": "A crusty loaf for the bread page."}\n```')
    out = media_describe.suggest(png_bytes(), "image/png", "loaf.png", clients=[
        ("gemini", FakeVision(fail=True), "m"), ("anthropic", good, "m")])
    check("the first working provider answers", out["source"], "ai")
    check("the alt text is parsed", out["alt"], "Sourdough loaf on a board")
    check("the description is parsed", out["description"], "A crusty loaf for the bread page.")
    sent = good.seen[0][0]["content"][1]["image_url"]["url"]
    check("a JPEG preview is sent, not the original", sent.startswith("data:image/jpeg;base64,"), True)
    import base64
    from PIL import Image

    preview = Image.open(io.BytesIO(base64.b64decode(sent.split(",", 1)[1])))
    check("the preview is downscaled", max(preview.size) <= media_describe.MAX_SIDE, True)

    none = media_describe.suggest(png_bytes(), "image/png", "front-window.png", clients=[])
    check("no provider falls back to the file name",
          (none["source"], none["alt"]), ("filename", "Front window"))
    junk = media_describe.suggest(png_bytes(), "image/png", "x.png",
                                  clients=[("gemini", FakeVision("no json here"), "m")])
    check("an unusable reply falls back", junk["source"], "filename")


def test_bad_input_is_refused():
    for label, args in (("a PDF", (b"%PDF-1.4", "application/pdf", "menu.pdf")),
                        ("an unreadable image", (b"not an image", "image/png", "x.png"))):
        try:
            media_describe.suggest(*args, clients=[])
            check(label + " is refused", False, True)
        except media_describe.DescribeError:
            check(label + " is refused", True, True)


def login(email, password):
    client = appmod.app.test_client()
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return client


def test_route_boundaries():
    suffix = os.urandom(3).hex()
    org = orgs_service.create_org({"name": "Describe %s" % suffix,
                                   "email": "admin-%s@example.com" % suffix,
                                   "password": "Admin123!"})["id"]
    user_service.create_user({"email": "member-%s@example.com" % suffix, "name": "M",
                              "password": "Member123!", "role": "member"}, None, False, org)
    original = media_describe._vision_clients
    media_describe._vision_clients = lambda: []
    try:
        anon = appmod.app.test_client().post("/api/media/suggest-text")
        check("signed out is refused", anon.status_code, 401)
        member = login("member-%s@example.com" % suffix, "Member123!")
        resp = member.post("/api/media/suggest-text", data={
            "file": (io.BytesIO(png_bytes()), "cake.png", "image/png")},
            content_type="multipart/form-data")
        check("a member cannot use it (same rule as upload)", resp.status_code, 403)
        admin = login("admin-%s@example.com" % suffix, "Admin123!")
        resp = admin.post("/api/media/suggest-text", data={
            "file": (io.BytesIO(png_bytes()), "birthday-cake.png", "image/png")},
            content_type="multipart/form-data")
        check("a client admin gets a suggestion", resp.status_code, 200)
        check("from the file name when no AI is configured",
              (resp.get_json() or {}).get("alt"), "Birthday cake")
        resp = admin.post("/api/media/suggest-text", data={}, content_type="multipart/form-data")
        check("no file is a clear 400", resp.status_code, 400)
    finally:
        media_describe._vision_clients = original


if __name__ == "__main__":
    test_filename_labels()
    test_ai_suggestion_and_fallback()
    test_bad_input_is_refused()
    test_route_boundaries()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nMEDIA DESCRIBE OK - filename labels, AI fallback chain, admin-only route")
