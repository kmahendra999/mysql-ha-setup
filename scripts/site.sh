#!/usr/bin/env bash
# Run site.yml with system site-packages only (avoids ~/.local Jinja2 breaking apt Ansible).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$SCRIPT_DIR/run-playbook.sh" site.yml "$@"
