#!/usr/bin/env bash
# Full greenfield: steps 1-15 in site.yml order, including step 6 (mysqldump master.india -> all MySQL nodes).
# Destructive on DB nodes if data already exists. After success, set mysql_allow_seed_restore back to false in group_vars.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONNOUSERSITE=1
if [ -x "$(dirname "$0")/install-community-mysql-collection.sh" ]; then
  "$(dirname "$0")/install-community-mysql-collection.sh"
fi
exec ansible-playbook site.yml -e mysql_allow_seed_restore=true "$@"
