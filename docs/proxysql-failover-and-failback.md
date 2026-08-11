# ProxySQL regional failover and failback

**Documentation assumptions:** **`mysql1` / `mysql2` / `mysql3`** mean the three MySQL nodes **in that region** (e.g. `gmh-hyd-mysql1.ha` …). **`monitor`** is the MySQL user from **`mysql_monitor_user`** in `group_vars/all.yml`. See [conventions-and-placeholders.md](conventions-and-placeholders.md).

This describes how **one region** behaves when the **designated MySQL master** (e.g. `mysql1`) fails and when it comes back. The logic is implemented by **`/usr/local/bin/proxysql_local_failover.sh`** on **each ProxySQL router**, invoked by the ProxySQL **scheduler** every **5 seconds** (see `proxysql_cluster.sql.j2`).

---

## 1. Names used in this repo

Per region, Ansible sets (in `host_vars/proxysql_*.yml`):

| Region   | Designated master (`proxysql_mysql_master`) | Replicas (`proxysql_mysql_slaves`) | `proxysql_original_master_hostname` |
|----------|---------------------------------------------|--------------------------------------|-------------------------------------|
| India    | `gmh-hyd-mysql1.ha`                         | `gmh-hyd-mysql2.ha`, `gmh-hyd-mysql3.ha` | Same as master (`mysql1`)      |
| US       | `gmh-us-mysql1.ha`                          | `gmh-us-mysql2.ha`, `gmh-us-mysql3.ha`   | Same as master                 |
| London   | `gmh-frk-mysql1.ha`                         | `gmh-frk-mysql2.ha`, `gmh-frk-mysql3.ha` | Same as master                 |

In **ProxySQL**:

- **Hostgroup 10** = **writer** (traffic from apps using default hostgroup 10).
- **Hostgroup 20** = **readers** (replicas; in the default playbook, app traffic still goes to HG 10 only unless you add query rules).

After a normal Ansible apply, **`mysql1`** is in **HG 10**, **`mysql2`** and **`mysql3`** are in **HG 20**.

---

## 2. What happens when `mysql1` (master) fails?

1. Every **5 s**, the script on **that region’s router** checks whether it can run `SELECT 1` on the host that is still recorded as the **designated master** in HG **10** (`proxysql_mysql_master`), using the **`monitor`** user (`mysql_monitor_user` / `mysql_monitor_password` in `group_vars/all.yml`).

2. If that check **fails** (master unreachable or MySQL not accepting the check):

   - The script picks **one replica** from HG **20** that is in your configured slave list.
   - **Which replica?** It runs  
     `ORDER BY hostname LIMIT 1`  
     so it is the **lexicographically first hostname** among `mysql2` and `mysql3` — in your naming, typically **`mysql2`** is promoted before **`mysql3`** (not based on lag or priority).

3. On the chosen replica it runs (as in the script; MySQL 8 still accepts these):

   - `STOP SLAVE;`
   - `RESET SLAVE ALL;`
   - `SET GLOBAL read_only=0` (make it writable).

4. In ProxySQL it **swaps hostgroups**:

   - Old master hostname → **HG 20** (reader).
   - Promoted replica → **HG 10** (writer).

5. It runs **`LOAD MYSQL SERVERS TO RUNTIME`** and **`SAVE MYSQL SERVERS TO DISK`**.

**Net effect for applications:** they keep using the **same regional router** and **same DB user**; ProxySQL sends writes to **whichever host is HG 10**, which is now **`mysql2`** (or the first slave by name), not **`mysql1`**.

---

## 3. What happens when `mysql1` is healthy again? (Failback)

The script **automatically fail back** when **all** of this is true:

1. **`proxysql_original_master_hostname`** answers `SELECT 1` with the **monitor** user (master is “up” from the router’s network).
2. The host currently in **HG 10** in ProxySQL is **not** the original master (someone else was promoted).

Then the script:

1. Runs `SET GLOBAL read_only=0` on the **original master** (again using **monitor**).
2. Moves the **current** writer (e.g. `mysql2`) from HG **10** → HG **20**.
3. Moves the **original master** (`mysql1`) from HG **20** → HG **10**.
4. **`LOAD MYSQL SERVERS TO RUNTIME`** / **`SAVE MYSQL SERVERS TO DISK`**.

You should see **`Original master is back. Performing failback.`** / **`Failback completed`** in **`/var/lib/proxysql/proxysql.log`** (or when running the script manually).

**Net effect:** applications again hit **`mysql1`** as the writer for that region **from ProxySQL’s point of view**.

---

## 4. Important limitations (operations / replication)

These are **not** fixed by the script alone:

1. **Replication topology after promotion**  
   The promoted node runs **`RESET SLAVE ALL`**. It is **no longer a replica** of the old master in MySQL’s sense. Other nodes may still be replicating from the **old** master or be in an inconsistent role. **You may need a manual plan** to `CHANGE REPLICATION SOURCE TO` / rebuild replicas so **`mysql1`**, **`mysql2`**, and **`mysql3`** match your desired topology after an incident.

2. **Failback does not re-point replication**  
   Moving hostgroups in ProxySQL does **not** automatically make **`mysql2`** a replica of **`mysql1`** again or vice versa. Treat failover/failback as **traffic routing**; **replication is a separate DBA task**.

3. **Replica choice**  
   Promotion uses **hostname order**, not **replication lag** or **data freshness**. Under load, consider whether you need a different policy (manual promotion, Orchestrator, etc.).

4. **Split-brain**  
   If **`mysql1`** is “up” but partitioned or still accepting writes while **`mysql2`** was promoted, you can have **two writers** with divergent data until you fix the database layer. The script only checks **`SELECT 1`** via **monitor**.

5. **Cross-region**  
   This script is **per region** on **that region’s router**. It does **not** move the **global** ring master; it only changes **which local node is HG 10** for that region’s ProxySQL.

6. **`monitor` user privileges (MySQL 8)**  
   Promotion uses **`STOP SLAVE` / `RESET SLAVE ALL` / `SET GLOBAL read_only`**. The **`monitor`** account needs **`REPLICATION_SLAVE_ADMIN`**, **`SYSTEM_VARIABLES_ADMIN`**, and **`RELOAD`** on `*.*` ( **`RELOAD`** is required for **`RESET SLAVE ALL`** on MySQL 8.0.x). Re-run **`--tags replication`** after role updates, or `GRANT` manually on every DB node.

---

## 5. Where to observe behavior

| What | Where |
|------|--------|
| Scheduler interval (5 s) | ProxySQL admin: `SELECT * FROM scheduler;` |
| Current HG 10 / HG 20 | `SELECT hostgroup_id, hostname, port FROM mysql_servers ORDER BY hostgroup_id, hostname;` |
| Script log messages | `sudo tail -f /var/lib/proxysql/proxysql.log` |
| Systemd | `sudo journalctl -u proxysql -f` |

On the **router**:

```bash
mysql -h 127.0.0.1 -P 6032 -u admin -p -e "SELECT hostgroup_id, hostname FROM mysql_servers ORDER BY hostgroup_id, hostname;"
```

---

## 6. Manual checks after an incident

On **MySQL** (each node, as appropriate):

```sql
SHOW REPLICA STATUS\G
SELECT @@read_only, @@super_read_only;
```

On **ProxySQL** (router):

```sql
SELECT hostgroup_id, hostname FROM mysql_servers ORDER BY hostgroup_id;
```

Confirm **one** clear **writable** source of truth for the app (HG **10**) and fix **replication** to match your runbook.

---

## 7. Manual failback (if you ever need to force routing)

Normally failback is **automatic** when **`mysql1`** passes the monitor check. If you must **only** adjust ProxySQL (not recommended without fixing MySQL roles):

- Use admin port **6032** and update **`mysql_servers`** the same way the script does (move hostnames between HG **10** and **20**), then **`LOAD MYSQL SERVERS TO RUNTIME`** / **`SAVE MYSQL SERVERS TO DISK`**.  
- Still resolve **read_only** and **replication** on the servers; otherwise data and routing can disagree.

---

## 8. Related files in this repository

| File | Role |
|------|------|
| `roles/proxysql_ha/templates/proxysql_local_failover.sh.j2` | Failover / failback shell logic |
| `roles/proxysql_ha/templates/proxysql_cluster.sql.j2` | `mysql_servers`, scheduler entry calling the script |
| `host_vars/proxysql_india.yml` (and `us` / `london`) | `proxysql_mysql_master`, `proxysql_mysql_slaves`, `proxysql_original_master_hostname` |

---

## 9. Summary table

| Event | ProxySQL HG 10 (writer) | Notes |
|--------|-------------------------|--------|
| Normal | `mysql1` | As deployed by Ansible |
| `mysql1` down | First of `mysql2`/`mysql3` by **hostname** | Script promotes replica, `RESET SLAVE ALL` on promoted node |
| `mysql1` up again & not HG 10 | Switched back to `mysql1` | Automatic failback; **verify replication** separately |

For **user** and **ProxySQL** setup, see [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md) and [regional-users-iitbombay.md](regional-users-iitbombay.md).

---

## 10. Why a correct `UPDATE` seemed to “revert” (two rows in HG 10)

The scheduler runs the failover script **every 5 seconds**. An older version of the script only treated **`mysql1`** as the writer when checking health. After **`mysql2`** was promoted, the script could still try another failover path, run **`UPDATE`s with an empty hostname**, and end up with **two servers in hostgroup 10** (e.g. **`mysql2`** and **`mysql3`**).

**While testing manual `mysql_servers` fixes**, either:

- **Pause** the scheduler:

```sql
UPDATE scheduler SET active = 0 WHERE id = 1;
LOAD SCHEDULER TO RUNTIME;
SAVE SCHEDULER TO DISK;
```

- Fix hostgroups, then set **`active = 1`** again when finished.

Or deploy the **updated** `proxysql_local_failover.sh.j2` from this repo (Ansible `proxysql` role), which:

1. Treats **whoever is in HG 10** as the live writer if **monitor** can connect — so a promoted **`mysql2`** is left alone.
2. On promotion, **moves every server out of HG 10**, then assigns **only** the chosen replica to HG 10 (avoids duplicate writers).
3. **Stops** if `STOP SLAVE` / promotion SQL fails on the target, instead of still changing ProxySQL.

**SQL hygiene:** do not break hostnames across lines inside quotes (e.g. `'gmh-hyd-` newline `mysql3.ha'` is a **different** string and will not match).

```bash
# Good: entire IN list on one line
UPDATE mysql_servers SET hostgroup_id = 20 WHERE hostname IN ('gmh-hyd-mysql1.ha','gmh-hyd-mysql3.ha');
```
