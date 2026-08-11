# Cluster architecture overview

A short, visual guide to this **12-node** design: **three regions**, each with **one MySQL writer**, **two replicas**, and **one ProxySQL router**. Data is **asynchronous MySQL replication** with **GTID** (this is **not** Galera or InnoDB Cluster).

**Example names:** Diagrams and tables use sample hostnames (**`gmh-hyd-mysql1.ha`**, etc.) and role labels (**`appuser`**, **`monitor`**) as in the default inventory and `group_vars` — swap in your real names; see [conventions-and-placeholders.md](conventions-and-placeholders.md).

---

## 1. One picture: three regions

Each region is a **copy of the same pattern**: applications talk only to **their** router; the router sends traffic to **that region’s** MySQL servers.

```mermaid
flowchart TB
  subgraph India["Region: India (Hyd)"]
    A1[Apps / clients] --> P1[gmh-hyd-router.ha\nProxySQL :3306]
    P1 --> W1[gmh-hyd-mysql1\nwriter]
    P1 -. readers in pool .-> R12[gmh-hyd-mysql2]
    P1 -. readers in pool .-> R13[gmh-hyd-mysql3]
    R12 --> W1
    R13 --> W1
  end

  subgraph US["Region: US"]
    A2[Apps / clients] --> P2[gmh-us-router.ha\nProxySQL :3306]
    P2 --> W2[gmh-us-mysql1]
    P2 -.-> R22[gmh-us-mysql2]
    P2 -.-> R23[gmh-us-mysql3]
    R22 --> W2
    R23 --> W2
  end

  subgraph London["Region: London (FRK)"]
    A3[Apps / clients] --> P3[gmh-frk-router.ha\nProxySQL :3306]
    P3 --> W3[gmh-frk-mysql1]
    P3 -.-> R32[gmh-frk-mysql2]
    P3 -.-> R33[gmh-frk-mysql3]
    R32 --> W3
    R33 --> W3
  end
```

**Takeaway:** there is **no single global load balancer** in this design. You choose **which region’s router** the app uses (or use DNS/geo routing outside this repo).

---

## 2. What runs where (inventory)

| Region   | Role        | DNS name (`ansible_host`)   |
|----------|-------------|-----------------------------|
| India    | Writer      | `gmh-hyd-mysql1.ha`         |
| India    | Replica     | `gmh-hyd-mysql2.ha`         |
| India    | Replica     | `gmh-hyd-mysql3.ha`         |
| India    | ProxySQL    | `gmh-hyd-router.ha`         |
| US       | Writer      | `gmh-us-mysql1.ha`          |
| US       | Replica     | `gmh-us-mysql2.ha`          |
| US       | Replica     | `gmh-us-mysql3.ha`          |
| US       | ProxySQL    | `gmh-us-router.ha`         |
| London   | Writer      | `gmh-frk-mysql1.ha`         |
| London   | Replica     | `gmh-frk-mysql2.ha`         |
| London   | Replica     | `gmh-frk-mysql3.ha`         |
| London   | ProxySQL    | `gmh-frk-router.ha`         |

**Total:** 9 × MySQL + 3 × ProxySQL = **12 servers**.

All names are **DNS** (`inventory/hosts.yml`). Optional Ansible can add `/etc/hosts` entries; by default the cluster expects **working DNS** between sites.

---

## 3. Replication: two layers

### 3a. Inside each region (master → replicas)

- **`mysql2`** and **`mysql3`** replicate from **that region’s `mysql1`** (see `mysql_region_masters` in `group_vars/all.yml`).
- Replicas are **read-only** (`read_only` / `super_read_only` in the slave template).

### 3b. Between regions (writer ring)

The **three regional writers** also participate in a **circular** replication ring so the **same databases** can exist in every region (with normal **async lag** and **conflict** rules you must design for at the application level).

Configured in `group_vars/all.yml` as **`mysql_mm_upstream`**: each **regional master** replicates from one **peer** master, forming a **directed ring** (binlog flows around the cycle with async delay):

```text
  gmh-us-mysql1  ──►  gmh-frk-mysql1  ──►  gmh-hyd-mysql1  ──►  gmh-us-mysql1
       (US)             (London)             (India)
```

Exact mapping in code:

| Regional master   | Upstream (ring source)   |
|-------------------|----------------------------|
| India `hyd-mysql1`| `gmh-frk-mysql1.ha`        |
| US `us-mysql1`    | `gmh-hyd-mysql1.ha`        |
| London `frk-mysql1` | `gmh-us-mysql1.ha`       |

So **global** changes written in one region **eventually** appear in others via this ring plus **local** replication to `mysql2`/`mysql3`.

---

## 4. ProxySQL in each region

| Port | Purpose |
|------|---------|
| **3306** | **Application** MySQL protocol (what apps use; set by `proxysql_mysql_listen_port` in `group_vars/all.yml`). |
| **6032** | **Admin** interface (`admin` user — `proxysql_admin_*` in `all.yml`). Not for app traffic. |

**Hostgroups** (same idea in every region):

| Hostgroup | Role | Typical members after Ansible |
|-----------|------|-------------------------------|
| **10**    | **Writer** | Regional `mysql1` |
| **20**    | **Readers** | Regional `mysql2`, `mysql3` |

**Default app behaviour (no extra query rules):** both reads and writes go to **hostgroup 10** (the current writer). Replicas are in the pool for **monitoring** and **automated failover** (see below).

**Failover:** a **scheduler** runs **`/usr/local/bin/proxysql_local_failover.sh`** every **5 seconds** on each router. If `mysql1` is down, a replica can be promoted in **ProxySQL** and MySQL; when `mysql1` is healthy again, the script can **fail back**. Details and caveats: [proxysql-failover-and-failback.md](proxysql-failover-and-failback.md).

---

## 5. MySQL on each DB node

| Item | Notes |
|------|--------|
| **Version** | MySQL **8.0.33** (bundle in `group_vars/all.yml`). |
| **Data directory** | `mysql_datadir` (default `/data/mysql`). |
| **GTID** | Enabled for replication consistency. |
| **Auto-increment** | Offset per region (`auto_increment_offset` in `host_vars`) to reduce cross-region PK collisions. |
| **Port** | **3306** (standard MySQL). |

---

## 6. Main accounts (conceptual)

Secrets live in **`group_vars/all.yml`** (use **Ansible Vault** in production).

| Account / role | Where it matters |
|----------------|------------------|
| **`root`** | Local admin on each MySQL node; also **`root`** in ProxySQL for backends (password `mysql_root_proxysql_password`). |
| **`repl`** | Replication between servers (`repl`@`%`). |
| **`monitor`** | ProxySQL health checks + **failover script** connecting to mysqld. |
| **`appuser`** | Typical application user in ProxySQL + backends (from `mysql_app_user` / `mysql_app_password`). |
| **ProxySQL `admin`** | Only **6032** admin API on routers. |

Creating users: [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md) and [regional-users-iitbombay.md](regional-users-iitbombay.md).

---

## 7. Ansible layout (where logic lives)

| Path | What it does |
|------|----------------|
| `site.yml` | Full rollout order (hosts → MySQL → replication → ProxySQL). |
| `inventory/hosts.yml` | Groups: `mysql`, `proxysql`, `mysql_masters`, `mysql_slaves`, regions. |
| `group_vars/all.yml` | Passwords, bundle URL, **ring** (`mysql_mm_upstream`), **regional masters** (`mysql_region_masters`), ProxySQL listen port. |
| `host_vars/*.yml` | `mysql_server_id`, master/slave flag, ProxySQL per-region backends. |
| `roles/mysql_ha_common` | Install/config **mysqld**, single `mysqld.cnf.j2`. |
| `roles/mysql_ha_replication` | Repl user, `CHANGE REPLICATION SOURCE`, ring on masters. |
| `roles/proxysql_ha` | Install ProxySQL, `proxysql_cluster.sql.j2`, failover script, **cnf** + **SQLite** alignment for **3306**. |
| `roles/mysql_ha_root` | Root password, `root`@router hosts for ProxySQL. |

Typical commands:

```bash
# Full site (example)
PYTHONNOUSERSITE=1 ansible-playbook site.yml

# Only ProxySQL routers
PYTHONNOUSERSITE=1 ansible-playbook site.yml --tags proxysql
```

---

## 8. Design choices in one glance

| Topic | This cluster |
|--------|----------------|
| **High availability inside a region** | **Async replication** + **ProxySQL** moving the writer to a replica if `mysql1` fails. |
| **Multi-region data** | **Ring** between the three **writers** + local replicas; **not** synchronous multi-master. |
| **Split brain** | Possible if networks partition; needs operational runbooks. |
| **Schema / user DDL** | Usually replicated; **regional-only** users may need **`sql_log_bin = 0`** (see regional user doc). |
| **Galera** | **Not used.** |

---

## 9. Related documentation

| Document | Content |
|----------|---------|
| [conventions-and-placeholders.md](conventions-and-placeholders.md) | Example vs real usernames, passwords, DB names, hostnames |
| [greenfield-new-cluster.md](greenfield-new-cluster.md) | New 12-node install from scratch |
| [architecture-overview.md](architecture-overview.md) | This page — big picture |
| [proxysql-failover-and-failback.md](proxysql-failover-and-failback.md) | Failover script, promotion, failback |
| [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md) | Global users + ProxySQL |
| [regional-users-iitbombay.md](regional-users-iitbombay.md) | Region-scoped users |
| [README.md](../README.md) | 16-step mapping, prerequisites, layout |

---

## 10. Glossary

| Term | Meaning here |
|------|----------------|
| **Region** | India, US, or London — isolated set of router + 3 DBs. |
| **Writer / master** | In normal state, regional **`mysql1`**; after failover, whichever host is ProxySQL **HG 10**. |
| **Replica / slave** | **`mysql2`**, **`mysql3`** — apply binlog from **that region’s** writer. |
| **Ring** | The three **regional writers** replicate from each other in a cycle. |
| **HG 10 / HG 20** | ProxySQL **writer** vs **reader** hostgroups. |
