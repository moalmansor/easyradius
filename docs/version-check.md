# Version and security check

Checked on 31 December 2026 for Phase 0, and again at the start of Phase 1 on the same day: all versions below were still the newest ones. Repeat at the start of every phase.

"Confirmed" means read from the project's own repository, package index or official page. "Reported" means found only in news or third-party pages.

## 1 Versions to use

| Software | In the specification | Current | Use | Evidence |
|---|---|---|---|---|
| FreeRADIUS | 3.2.10 | **3.2.11** (26 Nov 2026) | **3.2.11 or newer, never older** | Confirmed: git tags, ChangeLog and official packages for all four systems (x86-64 only, see F14). 3.2.12 is in preparation, not released |
| Ubuntu LTS | 24.04, 26.04 | 24.04, 26.04.1 | Both | Confirmed in the archive; 26.04.1 released in August 2026 |
| Debian | 12, 13 | 13 stable, 12 in LTS | Both; recommend 13 | Confirmed: Debian 12 moved to the LTS team on 12 July 2026, until 30 June 2028. x86-64 and ARM64 stay covered |
| PostgreSQL | any | 19.0, 18.7 | **18.7 or newer 18.x** | Confirmed tags. 19 is only weeks old |
| Python | any | 3.15.3, 3.14.11 | 3.14 (bundled) | Confirmed tags |
| FastAPI / Starlette | suggested | 0.170.9 / 1.11.2 | These or newer | Confirmed on PyPI |
| SQLAlchemy, Alembic, Pydantic | — | 2.1.10, 1.20.1, 2.14.4 | These or newer | PyPI |
| psycopg, Procrastinate, cryptography | — | 3.3.11, 3.12.0, 51.0.1 | These or newer | PyPI |
| Node.js (build only) | — | 26.15.1 LTS, 24.24.0 LTS | 24 LTS | nodejs.org |
| React, TypeScript, Vite | suggested | 19.3.1, 7.1.2, 8.4.6 | These or newer | npm |
| Tailwind CSS, Radix UI, shadcn | suggested | 4.3.5, 1.10.1, 4.24.1 | These or newer | npm |
| React Router, i18next, Playwright | — | 8.5.5, 27.2.17, 1.66.1 | These or newer | npm |
| Caddy | Nginx or Caddy | 2.11.9 | 2.11.9 or newer | Confirmed tag. Ubuntu's own packages (2.6.2) are far too old |

## 2 Security findings

| Software | Finding | What we do |
|---|---|---|
| FreeRADIUS | 3.2.11 has "many security fixes"; its ChangeLog says **all earlier 3.2 versions "are deprecated, and should not be used"**. The official security page (25 Nov 2026) lists one **critical** flaw in EAP-TTLS and high ones in EAP-MSCHAPv2, TEAP, EAP-SIM, EAP-FAST and DHCP. We use TTLS and MSCHAPv2, so 3.2.10 would be exposed | Installer refuses to finish with a version below 3.2.11. SIM and FAST are never loaded |
| FreeRADIUS | Clients read from SQL ignore the global BlastRADIUS settings unless a new option is on, and `limit_proxy_state` is `auto` by default | We do not read clients from SQL, and write both settings explicitly for each device |
| PostgreSQL | Reported: the 12 November 2026 releases (18.7 and others) fix 52 security problems | Minimum 18.7 |
| Starlette | Several 2026 problems (file upload, path matching), fixed up to 1.11.2 | Minimum 1.11.2 |
| Vite | Critical and exploited: CVE-2026-140097, dev server only; fixed in 8.3.7 and others | Minimum 8.4.6; the dev server is never used on a server |
| React Router | CVE-2026-139995 and -139996, framework mode only; fixed in 8.5.1 | Minimum 8.5.5; we do not use framework mode |
| Caddy | Several 2026 problems fixed up to 2.11.4, CVE-2026-77281 among them (confirmed in Phase 1 by Debian and GitLab) | Minimum 2.11.9 |
| Python and npm packages above | No open advisories in PyPI or the npm advisory service on this date | Dependabot, `pip-audit` and `npm audit` in CI |

## 3 What is out of date or technically wrong in the specification

The specification itself is not changed. Each item has a decision, collected in [ADR 0011](decisions/0011-specification-findings.md), for the owner to approve with this pull request.

| # | Specification | Finding | Proposal |
|---|---|---|---|
| F1 | FreeRADIUS 3.2.10 "at the time of writing" (section 1) | It has known security holes | 3.2.11 or newer. No conflict: the text asks for the latest stable release |
| F2 | Open UDP 3799 on the server's firewall (section 1) | The *router* listens on 3799; the server only sends. Opening it on the server gives nothing and adds risk. Some Cisco devices use 1700 | Do not open it; allow outgoing; port set per brand |
| F3 | CHAP for local users, but never plaintext passwords (section 4) | CHAP cannot be checked against a hash | CHAP works with system-made passwords (VPN password, vouchers), stored encrypted |
| F4 | Usage resets with `sqlcounter` on any day, in the organization's time zone (section 4) | `rlm_sqlcounter` knows one time zone (the server's) and days 1–28 | Keep `sqlcounter`, but let our SQL function calculate the period |
| F5 | FreeRADIUS "reloaded without dropping users" (section 4) | Reload does not re-read SQL, EAP, LDAP or client settings in 3.2 | Daily changes need no reload; the rest uses a tested restart of 1–2 seconds that disconnects nobody |
| F6 | Windows 11 warning (section 4) | Correct, with one detail: the October 2026 update (KB5127648) affects PCs where Credential Guard is **off**; those with it on were blocked before. It also affects wired networks and VPN. Typed passwords still work | Same advice, wider wording; event 4025 added to the help |
| F7 | TLS 1.3 allowed, with a compatibility switch (section 4) | FreeRADIUS 3.2.11 warns that most devices do not handle TLS 1.3 in EAP properly and leaves it off | Switch exists, off by default |
| F8 | TEAP "consider" (section 4) | FreeRADIUS calls its TEAP support "very, very limited" | Advanced and marked experimental |
| F9 | Wi-Fi certificate valid for 10 years (section 2) | Apple limits some TLS certificates to 825 days; whether that applies to Wi-Fi login could not be confirmed | 10 years, tested on real iPhones in Phase 4, with a prepared fallback |
| F10 | Let's Encrypt (sections 1 and 4) | Certificates shrink to 64 days on 10 Feb 2027 and later to 45. Certificates for bare IP addresses now exist, valid about 6 days | Automatic renewal only; trusted certificate possible without a domain name when the server has a public IP |
| F11 | RADIUS over UDP is being deprecated (section 4) | Correct; the IETF text is still a draft (version 10) | Wording "is planned to be deprecated" |
| F12 | Brand list (section 2) | Many vendors do not document which RADIUS attributes their devices follow | Unproven features are shown as "Not tested yet" ([architecture 4.2](architecture.md#42-attribute-mapping)) |
| F13 | "80% and 100%" and mid-session blocking (section 4) | Devices report every few minutes, so a limit can be passed by one interval of traffic | Stated in the help |
| F14 | ARM64, with the official packages (section 1) | The official repository has x86-64 packages only | On ARM64, our release provides packages built from the unchanged official release ([ADR 0012](decisions/0012-arm64-packages.md)) |

## 4 Could not be checked

| Point | Why | When it is settled |
|---|---|---|
| Current Samba version and advisories | Only news pages found; Samba is needed only for domain join | Phase 4 version check |
| Whether Apple's 825-day limit applies to Wi-Fi certificates (F9) | Needs a real iPhone | Phase 4 |
| How real routers react to each attribute (F12) | Needs the devices | Pilot, and each brand as devices become available |
| Which login kind (`Service-Type`) each brand sends for its own admin page, hotspot and VPN | Written in each brand file from the makers' documents; needs the devices to be sure | Pilot, and each brand as devices become available |
| Voice network answers on switches, page for ended plans, fixed addresses | Needs the devices; only Cisco and Aruba AOS-S information was found | Phase 5b |
| Personal Wi-Fi passwords and internet blocking on real access points | Needs the devices. Vendor pages were read through search only; several are missing or disagree ([architecture 4.4](architecture.md#44-personal-wi-fi-password-and-blocking-internet)) | Phase 5b, each brand as devices become available |

Checked and in order: FreeRADIUS 3.2.11 packages contain all five modules the specification names; PostgreSQL 18.7 exists for all four systems on x86-64 and ARM64; Caddy 2.11.9 on both; the official FreeRADIUS Docker image on x86-64 only (corrected in Phase 1).

Settled in Phase 1:

- **FreeRADIUS on ARM64 works.** The unchanged release 3.2.11 was built on real ARM64 machines for Ubuntu 24.04 and 26.04 and Debian 12 and 13, installed on a clean system, and answered right and wrong logins ([build](https://github.com/moalmansor/easyradius/actions/runs/53057701346)).
- **Caddy 2.11.9 is built with Go 1.27.3**, which has four known problems that can make a program slow (GO-2026-7037, -7038, -7051, -7052, fixed in Go 1.27.5). Two of its libraries have known problems, too (GO-2026-6860 and -7051 in `golang.org/x/net`, GHSA-fpmh-frq8-7rj8 in `klauspost/compress`). Judging by the advisories and our settings, none can be reached through our set-up; the reasons are in [grype.yaml](../packaging/grype.yaml). The next Caddy should bring the newer Go.
- **Support** for Ubuntu 24.04 ends in May 2029 and for 26.04 in May 2031.

Repeated for Phase 2 on 1 January 2027:

- **FreeRADIUS 3.2.11, PostgreSQL 18.7 and Caddy 2.11.9** are still the newest releases of the lines that we use, and the FreeRADIUS security page names nothing newer. PostgreSQL 19 and Ubuntu 26.04 as the base of the Docker images are offered by Dependabot and are decided separately.
- **New Python packages:** `fpdf2` (voucher cards), `uharfbuzz` (joins Arabic letters), `segno` (QR codes), `openpyxl` and `defusedxml` (Excel files), `pillow` (organization logo), `pyyaml` (brand files). Every run of the checks looks for known problems (`pip-audit`, `npm audit`, Grype) and for licenses that don't fit.
- **Pillow 13.0.0** has a known problem without a fixed version yet (CVE-2026-137940): a strange TIFF picture can crash its part `ImageMath`. Neither we nor our libraries use that part, and logos can only be PNG, JPEG or WebP. A test watches this, and the exception in the checks counts only for 13.0.0.
- **Removing a router while FreeRADIUS runs works** within 5 seconds, like adding and changing it.
- **Protected requests** (`Message-Authenticator`) need newer software on some routers: pfSense Plus 26.03, OPNsense 25.1.5, RouterOS 7.15. The guides say so.

Repeated for Phase 3 on 1 January 2027:

- **FreeRADIUS 3.2.11, PostgreSQL 18.7 and Caddy 2.11.9** are still the newest releases of the lines that we use.
- **No new packages.** Reports use `fpdf2` and `openpyxl`, which are there since Phase 2. `npm audit` names no known problem, and `pip-audit` only Pillow (see Phase 2).
- **Commands to routers** (RFC 5176) are sent with `radclient` of FreeRADIUS 3.2.11 and were checked against a small program that plays the router. Real routers are tried in the pilot.

## 5 Sources

- Phase 3: [FreeRADIUS security page](https://www.freeradius.org/security/), [FreeRADIUS releases](https://github.com/FreeRADIUS/freeradius-server/releases). The sources of each brand are in its file under [brands](../brands)

- Phase 2: [pfSense, protected requests](https://redmine.pfsense.org/issues/15952), [OPNsense, protected requests](https://forum.opnsense.org/index.php?topic=46773.0) and [its login code](https://github.com/opnsense/core/blob/master/src/opnsense/mvc/app/library/OPNsense/Auth/Radius.php). The sources of each brand are in its file under [brands](../brands), in the part `evidence`

- Phase 1: [Caddy problem at Debian](https://security-tracker.debian.org/tracker/CVE-2026-77281) and [at GitLab](https://advisories.gitlab.com/golang/github.com/caddyserver/caddy/v2/CVE-2026-77281/), [Ubuntu release cycle](https://ubuntu.com/about/release-cycle)
- Personal Wi-Fi passwords: [Omada](https://support.omadanetworks.com/document/13178/), [Meraki](https://documentation.meraki.com/MR/Encryption_and_Authentication/IPSK_with_RADIUS_Authentication), [Cisco](https://www.cisco.com/c/en/us/support/docs/wireless/catalyst-9800-series-wireless-controllers/216130-configure-catalyst-9800-wlc-ipsk-with-ci.html), [Fortinet](https://docs.fortinet.com/document/fortigate/7.0.0/new-features/139640/wireless-client-mac-authentication-and-mpsk-returned-through-radius-7-0-2) and [with WPA3](https://docs.fortinet.com/document/fortigate/7.4.0/new-features/488019/support-radius-mac-authentication-for-mpsk-on-wpa3-sae-ssid-7-4-5), [Aruba](https://arubanetworking.hpe.com/techdocs/central/2.5.8/content/nms/access-points/cfg/security/wpa2_mpsk.htm), [Aruba Instant On answer](https://community.instant-on.hpe.com/discussion/allow-for-mpsk?hlmlt=VT), [Ruckus](https://docs.ruckuswireless.com/smartzone/5.1/sz100-vsze-administrator-guide/GUID-AE5C6FB9-1FD3-45E5-887B-E5AB37E0CFD8.html), [MikroTik, older driver](https://wiki.mikrotik.com/Manual:Interface/Wireless) and [newer driver](https://manual.mikrotik.com/docs/wireless/wifi/configuring-ppsk), [UniFi](https://help.ui.com/hc/en-us/articles/29887064407319-Using-PPSK-RADIUS-for-Multiple-VLANs-On-an-SSID-in-UniFi-Network) and [community project](https://github.com/MisterErwin/UniFiPPSK), [OpenWrt](https://git.openwrt.org/98d91e4d5ee1bdc13764b14eb6d2784dfb2cac3c), [Huawei](https://support.huawei.com/enterprise/en/doc/EDOC1100064351/a76e396e/ppsk-user), [Ruijie](https://cloud-japan.ruijienetworks.com/wiki2/article/54), [Cambium](https://community.cambiumnetworks.com/t/cnpilot-e-series-system-release-4-2-2-is-available/82281)
- `rlm_dpsk` warning: [FreeRADIUS 3.2.11 configuration file](https://github.com/FreeRADIUS/freeradius-server/blob/release_3_2_11/raddb/mods-available/dpsk)
- Router logins: [MikroTik manual](https://manual.mikrotik.com/docs/authentication-authorization-accounting/radius)
- Desk phones: [Cisco community](https://community.cisco.com/t5/network-access-control/802-1x-authentication-not-happening-in-voice-domain-for-ip-phone/m-p/3857277), [Aruba AOS-S](https://arubanetworking.hpe.com/techdocs/AOS-S/16.10/ASG/KB/content/asg%20kb/tag-untag-vla-att.htm)
- Payments: [ZainCash](https://docs.zaincash.iq/), [Qi Card](https://developers-gate.qi.iq/docs/), [FastPay community package](https://packagist.org/packages/nizaamomer/laravel-fastpay)
- Roles: [Meraki](https://documentation.meraki.com/Wireless/Design_and_Configure/Configuration_Guides/Access_Control/MR_Meraki_RADIUS_2.0), [Cisco, public reports](https://community.cisco.com/t5/wireless/wlc-c9800-airspace-acl-does-not-get-applied/td-p/4539334)

- FreeRADIUS: [source and ChangeLog](https://github.com/FreeRADIUS/freeradius-server/blob/v3.2.x/doc/ChangeLog), [security page](https://www.freeradius.org/security/), [official packages](https://packages.inkbridgenetworks.com/)
- Windows: [KB5127648](https://support.microsoft.com/en-us/servicing/os/windows-11/2026/10/kb5127648-windows-11-24h2-25h2-26h2-security-update)
- Debian: [Bookworm handed over to the LTS team](https://www.debian.org/News/2026/20260712.en.html) · Ubuntu: [26.04.1 released](https://discourse.ubuntu.com/t/ubuntu-26-04-1-lts-released/86808)
- PostgreSQL: [report on the November 2026 release](https://corgea.com/research/cve-2026-6460-116318-116330-116314-120145-postgresql-18-7-52-security-fixes-november-2026)
- Let's Encrypt: [64-day certificates](https://letsencrypt.org/2026/10/07/64-day-certs.html), [upcoming features](https://letsencrypt.org/upcoming-features/), [IP address certificates](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability)
- RADIUS deprecation draft: [draft-ietf-radext-deprecating-radius](https://datatracker.ietf.org/doc/draft-ietf-radext-deprecating-radius/)
- Vite: [CVE-2026-140097](https://cipherssecurity.com/vite-cve-2026-140097/) · React Router: [fixes](https://brandefense.io/security-news/react-router-route-discovery-deserialization-flaws/) · Starlette: [CVE-2026-155725](https://cveinfo.dev/cve/CVE-2026-155725)
- Brands: [MikroTik RADIUS](https://help.mikrotik.com/docs/spaces/ROS/pages/328097/RADIUS), [Meraki sign-on page](https://documentation.meraki.com/General_Administration/Cross-Platform_Content/Configuring_RADIUS_Authentication_with_a_Sign-On_Splash_Page), [Meraki change of authorization](https://documentation.meraki.com/MR/Encryption_and_Authentication/Change_of_Authorization_with_RADIUS_(CoA)_on_MR_Access_Points), [Omada VLAN](https://www.tp-link.com/us/support/faq/4123/), [pfSense units](https://redmine.pfsense.org/issues/8074?tab=notes)
