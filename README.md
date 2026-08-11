# Ansible: 3-region MySQL replication + ProxySQL (no Galera)

This playbook automates your **12-server** design: three regions × (writer + 2 replicas + ProxySQL); **master→slave** per region; **master↔master** ring; **ProxySQL** routing and **scheduler failover/failback**; **DNS names** (`gmh-*.ha` in `inventory/hosts.yml` as `ansible_host`); optional `/etc/hosts` IP block; **no Galera**.

### Your 16 steps ↔ this repo

| Step | Manual procedure | Ansible |
|------|------------------|---------|
| 1 | Hostname + optional `/etc/hosts` | `etc_hosts_cluster` (`--tags hosts`); **`hostnamectl`** = `ansible_host`. **`cluster_etc_hosts_self_alias`** (default **true**) adds **one** local line so each node resolves **its own** FQDN (fixes self-ping when DNS does not hairpin). Full-cluster IP block: **`cluster_manage_etc_hosts_block`**. |
| 2 | `server-id` 101…109 | `host_vars/*.yml` → `mysqld.cnf.j2` |
| 3 | MySQL 8.0.33 bundle + `systemctl` | `mysql_ha_common` (place bundle tar under `files/`, or let role download) |
| 4 | Master `mysqld.cnf` (GTID, `auto_increment_*`, `report_host`, **`slave-skip-errors = 1007,1396`**) | Same text via `mysqld.cnf.j2` when `mysql_is_master` |
| 5 | Slave `mysqld.cnf` (`read_only`, `super_read_only`, relay settings, **no** slave-skip-errors) | Same template, slave branch |
| 6 | `mysqldump --all-databases --single-transaction --master-data=2 --set-gtid-purged=ON` → restore all nodes | `mysql_ha_seed` when **`mysql_allow_seed_restore=true`** (host in group **`mysql_bootstrap_master`**, e.g. `gmh-hyd-mysql1.ha`) |
| 7 | Repl user + **`CHANGE REPLICATION SOURCE`** on **slaves** to **regional** master | `mysql_ha_replication` + **`mysql_region_masters`** (values are **`gmh-*.ha`** DNS names) |
| 8 | Master↔master ring | `mysql_mm_upstream` on the three `mysql_masters` |
| 9 | ProxySQL apt repo + install | `proxysql_ha` uses **`signed-by`** keyring (same repo as your URL; avoids deprecated `apt-key`) |
| 10 | MySQL client + **`mysql-interfaces`** → **3306** | `proxysql_mysql_listen_port: 3306` in `all.yml`; role applies `UPDATE global_variables` + restart |
| 11 | `mysql_servers` HG 10 / 20 | `host_vars/proxysql_*.yml` → `proxysql_cluster.sql.j2` |
| 12 | `appuser` | `mysql_app_user` / `mysql_app_password` in `all.yml` |
| 13 | `root` in ProxySQL | `mysql_root_proxysql_password` |
| 14 | `monitor` on backends + ProxySQL monitor vars + lag intervals | Created on DB nodes in `mysql_ha_replication`; monitor settings in SQL template |
| 15 | `/usr/local/bin/proxysql_local_failover.sh` + scheduler 5s | `proxysql_local_failover.sh.j2` (**`STOP SLAVE` / `RESET SLAVE ALL`** on promote, per your script) |
| 16 | Test `SELECT @@hostname` via ProxySQL | Manual: **`mysql -u root -p -h <proxysql-ip> -P 3306`** (applications use **3306**, not 6033) |

### Why errors can look “sudden” after a working cluster

1. **1396 on replicas** — Account DDL was binlogged on the master and replayed on replicas that already had the same users from Ansible. Mitigation: **`sql_log_bin = 0`** around that DDL in the roles. Your slave `my.cnf` has no `slave-skip-errors`; if a replica is stuck on old duplicate DDL, add **`slave-skip-errors = 1007,1396`** under `[mysqld]` on that host (or a `conf.d` snippet), restart **mysqld**, then **`START REPLICA SQL_THREAD`**.
2. **Ansible + Jinja `environmentfilter`** — See **Control node: Jinja2 / Python path** below.

## Layout

| Path | Purpose |
|------|--------|
| `inventory/hosts.yml` | Set each host’s **`ansible_host`** to its DNS name (`gmh-hyd-mysql1.ha`, …). |
| `host_vars/*.yml` | `mysql_server_id` (101–109 in the sample), `mysql_is_master`, `mysql_region`, and ProxySQL region settings. |
| `group_vars/all.yml` | Passwords, bundle URL, **`mysql_mm_upstream`**, **`mysql_region_masters`**, **`cluster_manage_etc_hosts_block`**. |
| `roles/mysql_ha_common/templates/mysqld.cnf.j2` | **Single** config file for master and slave (your steps 4–5 merged into one template). |
| `uninstall.yml` + `roles/cluster_uninstall` | Remove MySQL / ProxySQL packages and deployed files from all DB + ProxySQL hosts. |
| `scripts/greenfield.sh` | One-shot greenfield: `site.yml` with **`mysql_allow_seed_restore=true`**. |

### Operator docs (`docs/`)

| Document | Topic |
|----------|--------|
| [docs/conventions-and-placeholders.md](docs/conventions-and-placeholders.md) | **Example names** — tutorial usernames/passwords/DBs vs `group_vars` |
| [docs/greenfield-new-cluster.md](docs/greenfield-new-cluster.md) | **New 12-node install** — prerequisites, inventory, variables, `./scripts/greenfield.sh`, verify |
| [docs/architecture-overview.md](docs/architecture-overview.md) | **Start here** — 12-node layout, replication, ProxySQL, ports, glossary |
| [docs/proxysql-failover-and-failback.md](docs/proxysql-failover-and-failback.md) | Regional master failure, replica promotion, automatic failback to `mysql1`, scheduler script |
| [docs/create-mysql-user-via-proxysql.md](docs/create-mysql-user-via-proxysql.md) | New global MySQL + ProxySQL user |
| [docs/regional-users-iitbombay.md](docs/regional-users-iitbombay.md) | Region-scoped users and `IITBOMBAY` |

## Prerequisites

- Control node: Ansible 2.12+ recommended (`sudo apt install ansible` on Ubuntu 22.04 is fine).
- Targets: Ubuntu 22.04 (matches the MySQL 8.0.33 bundle and ProxySQL repo codename).
- SSH access as a user with `sudo`.

### Control node: Jinja2 / `environmentfilter` errors

If Ansible loads Jinja2 from **`~/.local/lib/python3.*/site-packages`** (from `pip install --user` / `get-pip.py`), you can get:

`cannot import name 'environmentfilter' from 'jinja2.filters'`

**Do not use `sudo pip uninstall jinja2`** — that targets the **system** Python, not `ubuntu`’s `~/.local`.

**Option A (recommended, no uninstall):** run playbooks with user site-packages disabled:

```bash
cd mysql-ha-ansible
chmod +x scripts/run-playbook.sh
./scripts/run-playbook.sh site.yml --tags mysql,replication
```

Or one-off:

```bash
PYTHONNOUSERSITE=1 ansible-playbook site.yml
```

**Option B:** remove the **user** copy of Jinja2 (run as **`ubuntu`**, not root):

```bash
python3 -m pip uninstall -y jinja2 MarkupSafe
# or: ~/.local/bin/pip uninstall -y jinja2 MarkupSafe
```

Install the **`community.mysql`** collection (required for `mysql_query`):

```bash
cd mysql-ha-ansible
chmod +x scripts/install-community-mysql-collection.sh
./scripts/install-community-mysql-collection.sh
```

This downloads the collection tarball with **`curl`** into **`collections/ansible_collections/`** (no **`ansible-galaxy`**). Use it if **`ansible-galaxy`** fails with **`X509_V_FLAG_NOTIFY_POLICY`** / OpenSSL errors on the control node.

Optional: **`ansible-galaxy collection install -r collections/requirements.yml -p collections`** when Galaxy works.

If you see **`/usr/bin/env: 'bash\r': No such file or directory`**, scripts were saved with Windows line endings — fix once:

```bash
sed -i 's/\r$//' scripts/*.sh
```

## 1) Set IPs (template placeholders)

Edit `inventory/hosts.yml` so each **`ansible_host`** is the DNS name every node uses to reach that peer (`gmh-hyd-mysql1.ha`, `gmh-us-router.ha`, …). MySQL **`report_host`**, replication **`SOURCE_HOST`**, and ProxySQL **`mysql_servers`** all use these names. The **`hosts`** tag runs `etc_hosts_cluster`: it sets **`hostnamectl`** to **`ansible_host`** and, if **`cluster_manage_etc_hosts_block: true`**, writes an IP block; with the default **`false`**, cluster connectivity is **DNS-only** (no Ansible-managed cluster lines in `/etc/hosts`).

## 2) Set passwords and options

Edit `group_vars/all.yml`. Use [ansible-vault](https://docs.ansible.com/ansible/latest/vault_guide/index.html) for production secrets.

- **`mysql_allow_seed_restore`**: keep `false` for normal runs. Set to `true` **only** for the first bootstrap when you want the same **`mysqldump`** as your procedure on the host in **`mysql_bootstrap_master`** (India writer / `gmh-hyd-mysql1.ha` in the sample inventory), then **`mysql <`** that file on **every** MySQL host. Remote path defaults to **`/tmp/dump.sql`**; the controller keeps a copy under **`files/dump.sql`**. Destructive if data already exists.

## 3) Run

**First-time / empty data (steps 1–15 including step 6 dump+restore on every MySQL node):**

```bash
./scripts/greenfield.sh
```

Equivalent:

```bash
./scripts/run-playbook.sh site.yml -e mysql_allow_seed_restore=true
```

**Ongoing** (no dump/restore; keeps existing data):

```bash
./scripts/run-playbook.sh site.yml
```

If you hit Jinja2 / `environmentfilter` errors, use `./scripts/run-playbook.sh` or `PYTHONNOUSERSITE=1 ansible-playbook site.yml` (see Prerequisites).

**Seed only** (after MySQL is up, step 6 alone):

```bash
ansible-playbook site.yml -e mysql_allow_seed_restore=true --tags mysql_seed
```

Tagged slices:

| Tags | Steps covered |
|------|----------------|
| `hosts` | Step 1 |
| `mysql` | Steps 2–5 |
| `mysql_seed` | Step 6 |
| `replication` | Steps 7–8, replication + monitor users |
| `proxysql` | Steps 9–15 |

## Uninstall MySQL and ProxySQL

Playbook **`uninstall.yml`** targets **`mysql:proxysql`**: stops services, **purges** installed packages whose names start with **`mysql`** (MySQL nodes) or **`mysql` / `proxysql`** (ProxySQL nodes), removes the ProxySQL apt list and keyring, drops Ansible-managed files (`mysqld.cnf`, `/root/.my.cnf`, ProxySQL admin creds, failover script, bundle dir under `/tmp`).

**Packages only** (default — leaves data directories for inspection):

```bash
./scripts/run-playbook.sh uninstall.yml
```

**Also delete data** (irreversible — removes **`/var/lib/mysql`** and **`/var/lib/proxysql`**):

```bash
./scripts/run-playbook.sh uninstall.yml -e cluster_purge_data=true -e cluster_uninstall_confirm=yes
```

Tune behavior in **`roles/cluster_uninstall/defaults/main.yml`** or with `-e`.

## Ring topology (master ↔ master)

Configured in `group_vars/all.yml` as `mysql_mm_upstream`:

- `gmh-hyd-mysql1.ha` ← `gmh-frk-mysql1.ha`
- `gmh-us-mysql1.ha` ← `gmh-hyd-mysql1.ha`
- `gmh-frk-mysql1.ha` ← `gmh-us-mysql1.ha`

## Customizing server IDs

The sample `host_vars` use sequential **101–109** for the nine MySQL hosts. Change any `mysql_server_id` in `host_vars` to match your standard; the **same** `mysqld.cnf.j2` is used for every node.

## Verify cluster (read-only playbook)

After deployment or any replication change:

```bash
ansible-playbook verify_cluster.yml
```

This checks **every MySQL host**: `SHOW REPLICA STATUS` (IO/SQL threads **Yes**), and **regional masters**: binary log (primary) status. On **each ProxySQL** node it reads **`runtime_mysql_servers`** and fails if any row is **OFFLINE_HARD**.

For a lighter check (installed packages + `mysql.service` only), see **`verify_mysql.yml`**.

## Manual checks (step 16)

From an app or bastion host (port comes from `proxysql_mysql_listen_port` in `group_vars/all.yml`, default **3306**):

```bash
mysql -u root -p -h <proxysql-host> -P 3306 -e "SELECT @@hostname;"
```

Use the **`mysql_root_proxysql_password`** for `root` here (same value loaded into ProxySQL `mysql_users`). The playbook creates **`root@'<router-DNS-name>'`** for each **`ansible_host`** in the **`proxysql`** group (`gmh-hyd-router.ha`, …) on every MySQL node so forwarded client connections authenticate on the backend.

After changing the listen port or ProxySQL SQL template, re-apply ProxySQL: `ansible-playbook site.yml --tags proxysql`.

Stop MySQL on the regional master and confirm traffic moves to a slave; restore the master and confirm failback (scheduler runs the script every 5 seconds).

## `Access denied for user 'root'@'localhost'` (1045) on replicas during `mysql_ha_root`

Replicas ship with **`super_read_only=ON`** in **`mysqld.cnf`**. The role now applies **`ALTER USER`** for **`root@localhost`** with the **`mysql` CLI** (after **`SET GLOBAL super_read_only=0`**) so it matches fresh Oracle-bundle installs; **`community.mysql`** alone could report **1045** on slaves while writers succeeded.

## `Access denied for user 'root'@'localhost'` (1045) on masters / stale `.my.cnf`

`mysql_query` uses **`config_file: false`** and **`mysql_root_password`** from **`group_vars`**. Ensure that password matches **`root@localhost`** on every node.

## Step 6 restore: **ERROR 3546** (`GTID_PURGED` overlaps `GTID_EXECUTED`)

Fresh servers already have **GTID mode** and a non-empty **`@@GLOBAL.GTID_EXECUTED`** before import. Replaying a dump that contains **`SET @@GLOBAL.GTID_PURGED=...`** then fails. **`mysql_ha_seed`** now runs **`STOP REPLICA`**, **`RESET REPLICA ALL`**, **`RESET BINARY LOGS AND GTIDS`** (or **`RESET MASTER`**), then **`mysql < dump`** on each node.

## Regional replica SQL thread error 1396 (ER_CANNOT_USER)

If `Replica_SQL_Running` is **No** and `Last_SQL_Errno` is **1396**, the replica is usually replaying **account DDL** that Ansible already applied locally. The playbook runs that DDL with **`SET SESSION sql_log_bin = 0`** so new runs do not binlog it on the master.

Deployed **`mysqld.cnf`** follows your samples: **masters** include **`slave-skip-errors = 1007,1396`**; **slaves** do not.

If a replica is **still stuck** on **`Last_SQL_Errno: 1396`** after re-running Ansible with **`sql_log_bin = 0`** fixes:

1. On the affected replica, add **`slave-skip-errors = 1007,1396`** to **`/etc/mysql/mysql.conf.d/mysqld.cnf`** (or an extra file under **`mysql.conf.d/`**), **restart mysqld**, then **`START REPLICA SQL_THREAD`** (or re-run **`--tags mysql,replication`** if you merge that line into the template locally).
2. When caught up, you can remove **`slave-skip-errors`** from slaves again if you prefer a strict config, or use a GTID empty transaction / resync per MySQL docs.

For a **one-off** GTID skip, see MySQL docs for an empty transaction with `SET GTID_NEXT`.

## Note on ProxySQL repository

Step 9 used deprecated `apt-key`. The role installs the same ProxySQL 2.5.x repo using **`signed-by`** and `/usr/share/keyrings/proxysql.asc`, which is the supported layout on current Ubuntu.
