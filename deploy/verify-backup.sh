#!/usr/bin/env bash
# Prove the newest backup can be restored, without touching the live database.
#
#   BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass ./deploy/verify-backup.sh
#
# Checks, in order: the checksum matches, the archive decrypts with the passphrase,
# the tarball lists db.dump plus the file trees, and PostgreSQL itself can read the
# dump's table of contents (pg_restore --list, run inside the db container on a copy;
# nothing is restored). Exit 0 only when all pass, so it can run from cron after
# backup.sh and alert on a non-zero exit.
#
# Suggested cron (as root), 30 minutes after the backup:
#   45 2 * * * cd /opt/ascendplatform && BACKUP_PASSPHRASE_FILE=/etc/ascendplatform-backup.pass \
#       ./deploy/verify-backup.sh >>/var/log/ascend-backup.log 2>&1
set -euo pipefail

cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-/var/backups/ascendplatform}"
MAX_AGE_HOURS="${BACKUP_MAX_AGE_HOURS:-30}"
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -n "${BACKUP_PASSPHRASE_FILE:-}" ]; then
  BACKUP_PASSPHRASE="$(cat "$BACKUP_PASSPHRASE_FILE")"
  export BACKUP_PASSPHRASE
fi

fail() { echo "VERIFY FAILED: $*" >&2; exit 1; }

latest="$(ls -1t "$BACKUP_DIR"/ascendplatform-*.tar.gz.enc 2>/dev/null | head -1 || true)"
[ -n "$latest" ] || fail "no encrypted backup in $BACKUP_DIR"
echo "== checking $latest"

# A backup that stopped running days ago is a failure even if the old file is fine.
age_hours=$(( ( $(date +%s) - $(stat -c %Y "$latest") ) / 3600 ))
[ "$age_hours" -le "$MAX_AGE_HOURS" ] || fail "newest backup is ${age_hours}h old (limit ${MAX_AGE_HOURS}h)"

( cd "$BACKUP_DIR" && sha256sum -c "$(basename "$latest").sha256" >/dev/null ) \
  || fail "checksum mismatch"
echo "   checksum OK"

[ -n "${BACKUP_PASSPHRASE:-}" ] || fail "BACKUP_PASSPHRASE or BACKUP_PASSPHRASE_FILE is required"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/ascend-verify.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
chmod 700 "$TMP"

openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE \
  -in "$latest" -out "$TMP/archive.tar.gz" || fail "decryption failed (wrong passphrase?)"
echo "   decrypts OK"

listing="$(tar -tzf "$TMP/archive.tar.gz")" || fail "archive is not a readable tarball"
for required in db.dump artifacts sites Caddyfile; do
  echo "$listing" | grep -qE "^(\./)?${required}(/|$)" || fail "archive is missing $required"
done
echo "   archive lists db.dump, artifacts, sites, Caddyfile"

tar -xzf "$TMP/archive.tar.gz" -C "$TMP" db.dump
tables="$(docker compose exec -T db pg_restore --list < "$TMP/db.dump" | grep -c ' TABLE ' || true)"
[ "${tables:-0}" -gt 0 ] || fail "pg_restore cannot read the dump"
echo "   pg_restore reads the dump ($tables tables)"

echo "VERIFY OK: $(basename "$latest")"
