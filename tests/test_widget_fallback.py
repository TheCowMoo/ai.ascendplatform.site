"""The chat widget survives a single provider outage.

Run: .\\venv\\Scripts\\python.exe tests\\test_widget_fallback.py

DeepSeek is tried first; when it fails the reply comes from the next configured
provider, usage is billed to the provider that answered, and when every provider fails
the caller sees the error instead of an empty reply.
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(prefix="widget-fallback-"), "test.db").replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "0"

import app as appmod  # noqa: E402
import db  # noqa: E402

db.init_db()

FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


class _Message:
    def __init__(self, text):
        self.content = text


class _Choice:
    def __init__(self, text):
        self.message = _Message(text)


class _Response:
    def __init__(self, text, model):
        self.choices = [_Choice(text)]
        self.model = model
        self.usage = None


class FakeClient:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, 0
        self.chat = self
        self.completions = self

    def create(self, model=None, messages=None, **kwargs):
        self.calls += 1
        if self.fail:
            raise ConnectionError("%s is down" % self.name)
        return _Response("hello from %s" % self.name, model)


def with_chain(chain, fn):
    original = appmod.widget_providers
    appmod.widget_providers = lambda: chain
    try:
        return fn()
    finally:
        appmod.widget_providers = original


def test_the_first_healthy_provider_answers():
    deepseek, gemini = FakeClient("deepseek", fail=True), FakeClient("gemini")
    resp, provider, model = with_chain(
        [("deepseek", deepseek, "deepseek-chat"), ("gemini", gemini, "gemini-2.5-flash")],
        lambda: appmod.widget_completion([{"role": "user", "content": "hi"}]))
    check("the fallback provider answered", provider, "gemini")
    check("its model is reported", model, "gemini-2.5-flash")
    check("the reply is the fallback's", resp.choices[0].message.content, "hello from gemini")
    check("the primary was tried once", deepseek.calls, 1)


def test_the_primary_is_used_when_healthy():
    deepseek, gemini = FakeClient("deepseek"), FakeClient("gemini")
    _resp, provider, _model = with_chain(
        [("deepseek", deepseek, "deepseek-chat"), ("gemini", gemini, "gemini-2.5-flash")],
        lambda: appmod.widget_completion([{"role": "user", "content": "hi"}]))
    check("a healthy primary answers", provider, "deepseek")
    check("the fallback is not called", gemini.calls, 0)


def test_every_provider_failing_raises():
    chain = [("deepseek", FakeClient("deepseek", fail=True), "m"),
             ("anthropic", FakeClient("anthropic", fail=True), "m")]
    try:
        with_chain(chain, lambda: appmod.widget_completion([]))
        check("an all-down chain raises", False, True)
    except ConnectionError as exc:
        check("the last provider's error is raised", "anthropic" in str(exc), True)


def test_no_provider_is_a_clear_error():
    try:
        with_chain([], lambda: appmod.widget_completion([]))
        check("an empty chain raises", False, True)
    except RuntimeError as exc:
        check("an empty chain says nothing is configured", "configured" in str(exc), True)


def test_usage_is_billed_to_the_provider_that_answered():
    import usage as usage_service

    seen = []
    original = usage_service.record_model
    usage_service.record_model = lambda **kw: seen.append(kw.get("provider"))
    with db.get_connection() as conn:
        conn.execute("INSERT INTO bots (id, name, assistant_name) VALUES (?, ?, ?)",
                     ("fallbackbot", "Fallback", "Fallback"))
        row = conn.execute("SELECT * FROM bots WHERE id = ?", ("fallbackbot",)).fetchone()
    bot = appmod.bot_to_dict(row)
    chain = [("deepseek", FakeClient("deepseek", fail=True), "deepseek-chat"),
             ("anthropic", FakeClient("anthropic"), "claude")]
    try:
        reply, _cid, _payload = with_chain(
            chain, lambda: appmod.generate_reply(bot, "hi", [], "conv-fallback"))
    finally:
        usage_service.record_model = original
    check("the visitor gets the fallback reply", reply, "hello from anthropic")
    check("usage is recorded against the fallback", seen, ["anthropic"])


if __name__ == "__main__":
    test_the_first_healthy_provider_answers()
    test_the_primary_is_used_when_healthy()
    test_every_provider_failing_raises()
    test_no_provider_is_a_clear_error()
    test_usage_is_billed_to_the_provider_that_answered()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nWIDGET FALLBACK OK - one provider outage does not take the chatbot down")
