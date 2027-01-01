# 0023 Details that changed while building Phase 1

Status: accepted by the owner on 1 January 2027, by merging Phase 1

No requirement was dropped. These points differ from the architecture written in Phase 0, each because building it showed a better or a necessary way. The architecture is updated.

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 1 | `/etc/freeradius` points to our configuration | FreeRADIUS is started with our folder (`-d /etc/easyradius/radius/active`) through a systemd drop-in. `/etc/freeradius` is never touched | An upgrade of the FreeRADIUS package can't overwrite our files, and a configuration from before EasyRADIUS survives without being moved |
| 2 | On a server with its own `nftables` rules, the installer adds ours | It changes nothing and tells the admin which four ports to open. `firewalld` and `ufw` are still set up automatically | Rules in a strange rule set can end up before or after a "deny" that we don't understand. A wrong guess locks people out, or opens more than wanted |
| 3 | The FreeRADIUS Docker image exists for both processors | It exists only for x86-64. For ARM64 we build the image from our own packages | Found when pulling the image |
| 4 | `install-state.json` | `install-state`, one `key=value` per line | The installer runs before any tool that reads JSON is there |
| 5 | Trivy | Grype for images and packages, Gitleaks for secrets, Semgrep for code; all pinned by checksum | CodeQL and GitHub's secret scanning are not available for private repositories without a paid plan. CodeQL starts by itself when the repository is public |
| 6 | Installer tests in virtual machines for the firewall | Containers with systemd and their own network, on all four systems and both processors | They have a complete firewall of their own. GitHub's own machines have port 443 in use, so they are no clean server |
| 7 | PostgreSQL 18 on Ubuntu 26.04 from Ubuntu | From PostgreSQL's own repository on all four systems | Same version and same update speed everywhere |
| 8 | Uninstalling restores the old FreeRADIUS configuration | It also brings back the exact old packages | The newer FreeRADIUS refuses some older configurations (found by the tests) |
| 9 | — | Column `admins.totp_last_step` | A 6-digit code works only once, also when somebody reads it over the shoulder |

## What Phase 1 answers at login

Only the server's own test login is accepted, and only from the server itself. Users, plans and devices arrive in Phase 2, and the counting of usage (UDP 1813) in Phase 3. Every other request is refused or, without a valid Message-Authenticator, not answered at all.

## Menu

The menu shows only pages that exist. Phase 1 has Home, Settings and My account. Each phase adds its own pages from the [page map](../design/page-map.md).
