"""Error tracking is off by default and never ships credentials or request content.

Run: .\\venv\\Scripts\\python.exe tests\\test_observability.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import observability  # noqa: E402

FAILED = []


def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else " - got %r want %r" % (got, want)))
    if not ok:
        FAILED.append(name)


def test_off_without_a_dsn():
    os.environ.pop("SENTRY_DSN", None)
    check("no DSN means no reporting", observability.init("test"), False)
    observability.capture(RuntimeError("ignored"))      # must not raise
    check("capture is a no-op when off", observability._STATE["enabled"], False)


def test_scrubber_removes_credentials_and_content():
    event = {
        "user": {"ip_address": "203.0.113.9", "email": "someone@example.com"},
        "request": {
            "url": "https://app.example/api/x",
            "cookies": {"session": "abc"},
            "data": {"password": "hunter2"},
            "query_string": "token=abc",
            "headers": {"Cookie": "session=abc", "Authorization": "Bearer x",
                        "User-Agent": "test", "X-Hub-Signature-256": "sha256=1"},
        },
        "exception": {"values": [{"stacktrace": {"frames": [{"vars": {
            "api_key": "sk-live", "refresh_token": "r", "org_id": 7, "SECRET_KEY": "s",
        }}]}}]},
    }
    out = observability.scrub_event(event)
    request = out["request"]
    check("user (IP/email) is dropped", "user" in out, False)
    check("cookies are dropped", "cookies" in request, False)
    check("the body is dropped", "data" in request, False)
    check("the query string is dropped", "query_string" in request, False)
    check("credential headers are dropped", sorted(request["headers"]), ["User-Agent"])
    variables = out["exception"]["values"][0]["stacktrace"]["frames"][0]["vars"]
    check("secret-looking variables are redacted",
          (variables["api_key"], variables["refresh_token"], variables["SECRET_KEY"]),
          ("[redacted]",) * 3)
    check("ordinary variables survive", variables["org_id"], 7)


def test_a_real_event_goes_through_the_scrubber():
    try:
        import sentry_sdk
        from sentry_sdk.transport import Transport
    except ImportError:
        print("skip real-SDK check (sentry-sdk not installed)")
        return

    sent = []

    class Capture(Transport):
        def capture_envelope(self, envelope):
            for item in envelope.items:
                payload = item.payload.json
                if payload and payload.get("exception"):
                    sent.append(payload)

    os.environ["SENTRY_DSN"] = "https://public@o0.ingest.sentry.io/0"
    try:
        check("a DSN turns reporting on",
              observability.init("test", transport=Capture), True)
        # Built at runtime: the SDK quotes source lines, and a real secret is a runtime
        # value (from settings), never a literal in the code.
        secret = "-".join(["sk", "should", "not", "leave"])

        def failing_call(api_key):
            raise ValueError("boom")

        try:
            failing_call(secret)
        except ValueError as exc:
            observability.capture(exc, job_id="42")
        sentry_sdk.flush(2)
    finally:
        os.environ.pop("SENTRY_DSN", None)
    check("one event was sent", len(sent), 1)
    if sent:
        text = repr(sent[0])
        check("the secret value never left the process", "sk-should-not-leave" in text, False)
        check("the job tag is attached", sent[0].get("tags", {}).get("job_id"), "42")


if __name__ == "__main__":
    test_off_without_a_dsn()
    test_scrubber_removes_credentials_and_content()
    test_a_real_event_goes_through_the_scrubber()
    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nOBSERVABILITY OK - off by default, credentials and content scrubbed")
