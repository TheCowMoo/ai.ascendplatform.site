"""Session identity, roles and tenant scope for every Flask route.

Moved out of app.py so route modules (``routes/``) can use the same guards without
importing the whole application. ``app.py`` re-exports every name here, so existing
code and tests that use ``app.login_required`` or ``app.current_org`` are unchanged.

The invariants (AGENTS.md 1-3) live here: the tenant comes from the signed session
only, cross-tenant reads look like 404, and owner/client-admin routes stay guarded.
"""

from functools import wraps

from flask import jsonify, session

import orgs as orgs_service
import user_service


def _refresh_session(user):
    """Keep the signed session's identity hints in step with the user row."""
    session["user_id"] = user["id"]
    session["role"] = user["role"]
    session["name"] = user["name"]
    session["email"] = user["email"]
    session["org_id"] = user["org_id"]


def _session_account():
    """Resolve and revalidate the caller on every request.

    The returned code is ``401`` for a signed-out/deleted account and ``403`` for a
    suspended account. Re-reading the row is what makes a role change, a client move
    and a disable take effect immediately rather than at the next login.
    """
    uid = session.get("user_id")
    if not uid:
        return None, 401
    user = user_service.session_user(uid)
    if not user:
        session.clear()
        return None, 401
    if user.get("status") != "active":
        session.clear()
        return None, 403
    if not account_is_active(user.get("role"), user.get("org_id")):
        session.clear()
        return None, 403
    _refresh_session(user)
    return user, None


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        _user, error = _session_account()
        if error == 401:
            return jsonify({"error": "Unauthorized"}), 401
        if error:
            return _inactive_account()
        return f(*args, **kwargs)

    return wrapper


# Roles. `owner` is the platform operator: they belong to no org and see every
# client's rows. The other two belong to an org and are scoped to it.
OWNER_ROLE = "owner"
CLIENT_ADMIN_ROLE = "client_admin"
MEMBER_ROLE = "member"
ROLES = (OWNER_ROLE, CLIENT_ADMIN_ROLE, MEMBER_ROLE)

# Enforced when a password is set. The seeded first account uses the shorter default
# password so a fresh install is reachable; see README.
MIN_PASSWORD_LEN = 8

# Bump this when the four Studio walkthrough steps change. The server stores the version
# with the completion timestamp, so a new guide can re-arm without replaying it for every
# login and a new device can tell whether this account has seen it.
STUDIO_TOUR_VERSION = "2026-11-studio"

# The pre-tenancy name for the platform operator. Migration 0005 renames these rows
# to `owner`; the alias keeps a database that has not been migrated - and every
# existing login - working until it is.
LEGACY_OWNER_ROLE = "admin"


def current_org():
    """The tenant for this request, taken from the signed session only.

    Never read the org from request input: it is the one value an attacker controls,
    and it decides every scoped query. The operator can pick a client to act as - that
    choice is written to the session by ``/api/session/org``, so it arrives here the same
    way a client's own org does.
    """
    if is_owner():
        return session.get("acting_org_id") or session.get("org_id")
    return session.get("org_id")


def is_owner_role(role):
    """True for the platform operator. 'admin' is the pre-tenancy spelling."""
    return role in (OWNER_ROLE, LEGACY_OWNER_ROLE)


def is_owner():
    return is_owner_role(session.get("role"))


def account_is_active(role, org_id):
    """Whether a client account may use the workspace.

    Suspension is a commercial control, not decoration: a suspended client must not be
    able to log in or keep an existing session. The platform owner is never scoped to
    an org, and a legacy login with no org keeps its existing (empty) scope.
    """
    if is_owner_role(role):
        return True
    return orgs_service.is_active(org_id)


def _inactive_account():
    return jsonify({
        "error": "This client account is paused. Contact an Ascend specialist to restore access."
    }), 403


def owner_required(f):
    """Platform-operator only: clients, servers, the agent roster, platform settings."""

    @wraps(f)
    def wrapper(*args, **kwargs):
        user, error = _session_account()
        if error == 401:
            return jsonify({"error": "Unauthorized"}), 401
        if error:
            return _inactive_account()
        if not user_service.is_owner_role(user["role"]):
            return jsonify({"error": "Forbidden"}), 403
        return f(*args, **kwargs)

    return wrapper


def client_admin_required(f):
    """A client's own admin - or the platform operator, who can act for anyone."""

    @wraps(f)
    def wrapper(*args, **kwargs):
        user, error = _session_account()
        if error == 401:
            return jsonify({"error": "Unauthorized"}), 401
        if error:
            return _inactive_account()
        if (not user_service.is_owner_role(user["role"])
                and user["role"] != CLIENT_ADMIN_ROLE):
            return jsonify({"error": "Forbidden"}), 403
        return f(*args, **kwargs)

    return wrapper


def can_access_org(row_org_id):
    """True when the caller may touch a row owned by ``row_org_id``.

    The platform owner may touch anything. Everyone else is confined to their own
    org - and a signed-in user with *no* org (a legacy login, or one created without
    one) is confined to nothing, so they can never reach the NULL-org rows that
    predate tenancy. Comparing ``None != None`` would have said "yes" there.
    """
    if is_owner():
        return True
    return current_org() is not None and row_org_id == current_org()


def list_scope():
    """The org id a list endpoint should filter by.

    ``None`` means "every client", and only the platform owner may ask for that. A
    signed-in user with no org gets 0, which no row can have (ids start at 1) -
    passing their ``None`` straight through would hand them the owner's unfiltered
    view, which is the one value that must never leak.
    """
    if is_owner():
        # An owner who has picked a client sees that client's rows; with nothing picked
        # they still see everything, which is the operator's overview.
        return session.get("acting_org_id") or None
    return current_org() or 0
