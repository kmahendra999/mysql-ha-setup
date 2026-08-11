#!/usr/bin/env bash
# Ensures community.mysql is under ./collections/ansible_collections/ (no ansible-galaxy / OpenSSL required).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COL_ROOT="$ROOT/collections/ansible_collections/community/mysql"
MARKER="$COL_ROOT/MANIFEST.json"
VER="${COMMUNITY_MYSQL_COLLECTION_VER:-3.10.0}"
URL="https://galaxy.ansible.com/api/v3/plugin/ansible/content/published/collections/artifacts/community-mysql-${VER}.tar.gz"

if [ -f "$MARKER" ]; then
  exit 0
fi

echo "Installing community.mysql collection ${VER} into ${COL_ROOT} (offline-friendly curl)..."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$URL" -o "$TMP/cm.tar.gz"
mkdir -p "$COL_ROOT"
tar -xzf "$TMP/cm.tar.gz" -C "$COL_ROOT"
echo "Done. community.mysql is ready."
