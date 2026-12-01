"""Optional error tracking (Sentry) for the app, ASGI bridge and worker.

Off unless ``SENTRY_DSN`` is set in ``.env``. When on, unhandled exceptions in Flask,
FastAPI and arq jobs are reported with the release (``GIT_COMMIT``) and environment,
so a failed job or a 500 is visible before a client reports it.

Privacy rules, enforced in ``scrub_event`` rather than trusted to SDK defaults:

* no default PII (``send_default_pii=False``): no user IP, no cookies;
* request cookies, bodies and query strings are dropped;
* any header that can carry a credential is removed;
* frame variables whose name looks like a secret are redacted.

``SENTRY_DSN`` is structural (``.env`` only). It is not a Settings-panel field, so it
can never appear in a client payload.
"""

import os

SECRET_MARKERS = ("token", "secret", "password", "passwd", "api_key", "apikey",
                  "authorization", "cookie", "session", "dsn", "key")
DROP_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key",
                "x-hub-signature-256", "proxy-authorization"}

_STATE = {"enabled": False, "component": ""}


def _looks_secret(name):
    lowered = str(name or "").lower()
    return any(marker in lowered for marker in SECRET_MARKERS)


def scrub_event(event, hint=None):
    """Remove credentials and request content from a Sentry event before it is sent."""
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("cookies", None)
        request.pop("data", None)
        request.pop("query_string", None)
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {k: v for k, v in headers.items()
                                  if str(k).lower() not in DROP_HEADERS}
    event.pop("user", None)
    for exc in ((event.get("exception") or {}).get("values") or []):
        for frame in ((exc.get("stacktrace") or {}).get("frames") or []):
            variables = frame.get("vars")
            if isinstance(variables, dict):
                frame["vars"] = {k: ("[redacted]" if _looks_secret(k) else v)
                                 for k, v in variables.items()}
    return event


def init(component, **overrides):
    """Start Sentry for one process. Returns True when reporting is on.

    Safe to call more than once and when ``sentry-sdk`` is not installed.
    ``overrides`` exist for tests (a capturing transport); production passes none.
    """
    dsn = (os.environ.get("SENTRY_DSN") or "").strip()
    if not dsn:
        return False
    if _STATE["enabled"]:
        return True
    try:
        import sentry_sdk
    except ImportError:
        print("[observability] SENTRY_DSN is set but sentry-sdk is not installed")
        return False
    try:
        rate = float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE") or 0)
    except ValueError:
        rate = 0.0
    # Only options shared by sentry-sdk 2.x and 3.x. The PII switches differ between
    # them (send_default_pii vs data_collection), so privacy is enforced by
    # scrub_event, which runs on every event whatever the SDK version.
    options = dict(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT") or "production",
        release=os.environ.get("GIT_COMMIT") or None,
        traces_sample_rate=rate,
        before_send=scrub_event,
        max_request_body_size="never",
    )
    options.update(overrides)
    sentry_sdk.init(**options)
    sentry_sdk.set_tag("component", component)
    _STATE.update(enabled=True, component=component)
    return True


def capture(exc, **tags):
    """Report a handled exception (for example a failed job). No-op when off."""
    if not _STATE["enabled"]:
        return
    try:
        import sentry_sdk

        with sentry_sdk.new_scope() as scope:
            for key, value in tags.items():
                scope.set_tag(key, value)
            sentry_sdk.capture_exception(exc)
    except Exception:
        pass
