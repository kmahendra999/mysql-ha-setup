#!/usr/bin/env bash
# Use system Python site-packages only so apt Ansible + Jinja2 match.
# Fixes: "cannot import name 'environmentfilter' from 'jinja2.filters'"
# when ~/.local has a newer pip-installed Jinja2.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONNOUSERSITE=1
if [ -x "$(dirname "$0")/install-community-mysql-collection.sh" ]; then
  "$(dirname "$0")/install-community-mysql-collection.sh"
fi
exec ansible-playbook "$@"
