#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${HISAAB_ROOT:?}" "${BACKUP_REMOTE:?Use a dedicated off-site prefix}"
cd -- "$HISAAB_ROOT"
python_bin="${HISAAB_PYTHON:-$HISAAB_ROOT/.venv/bin/python}"
tmp=$(mktemp -d)
trap 'rm -f -- "$tmp/backup.enc"; rmdir -- "$tmp"' EXIT
case "${1:-}" in
  backup)
    exec 9>/var/lock/hisaab-backup.lock
    flock -n 9 || { echo 'Another backup is running' >&2; exit 1; }
    object="${BACKUP_REMOTE%/}/hisaab-$(date -u +%Y%m%dT%H%M%SZ).enc"
    "$python_bin" scripts/backup.py create --output "$tmp/backup.enc" >/dev/null
    rclone copyto --immutable "$tmp/backup.enc" "$object"
    hash=$(sha256sum "$tmp/backup.enc" | cut -d' ' -f1)
    uploaded=$(rclone cat "$object" | sha256sum | cut -d' ' -f1)
    [[ "$hash" == "$uploaded" ]]
    printf 'Uploaded and verified %s SHA256 %s\n' "$object" "$hash"
    ;;
  drill)
    name="${2:?Supply the encrypted object filename from the backup log}"
    [[ "$name" =~ ^hisaab-[0-9]{8}T[0-9]{6}Z\.enc$ ]] || exit 2
    rclone copyto "${BACKUP_REMOTE%/}/$name" "$tmp/backup.enc"
    "$python_bin" scripts/backup.py verify-restore "$tmp/backup.enc" --database "hisaab_restore_$(date -u +%Y%m%d_%H%M%S)_$$"
    ;;
  *) echo 'Usage: offsite.sh backup | drill OBJECT_FILENAME' >&2; exit 2 ;;
esac
