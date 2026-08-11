# Create a new database user (any host, ProxySQL + MySQL)

**Documentation assumptions:** Names like **`new_user`**, **`PASW0RD`**, and **`your_app_db`** are **examples only**. **`appuser`** usually matches **`mysql_app_user`** in `group_vars/all.yml` if you kept the default. See [conventions-and-placeholders.md](conventions-and-placeholders.md) for the full list.

**See also:** [Regional-only users (`IITBOMBAY`)](regional-users-iitbombay.md) — separate logins per region (Hyd / US / FRK).

This guide adds a MySQL user that can connect:

- Through **each regional ProxySQL router** (recommended for apps), and  
- **Directly to MySQL** on the DB nodes (if you open the network and use `%`).

Example placeholders (replace everywhere):

| Placeholder   | Example value |
|---------------|---------------|
| `new_user`    | Your login name |
| `PASW0RD`     | Your password   |

---

## 1. Understand the layout

| Region | ProxySQL router (app port **3306**) | MySQL backends (port **3306**) |
|--------|-------------------------------------|--------------------------------|
| India  | `gmh-hyd-router.ha`                 | `gmh-hyd-mysql1/2/3.ha`        |
| US     | `gmh-us-router.ha`                  | `gmh-us-mysql1/2/3.ha`         |
| London | `gmh-frk-router.ha`                 | `gmh-frk-mysql1/2/3.ha`        |

- **ProxySQL** keeps its own user list (`mysql_users`). It does **not** copy between routers.  
- **MySQL** accounts live on each `mysqld`. With healthy **replication**, you can create the user **once** on one **writable master** and let DDL replicate; if unsure, repeat on **each regional master**.

---

## 2. Create the user on MySQL (backends)

Use **`mysql_native_password`** so ProxySQL and older clients work reliably on MySQL 8.

### 2a. One-time on a single master (if replication covers all nodes)

SSH to **one** regional master (e.g. India writer `gmh-hyd-mysql1.ha`):

```bash
sudo mysql -u root -p
```

```sql
-- Any client IP (and ProxySQL, which connects from the router IP)
CREATE USER IF NOT EXISTS 'new_user'@'%' IDENTIFIED WITH mysql_native_password BY 'PASW0RD';

-- Example: one application database (change db name)
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, INDEX, REFERENCES
  ON your_app_db.* TO 'new_user'@'%';

-- Or full admin-style access (use only if you really need it)
-- GRANT ALL PRIVILEGES ON *.* TO 'new_user'@'%' WITH GRANT OPTION;

FLUSH PRIVILEGES;
```

Verify replication applied the user on other nodes (optional):

```sql
SELECT user, host, plugin FROM mysql.user WHERE user = 'new_user';
```

Run that on **another region’s master** or a **slave**; you should see `'new_user'@'%'`.

### 2b. If replication did not create the user everywhere

Repeat **the same** `CREATE USER` + `GRANT` on:

- `gmh-us-mysql1.ha` (US master), and  
- `gmh-frk-mysql1.ha` (London master),

then confirm on their replicas.

### 2c. Direct connections from “anywhere”

For TCP connections to MySQL (not via ProxySQL), you also need:

- `bind_address` on each DB node allowing remote TCP (if not already), and  
- **Firewall / security groups** allowing **3306** from the networks that should reach the servers.

ProxySQL path only requires the router’s **3306** to be reachable from clients.

---

## 3. Add the user to ProxySQL on **all three** routers

The password here must **match** MySQL exactly.

On **each** of: `gmh-hyd-router`, `gmh-us-router`, `gmh-frk-router`:

```bash
mysql -h 127.0.0.1 -P 6032 -u admin -p
```

(`admin` password is `proxysql_admin_password` in `group_vars/all.yml`.)

```sql
-- Writer hostgroup in this repo is 10 (same as appuser)
INSERT INTO mysql_users (username, password, default_hostgroup)
VALUES ('new_user', 'PASW0RD', 10);

LOAD MYSQL USERS TO RUNTIME;
SAVE MYSQL USERS TO DISK;
```

Check:

```sql
SELECT username, default_hostgroup FROM mysql_users WHERE username = 'new_user';
```

---

## 4. Smoke tests

**Through ProxySQL (from router or your laptop):**

```bash
mysql -h gmh-hyd-router.ha -P 3306 -u new_user -p -e "SELECT 1"
```

Repeat with `gmh-us-router.ha` and `gmh-frk-router.ha`.

**Direct to a DB node (optional):**

```bash
mysql -h gmh-hyd-mysql1.ha -P 3306 -u new_user -p -e "SELECT 1"
```

---

## 5. Optional: persist in Ansible

Today `roles/proxysql_ha/templates/proxysql_cluster.sql.j2` only seeds **`appuser`** and **`root`** into `mysql_users`. If you re-run `--tags proxysql` as-is, it may **remove** other users from that table (see `DELETE FROM mysql_users WHERE username IN (...)`).

To keep `new_user` under Ansible control, extend the template (or add extra SQL) so `new_user` is included in the same `DELETE`/`INSERT` pattern, or stop using a broad `DELETE` and manage rows explicitly.

---

## 6. Read vs write routing (current behaviour)

With the default playbook, **reads and writes** both use **default_hostgroup 10** (the **regional master**). Replicas in hostgroup **20** are not used for normal `SELECT`s unless you add **query rules** later.

---

## Checklist summary

1. [ ] `CREATE USER 'new_user'@'%'` + `GRANT` on MySQL (once or per region).  
2. [ ] Same password string in **`mysql_users`** on **hyd, us, and frk** routers.  
3. [ ] `LOAD MYSQL USERS TO RUNTIME` + `SAVE MYSQL USERS TO DISK` on **each** router.  
4. [ ] Test `mysql -h <router> -P 3306 -u new_user -p`.  
5. [ ] For direct MySQL access: firewall + `bind_address` as needed.
