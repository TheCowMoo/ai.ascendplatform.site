"""Google 401/403 responses name their real cause.

Run: python tests/test_ga4_denied.py

One status code covers an expired grant, a grant without the edit permission, the Admin
API being switched off for the Cloud project, and a Google login that may only view the
property. Telling everyone to "reconnect" sent people round in circles for the last two,
so each Google error body is mapped to its own instruction.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ga4_admin  # noqa: E402

FAILED = []


def check(name, got, want):
    ok = got == want
    print("%s %s" % ("ok  " if ok else "FAIL", name))
    if not ok:
        print("     got: %r\n    want: %r" % (got, want))
        FAILED.append(name)


def body(status, message, reason=None):
    error = {"code": 403, "status": status, "message": message}
    if reason:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                             "reason": reason}]
    return json.dumps({"error": error})


def raised(status, text, method="POST"):
    original = ga4_admin._transport
    ga4_admin._transport = lambda *a, **k: (status, text)
    try:
        ga4_admin._request("token", ga4_admin.BASE + "/properties/1/keyEvents",
                           method=method, payload={} if method != "GET" else None)
    except ga4_admin.GoogleApiError as exc:
        return str(exc)
    finally:
        ga4_admin._transport = original
    return ""


def main():
    disabled = raised(403, body(
        "PERMISSION_DENIED",
        "Google Analytics Admin API has not been used in project 123 before or it is "
        "disabled.", "SERVICE_DISABLED"))
    check("a disabled API says so", "Admin API is switched off" in disabled, True)
    check("a disabled API says reconnecting will not help",
          "Reconnecting will not fix this" in disabled, True)
    check("the project number is not shown", "123" in disabled, False)

    scope = raised(403, body("PERMISSION_DENIED",
                             "Request had insufficient authentication scopes.",
                             "ACCESS_TOKEN_SCOPE_INSUFFICIENT"))
    check("a missing permission asks for the consent boxes", "tick every Analytics box"
          in scope, True)

    role = raised(403, body("PERMISSION_DENIED", "The caller does not have permission"))
    check("a view-only login asks for the Editor role", "Editor or Administrator" in role,
          True)

    reading = raised(403, body("PERMISSION_DENIED", "The caller does not have permission"),
                     method="GET")
    check("a read refusal asks for property access", "cannot open this Analytics property"
          in reading, True)

    expired = raised(401, body("UNAUTHENTICATED", "Request had invalid credentials."))
    check("an expired grant asks to reconnect", "Reconnect Google" in expired, True)

    garbled = raised(403, "<html>Forbidden</html>")
    check("an unreadable body still gives a sentence", bool(garbled), True)

    if FAILED:
        print("\n%d FAILED" % len(FAILED))
        raise SystemExit(1)
    print("\nGA4 DENIED OK - every Google refusal names its cause")


if __name__ == "__main__":
    main()
