#!/usr/bin/env python3
"""Offline check for roles/etc_hosts_cluster/templates/cluster_host_ip.j2 (no Ansible required)."""
import re
from pathlib import Path

import jinja2

ROLE_TEMPLATES = Path(__file__).resolve().parent.parent / "roles" / "etc_hosts_cluster" / "templates"
env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE_TEMPLATES)))


def test_match(value, pattern, **_kwargs) -> bool:
    """Mimic Ansible's `match` test (regex anchored at start of string)."""
    if value is None:
        return False
    return re.match(pattern, str(value)) is not None


env.tests["match"] = test_match
tpl = env.get_template("cluster_host_ip.j2")


def render(h: dict) -> str:
    return tpl.render(h=h).strip()


def main() -> None:
    # Tailscale / default route skew: prefer LAN 192.168.x over 100.x
    h1 = {
        "ansible_all_ipv4_addresses": ["127.0.0.1", "192.168.1.11", "100.91.1.1"],
        "ansible_default_ipv4": {"address": "100.91.1.1"},
    }
    assert render(h1) == "192.168.1.11", render(h1)

    # Explicit override
    h2 = {"cluster_host_ipv4": " 192.168.1.99 ", "ansible_all_ipv4_addresses": []}
    assert render(h2) == "192.168.1.99", render(h2)

    # Default IPv4 is among LAN candidates: keep it
    h3 = {
        "ansible_all_ipv4_addresses": ["192.168.1.21", "192.168.1.22"],
        "ansible_default_ipv4": {"address": "192.168.1.22"},
    }
    assert render(h3) == "192.168.1.22", render(h3)

    # Docker + LAN: ignore 172.17
    h4 = {
        "ansible_all_ipv4_addresses": ["127.0.0.1", "172.17.0.1", "192.168.1.31"],
        "ansible_default_ipv4": {"address": "192.168.1.31"},
    }
    assert render(h4) == "192.168.1.31", render(h4)

    print("cluster_host_ip.j2: OK")


if __name__ == "__main__":
    main()
