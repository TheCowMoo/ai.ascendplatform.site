"""Versions to choose from (A/B/C) and AI-made images and video.

Run: .\\venv\\Scripts\\python.exe tests\\test_variants_media.py

No network: the image and video models are replaced by fakes that return real PNG and
MP4 bytes. Pinned here: save_deliverable saves versions of a draft (never into another
client's draft), keeping one copies it onto the first draft and deletes the rest; the
routes are scoped (another client gets 404, a member cannot keep); a social post with
``variants`` becomes versions of one slot, two versions can never both be approved,
approving or keeping one deletes the others, and the waiting count counts the slot
once; generated media lands in the client's Images with alt text, stays dry-run by
default and is metered; the console shows the switcher, badges and versions.
"""

import asyncio
import datetime
import io
import json
import os
import sys
import tempfile
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="variants-media-")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(TMP, "test.db").replace("\\", "/")
os.environ.setdefault("NOTIFICATIONS_ENABLED", "0")
os.environ.pop("ALLOW_LIVE_ACTIONS", None)
os.environ["MEDIA_DIR"] = os.path.join(TMP, "media")

from PIL import Image  # noqa: E402

import actions  # noqa: E402
import app as appmod  # noqa: E402
import db  # noqa: E402
import deliverables as library  # noqa: E402
import jobs  # noqa: E402
import media_library  # noqa: E402
import orgs as orgs_service  # noqa: E402
import settings  # noqa: E402
import social_planner as sp  # noqa: E402
import usage  # noqa: E402
from tools import deliverable as tools_deliverable  # noqa: E402
from tools import media as tools_media  # noqa: E402
from tools import social as tools_social  # noqa: E402

TAG = uuid.uuid4().hex[:8]
ORG_NAME = "Variants Client %s" % TAG
ORG_EMAIL = "variants-%s@example.test" % TAG
OTHER_NAME = "Variants Other %s" % TAG
OTHER_EMAIL = "variants-other-%s@example.test" % TAG
MEMBER_EMAIL = "variants-member-%s@example.test" % TAG
PASSWORD = "variants-pass-1234"
STATE = {}
FAILED = []
EVENTS = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def emit(source, kind, content):
    EVENTS.append((source, kind, content))


def login(email):
    client = appmod.app.test_client()
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.get_data(as_text=True)
    return client


def future(days=3, hour=10):
    when = datetime.datetime.now() + datetime.timedelta(days=days)
    return when.replace(hour=hour, minute=0, second=0, microsecond=0).strftime(
        "%Y-%m-%d %H:%M")


def png_bytes():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 80), (200, 120, 40)).save(buffer, "PNG")
    return buffer.getvalue()


MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64


def setup():
    db.init_db()
    STATE["org"] = orgs_service.create_org({"name": ORG_NAME, "email": ORG_EMAIL,
                                            "password": PASSWORD})
    STATE["other"] = orgs_service.create_org({"name": OTHER_NAME, "email": OTHER_EMAIL,
                                              "password": PASSWORD})
    orgs_service.add_org_user(STATE["org"]["id"], {
        "email": MEMBER_EMAIL, "name": "Member", "password": PASSWORD, "role": "member"})
    with db.get_connection() as conn:
        STATE["admin_id"] = conn.execute("SELECT id FROM users WHERE email = ?",
                                         (ORG_EMAIL,)).fetchone()["id"]
    STATE["client"] = login(ORG_EMAIL)
    STATE["member"] = login(MEMBER_EMAIL)
    STATE["rival"] = login(OTHER_EMAIL)
    settings.set_value("PLATFORM_URL", "https://platform.test")
    jobs.submit = lambda job_id: None


def job(org_key="org"):
    return jobs.create_job("t", "p", STATE["admin_id"], "selector", "chat",
                           org_id=STATE[org_key]["id"])


# ---------------------------------------------------------------------------
# Pages, emails and blog posts
# ---------------------------------------------------------------------------
def test_deliverable_versions():
    org = STATE["org"]["id"]
    run = job()
    save = tools_deliverable._build_save_deliverable(emit, run)
    said = asyncio.run(save("email", "Spring sale", "<p>Version A</p>", "First angle",
                            variant="A"))
    base = library.list_deliverables("email", org)[0]
    STATE["base"] = base["id"]
    check("the first save is version A", (base["variant_label"], base["variant_group"]),
          ("A", "d%d" % base["id"]))
    check("the reply tells the model how to add the others",
          "variant_of=%d" % base["id"] in said, True)

    said = asyncio.run(save("email", "Spring sale", "<p>Version B</p>", "Second angle",
                            variant="B", variant_of=base["id"]))
    check("version B is saved as a separate draft", "Saved version B" in said, True)
    asyncio.run(save("email", "Spring sale", "<p>Version C</p>", variant_of=base["id"]))
    rows = library.variant_siblings(library.get_deliverable(base["id"]))
    check("three versions share the group", [r["variant_label"] for r in rows],
          ["A", "B", "C"])
    STATE["c_id"] = rows[2]["id"]

    said = asyncio.run(save("email", "Spring sale", "<p>Version B, sharper</p>",
                            variant="B", variant_of=base["id"]))
    check("the same letter updates that version", "Updated version B" in said, True)
    check("...and adds no copy",
          len(library.variant_siblings(library.get_deliverable(base["id"]))), 3)

    asyncio.run(save("email", "Spring sale", "<p>D</p>", variant_of=base["id"]))
    said = asyncio.run(save("email", "Spring sale", "<p>E</p>", variant_of=base["id"]))
    check("at most four versions", "already has 4 versions" in said, True)

    said = asyncio.run(save("email", "x", "<p>x</p>", variant="Z"))
    check("a bad letter is refused", "letter from A to D" in said, True)

    rival = tools_deliverable._build_save_deliverable(emit, job("other"))
    said = asyncio.run(rival("email", "Mine now", "<p>x</p>", variant_of=base["id"]))
    check("another client cannot add a version to this draft",
          "does not belong to this client" in said, True)
    check("...and nothing was added",
          len(library.variant_siblings(library.get_deliverable(base["id"]))), 4)

    listed = STATE["client"].get("/api/deliverables?summary=1&kind=email").get_json()
    check("the list carries the version letter",
          sorted(d["variant_label"] for d in listed["deliverables"]), ["A", "B", "C", "D"])


def test_deliverable_routes_and_keep():
    base_id, c_id = STATE["base"], STATE["c_id"]
    response = STATE["client"].get("/api/deliverables/%d/variants" % c_id)
    check("the client lists the versions", response.status_code, 200)
    check("...all four", len(response.get_json()["variants"]), 4)
    check("another client gets 404 for the list",
          STATE["rival"].get("/api/deliverables/%d/variants" % c_id).status_code, 404)
    check("another client gets 404 for keep",
          STATE["rival"].post("/api/deliverables/%d/keep" % c_id).status_code, 404)
    check("a member cannot keep (it deletes drafts)",
          STATE["member"].post("/api/deliverables/%d/keep" % c_id).status_code, 403)

    library.update_deliverable(base_id, {"slug": "spring-sale"})
    response = STATE["client"].post("/api/deliverables/%d/keep" % c_id)
    check("keeping version C works", response.status_code, 200)
    kept = response.get_json()["deliverable"]
    check("the first draft holds the result (its id survives)", kept["id"], base_id)
    check("...with version C's content", kept["content"], "<p>Version C</p>")
    check("...and no version marks", (kept["variant_group"], kept["variant_label"]),
          ("", ""))
    check("...and its own slug", kept["slug"], "spring-sale")
    left = [d for d in library.list_deliverables("email", STATE["org"]["id"])
            if d["title"] == "Spring sale"]
    check("the other versions are deleted", [d["id"] for d in left], [base_id])
    old = [v for v in library.versions(base_id)]
    check("the replaced content is in the undo history", len(old) >= 2, True)

    plain = library.create_deliverable({"kind": "blog", "title": "Solo"},
                                       org_id=STATE["org"]["id"])
    check("keeping a draft with no versions changes nothing",
          library.keep_variant(plain["id"])["id"], plain["id"])
    check("...and it lists no versions",
          STATE["client"].get("/api/deliverables/%d/variants" % plain["id"])
          .get_json()["variants"], [])


def test_keep_the_first_and_slugs():
    org = STATE["org"]["id"]
    base = library.create_deliverable({"kind": "website", "title": "Home", "slug": "home",
                                       "content": "<h1>A</h1>"}, org_id=org)
    second, created = library.save_variant(base, {"content": "<h1>B</h1>"}, "B")
    check("a page version gets its own slug", (created, second["slug"]), (True, "home-v-b"))
    kept = library.keep_variant(second["id"])
    check("keeping B on a page keeps the page's slug and id",
          (kept["id"], kept["slug"], kept["content"]), (base["id"], "home", "<h1>B</h1>"))

    base = library.create_deliverable({"kind": "blog", "title": "Tips", "slug": "tips",
                                       "content": "A"}, org_id=org)
    other, _ = library.save_variant(base, {"content": "B"})
    check("a version without a letter takes the next free one", other["variant_label"], "B")
    kept = library.keep_variant(base["id"])
    check("keeping A deletes B", library.get_deliverable(other["id"]), None)
    check("...and A is unchanged", kept["content"], "A")


# ---------------------------------------------------------------------------
# Social posts
# ---------------------------------------------------------------------------
def test_social_versions():
    org = STATE["org"]["id"]
    when = future()
    saved = sp.create_plan(org, "Launch", "", [
        {"network": "facebook", "when": when, "topic": "launch", "variants": [
            {"caption": "Short and sweet."},
            {"caption": "A longer story about the launch."},
            "Third: a question to the audience?"]},
        {"network": "linkedin", "when": future(4), "caption": "One version only."},
    ], STATE["admin_id"])
    posts = sp.plan_posts(org, saved["plan_id"])
    fb = [p for p in posts if p["network"] == "facebook"]
    check("variants become three posts in one slot", len(fb), 3)
    check("...labelled A, B, C", [p["variant_label"] for p in fb], ["A", "B", "C"])
    check("...sharing a group", len({p["variant_group"] for p in fb}), 1)
    check("...and the same time", len({p["scheduled_at"] for p in fb}), 1)
    single = [p for p in posts if p["network"] == "linkedin"][0]
    check("an ordinary post has no versions", single["variant_group"], "")
    check("the waiting count counts the slot once", sp.summary(org)["drafts"], 2)

    try:
        sp.approve(org, [fb[0]["id"], fb[1]["id"]])
        check("two versions cannot both be approved", True, False)
    except sp.SocialError as exc:
        check("two versions cannot both be approved", "Pick one version" in str(exc), True)
    check("...and nothing was deleted",
          len(sp.variant_siblings(org, sp.get_post(org, fb[0]["id"]))), 3)

    response = STATE["member"].post("/api/social/posts/%d/keep" % fb[1]["id"])
    check("a member cannot keep a version", response.status_code, 403)
    response = STATE["rival"].post("/api/social/posts/%d/keep" % fb[1]["id"])
    check("another client cannot keep it", response.status_code, 404)
    response = STATE["client"].post("/api/social/approve",
                                    json={"ids": [fb[0]["id"], fb[2]["id"]]})
    check("the approve route refuses two versions with a sentence",
          (response.status_code, "Pick one version" in response.get_json()["error"]),
          (400, True))

    response = STATE["client"].post("/api/social/posts/%d/keep" % fb[1]["id"])
    check("the client keeps version B", response.status_code, 200)
    left = [p for p in sp.plan_posts(org, saved["plan_id"]) if p["network"] == "facebook"]
    check("the other versions are gone", [p["id"] for p in left], [fb[1]["id"]])
    check("...and B is an ordinary post", left[0]["variant_group"], "")

    saved = sp.create_plan(org, "Two", "", [
        {"network": "instagram", "when": future(5), "variants": [
            {"caption": "One", "image_urls": ["https://cdn.test/a.jpg"]},
            {"caption": "Two", "image_urls": ["https://cdn.test/b.jpg"]}]}],
        STATE["admin_id"])
    ig = sp.plan_posts(org, saved["plan_id"])
    check("each version keeps its own image", [p["media"][0]["url"] for p in ig],
          ["https://cdn.test/a.jpg", "https://cdn.test/b.jpg"])
    preview = sp.preview_document(org, ig, "Two")
    check("Studio's preview names the versions",
          "Version A" in preview and "Version B" in preview, True)
    sp.approve(org, [ig[1]["id"]], "tester")
    left = sp.plan_posts(org, saved["plan_id"])
    check("approving one version deletes the others and approves it",
          [(p["id"], p["status"]) for p in left], [(ig[1]["id"], "approved")])

    try:
        sp.create_plan(org, "Too many", "", [{"network": "facebook", "when": future(),
                                              "variants": ["a", "b", "c", "d"]}])
        check("at most three versions of a post", True, False)
    except sp.SocialError as exc:
        check("at most three versions of a post", "at most 3 versions" in str(exc), True)

    plan = asyncio.run(tools_social._build_plan(emit, job())("AI", "", [
        {"network": "facebook", "when": future(6), "variants": [
            {"caption": "AI one"}, {"caption": "AI two"}]}]))
    check("the AI tool saves versions", "Saved 2 draft post(s)" in plan, True)
    calendar = json.loads(asyncio.run(tools_social._build_calendar(emit, job())()))
    check("the calendar tells the AI which version is which",
          sorted(p.get("version", "") for p in calendar["posts"]
                 if p["caption"].startswith("AI ")), ["A", "B"])


# ---------------------------------------------------------------------------
# AI images and video
# ---------------------------------------------------------------------------
def test_generated_media():
    org = STATE["org"]["id"]
    run = job()
    settings.set_value("GEMINI_API_KEY", "test-key")
    image = tools_media._build_generate_image(emit, run)
    video = tools_media._build_generate_video(emit, run)
    said = asyncio.run(image("A loaf on a wooden table", aspect="portrait"))
    check("dry-run by default: no image is made", said.startswith("[dry-run]"), True)
    check("...and the named aspect is understood", "4:5" in said, True)
    check("dry-run video says so too",
          asyncio.run(video("Steam rising from bread")).startswith("[dry-run]"), True)

    calls = {}

    def fake_image(prompt, aspect):
        calls["image"] = (prompt, aspect)
        return png_bytes()

    def fake_video(prompt, aspect, seconds):
        calls["video"] = (prompt, aspect)
        return MP4

    metered = []
    original = (actions.is_dry_run, tools_media._generate_image_bytes,
                tools_media._generate_video_bytes, usage.record_image, usage.record_video)
    actions.is_dry_run = lambda: False
    tools_media._generate_image_bytes = fake_image
    tools_media._generate_video_bytes = fake_video
    usage.record_image = lambda **kw: metered.append(("image", kw))
    usage.record_video = lambda **kw: metered.append(("video", kw))
    try:
        result = json.loads(asyncio.run(image("A loaf on a wooden table", alt="Fresh loaf",
                                              aspect="9:16")))
        check("the image model got the prompt and shape", calls["image"],
              ("A loaf on a wooden table", "9:16"))
        row = media_library.get_media(result["media_id"], org)
        check("the image is in the client's Images", (row["kind"], row["org_id"]),
              ("image", org))
        check("...with the alt text", row["alt_text"], "Fresh loaf")
        check("...and the prompt in the description",
              "A loaf on a wooden table" in row["description"], True)
        check("...and an absolute URL for posts and emails",
              result["url"].startswith("https://platform.test/media/"), True)
        check("the image was metered for this client",
              (metered[0][0], metered[0][1]["org_id"]), ("image", org))

        result = json.loads(asyncio.run(video("Steam rising from bread", aspect="16:9")))
        row = media_library.get_media(result["media_id"], org)
        check("the video is in the client's Images", (row["kind"], row["mime"]),
              ("video", "video/mp4"))
        check("...with alt text written from the prompt",
              row["alt_text"].startswith("AI-generated video"), True)
        check("the video was metered in seconds",
              (metered[1][0], metered[1][1]["seconds"]), ("video", tools_media.VIDEO_SECONDS))
        check("an unknown video shape falls back to vertical",
              tools_media._aspect("1:1", tools_media.VIDEO_ASPECTS, "9:16"), "9:16")

        post = sp.create_post(org, {"network": "instagram", "when": future(7),
                                    "caption": "Reel", "media_ids": [result["media_id"]]})
        check("a generated video goes on a social post", post["media"][0]["type"],
              "video/mp4")

        settings.set_value("GEMINI_API_KEY", "")
        said = asyncio.run(image("x"))
        check("without a key the reply names no provider",
              ("not set up yet" in said, "Gemini" in said, "GEMINI" in said),
              (True, False, False))
    finally:
        (actions.is_dry_run, tools_media._generate_image_bytes,
         tools_media._generate_video_bytes, usage.record_image,
         usage.record_video) = original

    rival_media = media_library.list_media(STATE["other"]["id"])
    check("nothing landed in another client's Images", rival_media, [])


def test_roster_and_console():
    import agents
    import manager
    import tools as registry

    check("both media tools are registered",
          {"generate_image", "generate_video"} <= set(registry._REGISTRY), True)
    roster = {a["name"]: a["tools"] for a in agents.DEFAULT_ROSTER}
    check("the Image Artist can make video", "generate_video" in roster["Image Artist"], True)
    check("the Copywriter can make media for posts",
          {"generate_image", "generate_video"} <= set(roster["Copywriter"]), True)
    check("the Manager can make media",
          {"generate_image", "generate_video"} <= set(manager.GRANTED), True)
    check("the content rule explains versions", "variant_of" in agents.CONTENT_RULE, True)
    check("the Manager explains versions", "variant_of" in manager.SYSTEM, True)

    with open(os.path.join(ROOT, "admin", "admin.js"), encoding="utf-8") as handle:
        console = handle.read()
    with open(os.path.join(ROOT, "admin", "views", "social.js"), encoding="utf-8") as handle:
        social = handle.read()
    check("Studio has the version switcher", "studio-variants" in console and
          "/keep'" in console, True)
    check("Studio offers to try other versions", "Try other versions" in console, True)
    check("the content list shows the version letter", "badge-variant" in console, True)
    check("the Social page groups versions and keeps one",
          "social-versions" in social and "Keep this version" in social, True)
    check("the rate card can price video", "'video'], value: rate.kind" in console, True)


def main():
    setup()
    for test in (test_deliverable_versions, test_deliverable_routes_and_keep,
                 test_keep_the_first_and_slugs, test_social_versions,
                 test_generated_media, test_roster_and_console):
        try:
            test()
        except Exception as exc:  # noqa: BLE001 - report and keep going
            import traceback

            traceback.print_exc()
            FAILED.append("%s raised %s" % (test.__name__, exc))
    if FAILED:
        print("\n%d FAILED: %s" % (len(FAILED), ", ".join(FAILED)))
        sys.exit(1)
    print("\nvariants and media: all passed")


if __name__ == "__main__":
    main()
