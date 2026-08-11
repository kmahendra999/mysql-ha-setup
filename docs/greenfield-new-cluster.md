# Greenfield: new 12-node cluster from scratch

Step-by-step checklist to deploy **MySQL 8.0 + replication + ProxySQL** on **twelve new Ubuntu servers** using this repository. For how the cluster fits together, read [architecture-overview.md](architecture-overview.md) first.

**Naming:** This guide uses the sample **`gmh-*`** hostnames from `inventory/hosts.yml`; replace with your DNS names everywhere (inventory, `host_vars`, `mysql_region_masters`, `mysql_mm_upstream`). Password and account **keys** are in **`group_vars/all.yml`** — see [conventions-and-placeholders.md](conventions-and-placeholders.md).

---

## What you are building

| Count | Role |
|------:|------|
| 9 | MySQL (`mysql1` writer + `mysql2`/`mysql3` replicas × 3 regions) |
| 3 | ProxySQL routers (one per region) |

**Total: 12 nodes.** Names in the sample inventory look like `gmh-hyd-mysql1.ha`, `gmh-hyd-router.ha`, etc. You may use **your own DNS names** as long as you set them **consistently** everywhere (inventory, `host_vars`, `group_vars`).

---

## Phase A — Prepare the machines

1. **OS:** **Ubuntu 22.04** on all 12 hosts (matches the MySQL bundle and ProxySQL apt repo in this repo).

2. **Resources (typical):**
   - Enough disk for **`mysql_datadir`** (default **`/data/mysql`** in `group_vars/all.yml`). Create/mount **`/data`** before install if you use that path.
   - RAM/CPU per your workload.

3. **Network / DNS:**
   - Every node must resolve **every other cluster hostname** (`ansible_host` values) unless you enable Ansible-managed **`/etc/hosts`** (see `cluster_manage_etc_hosts_block` in `group_vars/all.yml`).
   - Firewalls must allow:
     - **MySQL 3306** between DB nodes and from **routers → DBs**.
     - **ProxySQL 3306** (app) and **6032** (admin) as you require.

4. **SSH:** Control node can SSH to all 12 hosts as a user with **`sudo`** (password or key per your standard). Optional: set `ansible_user` in `inventory/hosts.yml`.

---

## Phase B — Control node (Ansible)

1. Install **Ansible** (2.12+ recommended), e.g. on Ubuntu 22.04: `sudo apt install ansible`.

2. Clone or copy this **`mysql-ha-ansible`** tree onto the control node.

3. Install **`community.mysql`** (required for `mysql_query`):

   ```bash
   cd mysql-ha-ansible
   chmod +x scripts/install-community-mysql-collection.sh
   ./scripts/install-community-mysql-collection.sh
   ```

   Or: `ansible-galaxy collection install -r collections/requirements.yml -p collections` if Galaxy works.

4. Avoid pip Jinja2 shadowing system Ansible (see README **Prerequisites**). Prefer:

   ```bash
   export PYTHONNOUSERSITE=1
   ```

   or use **`./scripts/run-playbook.sh`**, which sets it for you.

5. **`ansible.cfg`** in the repo already sets `inventory`, `collections_paths`, and `become = true`.

---

## Phase C — Inventory and variables

### C1. `inventory/hosts.yml`

- Set each host’s **`ansible_host`** to the **FQDN** (or resolvable name) used for MySQL **`report_host`**, replication **`SOURCE_HOST`**, and ProxySQL **`mysql_servers`**.
- Keep groups **`mysql`**, **`proxysql`**, **`mysql_masters`**, **`mysql_slaves`**, **`mysql_bootstrap_master`**, and the three **`region_*`** groups consistent with your layout.
- **`mysql_bootstrap_master`:** should contain **one** host — the regional master used for the **initial mysqldump** in step 6 (sample: **`master_india`** → `gmh-hyd-mysql1.ha`).

### C2. `host_vars/*.yml` (nine MySQL + three ProxySQL files)

**Every MySQL host must have:**

- **`mysql_server_id`** — **unique integer** across all nine servers (sample uses **101–109**).
- **`mysql_is_master: true`** only on the three **regional writers** (`mysql1` per region).
- **`mysql_region`:** `india` / `us` / `london` (must match keys used in `group_vars/all.yml`).

**Every ProxySQL host must have** (see sample `host_vars/proxysql_*.yml`):

- **`proxysql_region`**
- **`proxysql_original_master_hostname`** and **`proxysql_mysql_master`** (usually the same as regional `mysql1`)
- **`proxysql_mysql_slaves`** — list of the two replica hostnames in that region

### C3. `group_vars/all.yml`

- **`mysql_root_password`**, **`mysql_repl_password`**, **`mysql_app_*`**, **`mysql_monitor_*`**, **`proxysql_admin_*`**, **`mysql_root_proxysql_password`** — use strong values; prefer **[Ansible Vault](https://docs.ansible.com/ansible/latest/vault_guide/index.html)** in production.
- **`proxysql_mysql_listen_port`:** default **3306** (app port on routers).
- **`mysql_region_masters`:** map each region name to that region’s **`mysql1`** DNS name.
- **`mysql_mm_upstream`:** map each **`inventory_hostname`** of the three masters to the **upstream** peer for the **ring** (must match **your** three writer hostnames).
- **`mysql_allow_seed_restore`:** leave **`false`** in the file for day-to-day runs. **Greenfield** forces it to **`true`** via **`scripts/greenfield.sh`** (see below).

### C4. MySQL 8.0.33 bundle

- URL and filename are in **`group_vars/all.yml`** (`mysql_bundle_url`, etc.).
- Either place the **`.tar`** under **`files/`** on the control node (see `mysql_bundle_local_path`) **or** let the role download it (needs outbound HTTPS from targets or controller, depending on role behavior).

---

## Phase D — First full install (greenfield)

This runs **`site.yml`** with **`mysql_allow_seed_restore=true`**, which:

1. Hosts / hostnames (`--tags hosts` as part of full run).
2. Installs and configures **MySQL** on all nine DB nodes.
3. **Step 6 — seed:** **`mysqldump`** from **`mysql_bootstrap_master`**, then restore that dump on **every** MySQL node (destructive if data already exists).
4. Configures **replication** (regional slaves + master ring) and **`monitor`** user (with privileges needed for failover).
5. Installs **ProxySQL** on three routers, applies **`mysql_servers`**, users, listen port, scheduler, failover script.

**Command:**

```bash
cd mysql-ha-ansible
chmod +x scripts/greenfield.sh scripts/run-playbook.sh
./scripts/greenfield.sh
```

Equivalent:

```bash
cd mysql-ha-ansible
PYTHONNOUSERSITE=1 ansible-playbook site.yml -e mysql_allow_seed_restore=true
```

**After a successful greenfield**, set **`mysql_allow_seed_restore: false`** in **`group_vars/all.yml`** (or never pass `-e mysql_allow_seed_restore=true` again) so later runs do **not** re-dump and wipe divergent data by accident.

---

## Phase E — Verify

1. **Automated:**

   ```bash
   cd mysql-ha-ansible
   PYTHONNOUSERSITE=1 ansible-playbook verify_cluster.yml
   ```

   Checks replica **IO/SQL** threads, binary log on masters, and ProxySQL **runtime_mysql_servers** not **OFFLINE_HARD**.

2. **Manual (example):** from a client, via **regional router** on **`proxysql_mysql_listen_port`** (default **3306**):

   ```bash
   mysql -h <router-dns> -P 3306 -u root -p -e "SELECT @@hostname;"
   ```

   Use **`mysql_root_proxysql_password`** for **`root`** through ProxySQL.

3. **Current writer per router:**

   ```bash
   mysql -h 127.0.0.1 -P 6032 -u admin -p -e "SELECT hostname, hostgroup_id FROM mysql_servers WHERE hostgroup_id = 10;"
   ```

---

## Phase F — Ongoing changes (not greenfield)

After the cluster exists, use **`site.yml` without** seed unless you intentionally re-bootstrap:

```bash
./scripts/run-playbook.sh site.yml
```

**Tagged slices:**

| Tags | Use |
|------|-----|
| `hosts` | Hostname / optional `/etc/hosts` |
| `mysql` | MySQL install/config + root |
| `mysql_seed` | Dump + restore only (dangerous on live data) |
| `replication` | Replication + monitor user |
| `proxysql` | ProxySQL only |

Example: `PYTHONNOUSERSITE=1 ansible-playbook site.yml --tags proxysql`

---

## When **not** to use greenfield

- **Production** with existing data you must keep — greenfield step 6 **reloads** the same dump on all nodes; coordinate backups and downtime.
- **Partial** refresh — use specific **tags** instead of full greenfield.
- Nodes that **already had MySQL data paths** populated differently — align `mysql_datadir` and uninstall/purge first if you need a truly clean install (`uninstall.yml`; optional `cluster_purge_data=true` — **irreversible**).

---

## Troubleshooting pointers

| Symptom | See |
|---------|-----|
| Jinja2 / `environmentfilter` | [README.md](../README.md) Prerequisites |
| Duplicate `server_id` | Unique **`mysql_server_id`** in every `host_vars` MySQL file |
| ProxySQL listens on 6033 not 3306 | [proxysql-failover-and-failback.md](proxysql-failover-and-failback.md) §10, `proxysql` role + `/etc/proxysql.cnf` |
| Failover `Access denied` for `monitor` | [proxysql-failover-and-failback.md](proxysql-failover-and-failback.md) §4 item 6 — **`REPLICATION_SLAVE_ADMIN`**, **`SYSTEM_VARIABLES_ADMIN`**, **`RELOAD`** |
| New users | [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md) |

---

## Quick checklist (printable)

- [ ] 12 × Ubuntu 22.04, DNS/SSH/firewall OK  
- [ ] Control node: Ansible + `community.mysql` + `PYTHONNOUSERSITE` habit  
- [ ] `inventory/hosts.yml` + `mysql_bootstrap_master` correct  
- [ ] All `host_vars`: unique `mysql_server_id`, master/slave flags, ProxySQL backends  
- [ ] `group_vars/all.yml`: passwords (vault), `mysql_region_masters`, `mysql_mm_upstream`, bundle path  
- [ ] MySQL bundle available under `files/` or downloadable  
- [ ] Run `./scripts/greenfield.sh`  
- [ ] Set `mysql_allow_seed_restore: false` after success  
- [ ] Run `verify_cluster.yml` + app smoke test via router **:3306**

---

## Related docs

- [conventions-and-placeholders.md](conventions-and-placeholders.md) — example hostnames vs your DNS; `group_vars` secrets  
- [architecture-overview.md](architecture-overview.md) — topology and ports  
- [README.md](../README.md) — 16-step mapping, uninstall, ring diagram  
- [proxysql-failover-and-failback.md](proxysql-failover-and-failback.md) — failover behaviour  
