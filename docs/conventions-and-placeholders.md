# Documentation conventions (examples vs real config)

Everything under **`docs/`** that looks like a **hostname**, **username**, **password**, or **database name** is meant as an **example** so procedures are easy to follow. **Replace** these with your own values in real environments.

---

## 1. Example hostnames (inventory)

We assume DNS names shaped like:

| Pattern | Meaning in docs |
|---------|------------------|
| `gmh-hyd-mysql1.ha`, `gmh-hyd-mysql2.ha`, `gmh-hyd-mysql3.ha` | India region MySQL nodes |
| `gmh-hyd-router.ha` | India ProxySQL router |
| `gmh-us-mysql*.ha`, `gmh-us-router.ha` | US region |
| `gmh-frk-mysql*.ha`, `gmh-frk-router.ha` | London (Frankfurt) region |

**Real setup:** set **`ansible_host`** (and related **`host_vars`**) in **`inventory/hosts.yml`** to **your** FQDNs or resolvable names. The playbooks do not require the `gmh-*` prefix.

---

## 2. Accounts defined in Ansible (`group_vars/all.yml`)

These are **real** variable names in the repo; **values** are yours to choose (prefer **Ansible Vault** in production):

| Variable(s) | Typical purpose |
|-------------|-----------------|
| `mysql_root_password` | `root`@`localhost` on each mysqld |
| `mysql_app_user` / `mysql_app_password` | Application user (sample value in examples: **`appuser`**) |
| `mysql_repl_user` / `mysql_repl_password` | Replication (`repl` in examples) |
| `mysql_monitor_user` / `mysql_monitor_password` | ProxySQL monitoring + failover script |
| `mysql_root_proxysql_password` | `root` through ProxySQL to backends |
| `proxysql_admin_user` / `proxysql_admin_password` | ProxySQL admin port **6032** (sample **`admin`/`admin`** in a fresh `all.yml.example` — **change** this) |

Docs may say **`appuser`** or **`monitor`** as the **default example username** that matches **`mysql_app_user`** / **`mysql_monitor_user`** when you have not customized them.

---

## 3. Tutorial-only placeholders (not in `all.yml` unless you add them)

Used in specific guides; **invented** for clarity:

| Name | Used in | Meaning |
|------|---------|---------|
| **`new_user`** | [create-mysql-user-via-proxysql.md](create-mysql-user-via-proxysql.md) | Generic new login |
| **`PASW0RD`** | Same | Generic example password (intentionally silly — **do not use in production**) |
| **`your_app_db`** | Same | Placeholder database for `GRANT` examples |
| **`user_hyd`**, **`user_frk`**, **`user_us`** | [regional-users-iitbombay.md](regional-users-iitbombay.md) | Example **region-scoped** MySQL logins |
| **`user_hyd_PasSW0rD`**, **`user_f_PasSW0rD`**, **`user_us_PasSW0rD`** | Same | Example passwords for those users |
| **`IITBOMBAY`** | Same | Example **database** name (mixed case — quoted as `` `IITBOMBAY` `` in SQL) |
| **`superuser`** | Older operator notes / chats | Example power-user; not shipped by default in the templates |

**Rule:** whenever you see these in **`docs/`**, substitute **your** usernames, **strong** passwords, and **your** database names.

---

## 4. ProxySQL / MySQL ports in examples

| Port | Role |
|------|------|
| **3306** | App traffic to ProxySQL (`proxysql_mysql_listen_port` in `all.yml`) and native MySQL on DB nodes |
| **6032** | ProxySQL **admin** (not for applications) |

---

## 5. File paths and tags

Examples use this repo’s layout: **`roles/`**, **`inventory/hosts.yml`**, **`site.yml`**, tags like **`proxysql`**, **`replication`**. Paths are relative to the **`mysql-ha-ansible`** project root unless stated otherwise.

---

## 6. Quick “what is fictional?” checklist

- **Fictional / replace:** `new_user`, `PASW0RD`, `user_hyd*`, `IITBOMBAY`, `your_app_db`, any `gmh-*` name if your DNS differs.  
- **Real keys (you set values):** everything under **`group_vars/all.yml`**.  
- **Mixed:** **`appuser`** — often the literal value of **`mysql_app_user`** in examples, but you may rename it in YAML.

---

## Related

- [greenfield-new-cluster.md](greenfield-new-cluster.md) — where to set real inventory and secrets for a new cluster  
- [architecture-overview.md](architecture-overview.md) — topology overview  
