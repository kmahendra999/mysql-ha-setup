# Regional-only MySQL users (`IITBOMBAY`)

**Documentation assumptions:** **`IITBOMBAY`**, **`user_hyd`**, **`user_frk`**, **`user_us`**, and the example passwords in this page are **illustrative** — use your real database name and credentials. Hostnames like **`gmh-hyd-router.ha`** match the sample inventory; yours may differ. See [conventions-and-placeholders.md](conventions-and-placeholders.md).

Use this when the **same** database (here **`IITBOMBAY`**) is replicated to every region, but you want **separate logins per region**:

| Username   | Password            | May use                         |
|------------|---------------------|---------------------------------|
| `user_hyd` | `user_hyd_PasSW0rD` | **Hyd** router + **Hyd** MySQL only |
| `user_frk` | `user_f_PasSW0rD`   | **Frankfurt** router + **Frankfurt** MySQL only |
| `user_us`  | `user_us_PasSW0rD`  | **US** router + **US** MySQL only |

**Idea:** each account exists **only** on that region’s **three MySQL nodes**, and **only** in that region’s **ProxySQL** `mysql_users`. Credentials used on another region’s router will fail (no ProxySQL user and/or no MySQL user on backends).

---

## Important: replication and `CREATE USER`

Your topology uses **multi-region replication**. A normal `CREATE USER` on one master is usually **written to the binary log** and can appear on **all** regions, which **breaks** “Hyd-only” accounts.

For **regional** users, run the MySQL steps **on that region’s writer** with **binary logging turned off** for that session so the DDL **does not replicate**:

```sql
SET sql_log_bin = 0;
-- CREATE USER / GRANT here
SET sql_log_bin = 1;
```

Use **`root`** (or another account allowed to set `sql_log_bin`).

Repeat the **Hyd** block on **`gmh-hyd-mysql1.ha`**, the **US** block on **`gmh-us-mysql1.ha`**, and the **FRK** block on **`gmh-frk-mysql1.ha`** (or the current **writable** master in each region).

Confirm the database exists before granting:

```sql
SHOW DATABASES LIKE 'IITBOMBAY';
```

If you use a mixed-case name, quote it: `` `IITBOMBAY` ``.

---

## 1. India (Hyd) — `user_hyd`

**Where:** `gmh-hyd-mysql1.ha` (Hyd master), then check **`gmh-hyd-mysql2` / `gmh-hyd-mysql3`** if users do not replicate inside the region.

**Note:** Stopping binlog for `CREATE USER` means **Hyd replicas do not get the user via replication**. Create the **same** user on **Hyd master** and, if needed, run the same statements on **Hyd slaves**, **or** create only on master and use a method your team accepts for replica auth (simplest for three Hyd nodes: run the same block on **all three** Hyd servers).

### 1a. On Hyd master (`gmh-hyd-mysql1`)

```bash
sudo mysql -u root -p
```

```sql
SET sql_log_bin = 0;

CREATE USER IF NOT EXISTS 'user_hyd'@'%' IDENTIFIED WITH mysql_native_password BY 'user_hyd_PasSW0rD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, INDEX, REFERENCES
  ON `IITBOMBAY`.* TO 'user_hyd'@'%';

FLUSH PRIVILEGES;

SET sql_log_bin = 1;
```

### 1b. On Hyd replicas (`gmh-hyd-mysql2`, `gmh-hyd-mysql3`)

If `sql_log_bin = 0` was used on the master, **repeat the same** `CREATE USER` + `GRANT` + `FLUSH` on each replica (with **`sql_log_bin = 0`** there too), so ProxySQL can use any Hyd backend.

### 1c. ProxySQL — **Hyd router only** (`gmh-hyd-router`)

```bash
mysql -h 127.0.0.1 -P 6032 -u admin -p
```

```sql
INSERT INTO mysql_users (username, password, default_hostgroup)
VALUES ('user_hyd', 'user_hyd_PasSW0rD', 10);

LOAD MYSQL USERS TO RUNTIME;
SAVE MYSQL USERS TO DISK;
```

**Do not** add `user_hyd` on US or FRK routers unless you intend to allow it there.

### 1d. Test (Hyd)

```bash
mysql -h gmh-hyd-router.ha -P 3306 -u user_hyd -p -e "USE \`IITBOMBAY\`; SELECT 1"
```

---

## 2. Frankfurt — `user_frk`

**Where:** `gmh-frk-mysql1.ha` (+ `gmh-frk-mysql2`, `gmh-frk-mysql3` if needed, same as Hyd).

### 2a. MySQL (FRK master, `sql_log_bin = 0`)

```sql
SET sql_log_bin = 0;

CREATE USER IF NOT EXISTS 'user_frk'@'%' IDENTIFIED WITH mysql_native_password BY 'user_f_PasSW0rD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, INDEX, REFERENCES
  ON `IITBOMBAY`.* TO 'user_frk'@'%';

FLUSH PRIVILEGES;

SET sql_log_bin = 1;
```

Repeat on FRK **mysql2** and **mysql3** if replicas did not receive the account.

### 2b. ProxySQL — **FRK router only** (`gmh-frk-router`)

```sql
INSERT INTO mysql_users (username, password, default_hostgroup)
VALUES ('user_frk', 'user_f_PasSW0rD', 10);

LOAD MYSQL USERS TO RUNTIME;
SAVE MYSQL USERS TO DISK;
```

### 2c. Test

```bash
mysql -h gmh-frk-router.ha -P 3306 -u user_frk -p -e "USE \`IITBOMBAY\`; SELECT 1"
```

---

## 3. US — `user_us`

**Where:** `gmh-us-mysql1.ha` (+ `gmh-us-mysql2`, `gmh-us-mysql3` if needed).

### 3a. MySQL (US master, `sql_log_bin = 0`)

```sql
SET sql_log_bin = 0;

CREATE USER IF NOT EXISTS 'user_us'@'%' IDENTIFIED WITH mysql_native_password BY 'user_us_PasSW0rD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, INDEX, REFERENCES
  ON `IITBOMBAY`.* TO 'user_us'@'%';

FLUSH PRIVILEGES;

SET sql_log_bin = 1;
```

Repeat on US **mysql2** and **mysql3** if needed.

### 3b. ProxySQL — **US router only** (`gmh-us-router`)

```sql
INSERT INTO mysql_users (username, password, default_hostgroup)
VALUES ('user_us', 'user_us_PasSW0rD', 10);

LOAD MYSQL USERS TO RUNTIME;
SAVE MYSQL USERS TO DISK;
```

### 3c. Test

```bash
mysql -h gmh-us-router.ha -P 3306 -u user_us -p -e "USE \`IITBOMBAY\`; SELECT 1"
```

---

## 4. What “region only” means in practice

| Check | Result |
|--------|--------|
| `user_hyd` on **`gmh-us-router.ha`** | Should **fail** (no `mysql_users` row, or backend rejects). |
| `user_hyd` on **`gmh-frk-router.ha`** | Should **fail**. |
| Direct `mysql -h gmh-us-mysql1 … -u user_hyd` | Should **fail** if `user_hyd` was never created on US MySQL. |

Tighten further with **firewall rules** so application subnets only reach **their** regional router or DB VLAN.

---

## 5. Grants: adjust to least privilege

The example grants are typical for an app owning **`IITBOMBAY`**. If the app is read-only, drop `INSERT`, `UPDATE`, `DELETE`, DDL, etc.

---

## 6. Ansible note

`proxysql_cluster.sql.j2` uses `DELETE FROM mysql_users WHERE username IN ('appuser','root');` and re-inserts those users. It does **not** know about `user_hyd` / `user_frk` / `user_us`. Re-running **`--tags proxysql`** will **not** remove these users unless you extend that `DELETE` list. To manage regional users in Git, add them to the template (or a separate SQL snippet) in a way that matches your security model.

---

## 7. Quick checklist

- [ ] `IITBOMBAY` exists on all regions (replication OK).  
- [ ] `user_hyd` created on **Hyd** MySQL nodes only (`sql_log_bin = 0` on master; replicas handled as above).  
- [ ] `user_frk` created on **FRK** MySQL nodes only.  
- [ ] `user_us` created on **US** MySQL nodes only.  
- [ ] `mysql_users` on **hyd / frk / us** routers respectively, with matching passwords.  
- [ ] Negative test: wrong region + wrong user fails.  

---

## Related

- General user creation (global): [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md)
