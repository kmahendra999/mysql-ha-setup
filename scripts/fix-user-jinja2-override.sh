#!/usr/bin/env bash
# Uninstalls pip-installed Jinja2/MarkupSafe from the user site (~/.local) so the
# system python3-jinja2 (apt) is used — fixes environmentfilter errors with apt ansible.
set -euo pipefail
echo "This removes user pip packages: Jinja2, MarkupSafe (if present)."
echo "Ubuntu ansible will then use /usr/lib/python3/dist-packages/jinja2."
if [[ "${1:-}" != "--yes" ]]; then
  read -r -p "Continue? [y/N] " ans
  case "$ans" in
    y|Y|yes|YES) ;;
    *) echo "Aborted. Non-interactive: $0 --yes"; exit 1 ;;
  esac
fi
python3 -m pip uninstall -y Jinja2 MarkupSafe || true
echo "Done. Try: ansible-playbook site.yml"
