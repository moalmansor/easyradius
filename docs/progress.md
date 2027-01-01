# Progress

Last update: 1 January 2027

## Where to resume

**Phases 0, 1 and 2 are complete and merged.** Phase 2: [pull request](https://github.com/moalmansor/easyradius/pull/135), 1 January 2027.

**Phase 3 is finished** on the branch `phase-3-sessions`, [milestone 4](https://github.com/moalmansor/easyradius/milestone/4), and waits for the owner in its pull request. After the merge, start the pilot (Phase 3.5) on the branch `phase-3.5-pilot` with the version and security check. It needs one real router and a few phones and laptops.

Still open from Phase 1: version 0.1.0 is not published yet. It needs the secret `RELEASE_SIGNING_KEY`, which only the owner can create ([how](development.md#publishing-a-version)).

## Phases

| Phase | Branch | Status |
|---|---|---|
| 0 Architecture, data model and design | `phase-0-architecture` | Complete, merged on 31 December 2026 |
| 1 Foundation and one-click installer | `phase-1-foundation` | Complete, [merged](https://github.com/moalmansor/easyradius/pull/129) on 1 January 2027 |
| 2 Setup wizard and core management | `phase-2-core` | Complete, [merged](https://github.com/moalmansor/easyradius/pull/135) on 1 January 2027 |
| 3 Sessions, allowances and dashboard | `phase-3-sessions` | Finished, waiting for the owner |
| 3.5 Pilot | `phase-3.5-pilot` | Not started |
| 4 Secure Wi-Fi and directories | `phase-4-secure-wifi` | Not started |
| 5a Guests and self-service | `phase-5a-guests` | Not started |
| 5b Devices and networks | `phase-5b-devices` | Not started, after 5a |
| 6 Operations | `phase-6-operations` | Not started |
| 7 Hardening and release | `phase-7-hardening` | Not started |

## Finished in Phase 3

- Counting of data and time with every report of a router, also beyond 4 GB, twice sent, late, or while the database is away
- Allowances per day, week, month or once, with reset day and hour in the organization's time zone; then stop or slow down
- Disconnect and change speed now, with the router's answer in plain words; changes of plans and people reach open connections
- Home page with numbers and charts, live list, history with a plain reason for every refusal
- On a person's page: usage, more data or time, start again, disconnect
- Reports with charts, as Excel, CSV and PDF, also by email
- Messages at 80% and 100% and before the end, by email and SMS, with texts that can be changed
- Special days, also from a calendar file
- A weekly [load test](../.github/workflows/load.yml) with 10,000 users
- [ADR 0027](decisions/0027-phase-3-details.md): what changed compared with the plan

All 42 checklist lines of Phase 3 are verified by a test. No real router and no real SMS provider took part. The new Arabic texts wait for the owner's review.

## Finished in Phase 2

- Setup wizard with all steps of the specification, with a self-test at the end, and "Getting started" on the home page
- [Seventeen brands](../brands/README.md) as files, each with a guide in both languages; a new brand needs no change of the program
- Routers: add, check, older method, unknown routers, what happens if this server is off
- Plans with templates, speed, hours, devices at once and validity; personal limits
- Users: one by one, from Excel or CSV, many at once, yearly change, Undo
- Guest vouchers with printed cards, also one code for several people
- "Test a login", search, and the page [What this system can and can't do](design/limits-page.md)
- Login rules in the database; logins to a router's own admin page are refused
- [ADR 0025](decisions/0025-phase-2-details.md): what changed compared with the plan

All 106 checklist lines of Phase 2 are verified by a test. No real router took part; that is the pilot.

Decided by the owner on 1 January 2027: the Arabic texts are approved by a native speaker; router passwords stay visible for 15 minutes after an admin typed their own; PostgreSQL 19 waits for a tested upgrade path ([issue 137](https://github.com/moalmansor/easyradius/issues/137)).

## Finished in Phase 1

- [Installer](../install.sh) for Ubuntu 24.04 and 26.04 and Debian 12 and 13 on x86-64 and ARM64, with upgrade, automatic way back and uninstall; [Docker](../docker-compose.yml) as the alternative
- FreeRADIUS 3.2.11 for ARM64, built by us from the unchanged official release
- Login service with one tested test login; configuration changes are tested first and rolled back by themselves
- Web application: first admin, sign-in, two-factor sign-in, four roles, organization, email, web certificate, change record, health, all in English and Arabic
- Command `easyradius`, encrypted backup and restore
- Checks for every change on GitHub, and a workflow for signed releases
- [User guide](guides/user-guide.md), [cloud guide](guides/cloud-server.md), README, in both languages; [screenshots](design/screenshots/README.md)
- [ADR 0023](decisions/0023-phase-1-details.md) (what changed compared with the plan) and [ADR 0024](decisions/0024-signed-releases.md) (signing)

Of the 105 checklist lines of Phase 1, 95 are verified. Ten are done but need something that a test can't give: a cloud server, a real public name, a wrong clock, a changing address, a first release, or the review of new Arabic texts.

## Finished in Phase 0

- [Version and security check](version-check.md) with 14 findings about the specification
- [Architecture](architecture.md) with the complete data model (89 tables, also as [SQL](data-model.sql)), brand definition format, API outline and test strategy
- [Design](design): [glossary](design/glossary.md), [design system](design/design-system.md), [page map](design/page-map.md) and [33 layouts](design/layouts/README.md) in English and Arabic
- [22 decision records](decisions)
- [Requirements checklist](requirements-checklist.md) (517 lines), 10 milestones and 116 requirement issues
- Owner's review of 31 December 2026: device groups and devices without an owner, "Local network only", personal Wi-Fi passwords ([ADR 0014](decisions/0014-devices-without-owner.md) to [0016](decisions/0016-personal-wifi-password.md))
- [Gap check](gap-check.md) with 32 gaps, all decided: 25 accepted ([ADR 0021](decisions/0021-accepted-gaps.md)), 5 later and 2 for other products ([ADR 0022](decisions/0022-later-and-not-ours.md))
- Networks with a name and a number per site ([ADR 0018](decisions/0018-named-networks.md)), router-admin logins refused ([ADR 0019](decisions/0019-router-admin-logins.md)), Phase 5 split ([ADR 0020](decisions/0020-split-phase-5.md))
- Full text of the help page [What this system can and can't do](design/limits-page.md)

## Checks run

| Check | Result |
|---|---|
| Design coverage: every requirement has a design reference that exists; a script compared the texts, and weak matches were read by hand | Pass, after four gaps were found and closed (guides and README, installer error messages, cloud and virtual servers, known limits) |
| Data model loaded into PostgreSQL 18.7; foreign keys indexed; behavior tests | Pass |
| Networks per site, devices, groups, plans and calendar tried in the database: right value wins, wrong combinations refused | Pass |
| FreeRADIUS 3.2.11: router-admin logins refused, hotspot and VPN accepted; VPN code; answers for desk phones | Pass; no real device was involved |
| FreeRADIUS 3.2.11 sends the personal Wi-Fi password and role attributes of Cisco, Aruba, MikroTik, Fortinet and Ruckus, and the standard form | Pass; no access point was involved |
| FreeRADIUS 3.2.11: new device and changed device password without a restart | Pass |
| Diagrams (11), links between documents | Pass |
| Color contrast (WCAG AA), layouts without overflow in both languages | Pass |
| Known security problems in the chosen Python and npm packages | None open on 31 December 2026 |

## Decisions accepted by the owner

Accepted by merging Phase 0. Details are in [ADR 0011](decisions/0011-specification-findings.md) and [ADR 0012](decisions/0012-arm64-packages.md).

1. **F2**: port 3799 is not opened on the server, because the router listens there, not the server.
2. **F3**: CHAP logins work only with passwords made by the system.
3. **F5**: daily changes need no reload; rare ones use a tested restart of 1–2 seconds.
4. **F7**: TLS 1.3 for Wi-Fi logins is off until turned on.
5. **F14**: on ARM64, FreeRADIUS comes from our own build of the official release.
6. All additions are in the checklist (section X). In `specification.md` only the split of Phase 5 was changed ([ADR 0020](decisions/0020-split-phase-5.md)); the owner may want to add them there too.

## Needed from the owner later

- Now: a review of the Arabic texts that are new in Phase 3.
- Now: the release signing key as a GitHub secret ([how](development.md#publishing-a-version)). Without it no release can be published.
- For online payment after 1.0.0: merchant contracts and test access for ZainCash, FastPay and Qi Card.
- The repository is public since 1 January 2027. The one-line install works for others as soon as the first version is published. Its Docker images must then be made public, too.
- One real router and a few phones and laptops for the pilot (Phase 3.5).
