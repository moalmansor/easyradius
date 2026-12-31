# Progress

Last update: 31 December 2026

## Where to resume

**Phase 0 was revised after the owner's review and waits for the owner again.** Its [pull request](https://github.com/moalmansor/easyradius/pull/86) is open and must not be merged by Claude.

After the owner has merged it:

1. Read the files listed in `CLAUDE.md`, then the owner's answers in the pull request and in [issue 91](https://github.com/moalmansor/easyradius/issues/91) (gap list). If the owner accepts gaps, add them first: checklist lines, issues, decision record. G1 changes the data model.
2. Record the answers to the decisions below in [ADR 0011](decisions/0011-specification-findings.md) and [ADR 0012](decisions/0012-arm64-packages.md).
3. Create branch `phase-1-foundation` from the newest `main`.
4. Repeat the [version and security check](version-check.md), including its "Could not be checked" list.
5. First task of Phase 1: prove the ARM64 build of FreeRADIUS, then the CI pipeline, then the installer.

## Phases

| Phase | Branch | Status |
|---|---|---|
| 0 Architecture, data model and design | `phase-0-architecture` | Complete, revised after review, pull request open |
| 1 Foundation and one-click installer | `phase-1-foundation` | Not started |
| 2 Setup wizard and core management | `phase-2-core` | Not started |
| 3 Sessions, allowances and dashboard | `phase-3-sessions` | Not started |
| 3.5 Pilot | `phase-3.5-pilot` | Not started |
| 4 Secure Wi-Fi and directories | `phase-4-secure-wifi` | Not started |
| 5 Guests, self-service and devices | `phase-5-guests` | Not started |
| 6 Operations | `phase-6-operations` | Not started |
| 7 Hardening and release | `phase-7-hardening` | Not started |

## Finished in Phase 0

- [Version and security check](version-check.md) with 14 findings about the specification
- [Architecture](architecture.md) with the complete data model (78 tables, also as [SQL](data-model.sql)), brand definition format, API outline and test strategy
- [Design](design): [glossary](design/glossary.md), [design system](design/design-system.md), [page map](design/page-map.md) and [29 layouts](design/layouts/README.md) in English and Arabic
- [17 decision records](decisions)
- [Requirements checklist](requirements-checklist.md) (454 lines), 9 milestones and 89 requirement issues
- Owner's review of 31 December 2026: device groups and devices without an owner, "Local network only", personal Wi-Fi passwords ([ADR 0014](decisions/0014-devices-without-owner.md) to [0016](decisions/0016-personal-wifi-password.md))
- [Gap check](gap-check.md) with 32 proposals; none is part of the project yet

## Checks run

| Check | Result |
|---|---|
| Design coverage: every requirement has a design reference that exists; a script compared the texts, and weak matches were read by hand | Pass, after four gaps were found and closed (guides and README, installer error messages, cloud and virtual servers, known limits) |
| Data model loaded into PostgreSQL 18.7; foreign keys indexed; behavior tests | Pass |
| Rules for devices, groups and plans tried in the database: right value wins, wrong combinations refused | Pass |
| FreeRADIUS 3.2.11 sends the personal Wi-Fi password and role attributes of Cisco, Aruba, MikroTik, Fortinet and Ruckus, and the standard form | Pass; no access point was involved |
| FreeRADIUS 3.2.11: new device and changed device password without a restart | Pass |
| Diagrams (11), links between documents | Pass |
| Color contrast (WCAG AA), layouts without overflow in both languages | Pass |
| Known security problems in the chosen Python and npm packages | None open on 31 December 2026 |

## Decisions the owner must confirm

By merging, the owner accepts the proposals. Details are in [ADR 0011](decisions/0011-specification-findings.md) and [ADR 0012](decisions/0012-arm64-packages.md).

1. **F2**: port 3799 is not opened on the server, because the router listens there, not the server.
2. **F3**: CHAP logins work only with passwords made by the system.
3. **F5**: daily changes need no reload; rare ones use a tested restart of 1–2 seconds.
4. **F7**: TLS 1.3 for Wi-Fi logins is off until turned on.
5. **F14**: on ARM64, FreeRADIUS comes from our own build of the official release.
6. **Gaps**: which of the 32 proposals to accept, above all G1 to G4 ([issue 91](https://github.com/moalmansor/easyradius/issues/91)).
7. The three additions are in the checklist (section X). The text of `specification.md` is unchanged; the owner may want to add them there too.

## Needed from the owner later

- The repository is private. `curl … install.sh | sudo bash` and the release downloads work for others only when it is public (before the pilot).
- A native Arabic speaker should review the glossary (before Phase 2 ends).
- One real router and a few phones and laptops for the pilot (Phase 3.5).
