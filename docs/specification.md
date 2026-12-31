# Specification: "EasyRADIUS" — a simple, all-in-one web manager for FreeRADIUS

## Goal

Build a complete, production-ready system that installs FreeRADIUS plus a friendly web interface with **one command**, then lets anyone (not a networking expert) set it up through a **setup wizard** and manage users, groups, data limits, time limits and internet speed from a clean dashboard.

The guiding rule for every screen: **a school secretary or small-shop owner must be able to use it without help.** No jargon on the main screens. Technical terms (EAP, NAS, VSA, CoA, etc.) may only appear in an "Advanced" section, always with a one-line plain explanation.

**Success test:** a person with no networking knowledge, starting from a fresh server, can install the system, finish the wizard and have one working Wi-Fi login and one guest voucher in **under 15 minutes**, using only the screens and built-in help.

---

## 0. Ease-of-use rules (apply to every screen)

### Words
- Use everyday words. Keep a single glossary in the code and use it everywhere, for example:
  - "Network device" instead of NAS or RADIUS client
  - "Plan" instead of profile or group policy
  - "Speed limit" instead of rate limit or bandwidth attribute
  - "Data allowance" instead of quota or octet counter
  - "Disconnect" instead of CoA / Disconnect-Request
  - "Secure Wi-Fi (company accounts)" instead of WPA2-Enterprise / 802.1X
  - "Guest login page" instead of captive portal
  - "Password for this device" instead of shared secret
- Units the user understands: Mbps for speed, MB/GB for data (1 GB = 1000 MB, stated once in help), hours and minutes for time, dates in the user's local format.
- Every setting has a small "What is this?" help icon with one or two plain sentences and, where useful, an example.

### Guidance
- Sensible defaults everywhere, so the admin can leave most fields as they are.
- Empty screens explain what to do next, with one big button (e.g. "No users yet — Add your first user").
- After the wizard, show a **"Getting started" checklist** on the dashboard (add a device, add a user, test a login, create guest vouchers, set up backups) that ticks itself off as things are done.
- Basic and Advanced modes: Advanced options are hidden behind an "Advanced" toggle on each page.
- A global search bar that finds users, devices, plans and sessions.

### Safety
- Ask for confirmation before anything destructive, and say exactly what will happen ("Delete 25 users? They will be signed out and can no longer connect.").
- Offer **Undo** for a few seconds after deletes and bulk changes where possible.
- Never leave the system half-configured: every change is validated first and rolled back automatically if it fails.
- Error messages always say **what went wrong and how to fix it**, never just a code or a stack trace.

### Look and feel
- Clean, modern, calm design; large readable text; works on phones and tablets.
- Light and dark mode.
- **Languages:** English is the main (default) language; Arabic is the second language with full right-to-left layout. A language switch (English / العربية) is always visible in the top bar of every page — admin dashboard, self-service portal and guest login page — so anyone can switch between Arabic and English at any time without losing their place. Remember each person's choice. Admins can also set the default language for the guest login page and for emails/SMS. All text lives in translation files so more languages can be added later.
- Accessible: keyboard navigation, good contrast, screen-reader labels (WCAG 2.1 AA).
- Fast: every page loads in under 2 seconds with 10,000 users.

---

## 1. One-click installation

- Provide a single install command, e.g.
  `curl -fsSL https://<repo>/install.sh | sudo bash`
- Supported OS: current Ubuntu LTS releases (24.04 and 26.04) and Debian (12 and 13), on both x86-64 and ARM64 (detect and refuse others with a clear message). Verify the current supported releases before starting.
- Works the same on a physical server, a virtual machine or a cloud VPS; include a short guide for cloud servers (public IP, cloud firewall/security group ports).
- **Never lock the admin out:** the installer must keep SSH (and any port already in use for remote access) open when it turns on the firewall.
- **Before installing, check and explain in plain words:** minimum hardware (e.g. 2 CPU, 2 GB RAM, 20 GB disk), internet access, free ports, correct date/time (enable NTP time sync — certificates and data allowances depend on it), and whether FreeRADIUS is already installed (never overwrite an existing setup without asking; offer to back it up).
- Warn if the server has no fixed IP address, because network devices need to reach it at a stable address.
- The script must:
  - Install the latest stable FreeRADIUS 3.2.x (3.2.10 at the time of writing; never the old 3.0 branch), from the official FreeRADIUS/InkBridge Networks packages rather than older distribution packages, with `rlm_sql`, `rlm_ldap`, `rlm_eap`, `rlm_sqlcounter`, `rlm_sqlippool`), the database, the backend, the frontend and a reverse proxy (Nginx or Caddy).
  - Create the database and schema, generate all secrets and passwords randomly (no default passwords anywhere), and generate a self-signed TLS certificate for the web page (with an option later in the UI to use Let's Encrypt or upload a certificate).
  - Open the needed firewall ports (UDP 1812/1813, 3799 for disconnect, TCP 443, and 2083 if remote sites are used).
  - Register everything as systemd services that start on boot, and offer to turn on automatic operating-system security updates.
  - Show clear progress ("Step 3 of 8: Installing the database…") and keep a full log file; if something fails, say what failed and how to fix it.
  - Be **idempotent** (safe to run twice) and support `--uninstall` and `--upgrade`.
  - Print at the end: "Open https://<server-ip> in your browser to start setup."
- Provide a small command-line helper for emergencies, e.g. `easyradius reset-admin-password`, `easyradius status`, `easyradius backup`.
- Also provide a `docker-compose.yml` as an alternative install method.

## 2. First-run setup wizard

Shown automatically the first time the web page is opened. Each step has a short plain-language explanation and sensible defaults so the user can mostly click "Next". Show a progress bar, allow going back, save progress so the wizard can be closed and resumed, and let optional steps be skipped.

1. **Welcome & language** — English by default, with a one-click switch to Arabic (full RTL); the choice can be changed at any time later.
2. **Create admin account** — name, email, strong password (with a strength meter), optional two-factor login.
3. **Your organization** — organization name, logo (optional), time zone, and the server's name or address (used for certificates and links).
4. **Where do your users come from?**
   - "I'll create users here" (local database)
   - "Microsoft Active Directory / Windows Server"
   - "Microsoft 365 / Entra ID"
   - "Google Workspace"
   - "Other LDAP server"
   - Can choose more than one. Includes a **"Test connection"** button and a test login with a real account.
   - Option: **"Only allow people from my organization"** (restrict by domain, e.g. `@mycompany.com`, and/or by directory group/OU).
5. **How will people connect?** (choose any)
   - Secure company Wi-Fi (WPA2/WPA3-Enterprise)
   - Guest / hotspot login page (captive portal)
   - VPN
   - Wired network (802.1X)
6. **Wi-Fi security certificate** (only if Secure Wi-Fi was chosen) — create it automatically with a long validity (e.g. 10 years) and a stable name. Explain in one sentence that phones and laptops will be asked to trust it once.
7. **Choose and add your routers / access points** — the admin picks which equipment they use from a list with brand logos: MikroTik, Ubiquiti UniFi, TP-Link Omada, Cisco (Meraki and Catalyst/WLC), Aruba (Instant On and Central), Ruckus, Fortinet, Huawei, Ruijie/Reyee, Grandstream, Cambium, pfSense/OPNsense, OpenWrt, CoovaChilli, and "Other / not sure" (uses standard settings that work with most devices). Then they enter the device's IP address, and the system generates the password for the device and shows **brand-specific, step-by-step setup instructions** for that exact brand (copy-paste values, with screenshots where possible). A "Check device" button confirms the device can reach the server.
8. **Default plan** — create the first plan (e.g. "Staff": 20 Mbps, unlimited data) with a template picker.
9. **Test it** — "Try a login now": enter a username and password and see a clear success or failure with the reason.
10. **Summary & finish** — review, apply, run a self-test, go to the dashboard with the "Getting started" checklist.

The wizard must be re-runnable later from Settings, and each part (add device, connect directory, etc.) must also be available as its own small wizard.

## 3. Main features (admin dashboard)

### Dashboard
- Who's online now, total usage today, top users, failed logins, system health (FreeRADIUS running, DB OK, directory connection OK, disk space, certificate expiry), all with simple charts.
- **"Unknown device" alert:** when a router or access point that isn't added yet tries to talk to the server, show it with an "Add this device" button.

### Users
- Add / edit / pause / disable / delete users; bulk import from CSV or Excel (with a downloadable template and a preview that shows errors before importing); bulk actions (move to another plan, extend expiry, disable).
- Search and filter by name, plan, status, online/offline.
- **User details page:** plan, data and time used with a progress bar, devices, sign-in history, and quick actions: "Reset password", "Add 1 GB more", "Reset this month's usage", "Extend by 7 days", "Disconnect now".
- Users synced from AD/Google/LDAP appear automatically (read-only identity, but plan/limits can be assigned here). Show the last sync time and a "Sync now" button.
- Per-user overrides of the plan's limits.
- Expiry date for an account.
- Password reset by email link for local users ("Forgot password" on the self-service page).
- Guest vouchers: bulk create with chosen plan and validity, printable cards (A4 sheet or receipt-printer size) with QR code, and the voucher status (unused / in use / expired).

### Plans (groups / profiles)
- A plan defines everything for its members, using plain labels:
  - **Internet speed** — download / upload limit (e.g. "10 Mbps down / 2 Mbps up").
  - **Data allowance** — per day / week / month, or total (e.g. "5 GB per month"), with the reset day and time chosen by the admin (e.g. "1st of each month at 00:00", using the organization's time zone).
  - **Time allowance** — per day / month, or total (e.g. "2 hours per day").
  - **Allowed hours** — e.g. "Weekdays 8:00–17:00 only".
  - **How many devices at once** (simultaneous sessions).
  - **What happens when the limit is reached** — block, or slow down to a lower speed.
  - **Account validity** — e.g. guest access valid 1 day, counted from first login or from creation.
- Copy (duplicate) a plan, and see how many users are on each plan.
- Map directory groups to plans automatically (e.g. AD group "Teachers" → plan "Staff"). If a user matches several plans, use a clear priority order the admin can drag to reorder.
- Templates: Staff, Students, Guests, Management, Unlimited.

### Live sessions (sign-in / sign-out)
- List of who is connected, since when, from which device/access point, IP and MAC, data used, auto-refreshing.
- **Disconnect** button and **change speed now** button (via RADIUS Disconnect/CoA, port 3799). Say clearly if the network device doesn't support this.
- Full history of every sign-in and sign-out, with search and filters.
- Clear, human-readable reason for every failed login (e.g. "Wrong password", "Monthly data used up", "Outside allowed hours", "Not a member of your organization", "Device not trusted the Wi-Fi certificate").

### Routers and access points
- A dedicated "Routers & access points" page where the admin can add, edit or remove devices at any time, and **change a device's brand/model later** (the system then re-applies the right settings for that brand automatically).
- Different brands can be mixed in the same system and site (e.g. MikroTik router + UniFi access points); each device uses the right settings for its own brand.
- For each device, show: brand, name, location/site, online status (last time it talked to the server), and which features it supports (speed limits, disconnect button, separate networks, guest login page), with a plain note when a feature isn't supported by that brand.
- A "Setup instructions" button on every device that opens the brand-specific guide again.
- The brand list is easy to extend: each brand is a small definition file (settings, speed-limit attributes, disconnect support, guide text) so new brands can be added without changing the core code.

### Reports
- Usage per user, per plan, per site, per day; busiest hours; failed logins; charts plus tables.
- Export to CSV/Excel/PDF, and scheduled reports by email (e.g. every Monday).

### Settings
- Network devices, directory connections, certificates, email sending (SMTP with a "Send test email" button), SMS provider, backup & restore (one click download/upload), admin accounts with roles (Super admin, Admin, Helpdesk, Read-only), audit log of every admin action (who changed what and when), language and time zone.

## 4. Technical requirements (implement correctly behind the simple UI)

### Authentication methods
- **WPA2/WPA3-Enterprise:** EAP-PEAP (MSCHAPv2), EAP-TTLS (PAP), EAP-TLS (certificates). Provide a built-in certificate authority to issue server and user/device certificates, and downloadable setup profiles/instructions for Windows, macOS/iOS (`.mobileconfig`), Android and Linux. Support WPA3-Enterprise 192-bit mode (EAP-TLS with the required cipher suites) as an advanced option.
- **Windows 11 warning (important, current):** Windows 11 Credential Guard (on by default since 22H2 on many business devices) and the October 2026 Windows security update block PEAP-MSCHAPv2 when it uses the Windows sign-in automatically on company (domain-joined) PCs. Typed-in usernames and passwords, and phones, Macs and personal laptops, are not affected. So:
  - The wizard asks "Do you have company-managed Windows laptops?" and, if yes, recommends **certificate login (EAP-TLS)** for them, explaining why in one plain sentence.
  - Make EAP-TLS easy: the built-in certificate authority issues device/user certificates, with step-by-step guides for automatic enrollment through Active Directory Certificate Services, Microsoft Intune, Google endpoint management and Apple/Android profiles. Consider TEAP support for Windows as an advanced option.
  - The "Why can't this person connect?" tool must recognize this case and explain it.
- **"Connect your device" page:** one link or QR code that users open; it detects the device type (Windows, iPhone/Mac, Android, Linux) and gives the right one-click profile or the exact few settings to enter, including the server name Android requires for certificate checking.
- Use TLS 1.2 as the minimum for EAP, allow TLS 1.3 with a compatibility switch for older devices, and **disable EAP methods that aren't needed** (e.g. EAP-MD5, LEAP, EAP-SIM, EAP-FAST, PWD) to reduce the attack surface; they can be enabled under Advanced.
- Keep the Wi-Fi (EAP) certificate separate from the web page certificate. Changing the EAP certificate can stop every device from connecting, so the UI must warn clearly before replacing it and remind the admin well before it expires.
- Local users who use PEAP-MSCHAPv2 need the NT hash stored; store the NT hash (or a strong hash for PAP-only users), never plaintext passwords, and explain which login methods work for which kind of account.
- **Captive portal / hotspot:** a simple, brandable login page (logo, colors, terms of use, Arabic and English) plus voucher login; support external portals of MikroTik, UniFi, CoovaChilli, pfSense, etc.
  - Generate the list of sites guests may reach **before** logging in (walled garden: the login page itself, SMS/email code services, payment pages) and show the brand-specific steps to add it on the router.
  - The login page needs a proper trusted HTTPS certificate on its own name (automatic Let's Encrypt), or phones will show security warnings; explain this in the wizard.
  - Work smoothly with the automatic "Sign in to network" pop-up on iPhone, Android, Windows and macOS.
- **MAC authentication** for devices without a password.
- **PAP/CHAP** for VPN and generic devices.

### Directory integration (handle the real-world gotchas)
- **Active Directory / Windows Server:** LDAP/LDAPS for lookups and group membership. Because PEAP-MSCHAPv2 cannot work with plain LDAP binds, the installer/wizard must offer to **join the server to the domain (Samba/winbind + `ntlm_auth`)** so PEAP works for AD users who type their password (phones, Macs, personal laptops). For company-managed Windows 11 PCs, recommend certificate login (see the Windows 11 warning above). Explain both in plain sentences. Respect disabled, locked and expired AD accounts, and expired passwords.
- **Google Workspace:** use Google Secure LDAP (the wizard asks the user to upload the client certificate and key from the Google Admin console, with step-by-step instructions). Because Google does not expose password hashes, Google users must use **EAP-TTLS/PAP** (or EAP-TLS); the wizard must configure this automatically and say so in plain words.
- **Microsoft Entra ID (Microsoft 365):** Entra ID has no normal LDAP, so support it through Entra Domain Services (LDAPS) or certificate-based login (EAP-TLS, e.g. certificates pushed by Intune). The wizard explains this in one plain sentence and guides the user through the option they choose.
- **Generic LDAP** (OpenLDAP, FreeIPA, etc.).
- Store directory passwords and keys encrypted. Cache lookups sensibly, sync on a schedule, and show clear errors if the directory is unreachable.

### Speed limits (vendor attributes)
- Speed limits are sent as vendor-specific RADIUS attributes. Implement a vendor mapping layer so the admin only types "10 Mbps" and the system sends the right attribute for each device brand: MikroTik `Mikrotik-Rate-Limit`, WISPr `WISPr-Bandwidth-Max-Down/Up`, ChilliSpot/CoovaChilli, Cisco, Aruba, Ubiquiti, pfSense, etc.
- Show in the UI which features each device brand supports (speed limit, disconnect, VLANs), so the admin isn't surprised.

### Data allowance and accounting
- Use RADIUS accounting stored in SQL (`radacct`), with `sqlcounter` for daily/weekly/monthly data and time counters, including Gigaword handling for large data totals. The server sends `Acct-Interim-Interval` (e.g. 5 minutes) so devices report usage regularly.
- Enforce limits mid-session using CoA/Disconnect when an allowance runs out. Also send `Session-Timeout` at login so a session ends by itself when the remaining time allowance runs out or the allowed hours end, even if the device doesn't support Disconnect. Resets follow the plan's reset day in the organization's time zone (handling daylight saving changes).
- Clean up stale sessions (devices that stopped sending updates), and close all open sessions of a device when it reboots (Accounting-On/Off), so "how many devices at once" limits never wrongly block users.
- Archive or partition old accounting data so the database stays fast; target at least 10,000 users and hundreds of logins per second on modest hardware.

### Remote sites and networking
- Support RADIUS over TLS (RadSec, port 2083) for branches connecting over the internet; never recommend plain RADIUS over the open internet (the standards are moving to deprecate it). RadSec also solves sites with changing IP addresses or many devices behind one public IP.
- Support IPv4 and IPv6.
- Optional realm routing (forward logins for other domains to another RADIUS server).

### Stack (suggested — justify any changes)
- FreeRADIUS 3.2.x with PostgreSQL (or MariaDB) via `rlm_sql`.
- Backend: Python (FastAPI) or Node.js (TypeScript) with a REST API, background jobs for syncing, alerts and enforcing allowances.
- Frontend: React + TypeScript, clean modern UI (e.g. Tailwind + shadcn/ui), responsive, light/dark mode, Arabic RTL.
- Config changes from the UI must be validated, written safely, and FreeRADIUS reloaded without dropping users; roll back automatically if the config test (`radiusd -XC`) fails.
- FreeRADIUS configuration is generated by the app from templates; generated files are clearly marked "managed by EasyRADIUS". An Advanced "Custom settings" area lets experts add their own snippets, which survive upgrades and are validated before applying.
- Keep the FreeRADIUS-specific parts behind a clear internal layer so a future move to FreeRADIUS 4 is possible without rewriting the app.
- Health endpoint and optional Prometheus metrics for monitoring tools; use Status-Server so devices and backup servers can check the server is alive.

### Security
- HTTPS only, hashed admin passwords, optional (or enforced) two-factor login for admins, rate-limited login, admin session timeout, CSRF protection, secure headers, input validation, secrets encrypted at rest and never shown after creation without re-authentication, least-privilege services, no default credentials.
- **BlastRADIUS protection (CVE-2024-3596):** require the Message-Authenticator attribute by default (`require_message_authenticator` and `limit_proxy_state`). If an older router can't send it, show a plain warning ("This device uses an older, less safe method — please update its firmware") with a per-device "Allow older devices" switch, never turned off silently.
- Strong random device passwords (shared secrets) by default, at least 20 characters.
- Protection against password guessing over Wi-Fi (rate limiting per user and per device MAC).
- Watch for FreeRADIUS security releases and show "Security update available" on the dashboard.
- Backups are encrypted with a password the admin chooses.

## 5. Extra features (also required)

### Self-service portal for users
- Users sign in with their normal account and can see their own data used, time left, speed plan and expiry date.
- They can change or reset their password (local users), see and remove their own devices, and download Wi-Fi setup profiles or certificates.

### Devices that can't type a password
- Allow printers, cameras, smart TVs and other IoT devices by their MAC address, with a simple "Add a device" form and bulk import.
- Optional "register my device" flow: a user signs in once on the hotspot page and their phone or laptop is remembered. Note that phones may use random MAC addresses, and explain this in the help.

### Network separation (VLANs)
- Each plan can be placed on its own network (VLAN), e.g. Staff on VLAN 10 and Guests on VLAN 20, using the standard tunnel attributes. In the UI, call this "Separate network for this plan".
- Option to give each plan its own IP address range (IP pools).

### Guest hotspot options
- Guest sign-up with a one-time code by SMS or email, with a pluggable SMS provider.
- Sponsor approval: a guest requests access and an employee approves it by email.
- Terms-of-use page and an optional redirect page after login.

### Account safety
- Lock an account after several wrong passwords, unlocking automatically after a set time or manually by an admin.
- Idle timeout and maximum session length per plan.
- Block a device or user instantly (block list).

### Troubleshooting made easy
- A "Why can't this person connect?" tool: enter a username or MAC address and get a plain answer from recent logs (wrong password, allowance used up, device not added, certificate not trusted, and so on) with the suggested fix.
- "Test a login" tool available at any time.
- Live log viewer for advanced users, plus a one-click "Run full self-test".
- One-click "Download support bundle" (logs and config with secrets removed) for getting help.

### Reliability
- Automatic scheduled backups (daily, keep the last N, optional copy to S3 or another server) and one-click restore.
- Optional second server for high availability, with database replication and a guide for adding it as a backup RADIUS server on devices.
- Alerts by email or Telegram when a service stops, the disk is almost full, a certificate is about to expire or the directory can't be reached.
- One-click updates from the UI, with automatic backup before updating and the option to roll back.

### Multiple locations / organizations
- Support several sites (branches) in one system, each with its own devices, plans and reports.
- Optional multi-tenant mode so one installation can serve several separate organizations, each with its own admins who can only see their own data.

### Notifications to users
- Email (and optional SMS) when a user reaches 80% and 100% of their allowance, or when their account is about to expire. Admin can edit the message text in both languages.

### Privacy and logs
- Settings for how long to keep sign-in history and usage data, with automatic cleanup.
- Export or delete a single user's data on request.
- **Connection records for legal requirements:** many countries require hotspots and ISPs to keep a record of who used which IP address, from which device, and when. Provide a setting to keep these records for a chosen period, protected from editing, with an export for official requests. Explain in plain words that the admin should check local rules.
- Show a privacy notice and consent checkbox on the guest login page (editable text in both languages).

### Making daily work easier for admins
- **Send login details** to new users by email, SMS or WhatsApp (pluggable provider), or print them.
- Generated passwords and voucher codes are easy to read and type: no confusing characters like 0/O or 1/l/I.
- Admins can optionally sign in to the dashboard with their Microsoft or Google work account (single sign-on), and roles can be limited to specific sites.
- The admin dashboard can be installed on a phone like an app (PWA), with notifications for important alerts.
- **Demo mode:** a "Try it with sample data" option to explore the system safely before using it for real, cleared with one click.
- Arabic interface can show Arabic or Western digits (admin's choice). The user guide and in-app help are available in both English and Arabic.

### Known limits the system must explain (no surprises)
Add a short "What this system can and can't do" help page, and show the relevant note in the right place:
- It decides **who** can connect and with which plan; it does **not** block websites or filter content. That is done on the router or with a DNS filter. (Optional later: assign a different DNS filtering profile per plan where the router supports it.)
- Speed limits and usage numbers are enforced and reported by the router or access point, so they're only as accurate as the device and its brand support.
- Phones often use a random ("private") Wi-Fi address, so "remember my device" and MAC-based rules may need the user to turn that off for this network.
- Company Windows 11 laptops should use certificate login (see the Windows 11 warning).
- Google Workspace users can't use the most common Wi-Fi login method (PEAP) and need a slightly different one, which the system sets up automatically.

### Moving from an old system
- Import users, plans and devices from an existing FreeRADIUS SQL database or daloRADIUS.

### Integration
- Documented REST API (OpenAPI) with API keys and webhooks (e.g. "user created", "allowance reached") so other systems can connect.
- Optional prepaid packages and simple billing: create plans with a price, sell vouchers, and see a sales report.

## 6. Deliverables

- Full source code in a clean repository structure, under an open-source license compatible with FreeRADIUS (GPLv2).
- `install.sh` (one command), `docker-compose.yml`, uninstall and upgrade paths, and the command-line helper.
- Automated tests:
  - Backend unit and API tests.
  - End-to-end RADIUS tests with `radtest`/`eapol_test` against the installed system for PAP, PEAP, TTLS, EAP-TLS, MAC login, vouchers and allowance enforcement.
  - Browser tests (e.g. Playwright) for the wizard and main screens, in English and Arabic.
  - A load test showing the performance targets are met.
- In-app help for every page, plus a short README with screenshots, a plain-language "Getting started in 15 minutes" guide, and per-device setup guides.

## 7. Working rules

- **All work happens in the GitHub repository.** Nothing is delivered as chat-only output; every file is committed.
- **Project memory files**, committed and updated at the end of every run:
  - `docs/specification.md` — this file, the contract. It wins over any assumption. Changed only with the owner's approval, recorded in `docs/decisions/`.
  - `docs/architecture.md` — the approved architecture, data model (ERD), FreeRADIUS integration design and API outline.
  - `docs/requirements-checklist.md` — every individual requirement of this specification as its own numbered line, with its phase, status (not started / in progress / done / verified), where it is implemented and how it was verified. Nothing may be merged away or left out.
  - `docs/progress.md` — phase status, completed features, verification results and the **exact resume point**.
  - `docs/decisions/` — one short record per significant decision (context, decision, alternatives, consequences).
  - `docs/design/` — the UI design: design system (colors, fonts, spacing, components), glossary of plain words (section 0), page map and layouts, and screenshots of every main page in English and Arabic, light and dark mode.
  - `docs/guides/` — admin guide, per-brand router guides and troubleshooting, in English and Arabic.
- Before starting any work: check the current stable versions and security advisories of FreeRADIUS, the supported operating systems, the database and the main frameworks, and use current releases. Report anything in this specification that is out of date or technically wrong.
- Never leave placeholders, stubs, TODOs, mock data or fake endpoints for anything inside the current phase's scope.
- Never drop, simplify or postpone a requirement without telling the owner; record it in `docs/decisions/` and `docs/requirements-checklist.md`, and open a GitHub issue labelled `later`.
- Everything a user sees follows the ease-of-use rules in section 0, in both English and Arabic.

## 8. GitHub workflow

### 8.1 Branches, commits and pull requests
- `main` is stable and is never committed to directly.
- One branch per phase: `phase-0-architecture`, `phase-1-foundation`, `phase-2-core`, `phase-3-sessions`, `phase-3.5-pilot`, `phase-4-secure-wifi`, `phase-5a-guests`, `phase-5b-devices`, `phase-6-operations`, `phase-7-hardening`. Fixes outside a phase use `fix-<short-name>`.
- Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `chore:`. Commit small steps and push regularly.
- Never force-push, rewrite history, or delete existing work.
- One pull request per phase, from the phase branch into `main`, carrying the verification report (8.3) and screenshots of new pages.
- **Never merge a pull request.** The owner reviews and merges.
- Create one GitHub milestone per phase and issues for each phase's requirements (with checklist numbers); link each pull request to the issues it closes. Every bug found gets an issue.
- When a phase is merged, tag a version (e.g. `v0.1.0`) and create a GitHub release with plain-language release notes. `install.sh` installs from the latest GitHub release by default.

### 8.2 Automated testing (GitHub Actions CI)
- On every push and pull request, run: linting and type checks; backend unit and API tests; frontend tests; browser tests (Playwright) in English and Arabic with screenshots saved as artifacts; and RADIUS end-to-end tests in containers (FreeRADIUS + database + `radtest`/`eapol_test`) for every login method built so far.
- Test `install.sh` on clean Ubuntu and Debian containers or VMs (fresh install, re-run, upgrade, uninstall).
- Dependency and security scanning (Dependabot, secret scanning, code scanning).
- A pull request is not ready while any check fails.
- CI runs the project's own tests only; it needs no AI or API credentials.
- Never commit passwords, keys, certificates or real user data. Use `.gitignore`, example config files, and GitHub secrets for CI.

### 8.3 Phase verification (mandatory at the end of each phase)
Before declaring a phase complete:

1. **Requirements checklist.** List every requirement of the phase (from `docs/requirements-checklist.md`). For each: status done, where it is implemented (files, endpoints, screens), and how it was verified.
2. **Automated tests.** Run the full test suite, including the RADIUS end-to-end tests and the browser tests in English and Arabic, and report the results. Any failure must be fixed before reporting.
3. **Security check** for this phase's features: authorization, input validation, secrets handling, OWASP Top 10, and RADIUS-specific risks (Message-Authenticator, shared secrets, EAP settings).
4. **Regression check.** Confirm all previous phases still work.
5. **Ease-of-use check.** Confirm every new screen follows section 0 (plain words, help texts, empty states, confirmations, clear errors, English and Arabic, phone layout).
6. **Manual verification guide.** Step-by-step instructions the owner can follow on a test server and with a real phone or laptop, with exact URLs, sample credentials and expected results.
7. **Known issues:** none are allowed. Any issue found must be fixed before the phase is closed.

For Phase 0, which produces no code, steps 2 to 6 are replaced by a **design coverage check**: confirm that every requirement in sections 0 to 6 is covered by the architecture, data model and design, and list where each is covered.

The verification report goes in the phase's pull request description. After opening the PR, **stop and wait**. Do not merge, and do not start the next phase until the owner explicitly approves it.

### 8.4 Ending and resuming a run
Before a session ends (including when usage limits are reached), always:
1. Commit and push everything to the phase branch.
2. Update `docs/progress.md` with what was completed and the exact resume point.

A run that stops mid-phase is fine. A run that stops with uncommitted work is not.

When resuming: read `docs/specification.md`, `CLAUDE.md`, `docs/architecture.md`, `docs/requirements-checklist.md`, `docs/progress.md` and `docs/decisions/`; check the current branches, open pull requests and latest CI results; verify the previous state is intact; then continue from the recorded resume point.

### 8.5 Phases

**Phase 0: Architecture, data model and design (no code)**
- Version and security check (section 7).
- Architecture document: components, folder structure, how the app drives FreeRADIUS (config generation from templates, SQL schema, reload and rollback), background jobs, security architecture.
- Complete ERD with every table, column, type, index and foreign key (users, plans, devices and brands, sites, tenants, sessions/accounting, vouchers, certificates, directories, admins and roles, audit log, settings).
- Brand definition format for routers and access points (section 3), and the vendor attribute mapping for speed limits, disconnect and VLANs.
- API outline: every endpoint group with methods, payloads and required permissions.
- Design: glossary of plain words, design system, page map, and low-fidelity layouts of the wizard and main pages, in English and Arabic (RTL).
- Test strategy, including RADIUS end-to-end tests.
- `docs/requirements-checklist.md`, `docs/progress.md`, milestones and issues.
- Design coverage check.

**Phase 1: Foundation and one-click installer**
- `install.sh` (checks, install, `--upgrade`, `--uninstall`), `docker-compose.yml`, command-line helper.
- FreeRADIUS + database + backend + frontend + reverse proxy running as services; HTTPS.
- Admin login, roles, two-factor, audit log; English/Arabic switching with RTL; design system in code.
- CI pipeline complete.

**Phase 2: Setup wizard and core management**
- Full setup wizard (section 2) with local users.
- Routers and access points: brand list, brand guides, device page, "Check device", unknown-device alert.
- Users, plans (speed, data, time, hours, devices at once, validity), vouchers, CSV import, "Test a login".

**Phase 3: Sessions, allowances and dashboard**
- Accounting, data and time allowances, enforcement (CoA/Disconnect and Session-Timeout), resets, stale sessions.
- Live sessions, history, plain failure reasons, dashboard, reports, user notifications.

**Phase 3.5: Pilot (mandatory)**
- The owner connects one real router/access point and a small group of real users and devices (phones, laptops, a guest voucher).
- Fix everything the pilot exposes before Phase 4. If the pilot shows that the specification should change, propose the changes and record them in `docs/decisions/`.

**Phase 4: Secure Wi-Fi and directories**
- EAP-PEAP, EAP-TTLS, EAP-TLS, built-in certificate authority, "Connect your device" page, Windows 11 handling.
- Active Directory (with domain join), Google Workspace, Microsoft Entra ID, generic LDAP; directory group to plan mapping; organization-only access.

**Phase 5a: Guests and self-service** (branch `phase-5a-guests`)
- Guest login page, walled garden, SMS/email codes, sponsor approval, consent.
- Self-service portal, account safety rules.

**Phase 5b: Devices and networks** (branch `phase-5b-devices`)
- MAC devices and "register my device", VLANs and IP pools.

**Phase 6: Operations**
- "Why can't this person connect?", self-test, support bundle, log viewer.
- Backups and restore, alerts, one-click updates, high availability, RadSec, multi-site and multi-tenant, legal connection records, privacy settings, REST API and webhooks, billing, import from old systems.

**Phase 7: Hardening and release**
- Security review, performance and load test against the targets, accessibility (WCAG 2.1 AA), full English/Arabic review.
- Final guides and in-app help.
- Final audit of `docs/requirements-checklist.md` line by line against this specification and the code.
- Walk through the success test (top of this file) as a non-technical first-time user, in English and Arabic, and fix anything confusing.
- Release `v1.0.0`.
