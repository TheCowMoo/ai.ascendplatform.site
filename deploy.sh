#!/usr/bin/env bash
# Deploy the current branch, then prove it works - and roll back if it does not.
#
#   ./deploy.sh            # pull, recreate, verify
#   SKIP_PULL=1 ./deploy.sh
#
# Why this exists: `docker compose up -d` succeeding only means a container was
# created. The site can still be unreachable - a Caddyfile with a syntax error makes
# Caddy exit immediately, and a bind mount whose source was missing leaves Caddy with
# no config at all. Both look like "deployed" and both produce ERR_CONNECTION_REFUSED
# in a browser. So this waits for the health endpoint *through Caddy* and reverts the
# commit if it never answers.
set -euo pipefail

cd "$(dirname "$0")"
BRANCH="${BRANCH:-main}"

ADMIN_DOMAIN="${ADMIN_DOMAIN:-}"
if [ -z "$ADMIN_DOMAIN" ] && [ -f .env ]; then
  ADMIN_DOMAIN="$(grep -E '^ADMIN_DOMAIN=' .env | head -1 | cut -d= -f2- | tr -d '"' || true)"
fi
ADMIN_DOMAIN="${ADMIN_DOMAIN:-localhost}"

# What to go back to if this deploy fails. After a pull made by hand (SKIP_PULL=1) this is
# the new commit, so pass PREVIOUS=<commit> to keep a way back.
PREVIOUS="${PREVIOUS:-$(git rev-parse HEAD)}"

if [ "${SKIP_PULL:-0}" != "1" ]; then
  echo "== pulling $BRANCH"
  git pull --ff-only origin "$BRANCH"
fi

# Name the build in the container, so /api/version reports the commit that is actually
# running rather than whatever happens to be checked out later. The version counter lives
# on this server (and in .gitignore) because it describes a deploy, not the code: keeping
# it in git would mean every deploy creates a commit here, which is what diverged the
# branch and blocked every later pull.
bump_version() {
  current="1.00"
  [ -f .build-version ] && current="$(tr -d '[:space:]' < .build-version)"
  major="${current%%.*}"
  minor="${current##*.}"
  minor=$((10#$minor + 1))
  if [ "$minor" -ge 100 ]; then
    major=$((major + 1))
    minor=0
  fi
  printf -v next "%s.%02d" "$major" "$minor"
  echo "$next" > .build-version
  echo "$next"
}

export APP_VERSION="$(bump_version)"
export GIT_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
export BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "== Version $APP_VERSION ($GIT_COMMIT) at $BUILD_TIME"

# Go back to PREVIOUS. `git revert HEAD` was used here and cannot undo a merge commit, so
# a merged pull request could never roll back; it also left a commit that blocked the next
# pull. --keep moves the checkout and refuses rather than lose a local edit.
#
# The older code does not know migrations the failed version already ran, and
# `alembic upgrade head` stops on them, so the old app starts without migrating. Ours only
# add things, which older code ignores.
rollback() {
  trap - ERR
  if [ "$(git rev-parse "$PREVIOUS")" = "$(git rev-parse HEAD)" ]; then
    echo "!! no earlier commit to go back to; rerun with PREVIOUS=<commit>" >&2
    exit 1
  fi
  echo "!! rolling back to $PREVIOUS" >&2
  git reset --keep "$PREVIOUS"
  export GIT_COMMIT="$(git rev-parse --short HEAD)"
  OVERRIDE="$(mktemp)"
  cat > "$OVERRIDE" <<'YAML'
services:
  app:
    command: ["uvicorn", "asgi:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
YAML
  docker compose build app worker
  docker compose -f docker-compose.yml -f "$OVERRIDE" up -d --force-recreate caddy app worker
  rm -f "$OVERRIDE"
  echo "!! rolled back; the site should be serving the previous version" >&2
  exit 1
}
trap rollback ERR

echo "== building app and worker (the code is COPYied into the image, so a recreate without"
echo "   a build serves the previous one; build first so a compile failure stops us here)"
docker compose build --progress=plain app worker

echo "== recreating caddy, app and worker"
docker compose up -d --force-recreate caddy app worker

echo "== waiting for https://$ADMIN_DOMAIN/api/health"
for attempt in $(seq 1 30); do
  if curl -fsS -o /dev/null --max-time 5 "https://$ADMIN_DOMAIN/api/health"; then
    echo "deploy OK - $ADMIN_DOMAIN answers, ports and TLS fine"
    docker compose ps
    exit 0
  fi
  sleep 2
done

echo "!! $ADMIN_DOMAIN does not answer after 60s - last caddy lines:" >&2
docker compose logs --tail=40 caddy >&2 || true
rollback
