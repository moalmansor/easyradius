# EasyRADIUS architecture

Status: approved by the owner with the Phase 0 merge (31 December 2026). The contract is [specification.md](specification.md).
Section numbers are stable: [requirements-checklist.md](requirements-checklist.md) points to them (for example "A3.5").

Contents: [1 Overview](#1-overview) · [2 Installation](#2-installation-and-life-cycle) · [3 FreeRADIUS](#3-how-the-app-drives-freeradius) · [4 Brands](#4-brand-definition-format) · [5 Data model](#5-data-model-erd) · [6 API](#6-api-outline) · [7 Security](#7-security-architecture) · [8 Application features](#8-application-features) · [9 Performance](#9-performance) · [10 Tests](#10-test-strategy)

---

## 1 Overview

### 1.1 Components

```mermaid
flowchart LR
  subgraph People
    A[Admin browser or phone]
    U[User and guest devices]
  end
  R[Routers and access points]
  subgraph Server["EasyRADIUS server"]
    C[Caddy<br/>HTTPS, certificates]
    API[API and web app<br/>FastAPI]
    W[Worker<br/>background jobs]
    AG[Agent<br/>small root helper]
    FR[FreeRADIUS 3.2]
    DB[(PostgreSQL 18)]
    WB[winbind<br/>only after domain join]
  end
  D[Directory: AD, Google, Entra DS, LDAP]
  A -->|443| C
  U -->|443 login page| C
  U -.Wi-Fi.-> R
  R -->|UDP 1812/1813, TLS 2083| FR
  FR -->|disconnect, change speed| R
  C --> API
  API --> DB
  W --> DB
  FR --> DB
  API --> AG
  W --> AG
  AG -->|files, restart, updates| FR
  W -->|radclient| R
  FR --> D
  FR --> WB --> D
  W -->|sync| D
```

| Component | Choice | Why |
|---|---|---|
| RADIUS | FreeRADIUS 3.2, 3.2.11 or newer | Required by the specification. Older 3.2 releases have known security holes ([ADR 0002](decisions/0002-versions.md)). |
| Database | PostgreSQL 18 | Row-Level Security for tenants, partitions, trigram search, and a job queue without Redis. |
| Backend | Python 3.14, FastAPI, SQLAlchemy 2.1, Alembic, Pydantic | Suggested stack. OpenAPI comes for free. |
| Jobs | Procrastinate (queue inside PostgreSQL) | One service fewer to install, back up and explain. |
| Frontend | React 19, TypeScript, Vite, Tailwind 4, shadcn/ui (Radix), TanStack Query, i18next, Recharts | Suggested stack. Radix components are keyboard-accessible and support RTL. |
| Guest pages | Plain HTML rendered by the server (Jinja2), works without JavaScript | The "Sign in to network" pop-up on phones is a very limited browser ([ADR 0009](decisions/0009-guest-pages-server-rendered.md)). |
| Reverse proxy | Caddy 2.11 | Automatic Let's Encrypt, including short-lived certificates for IP addresses. |
| Icons and fonts | Lucide, IBM Plex Sans and IBM Plex Sans Arabic, all bundled | No outside requests, works on isolated networks. |

Exact versions and the security check are in [version-check.md](version-check.md).

### 1.2 Processes and system accounts

| systemd unit | Account | May do |
|---|---|---|
| `easyradius-api` | `easyradius` | Database (app role), agent socket |
| `easyradius-worker` | `easyradius` | Same, plus outgoing connections to devices, directories and message providers |
| `easyradius-agent` | `root`, sandboxed | A fixed list of actions on a local socket, see 3.6. Accepts no free-form commands |
| `freeradius` | `freerad` | Reads its own configuration; database role `er_radius`, see 7.5 |
| `caddy` | `caddy` | Ports 80 and 443 |
| `postgresql` | `postgres` | Local socket only (plus the standby server when high availability is on) |
| `winbind` | `root` | Only after joining an Active Directory domain |

All units start on boot, restart on failure and use systemd sandboxing (`ProtectSystem=strict`, `NoNewPrivileges`, `PrivateTmp`).

### 1.3 Ports

| Port | Direction | When |
|---|---|---|
| UDP 1812, 1813 | in | Always |
| TCP 443 | in | Always |
| TCP 80 | in | Redirect to HTTPS, Let's Encrypt checks |
| TCP 2083 | in | Only when a remote site is added |
| UDP 3799 or 1700 | **out** | Disconnect and speed changes. The *router* listens on this port, so the server does not open it for incoming traffic ([ADR 0011](decisions/0011-specification-findings.md)) |
| TCP 5432 | in from the second server only | High availability |
| SSH and remote-access ports already in use | in | Always kept open, see 2.5 |

### 1.4 Folder structure

```text
easyradius/
├── install.sh                    one-command installer (small; downloads a signed release)
├── docker-compose.yml            alternative install
├── LICENSE                       GPL-2.0-or-later
├── backend/
│   ├── easyradius/
│   │   ├── api/                  one module per endpoint group (section 6)
│   │   ├── core/                 settings, security, encryption, tenancy, audit, i18n
│   │   ├── domain/               users, plans, devices, vouchers, sessions, guests, certificates …
│   │   ├── radius/               the only package that knows FreeRADIUS (3.16)
│   │   │   ├── interface.py      neutral interface used by the rest of the app
│   │   │   └── fr3/              FreeRADIUS 3.2: templates, compiler, radclient, log parser
│   │   ├── directories/          active_directory, google, entra, ldap
│   │   ├── messaging/providers/  smtp, sms_*, whatsapp_*, telegram, webpush
│   │   ├── jobs/                 background jobs (8.1)
│   │   ├── guest/                guest pages, templates and texts
│   │   └── cli.py                the `easyradius` command
│   ├── agent/                    privileged helper, no third-party dependencies
│   ├── migrations/               Alembic, including the SQL functions
│   └── tests/
├── frontend/
│   ├── src/{app,features,components,lib}/
│   ├── src/locales/{en,ar}/*.json
│   └── tests/                    Vitest and Playwright
├── glossary/glossary.yaml        single glossary: term, English, Arabic, forbidden words
├── brands/<key>/                 brand.yaml, guide.en.md, guide.ar.md, logo.svg, images/
├── packaging/                    systemd units, Dockerfiles, FreeRADIUS for ARM64, bundle, release signing
├── tools/                        small checks for documents and licenses
├── tests/{radius-e2e,installer,load}/
├── docs/
└── .github/workflows/
```

### 1.5 Docker variant

`docker-compose.yml` runs `db`, `api`, `worker`, `radius` and `proxy`. The agent runs inside the `radius` container, because it only has to write files and restart FreeRADIUS there. Not available in Docker, and said so on screen: Active Directory domain join, one-click updates (use `docker compose pull`), and firewall set-up.

---

## 2 Installation and life cycle

### 2.1 Checks before anything is changed

Every check prints a plain sentence and, on a problem, what to do.

| Check | Stops? |
|---|---|
| Supported system: Ubuntu 24.04 or 26.04, Debian 12 or 13, x86-64 or ARM64 | Yes |
| 2 CPU, 2 GB memory, 20 GB disk | Warns below this; stops below 1 GB memory or 8 GB free disk |
| Internet access to the needed download servers | Yes |
| Ports 80, 443, 1812, 1813 free, and which program uses them | Yes |
| Correct date and time; turns on NTP synchronization | Fixes; stops if the clock stays wrong |
| FreeRADIUS already installed | Asks. Offers a backup of `/etc/freeradius` and its database first. Never overwrites silently |
| Fixed IP address (DHCP, or a cloud server with a private address behind a public one) | Warns and explains; shows both addresses |
| IPv6 available on the machine | Recorded. FreeRADIUS refuses to start if it is told to listen on IPv6 and the machine has none (seen in the Phase 0 test) |

### 2.2 Install steps ("Step 3 of 8")

1. Check this server. 2. Add package sources and install packages. 3. Set up the database. 4. Install EasyRADIUS. 5. Create keys, passwords and the first web certificate. 6. Configure FreeRADIUS and test it. 7. Set up the firewall and services. 8. Check that everything works.

- Every step prints clear progress ("Step 3 of 8: Setting up the database…"). Full log file in `/var/log/easyradius/install.log`; secrets are never written to it.
- On failure it says which step failed, why in plain words, how to fix it, and that the same command can be run again. An unsupported system gets a clear message with the list of supported ones.
- All secrets and passwords are generated randomly on the server. There are no default credentials anywhere, not even for the first admin.
- Every step records completion in `/var/lib/easyradius/install-state` and checks the real state first, so a second run continues or repairs (idempotent).
- Without a keyboard (`curl … | sudo bash`) questions are read from `/dev/tty`; `--yes` accepts the safe answers for automation.
- The end shows `Open https://<server-ip> in your browser to start setup` and a one-time setup code. The code stops a stranger from claiming a new cloud server before its owner opens the page.
- Offers automatic operating-system security updates (`unattended-upgrades`).

### 2.3 Upgrade, uninstall and roll back

- `--upgrade`: encrypted backup, download and signature check, install next to the old version in `/opt/easyradius/releases/<version>`, database migration, configuration test, switch, health check. If the health check fails, the old version and the backup are restored.
- `--uninstall`: says exactly what will be removed, offers a final backup, asks separately before deleting data, and restores a FreeRADIUS configuration that was there before.
- The installer takes the latest GitHub release; checksums are signed, and the public key is inside `install.sh` ([ADR 0024](decisions/0024-signed-releases.md)).

### 2.4 Command-line helper

`easyradius status | reset-admin-password | backup | restore | self-test | support-bundle | logs | config test | config rollback | unlock-admin | promote | version`

### 2.5 Firewall without locking anyone out

The installer reads the SSH daemon's real ports (`sshd -T`), the port of the current SSH connection and every listening remote-access port (RDP, VNC, Cockpit, Webmin, VPN). It adds allow rules for them **before** turning the firewall on, then confirms that the rules are active. A timer turns the firewall off again after 60 seconds unless the installer confirms that it is still connected. If `firewalld` or `ufw` is active already, it only adds its own ports. If the server has its own `nftables` or `iptables` rules, it changes nothing and says which ports to open ([ADR 0023](decisions/0023-phase-1-details.md)).

### 2.6 Package sources

| Package | Source |
|---|---|
| FreeRADIUS on x86-64 | InkBridge Networks 3.2 repository, pinned above the distribution's packages |
| FreeRADIUS on ARM64 | Our release: built from the official release tag, checksum verified, because InkBridge has no ARM64 packages ([ADR 0012](decisions/0012-arm64-packages.md)) |
| PostgreSQL 18 | PostgreSQL's repository (PGDG) on every system |
| Caddy | Official Caddy repository |
| Python 3.14 | Bundled in the release, the same on every system ([ADR 0003](decisions/0003-stack.md)) |
| Samba/winbind | The distribution, installed only when joining a domain |

### 2.7 Cloud servers

The installer works the same on a physical server, a virtual machine and a cloud VPS; only the address check (2.1) reacts to the difference. A short guide for cloud servers explains which ports to open in the cloud firewall or security group, public versus private address, and why routers on the internet must connect with RADIUS over TLS (3.12).

---

## 3 How the app drives FreeRADIUS

### 3.1 Principle: daily work is data, not configuration

In FreeRADIUS 3.2 the "reload" signal does **not** re-read the SQL, EAP, LDAP or client settings (checked in the 3.2.11 source; only modules marked `HUP_SAFE` are re-read). So the design keeps everything that changes daily out of the configuration:

| Change | How it takes effect | Restart? |
|---|---|---|
| Users, plans, vouchers, limits, block list | FreeRADIUS asks the database at each login | No |
| Add, change or remove a UDP device | One file per device, read by FreeRADIUS on demand (3.5) | No |
| Wi-Fi certificate, directory connection, EAP options, remote sites, custom settings | New configuration, tested, then a controlled restart (3.6) | Yes, about 1–2 seconds |

A restart does not disconnect anyone: sessions live in the access points. Login requests sent during the restart are repeated by the devices. See [ADR 0004](decisions/0004-database-driven-policy.md).

### 3.2 Generated files

Everything is written from templates into `/etc/easyradius/radius/<version>/`; FreeRADIUS is started with the folder `active`, which points to the version in use. `/etc/freeradius` is never touched ([ADR 0023](decisions/0023-phase-1-details.md)). Each file begins with `# managed by EasyRADIUS - do not edit; changes are lost`.

| File | Content |
|---|---|
| `radiusd.conf` | Security defaults, thread pool, `suppress_secrets = yes` |
| `mods-enabled/sql`, `sqlcounter`, `sqlippool` | Connection pool and our queries (3.3) |
| `mods-enabled/eap`, `eap_inner` | Only the needed login methods (3.7) |
| `mods-enabled/mschap`, `ldap_<directory>` | One LDAP instance per directory |
| `mods-enabled/pap`, `chap`, `detail_buffer` | PAP/CHAP; local buffer for usage reports when the database is away |
| `sites-enabled/main`, `inner`, `radsec`, `status`, `devices`, `coa_radsec` | Virtual servers |
| `clients.d/<ip>` | One file per UDP device |
| `custom.d/*` | The admin's own snippets (3.15) |

### 3.3 What happens at a login

1. FreeRADIUS checks the device and the shared password; our first rule checks the Message-Authenticator (3.13).
2. The device id (from the client's short name, or the certificate for RADIUS over TLS) gives the site and the organization. User names only need to be unique inside one organization.
3. `radius.precheck(device, username, mac)` runs. It answers with "go on" or a reason code: unknown user, blocked, locked after wrong passwords, too many attempts, paused, expired, not allowed for this organization, not allowed on this Wi-Fi name (3.24), or a login to the router itself (3.22).
4. The password or certificate is checked: PAP, CHAP, MS-CHAP, EAP, or the device's address (3.11).
5. `radius.authorize(user, device, mac, Wi-Fi name)` finds the plan and the separate network (3.18), looks up the network's number at this site (3.21) and applies them: allowed hours with holidays (8.21), devices at once, validity, data and time left. It returns either a reason code or the reply attributes.
6. `rlm_sqlcounter` instances run as the counter stage for data and time. They use `reset = never` with our query, because their own reset supports only one time zone and days 1–28 ([ADR 0005](decisions/0005-allowance-counters.md)).
7. The result is written to `login_events`, with a reason code but never a password.

For EAP, steps 3 and 5 use the real (inner) identity, not the anonymous outer one. These functions are PL/pgSQL, are the only thing the `er_radius` database role may call, and have their own unit tests.

### 3.4 Reply attributes

When a plan, a personal limit or a brand file is saved, the app compiles it for each profile (a brand, or one model of a brand that wants other answers) into `plan_reply_items` / `user_reply_items` in the same transaction. The separate network is compiled into `network_reply_items`, once per number in use, because a device, device group or person can have another one. At login only a simple read is needed. `radius.authorize` adds the values that depend on the moment:

- `Session-Timeout` = the smallest of: time allowance left, end of the allowed hours, account expiry, maximum session length.
- `Idle-Timeout`, `Acct-Interim-Interval` (default 300 seconds), `Class` (links the login to its usage reports).
- Data left (`{data_left}`), for brands that can enforce it themselves.
- Slow or normal speed, depending on whether the allowance is used up.

### 3.5 Network devices, and finding unknown ones

- Each UDP device is one file in `clients.d/`, named after its IP address. FreeRADIUS loads all of them at start, re-reads a file when it changes, and reads new ones when the device first talks. **Tested in Phase 0 with FreeRADIUS 3.2.11**: adding a device and changing its password both worked without a restart.
- A request from an address with no file goes to the `devices` virtual server, which records it in `unknown_devices` and answers nothing. FreeRADIUS handles at most one new unknown address per second, so this cannot be used to flood the server. The dashboard then shows "Unknown device" with **Add this device**.
- Files are written atomically (write, then rename), owner `root:freerad`, mode 0640.
- "Check device" shows live progress: *waiting for the device* → *the device reached us* → *the password is wrong* or *all good*. A wrong password is recognized from the FreeRADIUS log line for that device.
- An address range (Advanced) needs a restart, because FreeRADIUS allows single addresses only for on-demand files.

### 3.6 Applying a configuration safely

```mermaid
sequenceDiagram
  participant App
  participant Agent
  participant FR as FreeRADIUS
  App->>App: validate input, build all files
  App->>Agent: apply(new version)
  Agent->>FR: test the new folder (radiusd -XC)
  alt test fails
    Agent-->>App: rejected + message, nothing changed
  else test passes
    Agent->>FR: switch folder, restart
    Agent->>FR: Status-Server + test login
    alt healthy within 10 seconds
      Agent-->>App: active
    else not healthy
      Agent->>FR: switch back, restart
      Agent-->>App: rolled back + reason
    end
  end
```

One change at a time (database lock). Versions are kept in `config_versions`, and the last 20 can be restored. The agent accepts only these actions: `apply`, `rollback`, `write_device`, `remove_device`, `restart_service`, `service_status`, `join_domain`, `leave_domain`, `set_firewall_port`, `install_web_certificate`, `backup`, `restore`, `update`, `rollback_update`. Each has a strict schema.

### 3.7 Secure Wi-Fi (EAP) and certificates

- Enabled: PEAP (MSCHAPv2), TTLS (PAP, MSCHAPv2) and TLS. Everything else is not loaded (MD5, LEAP, SIM, FAST, PWD, PSK, GTC). Advanced can turn methods on, with a warning. FreeRADIUS 3.2.11 fixed serious flaws in FAST, SIM and MSCHAPv2 handling, which confirms this approach.
- TLS 1.2 is the minimum. FreeRADIUS itself warns that many devices handle TLS 1.3 badly in EAP, so the maximum is 1.2 by default, with an Advanced switch "Allow TLS 1.3" and a compatibility note ([ADR 0011](decisions/0011-specification-findings.md)).
- **Built-in certificate authority** (Python `cryptography`): authority valid 20 years; Wi-Fi server certificate valid 10 years with a stable name such as `wifi.<organization>`; user and device certificates 1 year by default, renewed from the "My account" page. Keys: RSA 3072 for compatibility, ECDSA P-384 for the 192-bit mode.
- The long server certificate must be tested on real iPhones in Phase 4, because Apple limits TLS certificates to 825 days in some cases. If it is refused, the certificate becomes shorter and is renewed under the same authority and name.
- **Two separate certificates**: Wi-Fi and web page. Replacing the Wi-Fi certificate needs re-entering the admin password and typing the word shown. Reminders at 90, 60, 30, 14, 7 and 1 days.
- **Outside authorities** can be trusted for logins (AD Certificate Services, Intune, Google). Revocation: our own CRL is refreshed daily and at each revocation; outside ones by CRL address or OCSP.
- **WPA3-Enterprise 192-bit** (Advanced): EAP-TLS only, `ECDHE-ECDSA-AES256-GCM-SHA384` and `ECDHE-RSA-AES256-GCM-SHA384`, P-384 or RSA 3072 and above, on a separate EAP instance.
- **TEAP** (Advanced, experimental): FreeRADIUS describes its support as working in "a very, very limited set of situations"; the screen says so.
- **Windows 11**: the wizard question "Do you have company-managed Windows laptops?" leads to certificate login. A failed login matching the pattern (domain computer, PEAP, no typed password) gets its own reason code.

### 3.8 Directories

| Directory | Lookup and groups | Password logins | Certificates |
|---|---|---|---|
| Active Directory | LDAPS (`rlm_ldap` and sync) | PEAP through domain join (winbind `ntlm_auth`); TTLS/PAP by LDAP sign-in | Yes, recommended for company Windows PCs |
| Google Workspace | Secure LDAP with the client certificate from the Google console | TTLS/PAP only, set automatically | Yes |
| Microsoft Entra ID with Domain Services | LDAPS | TTLS/PAP | Yes |
| Microsoft Entra ID without Domain Services | None at login; people are created from the certificate name | No, explained in one sentence | Yes (Intune) |
| Other LDAP | LDAPS or StartTLS | TTLS/PAP; PEAP if the server gives FreeRADIUS an NT hash (FreeIPA) | Yes |

- The worker copies people and groups on a schedule (default hourly) and on **Sync now**. Identity is read-only here; plans and limits can be set.
- Account state (disabled, locked, expired, password expired) is synced **and** checked live at login, with a short cache (default 5 minutes). If the directory is unreachable, the message and the dashboard say so.
- "Only allow people from my organization" = allowed domains and/or allowed groups and OUs, checked in `radius.precheck`.
- Plan choice: plan set by hand → matching directory group with the highest plan priority → default plan.
- A safety stop: if a sync would remove more than 20% of people, it pauses and asks.

### 3.9 Usage, allowances and stale sessions

- FreeRADIUS writes usage reports with `radius.account(...)`. It updates the standard `radacct` row (64-bit, Gigawords included) and adds only the **increase** to `usage_hourly`, `usage_daily` and `usage_totals`. A session that crosses a reset is therefore split correctly.
- The current period is calculated in PostgreSQL from the plan's reset day and hour and the organization's time zone, so daylight-saving changes and short months are handled. Resets happen on full hours.
- If the database is unavailable, reports are buffered on disk (`detail` files) and replayed with the time they waited. A report that the working database refuses goes to a second file, so that it does not hold up the others.
- **Stale sessions**: no report for three intervals plus one minute → the session is marked closed and no longer counts for "devices at once". If the device reports again, the session reopens.
- **Accounting-On/Off** closes all sessions of that device at once.
- **Limit reached mid-session**: `radius.account` notices it and queues a `device_commands` row (`NOTIFY` wakes the worker): disconnect, or change to the slow speed. At a reset the normal speed is restored. The most that can be over-used is one report interval of traffic; the help text says so.
- Closed sessions move to monthly archive partitions after 62 days; `usage_daily` serves the reports.
- MikroTik, Cambium, CoovaChilli and pfSense also hear how much data is left and stop by themselves.
- What changed compared with the first plan: [ADR 0027](decisions/0027-phase-3-details.md).

### 3.10 Disconnect and change speed

- The worker asks the root helper, which sends the request with FreeRADIUS's own `radclient`, using the attributes the brand file asks for. The password is passed by file, never on the command line.
- The port comes from the brand (3799, or 1700 for some Cisco devices) and can be changed per device.
- For devices connected by TLS, the request travels back through their open connection (FreeRADIUS "reverse CoA").
- Each open connection keeps the speed that its router was told. When the plan or the person gets another speed, the router is told within a minute.
- Answers become plain words: done / the device refused / no answer / this brand can't do it. If speed cannot be changed live, the choice is offered: "Disconnect now; the new speed applies when they reconnect." When an allowance asks for the new speed, the connection is ended by itself.

### 3.11 Logins without EAP

| Login | How |
|---|---|
| VPN and generic devices | PAP, MS-CHAPv2, and CHAP. CHAP needs a readable password, which the specification forbids storing for chosen passwords, so CHAP works with system-made VPN passwords and vouchers only ([ADR 0006](decisions/0006-password-storage.md)) |
| Vouchers | The code is both user name and password. The hotspot page may also ask only for the code |
| Guest page | The brand's login method (MikroTik form, UniFi controller API, Coova and others), always over HTTPS; see 8.15 |
| Devices without a password | MAC address in any common format is normalized, then matched with `client_devices.may_skip_login`. It needs no user (3.18) |
| Personal Wi-Fi password | The access point asks with the MAC address; the answer carries the password of that device or its group (3.20) |

### 3.12 Remote sites, IPv6 and routing

- RADIUS over TLS on port 2083, with a certificate for each device from the built-in authority. The certificate, not the IP address, identifies the device. This solves changing addresses and many devices behind one address.
- The product never recommends plain RADIUS over the open internet: guides, help and the wizard offer TLS or a VPN for remote sites.
- Adding a UDP device with a public IP address shows a strong warning and offers TLS instead.
- IPv4 and IPv6 are both listened on when the machine has them (see 2.1).
- Realm routing (Advanced) builds `proxy.conf` from `realm_routes`.

### 3.13 Protection against forged answers (BlastRADIUS)

Our own rule in the virtual server checks every login request for the `Message-Authenticator`, before anything else, and `limit_proxy_state = yes` is written in every device file (never `auto`, which is FreeRADIUS's own default). FreeRADIUS could refuse such requests by itself (`require_message_authenticator = yes`), but then nobody would learn which router it was ([ADR 0025](decisions/0025-phase-2-details.md)). Our own test login has the strict setting. A device that does not send the attribute gets no answer, its reason is recorded, and the device page shows: "This device uses an older, less safe method — please update its firmware". "Allow older devices" is per device, needs a confirmation, is written to the audit log and stays visible as a yellow badge.

### 3.14 Separate networks and IP ranges

VLAN: `Tunnel-Type = VLAN`, `Tunnel-Medium-Type = IEEE-802`, `Tunnel-Private-Group-Id`, plus brand extras. IP ranges: `rlm_sqlippool` with one pool per range. The screen says that this works only when the router lets the server hand out addresses (mostly VPN and PPPoE); on normal Wi-Fi the router's own DHCP does it.

A separate network has a name and is chosen on a plan, a device group, a single device or a person; 3.18 says which one wins, and 3.21 how its number depends on the site. A network without internet is described in 3.19. One address for one customer is in 3.26.

### 3.15 Custom settings for experts

Snippets for fixed places only: before login check, after login check, usage reports, inner tunnel, extra module, extra dictionary. They go through 3.6 like everything else. After an update that breaks a snippet, the snippet is turned off, the system keeps running, and the admin is told. Super admin only, because a snippet can run programs.

### 3.16 Ready for FreeRADIUS 4

The app talks only to `radius/interface.py`: `build_config`, `apply`, `device_changed`, `send_command`, `test_login`, `parse_failure`, `status`. Attribute names and templates stay in `radius/fr3/` and the brand files. A future `fr4/` package replaces only that part.

### 3.17 Reason codes

One table in code maps each code to a title, an explanation and a suggested fix in both languages.

| Code | Shown as | Source |
|---|---|---|
| `wrong_password` | Wrong password | FreeRADIUS |
| `unknown_user` | No account with this name | precheck |
| `data_used_up_day` … `_total`, `time_used_up_day` … `_total` | Monthly data used up / Daily time used up (names the period) | authorize |
| `outside_hours` | Outside allowed hours | authorize |
| `too_many_devices` | Too many devices at once | authorize |
| `paused`, `disabled`, `expired`, `voucher_expired` | Account paused / disabled / expired, Voucher expired | precheck |
| `not_in_organization` | Not a member of your organization | precheck |
| `blocked_user`, `blocked_device` | On the block list | precheck |
| `locked_wrong_passwords`, `too_many_attempts` | Locked for a while after wrong passwords | precheck |
| `directory_disabled`, `directory_locked`, `directory_expired`, `directory_password_expired` | The account has this problem in the company directory | directory |
| `directory_unreachable` | The company directory can't be reached | directory |
| `certificate_not_trusted` | The device did not trust the Wi-Fi certificate | TLS alert, or an unfinished login (`eap_attempts`) |
| `client_certificate_expired`, `client_certificate_revoked`, `client_certificate_unknown` | This device's certificate is expired / cancelled / not from a trusted authority | TLS |
| `windows_credential_guard` | Windows blocked automatic sign-in; use certificate login | pattern |
| `method_not_supported` | The device used a login method this account can't use (e.g. PEAP with Google) | EAP |
| `device_password_wrong`, `older_method_refused`, `unknown_device` | Router password doesn't match / router uses an older method / router not added | FreeRADIUS log |
| `mac_not_registered` | This device isn't on the list | precheck |
| `device_paused`, `device_expired` | This device is paused / its end date has passed | precheck |
| `wrong_network_for_device` | This device can't use this Wi-Fi name, because it connects without a personal login | precheck |
| `wifi_password_not_tried` | The list is fine and we sent the password, but the device did not finish connecting. The password typed into the device is probably wrong | no usage report within 2 minutes after a personal-password answer |
| `router_admin_login` | Someone tried to sign in to the router itself with a user account. We always refuse this | precheck |
| `wifi_name_not_allowed` | This person's plan or group can't use this Wi-Fi name | precheck |
| `network_not_at_site` | The network "Cameras" doesn't exist at this site. Give it a number there, or choose another network | authorize |
| `paused_for_group` | The internet is paused for this class or group until 10:45 | authorize |
| `closed_day` | Closed today (names the holiday) | authorize |
| `second_step_missing`, `second_step_wrong` | The 6-digit code is missing / wrong | FreeRADIUS |
| `left` | This person has left | precheck |
| `code_full` | This code is already used by the allowed number of people | authorize |
| `unknown_error` | Something else, with the technical detail under Advanced | any |

### 3.18 Devices without a password, with or without an owner

A printer, camera or TV is a `client_devices` row that may connect by its address. It can belong to a user, to a device group, to both, or to nobody. A group ("Printers", "Cameras") is a `device_groups` row with an optional plan, separate network and Wi-Fi password. Templates: Printers, Cameras, TVs and screens, Desk phones, Doors and sensors.

Each value is looked up separately, and the first place that says something wins:

| Value | 1st | 2nd | 3rd | Nothing set |
|---|---|---|---|---|
| Plan (speed, data, time, hours) | the device | its group | its owner's plan | No limits |
| Separate network, and with it internet or not | the device | its group | the network of the plan found above | The Wi-Fi network's normal one |
| Personal Wi-Fi password | the device | its group | — | None |

- The device page shows every value with its origin, for example "Network Cameras (30 at this site), from the group Cameras".
- **Usage** is counted for the owner, as with a phone. If the device has no owner, or it or its group has its own plan, usage is counted for the device itself (`subject_kind = 'device'`), so a camera never uses up a person's allowance.
- Moving a device to another network ends its connection, because devices only get a new address when they reconnect.
- Deleting a user deletes their owned devices. The confirmation lists them and offers "Keep them without an owner".
- An address can be copied by an attacker. Therefore a device that connects by address is never accepted on a secure network (`wifi_networks.kind = 'secure'`), and the help recommends a separate network, best without internet. The answer is recorded as `wrong_network_for_device`.
- The Wi-Fi name is read from `Called-Station-Id`. If a brand does not send it, the rule cannot be applied and the device page of that router says so.

### 3.19 Local network only (no internet)

**The router does the blocking. This system only tells it which network the device belongs to.** The option exists on a device, a device group and a plan. Because a router blocks a whole network, the setting is stored on the network (`networks.internet_access`). Choosing "Local network only" therefore shows only networks without internet, and offers to create one.

1. The device is placed on the chosen separate network (3.14).
2. Where the brand supports it, the answer also carries a role or rule name (`block_internet` in the brand file). The name is always `easyradius-local-only`, and the brand's instructions create it. If the name is missing on the router, some brands refuse the device, so the instructions create it before the option is used.
3. The screen shows the router steps for **every** brand in use (4.4), each with a tick "I have done this on the router". Until it is ticked, a yellow note says: "Internet is not blocked yet. The router must do this." The tick belongs to the router and the network number: if the number changes, the warning returns. After the tick it says "Confirmed by Mona on 3 May", never "Internet is blocked", because the system cannot check it.
4. The instructions end with a test from a device on that network: a website must not open, the printer must still print.

- Rules block IPv4 **and** IPv6, and keep local services that devices need: address (DHCP), name and time service, and the printer or recorder itself.
- Some brands accept only one role per device. There the local-only role replaces the plan's role (`replaces_plan_role`), and the plan page says that the plan's speed must then be set inside that role.
- The help says plainly that cameras with a cloud app and automatic firmware updates stop working without internet.

### 3.20 Personal Wi-Fi password for a device or group

For devices that cannot use secure company Wi-Fi. One Wi-Fi name, but every device or group has its own password. Vendors call it PPSK, iPSK, DPSK, MPSK or ePSK.

- **How it works.** The access point sends the device's MAC address. FreeRADIUS answers with that device's password, its network and its plan. The access point then compares the password. The server never sees what was typed.
- **So the MAC address must be on the list.** New devices are added by hand, by import, or from the list "Tried to connect". Optionally, unknown devices may join one chosen group (`unknown_devices_group_id`). This is off by default, and there can be only one such group per Wi-Fi name, because the server cannot tell which password was typed.
- **Finding the owner of a password without the MAC address** is possible for a few brands that send extra data (FreeRADIUS module `rlm_dpsk`). The FreeRADIUS authors strongly advise against it, because every password must be tried. We do not use it ([ADR 0016](decisions/0016-personal-wifi-password.md)).
- **Storage.** The password must be readable, because the access point needs it. It is therefore always made by the system (16 easy-to-read characters), encrypted like other secrets, and given to FreeRADIUS through `radius.authorize` with the key of the connection.
- **On the wire.** `Tunnel-Password`, Aruba and most others hide it with the router's password. **Cisco and MikroTik send it readable inside the answer.** For those two the screen requires a protected or local connection between router and server, and never offers the feature over plain RADIUS from the internet.
- **Changing** a password: the affected devices must be updated by hand. The confirmation lists how many.
- **Limits, shown in the help:** mostly WPA2 only, so the 6 GHz band of newer access points is usually not available; phones with a private address must turn it off for this Wi-Fi.
- **Fallback: MAC login on a normal-password network.** For brands without personal passwords: one ordinary Wi-Fi password for all, and the server allows only listed addresses and chooses their network. The screen calls it "less safe" and explains why: the shared password is known to many, and addresses can be copied.

### 3.21 Networks with a number per site

A network has a **name** ("Staff", "Cameras"), a usual number, and an internet setting. Sites that use another number have their own entry. Plans, device groups, devices and people choose the name; nobody types a number twice ([ADR 0018](decisions/0018-named-networks.md)).

| Network | Usual number | Main office | Branch | Kiosk |
|---|---|---|---|---|
| Staff | 10 | 10 | 110 | 10 |
| Cameras (no internet) | 30 | 30 | 130 | does not exist |

At login, the site of the router decides:

1. The site has its own number: use it.
2. The site is marked "does not exist here": refuse with `network_not_at_site`. Nobody lands in a wrong network by accident.
3. Otherwise: use the usual number.

- With one site, the screen shows only "Name" and "Number". The columns per site appear with the second site, or under "Different numbers per branch" for people who prepare it.
- The app refuses two networks with the same number at one site, because the router could not tell them apart.
- Changing a number rewrites the prepared answers in the same transaction. People already online keep the old number until they reconnect; the confirmation shows how many and offers "Reconnect them now".
- A network in use cannot be deleted; the message lists where it is used.
- The setup check warns about networks that a router has not been prepared for.

### 3.22 Logins to the router itself are refused

Some routers can ask the same server who may open their admin page. A normal user's password must never open it ([ADR 0019](decisions/0019-router-admin-logins.md)).

| Request | Answer |
|---|---|
| `Service-Type` = Administrative-User or NAS-Prompt-User | Always refused |
| `Service-Type` = Login-User with a device address (MAC) in `Calling-Station-Id` | Normal check. Hotspots and guest pages look like this |
| `Service-Type` = Login-User without a device address | Refused |
| Everything else (Wi-Fi, cable, VPN with Framed-User) | Normal check |

- The refusal has its own reason, `router_admin_login`, appears under failed logins and raises an alert after 3 attempts.
- Attributes that give rights on a router (`Mikrotik-Group`, `Cisco-AVPair shell:…`, `Huawei-Exec-Privilege` and similar) are on a block list of the brand compiler and of custom settings.
- A brand whose VPN looks like a router login gets an exception in its brand file (`router_login.vpn_looks_like_login`), with a warning on that router's page and a step in the guide: "Don't use this server for the router's own users."
- The rule was tried with FreeRADIUS 3.2.11: router logins refused, hotspot and VPN logins accepted. Which values each brand really sends is on the list "To test".

### 3.23 Cables, switches and desk phones

A switch is a network device of the kind `switch`, added like a router. Guides: Cisco, Aruba / HPE, UniFi, Omada, MikroTik, Huawei and "Other". The guides set the same order on every port:

1. **Certificate or password first** (802.1X), for computers.
2. **Then the device address**, for printers, cameras and phones that are on the list (3.18).
3. **Otherwise** no access, or the group for unknown devices if the admin chose one (`wifi_networks` with `kind = 'cable'`), for example a guest network.

- The order is a setting in the switch. The server answers both kinds of question, so nothing has to be chosen here.
- Guides begin with one test port, so that nobody locks out a whole building. Ports of servers, access points and the router itself stay open; the guide says so first.
- On cables, a listed address is accepted, because there is no "secure Wi-Fi" to protect. The page says that addresses can be copied, and recommends a separate network.

**Desk phones.** A phone and a computer often share one port. The network for phones is marked `for_desk_phones`. The switch then lets the phone into the voice network and the computer behind it into its own. The switch must allow one phone and one computer per port; the guide sets this.

| Switch | Extra in the answer for a phone | Status |
|---|---|---|
| Cisco | `Cisco-AVPair` `device-traffic-class=voice` | Documented in Cisco's community; to test |
| Aruba / HPE (AOS-S) | `Egress-VLANID` with the mark "tagged" | Documented; to test |
| UniFi, Omada, MikroTik, Huawei, Aruba AOS-CX | not known yet | To test; until then the guide sets the voice network in the switch |
| Other | `Egress-VLANID` | To test |

FreeRADIUS 3.2.11 was tried with both forms.

### 3.24 Who may use which Wi-Fi name, and private devices

**Who.** Each Wi-Fi name has a list "Who may use it": plans or directory groups (`wifi_network_access`). An empty list means everyone, as now. The name comes from `Called-Station-Id`; groups come from the directory lookup of this login (3.8). If a router does not send the name, a login is accepted only on names without a list, and the router's page says so. Someone who is refused appears with `wifi_name_not_allowed`.

**Private devices.** A plan can have a second network "for personal devices". A device counts as a company device only if it signs in with a certificate from the company's authority (built-in or listed outside authority) that was made for a company device. Everything else on this plan gets the second network. The screen explains why the check is by certificate: names and addresses can be copied.

### 3.25 If this server can't be reached

New logins then fail or pass, as the **router** decides. People already online usually stay.

- Each router page asks "What does this router do then?": refuse, known devices only, or everyone. "Not said yet" appears as a hint in the setup check.
- Each brand guide has the section `server_down` with the safest choice for each kind of network: staff and devices may use "known devices" where the brand has it; **guests are always refused**; secure Wi-Fi cannot work without a server, so a second server is recommended (8.5).
- The self-test has "What happens if this server is off?". It lists every router with its answer and gives a safe way to try it at a quiet time. It never stops the server by itself.

### 3.26 Fixed addresses, home lines and ended plans

- **Home internet lines (PPPoE)** is the fifth answer to "How do people connect?". It switches on PAP and MS-CHAPv2 for that router kind, the guides for MikroTik and Huawei, and the fields below.
- **Fixed address.** A person or device can have one IPv4 address and one IPv6 range (`Framed-IP-Address`, `Delegated-IPv6-Prefix`). It works only where the router lets the server give addresses: PPPoE and most VPNs. On normal Wi-Fi the page says so and points to the router. The app refuses an address inside an automatic range (3.14) or already given to someone else, and the limit "devices at once" becomes 1.
- **Ended plan: show a page.** A third choice next to "stop" and "slow down". The customer connects but reaches only the page "Your plan has ended", with the contact and a field for a voucher. It is used when data or time is used up or the end date has passed. The answer carries the brand's rule name `easyradius-ended` (for example an address list on MikroTik) or the network chosen in `page_network_id`. The router needs one rule, shown and ticked like 3.19. Without the tick, or on a brand that cannot do it, the choice falls back to "stop", never to open internet. After payment or a voucher the person is reconnected.

### 3.27 Second step for VPN

A plan can ask for a code from an authenticator app for VPN logins. The person sets it up in My account by scanning a picture, and types **password and code together** in the VPN app (`secret123456`), because most VPN apps have only one field.

- `rlm_totp` of FreeRADIUS checks the code; `last_used_step` stops a code from being used twice. The module was tried with 3.2.11.
- It works only when the VPN sends the password in readable form inside the protected connection (PAP). With MS-CHAPv2 the server never sees what was typed, so the plan page refuses this combination and says which VPN type to choose. PAP needs a trusted network or TLS between router and server (7.4).
- It applies to VPN only, never to Wi-Fi: phones reconnect by themselves many times a day.
- Lost phone: helpdesk can remove the second step; it is recorded and the person gets a message.

---

## 4 Brand definition format

### 4.1 The files

A brand is a folder: `brands/<key>/brand.yaml`, `guide.en.md`, `guide.ar.md`, `logo.svg`, optional `images/`. No code change is needed for a new brand. The files are checked against a JSON Schema in CI and when loaded. An admin's own brand can be placed in `/etc/easyradius/brands/`, where it survives upgrades.

```yaml
schema: 1
key: mikrotik
name: MikroTik
aliases: [routeros]
models:                          # optional; a model may override anything below
  - { key: routeros7, name: "RouterOS 7" }
kinds: [router, access_point, switch]
connections: [udp, radsec]
features:                        # yes | no | partial | unverified, with an optional note
  speed_limit:      { support: "yes" }
  change_speed_now: { support: "yes" }
  disconnect:       { support: "yes" }
  separate_network: { support: "partial", note: { en: "Wi-Fi only", ar: "لشبكات Wi-Fi فقط" } }
  guest_page:       { support: "yes", adapter: mikrotik }
  data_limit:       { support: "yes" }
  mac_login:        { support: "yes" }
  personal_wifi_password: { support: "partial", note: { en: "Older Wi-Fi driver only", ar: "مع برنامج الـ Wi-Fi الأقدم فقط" } }
  block_internet:   { support: "partial", note: { en: "By a rule on the router", ar: "بقاعدة على الراوتر" } }
  ended_page:       { support: "unverified" }
  fixed_address:    { support: "partial", note: { en: "PPPoE and VPN only", ar: "لخطوط PPPoE و VPN فقط" } }
  desk_phones:      { support: "unverified" }
evidence:                        # where each claim comes from; shown to maintainers
  - { feature: speed_limit, source: "https://help.mikrotik.com/docs/spaces/ROS/pages/328097/RADIUS", tested: null }
dictionary: null                 # optional extra dictionary file in this folder
reply:
  speed_limit:
    - { attribute: Mikrotik-Rate-Limit, value: "{up_kbps}k/{down_kbps}k" }   # upload first
  data_limit:
    - { attribute: Mikrotik-Total-Limit, value: "{data_left % 4294967296}" }
    - { attribute: Mikrotik-Total-Limit-Gigawords, value: "{data_left // 4294967296}" }
  separate_network:
    - { use: standard_vlan }     # the three tunnel attributes from 3.14
    - { attribute: Mikrotik-Wireless-VLANID, value: "{vlan_id}" }
  personal_wifi_password:
    readable_on_wire: true       # the screen then asks for a local or protected connection
    items:
      - { attribute: Mikrotik-Wireless-PSK, value: "{wifi_password}" }
  block_internet:
    replaces_plan_role: false    # true for brands that accept only one role
    items: []                    # MikroTik: only the rule on the router
  ended_page:
    - { attribute: Mikrotik-Address-List, value: "easyradius-ended" }
  fixed_address:
    - { attribute: Framed-IP-Address, value: "{fixed_ipv4}" }
    - { attribute: Delegated-IPv6-Prefix, value: "{fixed_ipv6_prefix}" }
  desk_phones: []                # Cisco: Cisco-AVPair "device-traffic-class=voice"
router_login: { vpn_looks_like_login: false }   # see 3.22
command:                         # disconnect and change speed
  port: 3799
  identify: [User-Name, Acct-Session-Id, Framed-IP-Address, NAS-IP-Address]
  change_speed: { use: reply.speed_limit }
mac_login: { format: "XX:XX:XX:XX:XX:XX", password: same_as_mac }
guest_page:
  adapter: mikrotik              # one of the login adapters in 8.15
  allowed_sites_steps: walled_garden
guide_variables: [server_address, device_password, coa_port, guest_page_url, vlan_id, server_dns]
guide_sections: [connect, secure_wifi, guest_page, separate_network, block_internet, personal_wifi_password, server_down, cable, desk_phones, ended_page, home_lines, share_printers]
```

Rules for values: placeholders are `{down_kbps} {up_kbps} {down_bps} {up_bps} {data_left} {vlan_id} {plan_name} {wifi_password} {fixed_ipv4} {fixed_ipv6_prefix} {slow_…}`, with only `+ - * // %` and `min()`. A small safe evaluator is used, not Python `eval`. A rule whose value is missing is skipped. Unlimited speed sends nothing. `{wifi_password}` is never compiled into a table; it is filled in at login only. The schema requires the guide sections `block_internet` and `server_down` in both languages for every brand, and `cable` for every brand of the kind `switch`.

### 4.2 Attribute mapping

Attribute names were checked against the dictionaries of FreeRADIUS 3.2.11. What each **device** really does with them could only partly be confirmed from public documents. "To test" entries are shown to admins as "Not tested yet" until they are proven with real equipment or vendor documents (Phase 2, and the pilot in Phase 3.5).

| Brand | Speed limit | Unit | Disconnect / live change | Separate network | Status |
|---|---|---|---|---|---|
| MikroTik | `Mikrotik-Rate-Limit` = up/down | k, M | Yes / yes, port 3799, must be turned on in the router | Standard tunnel + `Mikrotik-Wireless-VLANID` | Documented |
| Ubiquiti UniFi | `WISPr-Bandwidth-Max-Up/Down` | bit/s | To test | Standard tunnel | To test; vendor pages not confirmed |
| TP-Link Omada | Set in the controller; WISPr to test | bit/s | Yes when "RADIUS CoA" is on; no with the cloud controller according to an older guide | Standard tunnel; **not** together with the guest page | Partly documented |
| Cisco Meraki | Guest page: `Maximum-Data-Rate-Upstream/Downstream`. Secure Wi-Fi: group policy by `Filter-Id` | bit/s | Yes, port 1700 or 3799 | Standard tunnel | Documented |
| Cisco Catalyst / WLC | `Airespace-Data-Bandwidth-Average-Contract` and `…-Upstream` | kbit/s | Yes, port 1700 by default (to test) | Standard tunnel, `Airespace-Interface-Name` | To test |
| Aruba Instant On / Central | Role by `Aruba-User-Role`; the speed is set in that role | — | Central: yes. Instant On: to test | Standard tunnel, `Aruba-User-Vlan` | To test |
| Ruckus | `WISPr-Bandwidth-Max-Up/Down` on some models; role by `Ruckus-User-Groups` | bit/s | To test per controller | Standard tunnel | To test; the vendor says not every model supports it |
| Fortinet | Group by `Fortinet-Group-Name`; the speed is set in the firewall policy | — | To test | Standard tunnel | To test |
| Huawei | `Huawei-Input-Average-Rate`, `Huawei-Output-Average-Rate` | bit/s | To test | Standard tunnel | To test |
| Ruijie / Reyee | `WISPr-Bandwidth-Max-Up/Down` | bit/s | To test | Standard tunnel | To test; no public information found |
| Grandstream | `WISPr-Bandwidth-Max-Up/Down` | bit/s | To test | Standard tunnel | To test |
| Cambium | `WISPr-Bandwidth-Max-Up/Down`; data by `Cambium-Traffic-Quota-Limit-Total` | bit/s | To test | Standard tunnel | To test |
| pfSense | `pfSense-Bandwidth-Max-Up/Down` or WISPr | to test, because reports disagree on the unit | No; checks again every minute instead ("reauthenticate") | Not on the guest page | Partly documented |
| OPNsense | WISPr | bit/s | No; Session-Timeout is used | Not on the guest page | To test |
| OpenWrt | None by default | — | Disconnect yes (`radius_das_port`), live change no | Standard tunnel (full `wpad`/hostapd) | Partly documented |
| CoovaChilli | `ChilliSpot-Bandwidth-Max-Up/Down`; data by `ChilliSpot-Max-Total-Octets` | kbit/s | Yes, port 3799 | No | Documented |
| Other / not sure | WISPr | bit/s | Tried once, result remembered | Standard tunnel | Generic |

pfSense and OPNsense appear as one entry in the wizard, as the specification lists them, and split in a second question because they behave differently.

### 4.3 When a brand changes

Changing a device's brand rewrites its reply items and settings at once and offers **Setup instructions** for the new brand. Sessions that are already open keep the old values until the next login.

### 4.4 Personal Wi-Fi password and blocking internet

Status words: **Supported** = proven by us with real equipment. **Documented** = the vendor describes it. **To test** = shown as "Not tested yet". **No** = not possible from this system. Nothing is "Supported" yet, because Phase 0 has no equipment. In every case FreeRADIUS 3.2.11 was tested to send the attributes named here.

**Personal Wi-Fi password**

| Brand | Sent as | Status |
|---|---|---|
| MikroTik | `Mikrotik-Wireless-PSK` | Documented for the older `wireless` driver; to test for the newer `wifi` driver, which also has its own list of passwords in the router |
| Ubiquiti UniFi | — | No, according to a community project. The controller has its own per-network passwords; the guide explains them. Fallback: MAC login |
| TP-Link Omada | `Tunnel-Password` | Documented ("PPSK with RADIUS"), not on 6 GHz in this form |
| Cisco Meraki | `Tunnel-Password` | Documented ("iPSK with RADIUS") |
| Cisco Catalyst / WLC | `Cisco-AVPair` `psk-mode=ascii` and `psk=…` | Documented |
| Aruba Central | `Aruba-MPSK-Passphrase` | Documented with Aruba's own server ClearPass; to test with ours |
| Aruba Instant On | — | No, according to an undated staff answer; to test. Fallback: MAC login |
| Ruckus | `Ruckus-DPSK` (a key calculated from password and Wi-Fi name) | Documented as "External DPSK"; the calculation is to test |
| Fortinet | `Tunnel-Password` | Documented from FortiOS 7.0.2; WPA3 from 7.4.5 |
| Huawei | `Tunnel-Password` | To test. Only passwords stored in the controller are documented |
| Ruijie / Reyee | `Tunnel-Password` | To test. Only passwords stored in the cloud are documented |
| Grandstream | `Tunnel-Password` | To test; nothing found |
| Cambium | not known | To test. "RADIUS-based ePSK" exists; the attributes were not found |
| OpenWrt | `Tunnel-Password` | Documented (`ppsk` option, full `hostapd`) |
| pfSense / OPNsense, CoovaChilli | — | No: they are not access points. The access point behind them decides |
| Other / not sure | `Tunnel-Password` | To test |

**Local network only.** "Also sent" is an extra; the rule on the router is needed for every brand.

| Brand | Also sent | Status | What the instructions do on the router |
|---|---|---|---|
| MikroTik | — | Rule only | Firewall: drop traffic from the network's interface to the internet interface, for IPv4 and IPv6, above the general "allow" rule |
| Ubiquiti UniFi | — | Rule only | Network settings: turn off internet access for this network. With another gateway: rule there |
| TP-Link Omada | — | Rule only | Gateway access rule: deny from this network to the internet |
| Cisco Meraki | `Filter-Id` = group policy | Documented | Group policy with firewall rules that allow private addresses and deny the rest |
| Cisco Catalyst / WLC | `Filter-Id`, or `Airespace-ACL-Name` on older controllers | To test; public reports disagree | Access list on the controller, or a rule on the router |
| Aruba Central / Instant On | `Aruba-User-Role`; Instant On to test | To test | Role that allows private addresses and denies the rest |
| Ruckus | `Filter-Id` = role | To test | Role with a firewall profile |
| Fortinet | `Fortinet-Group-Name` | To test | No policy from this network to the internet. FortiGate blocks what is not allowed |
| Huawei | `Filter-Id` = number of an access list | To test | Access list that allows private addresses and denies the rest |
| Ruijie / Reyee | — | Rule only | Gateway access control: deny from this network to the internet |
| Grandstream | — | Rule only | Gateway firewall rule: deny from this network to the internet |
| Cambium | — | Rule only | Rule on the router behind the access point |
| pfSense / OPNsense | — | Rule only | Interface rules: allow local networks, no rule to the internet |
| OpenWrt | — | Rule only | Firewall zone for this network without forwarding to `wan` |
| CoovaChilli | — | Rule only | Firewall on the machine that runs it |
| Other / not sure | — | Rule only | General steps: find "firewall" or "access rules", deny from this network to the internet |

The brand names several places for the same thing, and menus change. The exact, clickable steps are written in the phase that builds the feature, with the version they were checked on. Brands with a single role (Meraki, Cisco, Aruba, Ruckus, Fortinet, Huawei) have `replaces_plan_role: true`.

---

## 5 Data model (ERD)

The reference model is [data-model.sql](data-model.sql). It was loaded into PostgreSQL 18.7 to check every type, key and constraint; the diagrams and tables below are generated from that database. The job queue's own tables (Procrastinate) and Alembic's version table are not listed.

Rules:
- **Tenancy**: every tenant-owned table has `tenant_id`, or belongs to a row that has it. Row-Level Security applies to both.
- **History without foreign keys**: accounting, login events, audit log and legal records keep plain ids on purpose. An accounting packet must never be refused, and history must survive deletes.
- **Partitions**: monthly partitions are created three months ahead by a job; a default partition catches anything unexpected.
- **Deleted rows**: `deleted_at` gives Undo; rows are really removed after 24 hours.

<!-- ERD:start, generated from data-model.sql -->

### 5.0 Overview

89 tables. Solid lines are foreign keys. Dotted lines are plain ids without a foreign key (see the rule above). Each diagram shows key columns; the tables below it list every column.

### 5.1 Organizations, admins and access

```mermaid
erDiagram
  tenants {
    uuid id PK
    uuid logo_file_id FK
  }
  files |o--o{ tenants : "logo_file_id"
  files {
    uuid id PK
    uuid tenant_id FK
  }
  sites {
    uuid id PK
    uuid tenant_id FK
  }
  tenants ||--o{ sites : "tenant_id"
  roles {
    text key PK
  }
  role_permissions {
    text role_key PK,FK
    text permission PK
  }
  roles ||--o{ role_permissions : "role_key"
  admins {
    uuid id PK
    uuid tenant_id FK
    text role_key FK
  }
  roles ||--o{ admins : "role_key"
  tenants |o--o{ admins : "tenant_id"
  admin_sites {
    uuid admin_id PK,FK
    uuid site_id PK,FK
  }
  admins ||--o{ admin_sites : "admin_id"
  sites ||--o{ admin_sites : "site_id"
  admin_sessions {
    uuid id PK
    uuid admin_id FK
  }
  admins ||--o{ admin_sessions : "admin_id"
  admin_recovery_codes {
    uuid id PK
    uuid admin_id FK
  }
  admins ||--o{ admin_recovery_codes : "admin_id"
  audit_log {
    bigint id PK
    timestamptz at PK
  }
  tenants |o..o{ audit_log : "id only"
  api_keys {
    uuid id PK
    uuid tenant_id FK
    uuid created_by FK
  }
  admins |o--o{ api_keys : "created_by"
  webhooks {
    uuid id PK
    uuid tenant_id FK
  }
  webhook_deliveries {
    uuid id PK
    uuid webhook_id FK
  }
  webhooks ||--o{ webhook_deliveries : "webhook_id"
```

#### `app.tenants`

Organizations. A normal install has exactly one; multi-tenant mode adds more. Demo mode is a tenant with is_demo = true, so clearing it is one delete.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `name` | text |  |  |  |
| `slug` | citext |  |  |  |
| `logo_file_id` | uuid | yes |  | FK → files(id), on delete set null |
| `time_zone` | text |  | `'UTC'` |  |
| `default_language` | text |  | `'en'` |  |
| `guest_language` | text |  | `'en'` |  |
| `message_language` | text |  | `'en'` |  |
| `digits` | text |  | `'western'` |  |
| `currency` | char(3) | yes |  |  |
| `is_demo` | boolean |  | `false` |  |
| `status` | text |  | `'active'` |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(slug)`

Indexes: `tenants_logo_idx btree (logo_file_id)`

Checks: `CHECK ((digits = ANY (ARRAY['western', 'arabic'])))`; `CHECK ((status = ANY (ARRAY['active', 'suspended'])))`

#### `app.files`

Small uploads (logos, guest page images). Kept in the database so that backup and replication cover them.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `purpose` | text |  |  |  |
| `media_type` | text |  |  |  |
| `size_bytes` | bigint |  |  |  |
| `sha256` | bytea |  |  |  |
| `content` | bytea |  |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `files_tenant_idx btree (tenant_id, purpose)`

#### `app.sites`

Branches or locations of an organization. One default site is created by the wizard.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `address` | text | yes |  |  |
| `time_zone` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, name)`

#### `app.roles`

Fixed roles: super_admin, admin, helpdesk, teacher, read_only. A teacher sees only what admin_scopes lists.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `key` | text |  |  | PK |
| `rank` | smallint |  |  |  |

Unique: `(rank)`

#### `app.role_permissions`

What each role may do. Permission names are listed in architecture section 6.2.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `role_key` | text |  |  | PK; FK → roles(key), on delete cascade |
| `permission` | text |  |  | PK |

#### `app.admins`

People who use the dashboard. tenant_id is NULL only for the installation owner in multi-tenant mode. password_hash is Argon2id.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `role_key` | text |  |  | FK → roles(key) |
| `name` | text |  |  |  |
| `email` | citext |  |  |  |
| `password_hash` | text | yes |  |  |
| `totp_secret_enc` | bytea | yes |  |  |
| `totp_enabled_at` | timestamptz | yes |  |  |
| `totp_last_step` | bigint | yes |  |  |
| `sso_provider` | text | yes |  |  |
| `sso_subject` | text | yes |  |  |
| `language` | text |  | `'en'` |  |
| `theme` | text |  | `'system'` |  |
| `advanced_mode` | boolean |  | `false` |  |
| `all_sites` | boolean |  | `true` |  |
| `failed_logins` | integer |  | `0` |  |
| `locked_until` | timestamptz | yes |  |  |
| `last_login_at` | timestamptz | yes |  |  |
| `disabled_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(email)`; `(sso_provider, sso_subject)`

Indexes: `admins_tenant_idx btree (tenant_id)`; `admins_role_idx btree (role_key)`

Checks: `CHECK ((sso_provider = ANY (ARRAY['microsoft', 'google'])))`; `CHECK ((theme = ANY (ARRAY['light', 'dark', 'system'])))`

#### `app.admin_sites`

Limits an admin to chosen sites when admins.all_sites is false.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `admin_id` | uuid |  |  | PK; FK → admins(id), on delete cascade |
| `site_id` | uuid |  |  | PK; FK → sites(id), on delete cascade |

Indexes: `admin_sites_site_idx btree (site_id)`

#### `app.admin_sessions`

Server-side dashboard sessions, so sign-out and time-out are immediate.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `admin_id` | uuid |  |  | FK → admins(id), on delete cascade |
| `token_hash` | bytea |  |  |  |
| `csrf_hash` | bytea |  |  |  |
| `ip` | inet | yes |  |  |
| `user_agent` | text | yes |  |  |
| `reauthenticated_at` | timestamptz | yes |  |  |
| `last_seen_at` | timestamptz |  | `now()` |  |
| `expires_at` | timestamptz |  |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(token_hash)`

Indexes: `admin_sessions_admin_idx btree (admin_id)`; `admin_sessions_expiry_idx btree (expires_at)`

#### `app.admin_recovery_codes`

One-time codes for two-factor login when the phone is lost.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `admin_id` | uuid |  |  | FK → admins(id), on delete cascade |
| `code_hash` | text |  |  |  |
| `used_at` | timestamptz | yes |  |  |

Indexes: `admin_recovery_codes_admin_idx btree (admin_id)`

#### `app.audit_log`

Who changed what and when. Insert-only: the application role has no UPDATE or DELETE. Secrets are masked in changes. No FK, history survives deletes. Monthly partitions.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | bigint |  | `identity` | PK |
| `at` | timestamptz |  | `now()` | PK |
| `tenant_id` | uuid | yes |  |  |
| `actor_type` | text |  |  |  |
| `actor_id` | uuid | yes |  |  |
| `actor_label` | text |  |  |  |
| `action` | text |  |  |  |
| `object_type` | text |  |  |  |
| `object_id` | text | yes |  |  |
| `object_label` | text | yes |  |  |
| `changes` | jsonb | yes |  |  |
| `ip` | inet | yes |  |  |

Indexes: `audit_log_tenant_idx btree (tenant_id, at DESC)`; `audit_log_object_idx btree (object_type, object_id, at DESC)`

Checks: `CHECK ((actor_type = ANY (ARRAY['admin', 'api_key', 'system', 'cli', 'user'])))`

#### `app.api_keys`

Keys for other systems. Shown once at creation; only a hash is kept.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `prefix` | text |  |  |  |
| `key_hash` | bytea |  |  |  |
| `permissions` | text[] |  |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `last_used_at` | timestamptz | yes |  |  |
| `expires_at` | timestamptz | yes |  |  |
| `revoked_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(prefix)`

Indexes: `api_keys_tenant_idx btree (tenant_id)`; `api_keys_creator_idx btree (created_by)`

#### `app.webhooks`

Addresses that are called when something happens, for example user.created or allowance.reached.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `url` | text |  |  |  |
| `events` | text[] |  |  |  |
| `signing_secret_enc` | bytea |  |  |  |
| `enabled` | boolean |  | `true` |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `webhooks_tenant_idx btree (tenant_id)`

#### `app.webhook_deliveries`

Delivery history and retries for webhooks.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `webhook_id` | uuid |  |  | FK → webhooks(id), on delete cascade |
| `event` | text |  |  |  |
| `payload` | jsonb |  |  |  |
| `attempts` | integer |  | `0` |  |
| `status` | text |  | `'pending'` |  |
| `response_code` | integer | yes |  |  |
| `next_attempt_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `webhook_deliveries_hook_idx btree (webhook_id, created_at DESC)`; `webhook_deliveries_due_idx btree (next_attempt_at) WHERE (status = 'pending')`

Checks: `CHECK ((status = ANY (ARRAY['pending', 'delivered', 'failed'])))`

### 5.2 Settings and system

```mermaid
erDiagram
  settings {
    uuid id PK
    uuid tenant_id FK
    uuid updated_by FK
  }
  admins |o--o{ settings : "updated_by"
  secrets {
    uuid id PK
    uuid tenant_id FK
  }
  setup_progress {
    uuid tenant_id PK,FK
    text item PK
    text kind PK
  }
  config_versions {
    bigint id PK
    uuid created_by FK
  }
  admins |o--o{ config_versions : "created_by"
  custom_snippets {
    uuid id PK
    uuid updated_by FK
  }
  admins |o--o{ custom_snippets : "updated_by"
  nodes {
    uuid id PK
  }
  health_checks {
    uuid id PK
    uuid node_id FK
  }
  nodes ||--o{ health_checks : "node_id"
  self_test_runs {
    uuid id PK
    uuid tenant_id FK
    uuid started_by FK
  }
  admins |o--o{ self_test_runs : "started_by"
  backup_targets {
    uuid id PK
  }
  backups {
    uuid id PK
    uuid target_id FK
  }
  backup_targets |o--o{ backups : "target_id"
  update_runs {
    uuid id PK
    uuid backup_id FK
    uuid started_by FK
  }
  backups |o--o{ update_runs : "backup_id"
  admins |o--o{ update_runs : "started_by"
```

#### `app.settings`

Validated settings. tenant_id NULL means the whole installation. Every key has a schema and a default in code; secrets are not stored here.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `key` | text |  |  |  |
| `value` | jsonb |  |  |  |
| `updated_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `NULLS NOT DISTINCT (tenant_id, key)`

Indexes: `settings_updated_by_idx btree (updated_by)`

#### `app.secrets`

Encrypted secrets for settings: email password, SMS keys, Telegram token, backup destination keys and so on.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `value_enc` | bytea |  |  |  |
| `key_version` | integer |  | `1` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `NULLS NOT DISTINCT (tenant_id, name)`

#### `app.setup_progress`

Saved wizard steps (so it can be closed and resumed) and the Getting started checklist. Drafts never contain passwords.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `tenant_id` | uuid |  |  | PK; FK → tenants(id), on delete cascade |
| `item` | text |  |  | PK |
| `kind` | text |  |  | PK |
| `status` | text |  | `'open'` |  |
| `draft` | jsonb | yes |  |  |
| `updated_at` | timestamptz |  | `now()` |  |

Checks: `CHECK ((kind = ANY (ARRAY['wizard', 'checklist'])))`; `CHECK ((status = ANY (ARRAY['open', 'done', 'skipped'])))`

#### `app.config_versions`

Every generated FreeRADIUS configuration, with its test result. Used for automatic rollback.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | bigint |  | `identity` | PK |
| `reason` | text |  |  |  |
| `checksum` | bytea |  |  |  |
| `archive_enc` | bytea |  |  |  |
| `status` | text |  |  |  |
| `test_output` | text | yes |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |
| `activated_at` | timestamptz | yes |  |  |

Indexes: `UNIQUE config_versions_one_active btree (status) WHERE (status = 'active')`; `config_versions_creator_idx btree (created_by)`

Checks: `CHECK ((status = ANY (ARRAY['testing', 'active', 'superseded', 'rejected', 'rolled_back'])))`

#### `app.custom_snippets`

Advanced: extra FreeRADIUS settings written by experts. Survive upgrades and are tested before use. Super admin only.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `location` | text |  |  |  |
| `name` | text |  |  |  |
| `content` | text |  |  |  |
| `enabled` | boolean |  | `true` |  |
| `updated_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(name)`

Indexes: `custom_snippets_updated_by_idx btree (updated_by)`

#### `app.nodes`

The servers of this installation: one, or two with high availability.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `name` | text |  |  |  |
| `role` | text |  |  |  |
| `address` | inet |  |  |  |
| `app_version` | text | yes |  |  |
| `freeradius_version` | text | yes |  |  |
| `replication_lag_seconds` | integer | yes |  |  |
| `last_seen_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(name)`

Checks: `CHECK ((role = ANY (ARRAY['primary', 'standby'])))`

#### `app.health_checks`

Latest result of each health check: services, database, directory, disk, certificates, clock, security updates.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `node_id` | uuid |  |  | FK → nodes(id), on delete cascade |
| `check_key` | text |  |  |  |
| `subject` | text |  | `''` |  |
| `status` | text |  |  |  |
| `detail` | jsonb | yes |  |  |
| `checked_at` | timestamptz |  | `now()` |  |

Unique: `(node_id, check_key, subject)`

Checks: `CHECK ((status = ANY (ARRAY['ok', 'warning', 'problem', 'unknown'])))`

#### `app.self_test_runs`

Results of Test a login, Check device, Test connection and the full self-test. Passwords are never stored in input.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `kind` | text |  |  |  |
| `input` | jsonb |  | `'{}'` |  |
| `result` | text |  | `'running'` |  |
| `steps` | jsonb |  | `'[]'` |  |
| `started_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `started_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |

Indexes: `self_test_runs_tenant_idx btree (tenant_id, started_at DESC)`; `self_test_runs_admin_idx btree (started_by)`

Checks: `CHECK ((kind = ANY (ARRAY['full', 'login', 'device', 'directory'])))`; `CHECK ((result = ANY (ARRAY['running', 'passed', 'failed'])))`

#### `app.backup_targets`

Where backups are copied: this server, S3-compatible storage or another server.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `kind` | text |  |  |  |
| `name` | text |  |  |  |
| `config` | jsonb |  | `'{}'` |  |
| `credentials_enc` | bytea | yes |  |  |
| `enabled` | boolean |  | `true` |  |

Checks: `CHECK ((kind = ANY (ARRAY['local', 's3', 'sftp'])))`

#### `app.backups`

List of encrypted backups. The backup password is never stored in clear.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `target_id` | uuid | yes |  | FK → backup_targets(id), on delete set null |
| `trigger` | text |  |  |  |
| `app_version` | text |  |  |  |
| `file_name` | text |  |  |  |
| `size_bytes` | bigint | yes |  |  |
| `sha256` | bytea | yes |  |  |
| `status` | text |  |  |  |
| `error` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `backups_target_idx btree (target_id, created_at DESC)`

Checks: `CHECK ((status = ANY (ARRAY['running', 'done', 'failed'])))`; `CHECK ((trigger = ANY (ARRAY['schedule', 'manual', 'before_update', 'before_restore'])))`

#### `app.update_runs`

One-click updates, each linked to the backup taken before it.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `from_version` | text |  |  |  |
| `to_version` | text |  |  |  |
| `backup_id` | uuid | yes |  | FK → backups(id), on delete set null |
| `status` | text |  |  |  |
| `log` | text | yes |  |  |
| `started_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `started_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |

Indexes: `update_runs_backup_idx btree (backup_id)`; `update_runs_admin_idx btree (started_by)`

Checks: `CHECK ((status = ANY (ARRAY['running', 'done', 'failed', 'rolled_back'])))`

### 5.3 Plans, brands and network devices

```mermaid
erDiagram
  ip_pools {
    uuid id PK
    uuid tenant_id FK
  }
  networks {
    uuid id PK
    uuid tenant_id FK
  }
  network_site_numbers {
    uuid network_id PK,FK
    uuid site_id PK,FK
  }
  networks ||--o{ network_site_numbers : "network_id"
  sites ||--o{ network_site_numbers : "site_id"
  plans {
    uuid id PK
    uuid tenant_id FK
    uuid network_id FK
    uuid personal_devices_network_id FK
    uuid page_network_id FK
    uuid ip_pool_id FK
  }
  ip_pools |o--o{ plans : "ip_pool_id"
  networks |o--o{ plans : "network_id"
  networks |o--o{ plans : "page_network_id"
  networks |o--o{ plans : "personal_devices_network_id"
  tenants ||--o{ plans : "tenant_id"
  plan_hours {
    uuid id PK
    uuid plan_id FK
  }
  plans ||--o{ plan_hours : "plan_id"
  calendar_exceptions {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    uuid plan_id FK
  }
  plans |o--o{ calendar_exceptions : "plan_id"
  sites |o--o{ calendar_exceptions : "site_id"
  pauses {
    uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    uuid device_group_id FK
    uuid created_by FK
  }
  admins |o--o{ pauses : "created_by"
  device_groups |o--o{ pauses : "device_group_id"
  plans |o--o{ pauses : "plan_id"
  admin_scopes {
    uuid id PK
    uuid admin_id FK
    uuid plan_id FK
    uuid device_group_id FK
  }
  admins ||--o{ admin_scopes : "admin_id"
  device_groups |o--o{ admin_scopes : "device_group_id"
  plans |o--o{ admin_scopes : "plan_id"
  brands {
    text key PK
  }
  brand_profiles {
    text key PK
    text brand_key FK
  }
  brands ||--o{ brand_profiles : "brand_key"
  devices {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    text brand_key FK
    text profile FK
    uuid radsec_certificate_id FK
    uuid allow_older_confirmed_by FK
  }
  admins |o--o{ devices : "allow_older_confirmed_by"
  brands ||--o{ devices : "brand_key"
  brand_profiles ||--o{ devices : "profile"
  certificates |o--o{ devices : "radsec_certificate_id"
  sites ||--o{ devices : "site_id"
  tenants ||--o{ devices : "tenant_id"
  unknown_devices {
    inet address PK
  }
  plan_reply_items {
    uuid plan_id PK,FK
    text profile PK,FK
    text part PK
    smallint position PK
  }
  plans ||--o{ plan_reply_items : "plan_id"
  brand_profiles ||--o{ plan_reply_items : "profile"
  network_reply_items {
    uuid network_id PK,FK
    integer vlan_id PK
    text brand_key PK,FK
    smallint position PK
  }
  brands ||--o{ network_reply_items : "brand_key"
  networks ||--o{ network_reply_items : "network_id"
  router_steps {
    uuid device_id PK,FK
    text step PK
    integer vlan_id PK
    uuid confirmed_by FK
  }
  admins |o--o{ router_steps : "confirmed_by"
  devices ||--o{ router_steps : "device_id"
  realm_routes {
    uuid id PK
    uuid tenant_id FK
    uuid certificate_id FK
  }
  certificates |o--o{ realm_routes : "certificate_id"
```

#### `app.ip_pools`

IP address ranges that a plan can hand out.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `first_address` | inet |  |  |  |
| `last_address` | inet |  |  |  |
| `lease_seconds` | integer |  | `3600` |  |

Unique: `(tenant_id, name)`

Checks: `CHECK (((family(first_address) = family(last_address)) AND (first_address <= last_address)))`

#### `app.networks`

Separate networks with a name, for example Staff or Cameras. Plans, device groups, devices and people choose a network, never a number. vlan_id is the usual number; network_site_numbers holds the sites that differ. internet_access belongs here because the router blocks a whole network. for_desk_phones = the switch port gets it as the voice network.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `template_key` | text | yes |  |  |
| `vlan_id` | integer |  |  |  |
| `internet_access` | text |  | `'allowed'` |  |
| `for_desk_phones` | boolean |  | `false` |  |
| `created_at` | timestamptz |  | `now()` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, name)`

Checks: `CHECK ((internet_access = ANY (ARRAY['allowed', 'local_only'])))`; `CHECK (((vlan_id >= 1) AND (vlan_id <= 4094)))`

#### `app.network_site_numbers`

The number of a network at a site where it is not the usual one. NULL = this network does not exist there, so a login that needs it is refused with a plain reason instead of landing in the wrong network.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `network_id` | uuid |  |  | PK; FK → networks(id), on delete cascade |
| `site_id` | uuid |  |  | PK; FK → sites(id), on delete cascade |
| `vlan_id` | integer | yes |  |  |

Indexes: `network_site_numbers_site_idx btree (site_id)`

Checks: `CHECK (((vlan_id >= 1) AND (vlan_id <= 4094)))`

#### `app.plans`

Everything a plan gives its members. NULL means unlimited. A reset_day of 29 to 31 falls on the last day of shorter months. personal_devices_network_id = network for devices without a company certificate. on_limit page = the customer reaches only the "your plan has ended" page; page_network_id is used where the brand has no rule name for it.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `description` | text | yes |  |  |
| `template_key` | text | yes |  |  |
| `priority` | integer |  |  |  |
| `is_default` | boolean |  | `false` |  |
| `down_kbps` | integer | yes |  |  |
| `up_kbps` | integer | yes |  |  |
| `data_limit_bytes` | bigint | yes |  |  |
| `data_period` | text | yes |  |  |
| `time_limit_seconds` | bigint | yes |  |  |
| `time_period` | text | yes |  |  |
| `reset_day` | smallint |  | `1` |  |
| `reset_weekday` | smallint |  | `1` |  |
| `reset_hour` | smallint |  | `0` |  |
| `max_devices` | integer | yes |  |  |
| `on_limit` | text |  | `'block'` |  |
| `slow_down_kbps` | integer | yes |  |  |
| `slow_up_kbps` | integer | yes |  |  |
| `valid_for_seconds` | bigint | yes |  |  |
| `valid_from` | text |  | `'first_login'` |  |
| `idle_timeout_seconds` | integer | yes |  |  |
| `max_session_seconds` | integer | yes |  |  |
| `network_id` | uuid | yes |  | FK → networks(id) |
| `personal_devices_network_id` | uuid | yes |  | FK → networks(id) |
| `page_network_id` | uuid | yes |  | FK → networks(id) |
| `max_registered_devices` | integer | yes |  |  |
| `vpn_second_step` | boolean |  | `false` |  |
| `ip_pool_id` | uuid | yes |  | FK → ip_pools(id) |
| `dns_filter_profile` | text | yes |  |  |
| `price_minor` | bigint | yes |  |  |
| `archived_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, priority) DEFERRABLE INITIALLY DEFERRED`

Indexes: `UNIQUE plans_name_idx btree (tenant_id, lower(name)) WHERE (archived_at IS NULL)`; `UNIQUE plans_one_default btree (tenant_id) WHERE is_default`; `plans_pool_idx btree (ip_pool_id)`; `plans_network_idx btree (network_id)`; `plans_personal_network_idx btree (personal_devices_network_id)`; `plans_page_network_idx btree (page_network_id)`

Checks: `CHECK (((data_limit_bytes IS NULL) = (data_period IS NULL)))`; `CHECK (((time_limit_seconds IS NULL) = (time_period IS NULL)))`; `CHECK (((on_limit <> 'slow') OR ((slow_down_kbps IS NOT NULL) AND (slow_up_kbps IS NOT NULL))))`; `CHECK ((data_limit_bytes > 0))`; `CHECK ((data_period = ANY (ARRAY['day', 'week', 'month', 'total'])))`; `CHECK ((down_kbps > 0))`; `CHECK ((idle_timeout_seconds > 0))`; `CHECK ((max_devices > 0))`; `CHECK ((max_registered_devices > 0))`; `CHECK ((max_session_seconds > 0))`; `CHECK ((on_limit = ANY (ARRAY['block', 'slow', 'page'])))`; `CHECK ((price_minor >= 0))`; `CHECK (((reset_day >= 1) AND (reset_day <= 31)))`; `CHECK (((reset_hour >= 0) AND (reset_hour <= 23)))`; `CHECK (((reset_weekday >= 1) AND (reset_weekday <= 7)))`; `CHECK ((slow_down_kbps > 0))`; `CHECK ((slow_up_kbps > 0))`; `CHECK ((time_limit_seconds > 0))`; `CHECK ((time_period = ANY (ARRAY['day', 'month', 'total'])))`; `CHECK ((up_kbps > 0))`; `CHECK ((valid_for_seconds > 0))`; `CHECK ((valid_from = ANY (ARRAY['first_login', 'creation'])))`

#### `app.plan_hours`

Allowed hours, in the site or organization time zone. No rows means any time. end_time before start_time crosses midnight.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `plan_id` | uuid |  |  | FK → plans(id), on delete cascade |
| `weekdays` | smallint[] |  |  |  |
| `start_time` | time |  |  |  |
| `end_time` | time |  |  |  |

Indexes: `plan_hours_plan_idx btree (plan_id)`

#### `app.calendar_exceptions`

Special days: closed, or other hours. Only for plans with allowed hours. The most exact entry wins: plan and site, then plan, then site, then all.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `site_id` | uuid | yes |  | FK → sites(id), on delete cascade |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete cascade |
| `name` | text |  |  |  |
| `first_day` | date |  |  |  |
| `last_day` | date |  |  |  |
| `kind` | text |  |  |  |
| `start_time` | time | yes |  |  |
| `end_time` | time | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `calendar_exceptions_tenant_idx btree (tenant_id, first_day)`; `calendar_exceptions_site_idx btree (site_id)`; `calendar_exceptions_plan_idx btree (plan_id)`

Checks: `CHECK ((first_day <= last_day))`; `CHECK (((kind = 'other_hours') = ((start_time IS NOT NULL) AND (end_time IS NOT NULL))))`; `CHECK (((kind = 'other_hours') OR ((start_time IS NULL) AND (end_time IS NULL))))`; `CHECK ((kind = ANY (ARRAY['closed', 'other_hours'])))`

#### `app.pauses`

Internet paused for a plan or device group, for example by a teacher. Always with an end. Resume sets ends_at to now.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete cascade |
| `device_group_id` | uuid | yes |  | FK → device_groups(id), on delete cascade |
| `starts_at` | timestamptz |  | `now()` |  |
| `ends_at` | timestamptz |  |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `pauses_plan_idx btree (plan_id, ends_at)`; `pauses_group_idx btree (device_group_id, ends_at)`; `pauses_admin_idx btree (created_by)`; `pauses_tenant_idx btree (tenant_id)`

Checks: `CHECK ((num_nonnulls(plan_id, device_group_id) = 1))`; `CHECK ((ends_at > starts_at))`

#### `app.admin_scopes`

The plans and device groups that an admin with the role Teacher may see and pause.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `admin_id` | uuid |  |  | FK → admins(id), on delete cascade |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete cascade |
| `device_group_id` | uuid | yes |  | FK → device_groups(id), on delete cascade |

Unique: `NULLS NOT DISTINCT (admin_id, plan_id, device_group_id)`

Indexes: `admin_scopes_plan_idx btree (plan_id)`; `admin_scopes_group_idx btree (device_group_id)`

Checks: `CHECK ((num_nonnulls(plan_id, device_group_id) = 1))`

#### `app.brands`

Brand definition files (brands/<key>/brand.yaml) loaded at start-up. The files are the source of truth.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `key` | text |  |  | PK |
| `name` | text |  |  |  |
| `schema_version` | integer |  |  |  |
| `definition` | jsonb |  |  |  |
| `checksum` | bytea |  |  |  |
| `source` | text |  | `'builtin'` |  |
| `sort_order` | integer |  | `100` |  |
| `loaded_at` | timestamptz |  | `now()` |  |

Checks: `CHECK ((source = ANY (ARRAY['builtin', 'custom'])))`

#### `app.brand_profiles`

How the answers for a router are written. Usually one per brand; a model that wants other answers has its own (key brand/model).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `key` | text |  |  | PK |
| `brand_key` | text |  |  | FK → brands(key), on delete cascade |
| `vpn_looks_like_login` | boolean |  | `false` |  |
| `can_disconnect` | boolean |  | `true` |  |
| `can_change_speed` | boolean |  | `true` |  |
| `data_limit` | jsonb |  | `'[]'` |  |

Indexes: `brand_profiles_brand_idx btree (brand_key)`

#### `app.devices`

Network devices: routers, access points and switches (RADIUS clients). The address is unique in the whole installation because it is how FreeRADIUS recognizes a UDP device. when_server_down = what the admin says the router does when this server is off (NULL = not said yet).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `site_id` | uuid |  |  | FK → sites(id) |
| `brand_key` | text |  |  | FK → brands(key) |
| `profile` | text |  |  | FK → brand_profiles(key) |
| `kind` | text |  | `'router'` |  |
| `model` | text | yes |  |  |
| `name` | text |  |  |  |
| `location_note` | text | yes |  |  |
| `connection` | text |  | `'udp'` |  |
| `address` | inet | yes |  |  |
| `secret_enc` | bytea | yes |  |  |
| `radsec_certificate_id` | uuid | yes |  | FK → certificates(id) |
| `coa_address` | inet | yes |  |  |
| `coa_port` | integer | yes |  |  |
| `allow_older` | boolean |  | `false` |  |
| `allow_older_confirmed_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `sends_message_authenticator` | boolean | yes |  |  |
| `feature_overrides` | jsonb |  | `'{}'` |  |
| `interim_seconds` | integer |  | `300` |  |
| `when_server_down` | text | yes |  |  |
| `enabled` | boolean |  | `true` |  |
| `last_seen_at` | timestamptz | yes |  |  |
| `last_accounting_at` | timestamptz | yes |  |  |
| `last_boot_at` | timestamptz | yes |  |  |
| `deleted_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `UNIQUE devices_address_idx btree (address) WHERE ((connection = 'udp') AND (deleted_at IS NULL))`; `UNIQUE devices_name_idx btree (tenant_id, lower(name)) WHERE (deleted_at IS NULL)`; `devices_site_idx btree (site_id)`; `devices_brand_idx btree (brand_key)`; `devices_admin_idx btree (allow_older_confirmed_by)`; `UNIQUE devices_radsec_idx btree (radsec_certificate_id) WHERE (radsec_certificate_id IS NOT NULL)`

Checks: `CHECK ((((connection = 'udp') AND (address IS NOT NULL) AND (secret_enc IS NOT NULL)) OR ((connection = 'radsec') AND (radsec_certificate_id IS NOT NULL))))`; `CHECK (((coa_port >= 1) AND (coa_port <= 65535)))`; `CHECK ((connection = ANY (ARRAY['udp', 'radsec'])))`; `CHECK (((interim_seconds >= 60) AND (interim_seconds <= 3600)))`; `CHECK ((kind = ANY (ARRAY['router', 'access_point', 'controller', 'switch'])))`; `CHECK ((when_server_down = ANY (ARRAY['refuse', 'known_devices', 'everyone'])))`

#### `app.unknown_devices`

Addresses that tried to talk to the server but are not added yet. Capped at 1000 rows, oldest removed first.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `address` | inet |  |  | PK |
| `first_seen_at` | timestamptz |  | `now()` |  |
| `last_seen_at` | timestamptz |  | `now()` |  |
| `attempts` | bigint |  | `1` |  |
| `dismissed_at` | timestamptz | yes |  |  |

#### `app.plan_reply_items`

Compiled from plan + brand definition whenever either changes, in the same transaction. FreeRADIUS only reads it.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `plan_id` | uuid |  |  | PK; FK → plans(id), on delete cascade |
| `profile` | text |  |  | PK; FK → brand_profiles(key), on delete cascade |
| `part` | text |  | `'normal'` | PK |
| `position` | smallint |  |  | PK |
| `attribute` | text |  |  |  |
| `op` | text |  | `':='` |  |
| `value` | text |  |  |  |

Indexes: `plan_reply_items_profile_idx btree (profile)`

Checks: `CHECK ((part = ANY (ARRAY['normal', 'slow', 'page'])))`

#### `app.network_reply_items`

Compiled answer for each network, per number in use and brand. Kept apart from the plan, because a device, group or person can have another network. replaces_plan_role = this brand accepts only one role, so the plan's role is not sent as well.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `network_id` | uuid |  |  | PK; FK → networks(id), on delete cascade |
| `vlan_id` | integer |  |  | PK |
| `brand_key` | text |  |  | PK; FK → brands(key), on delete cascade |
| `position` | smallint |  |  | PK |
| `attribute` | text |  |  |  |
| `op` | text |  | `':='` |  |
| `value` | text |  |  |  |
| `replaces_plan_role` | boolean |  | `false` |  |

Indexes: `network_reply_items_brand_idx btree (brand_key)`

Checks: `CHECK (((vlan_id >= 1) AND (vlan_id <= 4094)))`

#### `app.router_steps`

Steps that only a person can do in the router, ticked as done. The system cannot check them, so the screen says "Confirmed by Mona on 3 May", never "Internet is blocked". vlan_id 0 = not about one network. If the number of a network changes, its tick no longer matches and the warning returns.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `device_id` | uuid |  |  | PK; FK → devices(id), on delete cascade |
| `step` | text |  |  | PK |
| `vlan_id` | integer |  | `0` | PK |
| `confirmed_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `confirmed_at` | timestamptz |  | `now()` |  |

Indexes: `router_steps_admin_idx btree (confirmed_by)`

Checks: `CHECK ((step = ANY (ARRAY['block_internet', 'ended_page', 'server_down'])))`; `CHECK (((vlan_id >= 0) AND (vlan_id <= 4094)))`

#### `app.realm_routes`

Advanced: forward logins of other domains to another RADIUS server.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `realm` | citext |  |  |  |
| `protocol` | text |  |  |  |
| `host` | text |  |  |  |
| `port` | integer |  |  |  |
| `secret_enc` | bytea | yes |  |  |
| `certificate_id` | uuid | yes |  | FK → certificates(id) |
| `strip_realm` | boolean |  | `false` |  |
| `priority` | smallint |  | `1` |  |
| `enabled` | boolean |  | `true` |  |

Unique: `(realm, priority)`

Indexes: `realm_routes_tenant_idx btree (tenant_id)`; `realm_routes_cert_idx btree (certificate_id)`

Checks: `CHECK ((protocol = ANY (ARRAY['udp', 'radsec'])))`

### 5.4 Users and directories

```mermaid
erDiagram
  directories {
    uuid id PK
    uuid tenant_id FK
  }
  tenants ||--o{ directories : "tenant_id"
  directory_groups {
    uuid id PK
    uuid directory_id FK
    uuid plan_id FK
  }
  directories ||--o{ directory_groups : "directory_id"
  plans |o--o{ directory_groups : "plan_id"
  directory_sync_runs {
    uuid id PK
    uuid directory_id FK
  }
  directories ||--o{ directory_sync_runs : "directory_id"
  users {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    uuid directory_id FK
    uuid plan_id FK
  }
  directories |o--o{ users : "directory_id"
  plans |o--o{ users : "plan_id"
  sites |o--o{ users : "site_id"
  tenants ||--o{ users : "tenant_id"
  user_credentials {
    uuid user_id PK,FK
  }
  users ||--o| user_credentials : "user_id"
  user_overrides {
    uuid user_id PK,FK
    uuid network_id FK
  }
  networks |o--o{ user_overrides : "network_id"
  users ||--o| user_overrides : "user_id"
  user_reply_items {
    uuid user_id PK,FK
    text profile PK,FK
    text part PK
    smallint position PK
  }
  brand_profiles ||--o{ user_reply_items : "profile"
  users ||--o{ user_reply_items : "user_id"
  allowance_adjustments {
    uuid id PK
    uuid user_id FK
    uuid client_device_id FK
    uuid created_by FK
  }
  client_devices |o--o{ allowance_adjustments : "client_device_id"
  admins |o--o{ allowance_adjustments : "created_by"
  users |o--o{ allowance_adjustments : "user_id"
  device_groups {
    uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    uuid network_id FK
  }
  networks |o--o{ device_groups : "network_id"
  plans |o--o{ device_groups : "plan_id"
  client_devices {
    uuid id PK
    uuid tenant_id FK
    uuid user_id FK
    uuid device_group_id FK
    uuid plan_id FK
    uuid site_id FK
    uuid network_id FK
  }
  device_groups |o--o{ client_devices : "device_group_id"
  networks |o--o{ client_devices : "network_id"
  plans |o--o{ client_devices : "plan_id"
  sites |o--o{ client_devices : "site_id"
  users |o--o{ client_devices : "user_id"
  departures {
    uuid user_id PK,FK
    uuid created_by FK
  }
  admins |o--o{ departures : "created_by"
  users ||--o| departures : "user_id"
  user_second_factors {
    uuid user_id PK,FK
  }
  users ||--o| user_second_factors : "user_id"
  wifi_networks {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    uuid unknown_devices_group_id FK
  }
  sites |o--o{ wifi_networks : "site_id"
  device_groups |o--o{ wifi_networks : "unknown_devices_group_id"
  wifi_network_access {
    uuid id PK
    uuid wifi_network_id FK
    uuid plan_id FK
    uuid directory_group_id FK
  }
  directory_groups |o--o{ wifi_network_access : "directory_group_id"
  plans |o--o{ wifi_network_access : "plan_id"
  wifi_networks ||--o{ wifi_network_access : "wifi_network_id"
  blocks {
    uuid id PK
    uuid tenant_id FK
    uuid user_id FK
    uuid created_by FK
  }
  admins |o--o{ blocks : "created_by"
  users |o--o{ blocks : "user_id"
  login_throttle {
    uuid tenant_id PK,FK
    text subject PK
  }
  portal_sessions {
    uuid id PK
    uuid user_id FK
  }
  users ||--o{ portal_sessions : "user_id"
  one_time_tokens {
    uuid id PK
    uuid tenant_id FK
    uuid user_id FK
    uuid admin_id FK
    uuid guest_request_id FK
  }
  admins |o--o{ one_time_tokens : "admin_id"
  guest_requests |o--o{ one_time_tokens : "guest_request_id"
  users |o--o{ one_time_tokens : "user_id"
```

#### `app.directories`

Connections to Active Directory, Google Workspace, Microsoft Entra ID and other LDAP servers.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `kind` | text |  |  |  |
| `name` | text |  |  |  |
| `servers` | text[] |  | `'{}'` |  |
| `base_dn` | text | yes |  |  |
| `bind_dn` | text | yes |  |  |
| `bind_password_enc` | bytea | yes |  |  |
| `client_certificate_enc` | bytea | yes |  |  |
| `client_key_enc` | bytea | yes |  |  |
| `ca_certificate` | text | yes |  |  |
| `domain_joined` | boolean |  | `false` |  |
| `allowed_domains` | text[] |  | `'{}'` |  |
| `attribute_map` | jsonb |  | `'{}'` |  |
| `sync_interval_seconds` | integer |  | `3600` |  |
| `cache_seconds` | integer |  | `300` |  |
| `enabled` | boolean |  | `true` |  |
| `last_sync_at` | timestamptz | yes |  |  |
| `last_error` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, name)`

Checks: `CHECK ((kind = ANY (ARRAY['active_directory', 'google', 'entra_ds', 'entra_certificate', 'ldap'])))`

#### `app.directory_groups`

Groups and OUs found in a directory, the plan each one gives, and whether it is on the allowed list. If a user matches several, plans.priority decides.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `directory_id` | uuid |  |  | FK → directories(id), on delete cascade |
| `external_id` | text |  |  |  |
| `dn` | text | yes |  |  |
| `name` | text |  |  |  |
| `is_ou` | boolean |  | `false` |  |
| `allowed` | boolean |  | `false` |  |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete set null |

Unique: `(directory_id, external_id)`

Indexes: `directory_groups_plan_idx btree (plan_id)`

#### `app.directory_sync_runs`

History behind Last sync and Sync now.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `directory_id` | uuid |  |  | FK → directories(id), on delete cascade |
| `started_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |
| `status` | text |  | `'running'` |  |
| `added` | integer |  | `0` |  |
| `updated` | integer |  | `0` |  |
| `removed` | integer |  | `0` |  |
| `error` | text | yes |  |  |

Indexes: `directory_sync_runs_idx btree (directory_id, started_at DESC)`

Checks: `CHECK ((status = ANY (ARRAY['running', 'done', 'failed'])))`

#### `app.users`

Everyone and everything that can connect. Vouchers and password-less devices are users too, so plans, usage and history work the same for all. deleted_at supports Undo; rows are purged after 24 hours.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `kind` | text |  | `'person'` |  |
| `username` | citext |  |  |  |
| `full_name` | text | yes |  |  |
| `email` | citext | yes |  |  |
| `phone` | text | yes |  |  |
| `language` | text | yes |  |  |
| `site_id` | uuid | yes |  | FK → sites(id), on delete set null |
| `directory_id` | uuid | yes |  | FK → directories(id), on delete cascade |
| `external_id` | text | yes |  |  |
| `reference_number` | text | yes |  |  |
| `fixed_ipv4` | inet | yes |  |  |
| `fixed_ipv6_prefix` | cidr | yes |  |  |
| `directory_state` | text | yes |  |  |
| `plan_id` | uuid | yes |  | FK → plans(id) |
| `plan_source` | text |  | `'manual'` |  |
| `status` | text |  | `'active'` |  |
| `paused_until` | timestamptz | yes |  |  |
| `expires_at` | timestamptz | yes |  |  |
| `first_login_at` | timestamptz | yes |  |  |
| `last_login_at` | timestamptz | yes |  |  |
| `failed_logins` | integer |  | `0` |  |
| `locked_until` | timestamptz | yes |  |  |
| `notes` | text | yes |  |  |
| `deleted_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(directory_id, external_id)`

Indexes: `UNIQUE users_username_idx btree (tenant_id, username) WHERE (deleted_at IS NULL)`; `users_plan_idx btree (plan_id)`; `users_site_idx btree (site_id)`; `users_expiry_idx btree (expires_at) WHERE (deleted_at IS NULL)`; `users_search_idx gin (((((((username) \|\| ' ') \|\| COALESCE(full_name, '')) \|\| ' ') \|\| COALESCE((email), ''))) gin_trgm_ops)`; `UNIQUE users_reference_idx btree (tenant_id, reference_number) WHERE (deleted_at IS NULL)`; `UNIQUE users_ipv4_idx btree (tenant_id, fixed_ipv4) WHERE (deleted_at IS NULL)`; `UNIQUE users_ipv6_idx btree (tenant_id, fixed_ipv6_prefix) WHERE (deleted_at IS NULL)`

Checks: `CHECK ((directory_state = ANY (ARRAY['ok', 'disabled', 'locked', 'expired', 'password_expired', 'missing'])))`; `CHECK ((family(fixed_ipv4) = 4))`; `CHECK ((family((fixed_ipv6_prefix)::inet) = 6))`; `CHECK ((kind = ANY (ARRAY['person', 'guest', 'voucher'])))`; `CHECK ((plan_source = ANY (ARRAY['manual', 'directory', 'default'])))`; `CHECK ((status = ANY (ARRAY['active', 'paused', 'disabled'])))`

#### `app.user_credentials`

Login secrets for local users. A chosen password is stored only as a hash. generated_secret_enc holds system-made codes (vouchers, VPN password for older CHAP devices), encrypted.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `nt_hash_enc` | bytea | yes |  |  |
| `pbkdf2_sha256` | text | yes |  |  |
| `generated_secret_enc` | bytea | yes |  |  |
| `must_change` | boolean |  | `false` |  |
| `changed_at` | timestamptz |  | `now()` |  |

#### `app.user_overrides`

Personal limits that replace the plan's limits. NULL means use the plan; names in unlimited remove that limit.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `down_kbps` | integer | yes |  |  |
| `up_kbps` | integer | yes |  |  |
| `data_limit_bytes` | bigint | yes |  |  |
| `time_limit_seconds` | bigint | yes |  |  |
| `max_devices` | integer | yes |  |  |
| `network_id` | uuid | yes |  | FK → networks(id) |
| `unlimited` | text[] |  | `'{}'` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Indexes: `user_overrides_network_idx btree (network_id)`

Checks: `CHECK ((data_limit_bytes > 0))`; `CHECK ((down_kbps > 0))`; `CHECK ((max_devices > 0))`; `CHECK ((time_limit_seconds > 0))`; `CHECK ((up_kbps > 0))`

#### `app.user_reply_items`

Same as plan_reply_items, only for users with personal limits.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `profile` | text |  |  | PK; FK → brand_profiles(key), on delete cascade |
| `part` | text |  | `'normal'` | PK |
| `position` | smallint |  |  | PK |
| `attribute` | text |  |  |  |
| `op` | text |  | `':='` |  |
| `value` | text |  |  |  |

Indexes: `user_reply_items_profile_idx btree (profile)`

Checks: `CHECK ((part = ANY (ARRAY['normal', 'slow', 'page'])))`

#### `app.allowance_adjustments`

Add 1 GB more, and Reset usage. Valid only for the period that starts at period_start (-infinity for a one-time allowance). A reset keeps what was used until then in amount and takes it off, so the history of usage stays true.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `client_device_id` | uuid | yes |  | FK → client_devices(id), on delete cascade |
| `kind` | text |  |  |  |
| `amount` | bigint |  |  |  |
| `period_start` | timestamptz |  |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `allowance_adjustments_user_idx btree (user_id, period_start)`; `allowance_adjustments_admin_idx btree (created_by)`; `allowance_adjustments_device_idx btree (client_device_id)`

Checks: `CHECK ((amount > 0))`; `CHECK ((num_nonnulls(user_id, client_device_id) = 1))`; `CHECK ((kind = ANY (ARRAY['extra_data', 'extra_time', 'reset_data', 'reset_time'])))`

#### `app.device_groups`

Groups of devices without a password, for example Printers or Cameras, with their own plan, separate network and personal Wi-Fi password. NULL = not decided here, so the plan decides.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `template_key` | text | yes |  |  |
| `plan_id` | uuid | yes |  | FK → plans(id) |
| `network_id` | uuid | yes |  | FK → networks(id) |
| `wifi_password_enc` | bytea | yes |  |  |
| `wifi_password_changed_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, name)`

Indexes: `device_groups_plan_idx btree (plan_id)`; `device_groups_network_idx btree (network_id)`

#### `app.client_devices`

Phones, laptops, printers and so on. A device without an owner (user_id NULL) must be allowed to connect by its address. may_skip_login = connects without a typed login. plan_id and network_id are optional and win over the group. For a code that many people share (voucher_batches.people_per_code), each device is one person: it belongs to the code and its usage is counted for itself.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `device_group_id` | uuid | yes |  | FK → device_groups(id) |
| `plan_id` | uuid | yes |  | FK → plans(id) |
| `site_id` | uuid | yes |  | FK → sites(id), on delete set null |
| `mac` | macaddr |  |  |  |
| `label` | text | yes |  |  |
| `device_type` | text | yes |  |  |
| `location_note` | text | yes |  |  |
| `source` | text |  |  |  |
| `may_skip_login` | boolean |  | `false` |  |
| `network_id` | uuid | yes |  | FK → networks(id) |
| `wifi_password_enc` | bytea | yes |  |  |
| `wifi_password_changed_at` | timestamptz | yes |  |  |
| `fixed_ipv4` | inet | yes |  |  |
| `fixed_ipv6_prefix` | cidr | yes |  |  |
| `status` | text |  | `'active'` |  |
| `paused_reason` | text | yes |  |  |
| `expires_at` | timestamptz | yes |  |  |
| `is_random_mac` | boolean | yes | `generated` |  |
| `remembered_until` | timestamptz | yes |  |  |
| `first_seen_at` | timestamptz | yes |  |  |
| `last_seen_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(user_id, mac)`

Indexes: `UNIQUE client_devices_login_idx btree (tenant_id, mac) WHERE may_skip_login`; `client_devices_mac_idx btree (tenant_id, mac)`; `client_devices_group_idx btree (device_group_id)`; `client_devices_plan_idx btree (plan_id)`; `client_devices_network_idx btree (network_id)`; `UNIQUE client_devices_ipv4_idx btree (tenant_id, fixed_ipv4)`; `UNIQUE client_devices_ipv6_idx btree (tenant_id, fixed_ipv6_prefix)`; `client_devices_site_idx btree (site_id)`

Checks: `CHECK (((user_id IS NOT NULL) OR may_skip_login))`; `CHECK (((paused_reason IS NULL) OR (status = 'paused')))`; `CHECK ((may_skip_login OR ((device_group_id IS NULL) AND (plan_id IS NULL) AND (network_id IS NULL) AND (wifi_password_enc IS NULL))))`; `CHECK ((family(fixed_ipv4) = 4))`; `CHECK ((family((fixed_ipv6_prefix)::inet) = 6))`; `CHECK ((paused_reason = ANY (ARRAY['admin', 'not_seen', 'owner_left'])))`; `CHECK ((source = ANY (ARRAY['admin', 'import', 'self_registered', 'seen'])))`; `CHECK ((status = ANY (ARRAY['active', 'paused'])))`

#### `app.departures`

This person is leaving: at leaves_at the account is disabled, connections are ended, certificates cancelled, devices paused and Wi-Fi passwords changed. keep_device_ids stay, without an owner. result lists what was done.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `leaves_at` | timestamptz |  |  |  |
| `reason` | text |  | `'admin'` |  |
| `keep_device_ids` | uuid[] |  | `'{}'` |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |
| `done_at` | timestamptz | yes |  |  |
| `result` | jsonb |  | `'{}'` |  |

Indexes: `departures_due_idx btree (leaves_at) WHERE (done_at IS NULL)`; `departures_admin_idx btree (created_by)`

Checks: `CHECK ((reason = ANY (ARRAY['admin', 'directory'])))`

#### `app.user_second_factors`

Authenticator app for VPN logins (plans.vpn_second_step). last_used_step stops a code from being used twice.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `totp_secret_enc` | bytea |  |  |  |
| `confirmed_at` | timestamptz | yes |  |  |
| `last_used_step` | bigint | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

#### `app.wifi_networks`

The Wi-Fi names of the organization, plus one entry for cables per site, and how people and devices connect to each. A device that connects by its address is accepted only on personal_password, shared_password and guest networks and on cables, never on secure ones. unknown_devices_group_id = devices not on the list join this group (off by default).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `site_id` | uuid | yes |  | FK → sites(id), on delete cascade |
| `ssid` | text | yes |  |  |
| `kind` | text |  |  |  |
| `unknown_devices_group_id` | uuid | yes |  | FK → device_groups(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `NULLS NOT DISTINCT (tenant_id, site_id, ssid)`

Indexes: `wifi_networks_site_idx btree (site_id)`; `wifi_networks_group_idx btree (unknown_devices_group_id)`

Checks: `CHECK (((unknown_devices_group_id IS NULL) OR (kind = ANY (ARRAY['personal_password', 'shared_password', 'cable']))))`; `CHECK (((kind = 'cable') = (ssid IS NULL)))`; `CHECK ((kind = ANY (ARRAY['secure', 'personal_password', 'shared_password', 'guest', 'cable'])))`

#### `app.wifi_network_access`

Who may use a Wi-Fi name: members of these plans or directory groups. No rows = everyone.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `wifi_network_id` | uuid |  |  | FK → wifi_networks(id), on delete cascade |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete cascade |
| `directory_group_id` | uuid | yes |  | FK → directory_groups(id), on delete cascade |

Unique: `NULLS NOT DISTINCT (wifi_network_id, plan_id, directory_group_id)`

Indexes: `wifi_network_access_plan_idx btree (plan_id)`; `wifi_network_access_group_idx btree (directory_group_id)`

Checks: `CHECK ((num_nonnulls(plan_id, directory_group_id) = 1))`

#### `app.blocks`

Block list for users and devices.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `mac` | macaddr | yes |  |  |
| `reason` | text | yes |  |  |
| `blocked_until` | timestamptz | yes |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `UNIQUE blocks_mac_idx btree (tenant_id, mac) WHERE (mac IS NOT NULL)`; `UNIQUE blocks_user_idx btree (user_id) WHERE (user_id IS NOT NULL)`; `blocks_admin_idx btree (created_by)`

Checks: `CHECK ((num_nonnulls(user_id, mac) = 1))`

#### `app.login_throttle`

Recent wrong passwords per user name and per device address (subject = user:… or mac:…). Slows down password guessing.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `tenant_id` | uuid |  |  | PK; FK → tenants(id), on delete cascade |
| `subject` | text |  |  | PK |
| `window_start` | timestamptz |  |  |  |
| `failures` | integer |  | `0` |  |
| `blocked_until` | timestamptz | yes |  |  |

#### `app.portal_sessions`

Sign-ins to the My account pages.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `user_id` | uuid |  |  | FK → users(id), on delete cascade |
| `token_hash` | bytea |  |  |  |
| `csrf_hash` | bytea |  |  |  |
| `ip` | inet | yes |  |  |
| `expires_at` | timestamptz |  |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(token_hash)`

Indexes: `portal_sessions_user_idx btree (user_id)`

#### `app.one_time_tokens`

Short-lived links and codes sent by email or SMS. Only hashes are stored.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `purpose` | text |  |  |  |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `admin_id` | uuid | yes |  | FK → admins(id), on delete cascade |
| `guest_request_id` | uuid | yes |  | FK → guest_requests(id), on delete cascade |
| `token_hash` | bytea |  |  |  |
| `attempts` | smallint |  | `0` |  |
| `expires_at` | timestamptz |  |  |  |
| `used_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(token_hash)`

Indexes: `one_time_tokens_tenant_idx btree (tenant_id)`; `one_time_tokens_user_idx btree (user_id)`; `one_time_tokens_admin_idx btree (admin_id)`; `one_time_tokens_guest_idx btree (guest_request_id)`

Checks: `CHECK ((purpose = ANY (ARRAY['password_reset', 'admin_password_reset', 'admin_invite', 'guest_code', 'sponsor_approval', 'device_setup'])))`

### 5.5 Vouchers, sales and guests

```mermaid
erDiagram
  voucher_batches {
    uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    uuid site_id FK
    uuid created_by FK
  }
  admins |o--o{ voucher_batches : "created_by"
  plans ||--o{ voucher_batches : "plan_id"
  sites |o--o{ voucher_batches : "site_id"
  vouchers {
    uuid user_id PK,FK
    uuid batch_id FK
  }
  voucher_batches ||--o{ vouchers : "batch_id"
  users ||--o| vouchers : "user_id"
  sales {
    uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    uuid user_id FK
    uuid site_id FK
    uuid refunds_sale_id FK
    uuid sold_by FK
  }
  plans |o--o{ sales : "plan_id"
  sales |o--o{ sales : "refunds_sale_id"
  sites |o--o{ sales : "site_id"
  admins |o--o{ sales : "sold_by"
  users |o--o{ sales : "user_id"
  guest_pages {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    uuid logo_file_id FK
    uuid background_file_id FK
    uuid signup_plan_id FK
  }
  files |o--o{ guest_pages : "background_file_id"
  files |o--o{ guest_pages : "logo_file_id"
  plans |o--o{ guest_pages : "signup_plan_id"
  sites |o--o{ guest_pages : "site_id"
  guest_page_texts {
    uuid id PK
    uuid guest_page_id FK
  }
  guest_pages ||--o{ guest_page_texts : "guest_page_id"
  allowed_sites {
    uuid id PK
    uuid guest_page_id FK
  }
  guest_pages ||--o{ allowed_sites : "guest_page_id"
  guest_stays {
    uuid id PK
    uuid tenant_id FK
    uuid site_id FK
    uuid user_id FK
  }
  sites ||--o{ guest_stays : "site_id"
  users ||--o| guest_stays : "user_id"
  guest_requests {
    uuid id PK
    uuid tenant_id FK
    uuid guest_page_id FK
    uuid user_id FK
  }
  guest_pages ||--o{ guest_requests : "guest_page_id"
  users |o--o{ guest_requests : "user_id"
  consents {
    uuid id PK
    uuid tenant_id FK
    uuid text_id FK
    uuid user_id FK
  }
  guest_page_texts ||--o{ consents : "text_id"
  users |o--o{ consents : "user_id"
```

#### `app.voucher_batches`

One Create vouchers action.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `plan_id` | uuid |  |  | FK → plans(id) |
| `site_id` | uuid | yes |  | FK → sites(id), on delete set null |
| `name` | text |  |  |  |
| `quantity` | integer |  |  |  |
| `code_length` | smallint |  | `8` |  |
| `valid_for_seconds` | bigint | yes |  |  |
| `valid_from` | text |  | `'first_login'` |  |
| `use_before` | timestamptz | yes |  |  |
| `people_per_code` | integer |  | `1` |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `voucher_batches_tenant_idx btree (tenant_id, created_at DESC)`; `voucher_batches_plan_idx btree (plan_id)`; `voucher_batches_site_idx btree (site_id)`; `voucher_batches_admin_idx btree (created_by)`

Checks: `CHECK (((code_length >= 6) AND (code_length <= 16)))`; `CHECK (((people_per_code >= 1) AND (people_per_code <= 10000)))`; `CHECK (((quantity >= 1) AND (quantity <= 5000)))`; `CHECK ((valid_from = ANY (ARRAY['first_login', 'creation'])))`

#### `app.vouchers`

Voucher details. The code is the user name of the linked users row.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `user_id` | uuid |  |  | PK; FK → users(id), on delete cascade |
| `batch_id` | uuid |  |  | FK → voucher_batches(id), on delete cascade |
| `serial` | integer |  |  |  |
| `status` | text |  | `'unused'` |  |
| `printed_at` | timestamptz | yes |  |  |

Unique: `(batch_id, serial)`

Indexes: `vouchers_status_idx btree (batch_id, status)`

Checks: `CHECK ((status = ANY (ARRAY['unused', 'in_use', 'expired', 'cancelled'])))`

#### `app.sales`

Prepaid sales for the sales report. Amounts are in the smallest currency unit. A refund is a negative sale.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `plan_id` | uuid | yes |  | FK → plans(id), on delete set null |
| `user_id` | uuid | yes |  | FK → users(id), on delete set null |
| `site_id` | uuid | yes |  | FK → sites(id), on delete set null |
| `description` | text |  |  |  |
| `amount_minor` | bigint |  |  |  |
| `currency` | char(3) |  |  |  |
| `method` | text |  | `'cash'` |  |
| `refunds_sale_id` | uuid | yes |  | FK → sales(id) |
| `sold_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `sold_at` | timestamptz |  | `now()` |  |

Indexes: `sales_tenant_idx btree (tenant_id, sold_at DESC)`; `sales_plan_idx btree (plan_id)`; `sales_user_idx btree (user_id)`; `sales_site_idx btree (site_id)`; `sales_admin_idx btree (sold_by)`; `sales_refund_idx btree (refunds_sale_id)`

#### `app.guest_pages`

Look and rules of the guest login page. site_id NULL is the default page.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `site_id` | uuid | yes |  | FK → sites(id), on delete cascade |
| `host_name` | text | yes |  |  |
| `logo_file_id` | uuid | yes |  | FK → files(id), on delete set null |
| `background_file_id` | uuid | yes |  | FK → files(id), on delete set null |
| `primary_color` | text |  | `'#0F766E'` |  |
| `methods` | text[] |  | `'{account,voucher}'` |  |
| `signup_plan_id` | uuid | yes |  | FK → plans(id), on delete set null |
| `sponsor_domains` | text[] |  | `'{}'` |  |
| `remember_device_days` | integer | yes |  |  |
| `require_terms` | boolean |  | `true` |  |
| `require_consent` | boolean |  | `true` |  |
| `redirect_url` | text | yes |  |  |

Unique: `NULLS NOT DISTINCT (tenant_id, site_id)`

Indexes: `guest_pages_site_idx btree (site_id)`; `guest_pages_logo_idx btree (logo_file_id)`; `guest_pages_bg_idx btree (background_file_id)`; `guest_pages_plan_idx btree (signup_plan_id)`

#### `app.guest_page_texts`

Editable texts per language. A change creates a new version, so each consent points to the exact text that was shown.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `guest_page_id` | uuid |  |  | FK → guest_pages(id), on delete cascade |
| `language` | text |  |  |  |
| `version` | integer |  | `1` |  |
| `title` | text |  |  |  |
| `welcome` | text | yes |  |  |
| `terms` | text | yes |  |  |
| `privacy_notice` | text | yes |  |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(guest_page_id, language, version)`

#### `app.allowed_sites`

Sites guests may reach before logging in (walled garden).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `guest_page_id` | uuid |  |  | FK → guest_pages(id), on delete cascade |
| `host` | text |  |  |  |
| `reason` | text |  |  |  |
| `is_automatic` | boolean |  | `true` |  |

Unique: `(guest_page_id, host)`

#### `app.guest_stays`

Hotel guests who sign in with room number and last name. One guest account per stay holds the plan, so the room shares one allowance. It expires at leaves_at.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `site_id` | uuid |  |  | FK → sites(id), on delete cascade |
| `room` | text |  |  |  |
| `last_name` | text |  |  |  |
| `user_id` | uuid |  |  | FK → users(id), on delete cascade |
| `arrives_at` | timestamptz |  |  |  |
| `leaves_at` | timestamptz |  |  |  |
| `source` | text |  |  |  |
| `external_id` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, site_id, external_id)`; `(user_id)`

Indexes: `guest_stays_room_idx btree (site_id, lower(room), leaves_at)`

Checks: `CHECK ((leaves_at > arrives_at))`; `CHECK ((source = ANY (ARRAY['admin', 'import', 'api'])))`

#### `app.guest_requests`

Guests asking for access by SMS code, email code or employee approval.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `guest_page_id` | uuid |  |  | FK → guest_pages(id), on delete cascade |
| `method` | text |  |  |  |
| `full_name` | text | yes |  |  |
| `contact` | text |  |  |  |
| `sponsor_email` | citext | yes |  |  |
| `mac` | macaddr | yes |  |  |
| `status` | text |  | `'pending'` |  |
| `user_id` | uuid | yes |  | FK → users(id), on delete set null |
| `decided_at` | timestamptz | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `guest_requests_tenant_idx btree (tenant_id, status, created_at DESC)`; `guest_requests_page_idx btree (guest_page_id)`; `guest_requests_user_idx btree (user_id)`

Checks: `CHECK ((method = ANY (ARRAY['sms', 'email', 'sponsor'])))`; `CHECK ((status = ANY (ARRAY['pending', 'approved', 'rejected', 'expired'])))`

#### `app.consents`

Proof that a guest accepted the terms and the privacy notice.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `text_id` | uuid |  |  | FK → guest_page_texts(id) |
| `user_id` | uuid | yes |  | FK → users(id), on delete set null |
| `mac` | macaddr | yes |  |  |
| `ip` | inet | yes |  |  |
| `accepted_at` | timestamptz |  | `now()` |  |

Indexes: `consents_tenant_idx btree (tenant_id, accepted_at DESC)`; `consents_user_idx btree (user_id)`; `consents_text_idx btree (text_id)`

### 5.6 Certificates

```mermaid
erDiagram
  certificate_authorities {
    uuid id PK
    uuid tenant_id FK
  }
  tenants ||--o{ certificate_authorities : "tenant_id"
  certificates {
    uuid id PK
    uuid tenant_id FK
    uuid ca_id FK
    uuid user_id FK
    uuid client_device_id FK
  }
  certificate_authorities |o--o{ certificates : "ca_id"
  client_devices |o--o{ certificates : "client_device_id"
  users |o--o{ certificates : "user_id"
```

#### `app.certificate_authorities`

The built-in certificate authority, and outside ones we trust for logins (AD Certificate Services, Intune, Google).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `kind` | text |  |  |  |
| `name` | text |  |  |  |
| `certificate_pem` | text |  |  |  |
| `private_key_enc` | bytea | yes |  |  |
| `crl_pem` | text | yes |  |  |
| `crl_url` | text | yes |  |  |
| `ocsp_url` | text | yes |  |  |
| `next_serial` | numeric |  | `1` |  |
| `not_after` | timestamptz |  |  |  |
| `is_active` | boolean |  | `true` |  |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `certificate_authorities_tenant_idx btree (tenant_id)`

Checks: `CHECK (((kind = 'external') OR (private_key_enc IS NOT NULL)))`; `CHECK ((kind = ANY (ARRAY['builtin', 'external'])))`

#### `app.certificates`

All certificates. The Wi-Fi certificate and the web page certificate are always separate rows. private_key_enc of user certificates is erased after download.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `ca_id` | uuid | yes |  | FK → certificate_authorities(id) |
| `purpose` | text |  |  |  |
| `source` | text |  |  |  |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `client_device_id` | uuid | yes |  | FK → client_devices(id), on delete set null |
| `common_name` | text |  |  |  |
| `alt_names` | text[] |  | `'{}'` |  |
| `serial` | numeric | yes |  |  |
| `fingerprint_sha256` | bytea |  |  |  |
| `certificate_pem` | text |  |  |  |
| `private_key_enc` | bytea | yes |  |  |
| `not_before` | timestamptz |  |  |  |
| `not_after` | timestamptz |  |  |  |
| `is_active` | boolean |  | `true` |  |
| `revoked_at` | timestamptz | yes |  |  |
| `revoke_reason` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(ca_id, serial)`; `(fingerprint_sha256)`

Indexes: `certificates_tenant_idx btree (tenant_id, purpose)`; `certificates_user_idx btree (user_id)`; `certificates_device_idx btree (client_device_id)`; `certificates_expiry_idx btree (not_after) WHERE (is_active AND (revoked_at IS NULL))`

Checks: `CHECK ((purpose = ANY (ARRAY['wifi_server', 'web', 'guest_page', 'radsec_server', 'radsec_device', 'user', 'device'])))`; `CHECK ((source = ANY (ARRAY['builtin', 'self_signed', 'lets_encrypt', 'uploaded'])))`

### 5.7 Sessions, usage and logins (written by FreeRADIUS)

```mermaid
erDiagram
  radacct {
    bigint radacctid PK
  }
  tenants |o..o{ radacct : "id only"
  sites |o..o{ radacct : "id only"
  devices |o..o{ radacct : "id only"
  users |o..o{ radacct : "id only"
  client_devices |o..o{ radacct : "id only"
  plans |o..o{ radacct : "id only"
  radacct_archive {
    bigint radacctid PK
    timestamptz acctstarttime PK
  }
  tenants |o..o{ radacct_archive : "id only"
  users |o..o{ radacct_archive : "id only"
  usage_hourly {
    uuid subject_id PK
    timestamptz hour_start PK
    uuid device_id PK
  }
  users |o..o{ usage_hourly : "id only"
  client_devices |o..o{ usage_hourly : "id only"
  devices |o..o{ usage_hourly : "id only"
  usage_daily {
    uuid subject_id PK
    date day PK
    uuid site_id PK
    uuid plan_id PK
  }
  users |o..o{ usage_daily : "id only"
  client_devices |o..o{ usage_daily : "id only"
  plans |o..o{ usage_daily : "id only"
  sites |o..o{ usage_daily : "id only"
  usage_totals {
    uuid subject_id PK
  }
  users |o..o{ usage_totals : "id only"
  client_devices |o..o{ usage_totals : "id only"
  login_events {
    bigint id PK
    timestamptz at PK
  }
  users |o..o{ login_events : "id only"
  client_devices |o..o{ login_events : "id only"
  devices |o..o{ login_events : "id only"
  eap_attempts {
    uuid device_id PK
    text mac PK
  }
  devices |o..o{ eap_attempts : "id only"
  radippool {
    bigint id PK
  }
  ip_pools |o..o{ radippool : "id only"
  device_commands {
    uuid id PK
    uuid tenant_id FK
    uuid device_id FK
    uuid requested_by FK
  }
  devices ||--o{ device_commands : "device_id"
  admins |o--o{ device_commands : "requested_by"
  connection_records {
    bigint id PK
    timestamptz started_at PK
  }
  tenants |o..o{ connection_records : "id only"
```

#### `radius.radacct`

Live and recent sessions: the standard FreeRADIUS table plus our ids, stamped at login. Octets are 64-bit (Gigawords already added). No FK, so an accounting packet is never refused. Closed sessions move to radacct_archive after 62 days.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `radacctid` | bigint |  | `identity` | PK |
| `acctsessionid` | text |  |  |  |
| `acctuniqueid` | text |  |  |  |
| `username` | text | yes |  |  |
| `nasipaddress` | inet |  |  |  |
| `nasporttype` | text | yes |  |  |
| `acctstarttime` | timestamptz | yes |  |  |
| `acctupdatetime` | timestamptz | yes |  |  |
| `acctstoptime` | timestamptz | yes |  |  |
| `acctsessiontime` | bigint | yes |  |  |
| `acctinputoctets` | bigint | yes |  |  |
| `acctoutputoctets` | bigint | yes |  |  |
| `calledstationid` | text | yes |  |  |
| `callingstationid` | text | yes |  |  |
| `acctterminatecause` | text | yes |  |  |
| `framedipaddress` | inet | yes |  |  |
| `tenant_id` | uuid | yes |  |  |
| `site_id` | uuid | yes |  |  |
| `device_id` | uuid | yes |  |  |
| `user_id` | uuid | yes |  |  |
| `client_device_id` | uuid | yes |  |  |
| `plan_id` | uuid | yes |  |  |
| `speed_mode` | text |  | `'normal'` |  |
| `closed_by` | text | yes |  |  |
| `told_down_kbps` | integer | yes |  |  |
| `told_up_kbps` | integer | yes |  |  |

Unique: `(acctuniqueid)`

Indexes: `radacct_active_idx btree (tenant_id, user_id) WHERE (acctstoptime IS NULL)`; `radacct_bulk_close btree (nasipaddress, acctstarttime) WHERE (acctstoptime IS NULL)`; `radacct_stale_idx btree (acctupdatetime) WHERE (acctstoptime IS NULL)`; `radacct_user_idx btree (user_id, acctstarttime DESC)`; `radacct_tenant_idx btree (tenant_id, acctstarttime DESC)`; `radacct_mac_idx btree (tenant_id, callingstationid, acctstarttime DESC)`

Checks: `CHECK ((closed_by = ANY (ARRAY['router', 'restart', 'silence'])))`; `CHECK ((speed_mode = ANY (ARRAY['normal', 'slow', 'custom'])))`

#### `radius.radacct_archive`

Older sessions in monthly partitions. Clean-up drops whole partitions.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `radacctid` | bigint |  |  | PK |
| `acctsessionid` | text |  |  |  |
| `acctuniqueid` | text |  |  |  |
| `username` | text | yes |  |  |
| `nasipaddress` | inet |  |  |  |
| `nasporttype` | text | yes |  |  |
| `acctstarttime` | timestamptz |  |  | PK |
| `acctupdatetime` | timestamptz | yes |  |  |
| `acctstoptime` | timestamptz | yes |  |  |
| `acctsessiontime` | bigint | yes |  |  |
| `acctinputoctets` | bigint | yes |  |  |
| `acctoutputoctets` | bigint | yes |  |  |
| `calledstationid` | text | yes |  |  |
| `callingstationid` | text | yes |  |  |
| `acctterminatecause` | text | yes |  |  |
| `framedipaddress` | inet | yes |  |  |
| `tenant_id` | uuid | yes |  |  |
| `site_id` | uuid | yes |  |  |
| `device_id` | uuid | yes |  |  |
| `user_id` | uuid | yes |  |  |
| `client_device_id` | uuid | yes |  |  |
| `plan_id` | uuid | yes |  |  |
| `speed_mode` | text |  | `'normal'` |  |
| `closed_by` | text | yes |  |  |
| `told_down_kbps` | integer | yes |  |  |
| `told_up_kbps` | integer | yes |  |  |

Indexes: `radacct_archive_user_idx btree (user_id, acctstarttime DESC)`; `radacct_archive_tenant_idx btree (tenant_id, acctstarttime DESC)`; `radacct_archive_mac_idx btree (tenant_id, callingstationid, acctstarttime DESC)`

#### `radius.usage_hourly`

Usage added per local hour each time a device reports. subject_id = the user, or the client device when it has no owner or has its own plan. Allowances are summed from here, so a session that crosses a reset is split correctly. Kept 93 days.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `subject_id` | uuid |  |  | PK |
| `subject_kind` | text |  |  |  |
| `hour_start` | timestamptz |  |  | PK |
| `device_id` | uuid |  |  | PK |
| `tenant_id` | uuid |  |  |  |
| `site_id` | uuid | yes |  |  |
| `plan_id` | uuid | yes |  |  |
| `bytes_in` | bigint |  | `0` |  |
| `bytes_out` | bigint |  | `0` |  |
| `seconds` | bigint |  | `0` |  |

Indexes: `usage_hourly_tenant_idx btree (tenant_id, hour_start)`

Checks: `CHECK ((subject_kind = ANY (ARRAY['user', 'device'])))`

#### `radius.usage_daily`

Daily totals for reports and long history, in the organization time zone. Written together with usage_hourly. A plan_id of zeros = no plan.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `subject_id` | uuid |  |  | PK |
| `subject_kind` | text |  |  |  |
| `day` | date |  |  | PK |
| `site_id` | uuid |  |  | PK |
| `plan_id` | uuid |  | `'00000000-0000-0000-0000-000000000000'` | PK |
| `tenant_id` | uuid |  |  |  |
| `user_id` | uuid |  |  |  |
| `bytes_in` | bigint |  | `0` |  |
| `bytes_out` | bigint |  | `0` |  |
| `seconds` | bigint |  | `0` |  |
| `sessions` | integer |  | `0` |  |

Indexes: `usage_daily_tenant_idx btree (tenant_id, day)`

Checks: `CHECK ((subject_kind = ANY (ARRAY['user', 'device'])))`

#### `radius.usage_totals`

Lifetime totals of a user or client device, for plans with a one-time (total) allowance. No FK; rows are removed when the user or device is really deleted. Not affected by history clean-up.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `subject_id` | uuid |  |  | PK |
| `subject_kind` | text |  |  |  |
| `bytes_total` | bigint |  | `0` |  |
| `seconds_total` | bigint |  | `0` |  |
| `updated_at` | timestamptz |  | `now()` |  |

Checks: `CHECK ((subject_kind = ANY (ARRAY['user', 'device'])))`

#### `radius.login_events`

Every sign-in attempt with a reason code that the interface turns into plain words. Replaces radpostauth and never stores passwords. No FK. Monthly partitions.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | bigint |  | `identity` | PK |
| `at` | timestamptz |  | `now()` | PK |
| `tenant_id` | uuid | yes |  |  |
| `site_id` | uuid | yes |  |  |
| `device_id` | uuid | yes |  |  |
| `user_id` | uuid | yes |  |  |
| `client_device_id` | uuid | yes |  |  |
| `username` | text | yes |  |  |
| `mac` | text | yes |  |  |
| `method` | text | yes |  |  |
| `accepted` | boolean |  |  |  |
| `reason_code` | text |  |  |  |
| `technical_detail` | text | yes |  |  |
| `source` | text |  | `'radius'` |  |

Indexes: `login_events_tenant_idx btree (tenant_id, at DESC)`; `login_events_failed_idx btree (tenant_id, at DESC) WHERE (NOT accepted)`; `login_events_user_idx btree (user_id, at DESC)`; `login_events_name_idx btree (tenant_id, username, at DESC)`; `login_events_mac_idx btree (tenant_id, mac, at DESC)`

#### `radius.eap_attempts`

Secure Wi-Fi logins that have started but not finished. A row older than 60 seconds becomes a failed login "The device did not trust the Wi-Fi certificate" (probable). Short-lived, so not logged to disk.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `device_id` | uuid |  |  | PK |
| `mac` | text |  |  | PK |
| `tenant_id` | uuid |  |  |  |
| `username` | text | yes |  |  |
| `started_at` | timestamptz |  | `now()` |  |

Indexes: `eap_attempts_started_idx btree (started_at)`

#### `radius.radippool`

Standard FreeRADIUS table for rlm_sqlippool. Filled from ip_pools (pool_name = ip_pools.id).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | bigint |  | `identity` | PK |
| `pool_name` | text |  |  |  |
| `framedipaddress` | inet |  |  |  |
| `nasipaddress` | text |  | `''` |  |
| `pool_key` | text |  | `''` |  |
| `calledstationid` | text |  | `''` |  |
| `callingstationid` | text |  | `''` |  |
| `expiry_time` | timestamp |  | `now()` |  |
| `username` | text | yes | `''` |  |

Indexes: `radippool_poolname_expire btree (pool_name, expiry_time)`; `radippool_framedipaddress btree (framedipaddress)`; `radippool_nasip_poolkey_ipaddress btree (nasipaddress, pool_key, framedipaddress)`

#### `radius.device_commands`

Disconnect and Change speed now, with the answer of the router. cause = who or what wanted it.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `device_id` | uuid |  |  | FK → devices(id), on delete cascade |
| `radacctid` | bigint |  |  |  |
| `kind` | text |  |  |  |
| `cause` | text |  |  |  |
| `down_kbps` | integer | yes |  |  |
| `up_kbps` | integer | yes |  |  |
| `requested_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `status` | text |  | `'pending'` |  |
| `error_cause` | text | yes |  |  |
| `attempts` | smallint |  | `0` |  |
| `created_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |

Indexes: `device_commands_pending_idx btree (created_at) WHERE (status = 'pending')`; `device_commands_tenant_idx btree (tenant_id, created_at DESC)`; `device_commands_device_idx btree (device_id)`; `device_commands_admin_idx btree (requested_by)`

Checks: `CHECK ((kind = ANY (ARRAY['disconnect', 'change_speed'])))`; `CHECK ((status = ANY (ARRAY['pending', 'sending', 'done', 'refused', 'no_answer', 'failed', 'not_supported', 'over'])))`

#### `radius.connection_records`

Legal record of who used which IP address, from which device and when. Insert-only and hash-chained, so edits are detected. Text is copied in, because users may be deleted later. No FK.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | bigint |  | `identity` | PK |
| `started_at` | timestamptz |  |  | PK |
| `ended_at` | timestamptz | yes |  |  |
| `tenant_id` | uuid |  |  |  |
| `username` | text | yes |  |  |
| `person_label` | text | yes |  |  |
| `contact` | text | yes |  |  |
| `mac` | text | yes |  |  |
| `client_device_id` | uuid | yes |  |  |
| `ip` | inet | yes |  |  |
| `ipv6` | inet | yes |  |  |
| `device_name` | text | yes |  |  |
| `site_name` | text | yes |  |  |
| `previous_hash` | bytea |  |  |  |
| `record_hash` | bytea |  |  |  |

Indexes: `connection_records_ip_idx btree (tenant_id, ip, started_at)`; `connection_records_user_idx btree (tenant_id, username, started_at)`

### 5.8 Messages, alerts, reports, imports and privacy

```mermaid
erDiagram
  message_providers {
    uuid id PK
    uuid tenant_id FK
  }
  message_templates {
    uuid id PK
    uuid tenant_id FK
  }
  messages {
    uuid id PK
    uuid tenant_id FK
    uuid user_id FK
  }
  users |o--o{ messages : "user_id"
  alert_rules {
    uuid id PK
    uuid tenant_id FK
  }
  alerts {
    uuid id PK
    uuid tenant_id FK
  }
  log_targets {
    uuid id PK
    uuid tenant_id FK
  }
  push_subscriptions {
    uuid id PK
    uuid admin_id FK
  }
  admins ||--o{ push_subscriptions : "admin_id"
  scheduled_reports {
    uuid id PK
    uuid tenant_id FK
    uuid created_by FK
  }
  admins |o--o{ scheduled_reports : "created_by"
  bulk_operations {
    uuid id PK
    uuid tenant_id FK
    uuid source_file_id FK
    uuid created_by FK
  }
  admins |o--o{ bulk_operations : "created_by"
  files |o--o{ bulk_operations : "source_file_id"
  privacy_requests {
    uuid id PK
    uuid tenant_id FK
    uuid user_id FK
    uuid requested_by FK
  }
  admins |o--o{ privacy_requests : "requested_by"
  users |o--o{ privacy_requests : "user_id"
```

#### `app.message_providers`

Email (SMTP), SMS, WhatsApp and Telegram connections. provider_key picks the plug-in.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `channel` | text |  |  |  |
| `provider_key` | text |  |  |  |
| `config` | jsonb |  | `'{}'` |  |
| `credentials_enc` | bytea | yes |  |  |
| `enabled` | boolean |  | `true` |  |
| `last_test_at` | timestamptz | yes |  |  |
| `last_test_ok` | boolean | yes |  |  |

Indexes: `UNIQUE message_providers_one btree (tenant_id, channel) NULLS NOT DISTINCT WHERE enabled`

Checks: `CHECK ((channel = ANY (ARRAY['email', 'sms', 'whatsapp', 'telegram'])))`

#### `app.message_templates`

Message texts the admin has edited. If there is no row, the built-in text is used.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `event` | text |  |  |  |
| `channel` | text |  |  |  |
| `language` | text |  |  |  |
| `subject` | text | yes |  |  |
| `body` | text |  |  |  |
| `updated_at` | timestamptz |  | `now()` |  |

Unique: `(tenant_id, event, channel, language)`

Checks: `CHECK ((channel = ANY (ARRAY['email', 'sms'])))`; `CHECK ((language = ANY (ARRAY['en', 'ar'])))`

#### `app.messages`

Log of sent messages, without their content. dedupe_key stops the 80% notice from being sent twice in one period.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `user_id` | uuid | yes |  | FK → users(id), on delete cascade |
| `event` | text |  |  |  |
| `channel` | text |  |  |  |
| `recipient` | text |  |  |  |
| `dedupe_key` | text | yes |  |  |
| `status` | text |  | `'queued'` |  |
| `error` | text | yes |  |  |
| `created_at` | timestamptz |  | `now()` |  |
| `sent_at` | timestamptz | yes |  |  |

Indexes: `UNIQUE messages_dedupe_idx btree (dedupe_key) WHERE (dedupe_key IS NOT NULL)`; `messages_tenant_idx btree (tenant_id, created_at DESC)`; `messages_user_idx btree (user_id)`

Checks: `CHECK ((status = ANY (ARRAY['queued', 'sent', 'failed'])))`

#### `app.alert_rules`

Which problems are reported, to whom and how.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `alert_key` | text |  |  |  |
| `channels` | text[] |  | `'{email}'` |  |
| `recipients` | text[] |  | `'{}'` |  |
| `threshold` | jsonb | yes |  |  |
| `enabled` | boolean |  | `true` |  |

Unique: `NULLS NOT DISTINCT (tenant_id, alert_key)`

#### `app.alerts`

Open and past problems. One open alert per problem, so nobody is flooded.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `alert_key` | text |  |  |  |
| `subject` | text |  | `''` |  |
| `severity` | text |  |  |  |
| `detail` | jsonb |  | `'{}'` |  |
| `opened_at` | timestamptz |  | `now()` |  |
| `notified_at` | timestamptz | yes |  |  |
| `resolved_at` | timestamptz | yes |  |  |

Indexes: `UNIQUE alerts_open_idx btree (tenant_id, alert_key, subject) NULLS NOT DISTINCT WHERE (resolved_at IS NULL)`

Checks: `CHECK ((severity = ANY (ARRAY['info', 'warning', 'critical'])))`

#### `app.log_targets`

Central log servers (syslog, RFC 5424) that receive logins, changes by admins and alerts. NULL tenant = whole installation.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid | yes |  | FK → tenants(id), on delete cascade |
| `name` | text |  |  |  |
| `host` | text |  |  |  |
| `port` | integer |  | `6514` |  |
| `protocol` | text |  | `'tls'` |  |
| `ca_certificate` | text | yes |  |  |
| `events` | text[] |  | `'{logins,audit,alerts}'` |  |
| `enabled` | boolean |  | `true` |  |
| `last_sent_at` | timestamptz | yes |  |  |
| `last_error` | text | yes |  |  |

Indexes: `log_targets_tenant_idx btree (tenant_id)`

Checks: `CHECK (((port >= 1) AND (port <= 65535)))`; `CHECK ((protocol = ANY (ARRAY['tls', 'tcp', 'udp'])))`

#### `app.push_subscriptions`

Phones and browsers of admins that receive alert notifications (PWA).

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `admin_id` | uuid |  |  | FK → admins(id), on delete cascade |
| `endpoint` | text |  |  |  |
| `keys_enc` | bytea |  |  |  |
| `created_at` | timestamptz |  | `now()` |  |

Unique: `(endpoint)`

Indexes: `push_subscriptions_admin_idx btree (admin_id)`

#### `app.scheduled_reports`

Reports sent by email, for example every Monday.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `report_key` | text |  |  |  |
| `filters` | jsonb |  | `'{}'` |  |
| `format` | text |  |  |  |
| `frequency` | text |  |  |  |
| `send_on` | smallint | yes |  |  |
| `send_time` | time |  | `'08:00:00'` |  |
| `language` | text |  | `'en'` |  |
| `recipients` | text[] |  |  |  |
| `enabled` | boolean |  | `true` |  |
| `next_run_at` | timestamptz |  |  |  |
| `last_sent_at` | timestamptz | yes |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |

Indexes: `scheduled_reports_due_idx btree (next_run_at) WHERE enabled`; `scheduled_reports_tenant_idx btree (tenant_id)`; `scheduled_reports_admin_idx btree (created_by)`

Checks: `CHECK ((format = ANY (ARRAY['csv', 'xlsx', 'pdf'])))`; `CHECK ((frequency = ANY (ARRAY['daily', 'weekly', 'monthly'])))`; `CHECK ((language = ANY (ARRAY['en', 'ar'])))`; `CHECK (((cardinality(recipients) >= 1) AND (cardinality(recipients) <= 20)))`

#### `app.bulk_operations`

CSV and Excel imports, moves from FreeRADIUS SQL or daloRADIUS, and bulk changes: preview, progress and Undo.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `kind` | text |  |  |  |
| `status` | text |  |  |  |
| `source_file_id` | uuid | yes |  | FK → files(id), on delete set null |
| `parameters` | jsonb |  | `'{}'` |  |
| `total` | integer |  | `0` |  |
| `succeeded` | integer |  | `0` |  |
| `problems` | jsonb |  | `'[]'` |  |
| `undo_data` | jsonb | yes |  |  |
| `undo_until` | timestamptz | yes |  |  |
| `created_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |

Indexes: `bulk_operations_tenant_idx btree (tenant_id, created_at DESC)`; `bulk_operations_file_idx btree (source_file_id)`; `bulk_operations_admin_idx btree (created_by)`

Checks: `CHECK ((status = ANY (ARRAY['preview', 'running', 'done', 'failed', 'undone'])))`

#### `app.privacy_requests`

Export or deletion of one person's data, kept as proof that it was done.

| Column | Type | Null | Default | Key |
|---|---|:-:|---|---|
| `id` | uuid |  | `uuidv7()` | PK |
| `tenant_id` | uuid |  |  | FK → tenants(id), on delete cascade |
| `kind` | text |  |  |  |
| `user_id` | uuid | yes |  | FK → users(id), on delete set null |
| `subject_label` | text |  |  |  |
| `status` | text |  | `'pending'` |  |
| `requested_by` | uuid | yes |  | FK → admins(id), on delete set null |
| `created_at` | timestamptz |  | `now()` |  |
| `finished_at` | timestamptz | yes |  |  |

Indexes: `privacy_requests_tenant_idx btree (tenant_id, created_at DESC)`; `privacy_requests_user_idx btree (user_id)`; `privacy_requests_admin_idx btree (requested_by)`

Checks: `CHECK ((kind = ANY (ARRAY['export', 'delete'])))`; `CHECK ((status = ANY (ARRAY['pending', 'done', 'failed'])))`

<!-- ERD:end -->

---

## 6 API outline

### 6.1 Conventions

- Base path `/api/v1`, JSON, OpenAPI 3.1 at `/api/v1/openapi.json`, documentation page at `/api/docs`.
- Sign-in: secure cookie plus `X-CSRF-Token` for browsers, or `Authorization: Bearer er_…` for API keys.
- Lists: `?q=&filter[…]=&sort=&cursor=&limit=` → `{items, next_cursor, total}`.
- Errors (RFC 9457): `{type, code, title, detail, how_to_fix, fields[], request_id}` in the caller's language. Never a stack trace.
- Changes that can be undone return `{undo_token, undo_until}`. Destructive bulk calls need `confirm: <count>`, so what was confirmed is what happens.
- Long work returns `202 {operation_id}`; progress by server-sent events on `/events`.
- `Idempotency-Key` on create calls. Limits per key and per address return `429` with a wait time.

### 6.2 Permissions

| Permission | Super admin | Admin | Helpdesk | Teacher | Read-only |
|---|:-:|:-:|:-:|:-:|:-:|
| `dashboard.view`, `users.view`, `plans.view`, `devices.view`, `sessions.view`, `reports.view` | ✓ | ✓ | ✓ | | ✓ |
| `classes.pause` (pause and resume the plans and device groups in `admin_scopes`, always with an end) | ✓ | ✓ | ✓ | ✓ | |
| `users.support` (reset password, add data, extend, unlock, block) | ✓ | ✓ | ✓ | | |
| `sessions.control` (disconnect, change speed) | ✓ | ✓ | ✓ | | |
| `vouchers.create`, `guests.approve`, `tools.use` | ✓ | ✓ | ✓ | | |
| `users.manage`, `plans.manage`, `devices.manage`, `guests.manage`, `sales.manage`, `reports.schedule` | ✓ | ✓ | | | |
| `sites.manage`, `messages.manage`, `certificates.issue` | ✓ | ✓ | | | |
| `audit.view`, `logs.view` | ✓ | ✓ | | | |
| `settings.manage`, `directories.manage`, `certificates.manage`, `admins.manage`, `api_keys.manage` | ✓ | | | | |
| `system.manage` (backup, update, custom settings, tenants, high availability), `records.export`, `privacy.manage` | ✓ | | | | |

A teacher sees one page: their classes, who is online in them, and the pause button (8.21). Every rule is checked on the server, together with the admin's organization and sites. "Password again" below means the admin must have typed the password within the last 5 minutes. Router passwords are the exception: they stay visible for 15 minutes in that session ([ADR 0025](decisions/0025-phase-2-details.md)).

### 6.3 Endpoint groups

`P` = permission. Payloads list the main fields only.

**Setup and sign-in**

| Method and path | Payload → result | P |
|---|---|---|
| GET `/setup` | → `{needed, step, steps[]}` | none until finished |
| POST `/setup/claim` | `{setup_code, name, email, password, language}` → session | setup code |
| PUT `/setup/steps/{step}` | step draft → saved | `settings.manage` |
| POST `/setup/finish` | → result of the self-test, `{tests[], ready}` | `settings.manage` |
| POST `/setup/restart` | opens the wizard again; changes nothing else | `settings.manage` |
| GET, PUT `/checklist` | → items; `{item, status}` | `dashboard.view` |
| POST `/auth/login` | `{email, password}` → session or `{second_factor_needed}` | none |
| POST `/auth/second-factor` | `{code}` or `{recovery_code}` | half session |
| POST `/auth/logout`, `/auth/confirm-password` | — / `{password}` | signed in |
| POST `/auth/forgot-password`, `/auth/reset-password` | `{email}` / `{token, password}` | none |
| GET `/auth/sso/{provider}/start`, `/callback` | OpenID Connect | none |
| GET, PATCH `/me` | `{name, language, theme, advanced_mode}` | signed in |
| POST, DELETE `/me/two-factor` | `{code}` → recovery codes | password again |
| GET, DELETE `/me/sessions[/{id}]`; POST `/me/push` | list / sign out; subscription | signed in |

**Overview and search**

| Method and path | Payload → result | P |
|---|---|---|
| GET `/dashboard` | `?site` → online now, usage today, top users, failed logins, health, alerts | `dashboard.view` |
| GET `/search` | `?q` → users, devices, plans, sessions | per result type |
| GET `/events` | server-sent events: sessions, operations, alerts | per topic |
| GET, POST `/alerts`, `/alerts/{id}/resolve` | | `dashboard.view` / `settings.manage` |

**Users**

| Method and path | Payload → result | P |
|---|---|---|
| GET, POST `/users` | `{username, full_name, email, phone, plan_id, password?, expires_at, overrides}` | `users.view` / `users.manage` |
| GET, PATCH, DELETE `/users/{id}` | | `users.view` / `users.manage` |
| POST `/users/{id}/reset-password` | `{kind: normal or vpn, password?}` → shown once | `users.support` |
| POST `/users/{id}/add-allowance`, `/reset-usage`, `/extend`, `/unlock`, `/disconnect` | `{bytes}` / — / `{days}` / — / — | `users.support` |
| PUT `/users/{id}/overrides` | limits; empty means "as in the plan" | `users.manage` |
| GET `/users/{id}/usage`, `/sessions`, `/logins`, `/devices` | | `users.view` |
| POST `/users/{id}/send-details` | `{channel, language}` or PDF to print | `users.support` |
| POST `/users/bulk` | `{ids or filter, action: pause, disable, enable, delete, restore, move, extend or set_end, plan_id?, days?, confirm}` → operation, undo; also for one person | `users.manage` |
| GET `/users/import/template`; POST `/users/import`; POST `/users/import/{id}/apply` | file → preview with errors → operation | `users.manage` |
| POST `/users/{id}/leaving/preview`; PUT, DELETE `/users/{id}/leaving` | `{leaves_at, keep_device_ids[]}` → what will happen / planned / cancelled | `users.manage` |
| DELETE `/users/{id}/second-step` | removes the VPN code | `users.support` |
| POST `/users/year-change`; POST `/users/year-change/{id}/apply` | file with student numbers → preview (move, extend, disable) → operation, undo | `users.manage` |
| GET, POST, DELETE `/blocks[/{id}]` | `{user_id or mac, until, reason}` | `users.support` |
| POST `/undo/{operation}` | once, within 24 hours | same as the original action |

**Plans, vouchers and sales**

| Method and path | Payload → result | P |
|---|---|---|
| GET, POST `/plans`; GET, PATCH `/plans/{id}`; POST `/plans/{id}/remove` `{move_to}`; POST `/plans/{id}/default` | all fields of `plans` including `network_id`, `personal_devices_network_id`, `on_limit`, `vpn_second_step`, `max_registered_devices`, `hours[]`; list includes the number of users | `plans.view` / `plans.manage` |
| GET, POST, PATCH, DELETE `/calendar[/{id}]` | `{name, first_day, last_day, kind, hours?, site_id?, plan_id?}` | `plans.view` / `plans.manage` |
| GET `/classes`; POST `/classes/pause`, `/classes/resume` | own plans and groups with people online / `{plan_id or device_group_id, minutes}` | `classes.pause` |
| POST `/plans/{id}/duplicate`; PUT `/plans/order`; GET `/plans/templates` | `{name}` / `{ids[]}` | `plans.manage` |
| GET `/plans/{id}/device-support` | what each brand in use can do with this plan | `plans.view` |
| GET, POST, PATCH, DELETE `/ip-pools[/{id}]` | `{name, first, last}` | `plans.manage` |
| GET, POST `/voucher-batches` | `{plan_id, quantity, people_per_code, valid_for, valid_from, use_before}` | `users.view` / `vouchers.create` |
| GET `/voucher-batches/{id}/print` | `?layout=a4 or receipt&language` → PDF | `vouchers.create` |
| GET `/vouchers`; POST `/vouchers/cancel` | `?status` / `{ids}` | `users.view` / `vouchers.create` |
| GET, POST `/sales`; POST `/sales/{id}/refund` | `{plan_id, voucher_ids, amount, method}` | `sales.manage` |

**Routers, access points and sites**

| Method and path | Payload → result | P |
|---|---|---|
| GET `/brands`, `/brands/{key}` | names, logos, features, notes | `devices.view` |
| GET, POST `/devices`; GET, PATCH, DELETE `/devices/{id}` | `{name, brand_key, model, site_id, address, connection}` → password shown once | `devices.view` / `devices.manage` |
| POST `/devices/{id}/new-password` | shown in the guide | `devices.manage`, password again |
| GET `/devices/{id}/guide` | `?language` → steps with values filled in, including the password; recorded in the audit log | `devices.manage`, password again within 15 minutes |
| GET `/devices/{id}/check` | `?since` → what arrived since then; the page asks every 2 seconds | `tools.use` |
| POST `/devices/{id}/allow-older` | `{allow, confirm}` | `devices.manage` |
| GET `/unknown-devices`; POST `/unknown-devices/{ip}/dismiss` | | `devices.view` / `devices.manage` |
| GET, POST, PATCH, DELETE `/sites[/{id}]` | `{name, address, time_zone}` | `dashboard.view` / `sites.manage` |
| GET, POST `/client-devices`; GET, PATCH, DELETE `/{id}`; POST `/import` | `{label, mac, owner_id?, group_id?, plan_id?, network_id?, fixed_ipv4?, fixed_ipv6_prefix?, site_id?, expires_at?}` → effective values with their origin | `users.view` / `users.manage` |
| GET `/client-devices/not-seen`; POST `/client-devices/pause-old` | `?days=90` → list / `{ids, confirm}` | `users.view` / `users.manage` |
| GET `/client-devices/{id}/label` | `?language` → PDF label with name and, if set, Wi-Fi QR code | `users.manage`, password again |
| GET `/client-devices/tried` | devices not on the list that tried to connect in the last 7 days | `users.view` |
| POST `/client-devices/{id}/pause`, `/disconnect` | | `users.support` |
| GET, POST `/device-groups`; PATCH, DELETE `/{id}`; GET `/device-groups/templates` | `{name, plan_id?, network_id?}`; delete asks where its devices go | `users.view` / `users.manage` |
| POST `/client-devices/{id}/wifi-password`, `/device-groups/{id}/wifi-password` | `{confirm}` → new password, shown once, with QR code | `users.manage` |
| GET the same paths | shows it again | `users.manage`, password again |
| GET, POST, PATCH, DELETE `/wifi-networks[/{id}]` | `{ssid?, kind, site_id?, unknown_devices_group_id?, allowed: [{plan_id or directory_group_id}]}` | `devices.view` / `devices.manage` |
| GET, POST `/networks`; PATCH, DELETE `/{id}` | `{name, vlan_id, internet_access, for_desk_phones, site_numbers: [{site_id, vlan_id or null}]}` → where it is used, people online | `devices.view` / `devices.manage` |
| GET `/networks/{id}/number` | `?site_id` → the number at this site, or "does not exist here" | `devices.view` |
| GET `/devices/{id}/router-steps/{step}` | step: `block-internet`, `ended-page`, `server-down`; `?network_id&language` → steps for this brand | `devices.view` |
| PUT, DELETE the same path | "I have done this on the router" | `devices.manage` |

**Sessions, reports and tools**

| Method and path | Payload → result | P |
|---|---|---|
| GET `/sessions/live`, `/sessions/history`, `/logins` | filters: user, device, site, time, reason | `sessions.view` |
| POST `/sessions/{id}/disconnect`, `/sessions/{id}/speed` | — / `{down_kbps, up_kbps}` → accepted, refused, no answer, not supported | `sessions.control` |
| GET `/reports/{key}` | `?from&to&group&site&plan&format=json, csv, xlsx, pdf` | `reports.view` |
| GET, POST, PATCH, DELETE `/scheduled-reports[/{id}]` | `{report_key, frequency, recipients, format, language}` | `reports.schedule` |
| POST `/tools/test-login` | `{username, password, method, device_id?}` → result and reason | `tools.use` |
| GET `/tools/why` | `?q=username or mac` → plain answer, evidence, fix | `tools.use` |
| POST `/tools/self-test`; GET `/tools/self-test/{id}` | → steps | `tools.use` |
| GET `/tools/logs` | live stream, `?service&level` | `logs.view` |
| POST `/tools/support-bundle` | → file without secrets | `system.manage` |

**Directories and certificates**

| Method and path | Payload → result | P |
|---|---|---|
| GET, POST, PATCH, DELETE `/directories[/{id}]` | `{kind, servers, base_dn, bind_dn, bind_password, files}` | `directories.manage` |
| POST `/directories/test`, `/directories/{id}/test-login`, `/sync`, `/join-domain`, `/leave-domain` | join: `{domain, admin_user, admin_password}`, never stored | `directories.manage` |
| GET, PUT `/directories/{id}/groups` | `[{group, allowed, plan_id}]` | `directories.manage` |
| GET `/certificates`; POST `/certificates/users/{id}`; POST `/certificates/{id}/revoke` | | `certificates.issue` |
| POST `/certificates/wifi/replace`, `/certificates/web` | `{mode, confirm}` / `{mode: lets_encrypt, upload or self_signed, …}` | `certificates.manage`, password again |
| GET, POST, DELETE `/certificates/authorities[/{id}]` | outside authorities | `certificates.manage` |

**Guests**

| Method and path | Payload → result | P |
|---|---|---|
| GET, PUT `/guest-pages[/{site}]`; GET `/preview` | look, methods, texts, terms, redirect | `guests.manage` |
| GET, PUT `/guest-pages/{id}/allowed-sites` | list, with router steps | `guests.manage` |
| GET, POST `/guest-stays`; PATCH, DELETE `/{id}`; POST `/guest-stays/import` | `{room, last_name, site_id, arrives_at, leaves_at, plan_id, external_id?}`; also for hotel programs with an API key | `users.view` / `guests.manage` |
| GET `/guest-requests`; POST `/guest-requests/{id}/decide` | `{approve}` | `guests.approve` |

**Settings and system**

| Method and path | Payload → result | P |
|---|---|---|
| GET, PUT `/settings/connections`, `/settings/server`, `/settings/vouchers`; PUT, DELETE `/settings/organization/logo` | how people connect; address for the routers; text on voucher cards; picture | `settings.manage` |
| GET, PATCH `/settings/{group}` | organization, language, security, retention, account safety, notifications … | `settings.manage` |
| GET, PUT `/settings/providers/{channel}`; POST `…/test` | SMTP, SMS, WhatsApp, Telegram | `settings.manage` |
| GET, PUT `/message-templates` | `{event, channel, language, subject, body}` | `messages.manage` |
| GET, PUT `/alert-rules` | | `settings.manage` |
| GET, POST, PATCH, DELETE `/log-targets[/{id}]`; POST `/{id}/test` | `{name, host, port, protocol, events}` | `settings.manage` |
| GET, POST, PATCH, DELETE `/admins[/{id}]` | `{name, email, role, sites, scopes[]}` | `admins.manage` |
| GET `/audit-log` | filters, export | `audit.view` |
| GET, POST, DELETE `/api-keys[/{id}]`, `/webhooks[/{id}]`; POST `/webhooks/{id}/test` | `{name, permissions}` → key shown once | `api_keys.manage` |
| GET, POST `/backups`; GET `/{id}/download`; POST `/restore`; GET, PUT `/backup-schedule`, `/backup-targets` | restore: `{file or id, backup_password, confirm}` | `system.manage`, password again |
| GET `/updates`; POST `/updates/install`, `/updates/rollback` | | `system.manage` |
| GET, PUT `/custom-settings`; POST `/custom-settings/test`; GET `/config-versions`; POST `/config-versions/{id}/restore` | | `system.manage` |
| GET, POST, DELETE `/realms[/{id}]`, `/nodes[/{id}]` | | `system.manage` |
| GET, POST, PATCH, DELETE `/tenants[/{id}]` | installation owner only | `system.manage` |
| POST `/imports/old-system`; POST `/imports/{id}/apply` | `{kind: freeradius or daloradius, connection or dump}` → preview → operation | `system.manage` |
| POST, DELETE `/demo` | | `system.manage` |
| GET `/connection-records`; POST `/connection-records/export`, `/verify` | `{from, to, ip?, user?}` → signed file | `records.export` |
| POST `/privacy-requests` | `{user_id, kind}` | `privacy.manage` |

**For users and guests** (outside `/api/v1` permissions; limited to their own data)

| Method and path | Purpose |
|---|---|
| POST `/portal/login`, `/logout`, `/forgot-password`, `/reset-password` | My account sign-in |
| GET `/portal/me`; PUT `/portal/password`; GET, DELETE `/portal/devices[/{id}]` | Usage, password, devices |
| GET, POST, DELETE `/portal/second-step` | Set up the VPN code |
| GET, POST `/ended` | "Your plan has ended": contact, voucher field |
| GET `/portal/setup/{platform}`; POST `/portal/certificates` | Profiles and certificates |
| GET `/connect`, `/connect/{token}` | Connect your device |
| GET, POST `/guest/…` | Login, voucher, sign-up, code, sponsor, room and name, terms, status, logout |
| GET, POST `/sponsor/{token}` | Approve a guest. Opening the link only shows a page, because mail scanners open links; approving needs a button press |

**Monitoring**: GET `/healthz` (public, up or down only), GET `/readyz` (local), GET `/metrics` (Prometheus, off by default, needs a token).

**Webhook events**: `user.created`, `user.updated`, `user.deleted`, `user.expired`, `login.failed`, `session.started`, `session.ended`, `allowance.warning`, `allowance.reached`, `voucher.used`, `device.offline`, `alert.opened`. Signed with HMAC-SHA256; private and local addresses are refused unless an admin allows them (SSRF protection).

---

## 7 Security architecture

### 7.1 Web

HTTPS only with HSTS once a trusted certificate is active. Admin passwords: Argon2id, at least 12 characters, checked against a bundled list of common passwords. Two-factor by authenticator app with recovery codes; can be required for all admins. Sign-in limits per account and per address. Session cookies `Secure`, `HttpOnly`, `SameSite=Lax`; time-out after 30 minutes without activity and 12 hours in total (adjustable). CSRF token on every change. Strict Content-Security-Policy without inline scripts, plus `frame-ancestors 'none'`, `nosniff` and `Referrer-Policy`. Input is validated by Pydantic; SQL only with parameters; uploads checked by content and size, and SVG logos converted to PNG. The Host header is checked against the configured names.

### 7.2 Roles

Fixed roles (6.2), optional limit to sites (for teachers: to plans and device groups), and Row-Level Security in PostgreSQL as a second wall: each request sets `app.tenant_id`, and the app's database role cannot bypass the policies. Nobody can give a role higher than their own, and the last super admin cannot be removed.

### 7.3 Secrets

- Master key: 32 random bytes in `/etc/easyradius/master.key` (root and `easyradius` only), never in the database. `*_enc` columns use AES-256-GCM with the table, column and row id as bound data; `key_version` allows rotation.
- NT hashes are as valuable as passwords. They are encrypted with a separate key that only FreeRADIUS has; it is given to the database per connection (`open_query`), and only `radius.nt_hash()` uses it ([ADR 0006](decisions/0006-password-storage.md)).
- The keys for the VPN second step are encrypted like other secrets and never shown again after set-up.
- Personal Wi-Fi passwords must be readable for the access point. They are made by the system, encrypted, and never written to logs or `login_events` (3.20).
- Shared passwords of devices: 32 random characters, easy to copy, at least 20 if typed by hand.
- Shown once at creation; later only after entering the admin password again, and recorded in the audit log.
- Backups are encrypted with the admin's password (Argon2id → AES-256-GCM, in chunks) and contain the master key, so a restore on a new server works.

### 7.4 RADIUS

Message-Authenticator required (3.13); unneeded EAP methods not loaded (3.7); password guessing limited per user and per MAC address (`login_throttle`), with a growing wait and only a short, temporary lock, so that an attacker cannot easily lock out real people; UDP only inside the local network or a VPN, TLS for the internet. PAP, CHAP and MS-CHAP without EAP are weakly protected on the wire; the VPN guide says to use them only on a trusted network or over TLS.

### 7.5 Least privilege

Database roles: `er_owner` (migrations), `er_app` (no superuser, Row-Level Security applies, insert-only on `audit_log` and `connection_records`), `er_radius` (may only run the `radius.*` functions and the standard pool queries), `er_backup` (read-only). The API and FreeRADIUS never run as root.

### 7.6 Main threats

| Threat | Answer |
|---|---|
| Stranger claims a fresh cloud server | One-time setup code |
| Admin of one organization reads another | Permission check, Row-Level Security, automated cross-tenant tests for every endpoint |
| Stolen database or backup | Encrypted columns and backups; keys stored outside the database |
| SQL injection through a RADIUS user name | FreeRADIUS escaping (`auto_escape`), functions with typed arguments, fuzz tests |
| Malicious text in a RADIUS field shown in the dashboard | React escaping, CSP; CSV export neutralizes formulas |
| Forged RADIUS answers | 3.13 |
| User password opens a router's admin page | Such requests are refused, and no attribute that gives rights on a router is ever sent (3.22) |
| Room numbers and names guessed | Limit per device and per room, a wait that grows, an alert; no hint which part was wrong (8.22) |
| Copied device address (MAC) | Never accepted on secure networks; separate network; block list (3.18) |
| Wi-Fi password read between router and server | Local or protected connection required for Cisco and MikroTik (3.20) |
| Webhook, SMTP or LDAP settings used to reach internal services | Super admin only, address checks for webhooks |
| Harmful import file | Size limits, no macros, no XML entities, preview first |
| Abuse of SMS codes | Limits per phone, MAC and day, plus a monthly budget cap |

### 7.7 Security updates

A daily job reads the signed release feed of the project and compares installed FreeRADIUS, PostgreSQL and Caddy versions with the minimum safe versions in it, then shows "Security update available". The feed is a file in the GitHub release; no data about the installation is sent.

---

## 8 Application features

### 8.1 Background jobs

| Job | When |
|---|---|
| Send device commands | At once (`NOTIFY`), with 3 tries |
| Close stale sessions; turn unfinished EAP logins into reasons | Every minute |
| Allowed hours ended, account expired: disconnect | Every minute |
| Allowance reset: restore normal speed | Every minute |
| 80%, 100% and expiry messages | Every 5 minutes |
| Health checks and alerts | Every minute |
| People who are leaving: do what was planned | Every 5 minutes, and at once when a directory disables someone |
| Devices not seen for 90 days: list, message, optional pause | Weekly |
| Directory sync | Per directory, default hourly |
| Archive; new partitions; clean-up by retention | Nightly |
| Backup; restore check of the newest backup | Daily / weekly |
| Certificate reminders, CRL, web certificate; security feed | Daily |
| Scheduled reports; webhooks; purge of deleted rows | When due |

Jobs are safe to repeat, and a failed job raises an alert after its last try.

### 8.2 Messages

Provider plug-ins (`send(message) → result`): SMTP; SMS through Twilio, Unifonic, Vonage and a generic HTTP provider; WhatsApp Business (Meta Cloud API and Twilio); Telegram bot for admin alerts; Web Push. Texts exist in both languages and can be edited with a live preview and placeholders. The language is the person's own, then the organization's.

### 8.3 Reports

Usage by user, plan, site and day; busiest hours; failed logins; sales. Chart plus table. CSV, Excel (openpyxl) and PDF (`fpdf2`, with correct Arabic shaping).

### 8.4 Backup, restore and updates

`pg_dump` plus configuration, certificates and keys in one encrypted file. Daily by default, keep the last 14, optional copy to S3-compatible storage or by SFTP. Restore: check the password and version, back up the current state, restore, test, and go back if the test fails. One-click updates use 2.3 through the agent. A new main version of PostgreSQL can't open the old data, so it needs an upgrade path of its own ([issue 137](https://github.com/moalmansor/easyradius/issues/137)).

### 8.5 High availability

A second server, added with a one-time join code. PostgreSQL streaming replication; both servers run FreeRADIUS. The second one answers logins from its local copy and buffers usage reports until the main server is reachable. Generated files are copied over an encrypted connection. Take-over is a deliberate button or `easyradius promote`, never automatic, because with two servers alone an automatic decision can create two main servers. Every router guide has a "backup server" step.

### 8.6 Sites and organizations

One organization and one site by default, so nothing about it is visible. A second site shows the site filter. Multi-tenant mode is a switch for the installation owner. Each organization has its own admins, users, plans, devices, guest page, certificates and directories. Active Directory domain join is possible for one organization per server (a winbind limit, shown in the help); others can use LDAPS with TTLS or certificates.

### 8.7 Privacy and legal records

- Separate retention for login history, sessions, usage and legal records, with automatic clean-up.
- Export of one person's data (ZIP with JSON and CSV) or deletion. Usage totals stay without a name. Legal records are kept until their own period ends, and the screen says so.
- **Connection records**: off by default. Insert-only and hash-chained, with a daily check. Clean-up removes whole months and stores the last hash as the new start. Export is a signed ZIP. The help says: "Check the rules in your country."
- The router's own address translation (NAT) is not visible to this system; the help explains that only the inside address is recorded.

### 8.8 Finding problems

- **Why can't this person connect?** looks at the account, plan, blocks, the last login events, the device and the directory, then gives one main answer, the evidence and a fix button.
- **Test a login** sends a real RADIUS request (`radclient`, or `eapol_test` for secure Wi-Fi) through the local server.
- **Full self-test**: services, database, clock, disk, certificates, configuration, test logins per method, directory, email, firewall.
- **Support bundle**: logs, versions, configuration and health; secrets, password hashes and personal names are removed. The file list is shown before the download.
- `eapol_test` comes from the distribution package `eapoltest` or `wpa_supplicant`; Phase 1 decides per system.

### 8.9 Moving from an old system

Reads `radcheck`, `radreply`, `radusergroup`, `radgroupcheck`, `radgroupreply`, `nas` and `userinfo` (daloRADIUS) from a live database or an SQL dump. Groups become plans. Attributes that cannot be translated are listed. Clear passwords are hashed during the import and never saved.

### 8.10 Demo mode

"Try it with sample data" creates a separate organization with `is_demo`. It has sample people, sessions and charts, never talks to real devices, and always shows a banner. One click deletes it. The sample data is made by a generator and exists nowhere else in the product.

### 8.11 Prepaid and sales

A price on a plan, selling vouchers (cash or other), refunds and a sales report by day, plan, site and seller. Online payment comes after version 1.0.0 ([ADR 0022](decisions/0022-later-and-not-ours.md)).

### 8.12 Languages

i18next for the app and the same key format for the server (guest pages, email, PDF). English is the default. The choice is saved per admin and user, and in a cookie for guests; switching keeps the page and typed text. CSS uses logical properties only (`ms-`, `pe-`), and a lint rule forbids `left`/`right`. Numbers and dates use `Intl` with `ar-u-nu-latn` or `ar-u-nu-arab` as the admin chooses. Technical values (IP, MAC, codes) are always shown left-to-right inside Arabic text. CI fails when a key is missing in one language or a forbidden word from the glossary appears outside Advanced.

### 8.13 Installable app

Web app manifest, a service worker that caches only the program (never personal data), and Web Push for important alerts. iPhones need the page added to the home screen first; the help says so.

### 8.14 Monitoring

Health and metrics endpoints (6.3), and Status-Server on UDP 1812 for devices and backup servers.

### 8.15 Guest page and self-service

- Login adapters: `mikrotik`, `unifi` (controller API), `omada`, `coova`, `meraki`, `aruba`, `ruckus`, `fortinet`, `cisco_wlc`, `pfsense`, `generic_wispr`. Each one turns the router's parameters into a login, a success page and a logout. Parameters from the router are checked, so the page cannot be used to send people to another site (open redirect).
- Trusted HTTPS on its own name with Let's Encrypt. If the server is not reachable from the internet, a DNS check with an API key or an uploaded certificate is offered. Certificates are getting shorter (64 days from February 2027, later 45), so renewal is always automatic.
- Allowed sites before login are built from the chosen methods and shown with the router steps. They must not include the addresses phones use to detect a login page, or the pop-up will not appear.
- Sign-up by SMS or email code, sponsor approval, terms, privacy notice with consent, redirect page, "remember this device".
- Email codes have a chicken-and-egg problem: the guest needs internet to read the email. The option "10 minutes of access to read the code" solves it and is explained.
- **My account**: usage, time left, plan, expiry, password, devices, profiles and certificates.

### 8.16 Connect your device

One link or QR code. The page detects the system (and lets people choose): iPhone and Mac get a signed `.mobileconfig`; Windows a small signed profile installer or the settings; Android 11+ the exact settings including the authority certificate and the domain name; Linux a NetworkManager file. Profiles contain the authority and the server name, never the password. The page is on the guest network's allowed list, so new people can reach it.

### 8.17 Undo, bulk work and safety

Deletes and bulk changes store what is needed to reverse them in `bulk_operations.undo_data`; Undo is offered for 10 seconds and works for 24 hours from the user list's "Deleted" filter. Sessions that were disconnected cannot be un-disconnected, and the confirmation says so.

### 8.18 In-app help

Help texts are Markdown files per page and per setting in both languages, checked by CI: every setting needs a "What is this?" text. The page "What this system can and can't do" is written in full, in both languages, in [limits page](design/limits-page.md). It holds the five known limits of the specification, what the router must do, and which jobs belong to other products (website filtering, billing). It also states our own findings (F13, NAT, Docker limits), and the same notes appear next to the matching settings.

### 8.19 Guides and README

| Guide | Where | Phase |
|---|---|---|
| Short README with screenshots | `README.md` | 7 (kept correct from Phase 1) |
| "Getting started in 15 minutes" | `docs/guides/` | 7 |
| Cloud servers: public address, cloud firewall ports | `docs/guides/` | 1 |
| One guide per router brand | `brands/<key>/guide.*.md`, shown in the app and linked from `docs/guides/` | 2 |
| Automatic certificates: AD Certificate Services, Microsoft Intune, Google endpoint management, Apple and Android profiles | `docs/guides/` and in the app | 4 |
| Second server | `docs/guides/` | 6 |
| Admin guide and troubleshooting | `docs/guides/` | grows with each phase, completed in 7 |

Every guide exists in English and Arabic and uses the words of the glossary.

### 8.20 People and devices that leave

- **This person is leaving.** One button, now or on a date. A preview lists everything: account disabled, connections ended, certificates cancelled, VPN codes removed, own devices paused, and personal Wi-Fi passwords of groups that the person knew ("Did they know this password?") offered for change. Each owned device can be kept without an owner. It runs once, records each result, and what failed is shown for a retry. The same runs by itself when the directory disables or removes the person; for directories this can be turned off.
- **Old devices.** A list "Not seen for 90 days" (days adjustable). Off by default: pause them by itself, 14 days after a message to the admin. Paused, never deleted; one click brings a device back. Devices that never connected count from the day they were added.
- **How many devices may a person register?** A number in the plan (`max_registered_devices`), next to "devices at once". The register page says "You have used 3 of 3 devices" and lets people remove one.
- **Label.** Prints name, group and, if there is a personal Wi-Fi password, a QR code for the installer. Uses the voucher print layout. The page warns that the label shows a password.
- **Yearly change.** A file with student number, new class (plan) and end date. Preview in three lists: moves up, leaves, not found. Matching by `reference_number`, never by name. Undo for 24 hours.

### 8.21 School days and teachers

- **Calendar.** Exceptions with a name and date range: closed, or other hours; for one site or all, one plan or all. The most exact entry wins: plan and site, then plan, then site, then all. Hours that cross midnight belong to the day they begin. Only plans with allowed hours are affected, so cameras keep working on holidays; the page says so. When a closed day begins, people online are disconnected like at the end of allowed hours. Files from calendar programs (`.ics`) can be imported with a preview.
- **Teacher.** A role that sees one page made for a phone: own classes, number of people online, **Pause** for 15, 45 or 90 minutes or until a time, at most until midnight, and **Resume**. A class is a plan or a device group (for example "Tablets, room 4"); the help shows how to copy a plan per class. Pausing disconnects people where the brand can do it and refuses new logins with `paused_for_group`; on other brands the button says that people already online stay. Every pause is in the audit log. Admins and helpdesk see all pauses and can end them.

### 8.22 Guests in rooms, and one code for many

- **Room and name.** A login method on the guest page: room number and last name. Stays are typed in, imported or sent by another program through the API. Each stay is one guest account with a plan, so the room shares one allowance; "devices at once" limits the phones. Access ends at check-out; moving to another room or staying longer is one edit. Names are compared without case, accents, spaces and Arabic letter variants (أ إ آ ا). Wrong tries are limited per device and per room. Names are deleted with the guest data (8.7).
- **One code for many people.** A voucher has "How many people may use it" (default 1). Each device counts as one person with its own allowance and end. The page shows "143 of 200 used". A phone that changes its private address counts again; the help recommends a small reserve.
- **Room as a small home network.** A personal Wi-Fi password per room (3.20, one device group per room). Whether the TV and the phone can see each other depends on the access point; the guide says how per brand.

### 8.23 More alerts, and a central log

- **A router has gone silent**: no request and no usage report for a time that fits its normal traffic (at least 30 minutes; not at night if it is always quiet then).
- **An address appears twice**: a listed device is seen at two sites within 10 minutes, or online twice at once. The message says "Perhaps someone copied its address" and offers "Pause this device".
- Both use the existing alert rules (channels, quiet time, one message per problem).
- **Central log server.** Sends logins, changes by admins and alerts as syslog (RFC 5424), by default over TLS. Passwords, codes and Wi-Fi passwords are never included. If the target is away, up to 100,000 messages wait on disk; then the oldest are dropped, and an alert says so. A test button sends one line.

### 8.24 Printers and screens across networks

If printers have their own network, laptops may not find them by themselves. This system cannot change that; the router can. The guide section `share_printers` explains per brand: allow Staff to reach Printers but not the other way round, and turn on the function that announces printers and screens in other networks (mDNS, sold as "Bonjour gateway" or "AirPrint across networks"). Its last step is a test print. The same page is linked where a device group gets its own network.

---

## 9 Performance

| Target | Design |
|---|---|
| Pages under 2 seconds with 10,000 users | Cursor pagination, trigram search, totals from `usage_daily`, split bundles. Measured every week |
| Hundreds of logins per second on 2–4 CPUs | One or two database calls per login on indexed keys, compiled reply items, connection pool |
| PBKDF2 cost | Checking a slow hash costs CPU on every PAP login. Phase 2 measures it and sets the number of rounds so that the target holds; a memory-only cache in FreeRADIUS covers repeated logins |
| 10,000 users online at 5-minute reports | About 35 writes per second |
| Growth | Monthly partitions, daily totals, retention |

The load test in Phase 7 uses 10,000 users, 300 logins and 100 usage reports per second for 15 minutes; 95% of logins must take under 100 ms (PAP) and none may fail. A shorter version runs weekly from Phase 3 ([load.yml](../.github/workflows/load.yml)). Measured in Phase 3 on 4 processor cores that also made the requests: at 300 logins and 100 reports per second for 20 seconds, 95% of logins took under 5 ms, and none failed.

---

## 10 Test strategy

| Level | Tool | What |
|---|---|---|
| Backend unit | pytest | Rules, brand compiler, periods and daylight saving (property-based), encryption |
| Database | pytest with real PostgreSQL 18 | SQL functions, Row-Level Security, migrations up from every release |
| API | pytest, Schemathesis | Every endpoint: success, bad input, no permission, other organization, other site |
| Configuration | `radiusd -XC` | Every template combination, plus an intentionally broken one that must roll back |
| **RADIUS end-to-end** | FreeRADIUS and PostgreSQL containers, `radclient`/`radtest`, `eapol_test` | See below |
| Frontend | Vitest, Testing Library, axe | Components and accessibility |
| Browser | Playwright: Chromium, Firefox, WebKit; desktop and phone; **English and Arabic** | Wizard, all main pages, guest page; screenshots light and dark as artifacts |
| Installer | Containers with systemd and their own firewall | Ubuntu 24.04, 26.04, Debian 12, 13 on x86-64 and ARM64: fresh, twice, upgrade, uninstall, SSH still open, port conflict |
| Load | k6 for the web, `radperf`/`radclient -p` for RADIUS | Section 9 |
| Security | Ruff security rules, CodeQL (one exception for two files, [ADR 0026](decisions/0026-codeql-weak-hash-exceptions.md)), Dependabot, secret scanning, `pip-audit`, `npm audit`, Semgrep, Gitleaks, Grype | Every pull request |
| Words | Custom check | Missing translations, forbidden words, settings without help |

**RADIUS end-to-end cases**, added in the phase that builds the feature:

| Phase | Cases |
|---|---|
| 1 | Server answers Status-Server; PAP success and wrong password; request without Message-Authenticator refused |
| 2 | Local users PAP and MS-CHAPv2; CHAP with a system-made password; voucher first use, validity from first login; expiry; allowed hours; devices at once; every brand's attributes compared with a stored expected reply; device added, changed and removed without restart; unknown device noticed; "Allow older devices"; router-admin login refused and hotspot login accepted; one code used by several devices up to its limit |
| 3 | Start, interim, stop; more than 4 GB; reset across midnight, month end and daylight saving; limit reached → disconnect or slow (a small simulated router answers accept, refuse or nothing); Session-Timeout; stale sessions; Accounting-On; database away and back; closed day, other hours, most exact entry wins |
| 4 | PEAP, TTLS, EAP-TLS good, expired, revoked and unknown certificate; TLS 1.1 refused; disabled methods refused; anonymous outer identity; Samba AD and OpenLDAP containers; Google and Entra with a simulated LDAPS server, plus a manual check with real accounts; 192-bit mode; cable login with certificate; Wi-Fi name allowed and not allowed by plan and by directory group; person who left is refused everywhere |
| 5a | Guest page with each adapter; voucher, code, sponsor; room and name right, wrong, too often, after check-out; lock and unlock; block list |
| 5b | Devices with and without an owner; every combination of device, group and plan value (3.18); **the number of a network at each site, and refusal where it does not exist (3.21)**; usage counted for the right one; a listed address refused on a secure network; local-only, personal password, desk phone, ended page and fixed address answer per brand compared with the stored expected answer; private device in the second network; no Wi-Fi password in any log; OpenWrt `hostapd` as a real access point in software for personal passwords; MAC login in all formats; VLAN and IP range; PPPoE request |
| 6 | RADIUS over TLS including disconnect back through the connection; realm routing; second server takes over; two organizations with the same user name; VPN code right, wrong, used twice, missing; pause and resume of a class; syslog target away and back |

A test is never skipped or weakened to make a build pass. Real-device checks (phones, laptops, one router) belong to each phase's manual verification guide and to the pilot.

