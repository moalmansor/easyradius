# Progress

Last update: 31 December 2026

## Where to resume

**Phase 0 is complete and waits for the owner.** Its [pull request](https://github.com/moalmansor/easyradius/pull/86) is open and must not be merged by Claude.

After the owner has merged it:

1. Read the files listed in `CLAUDE.md`, then the owner's answers in the pull request.
2. Record the answers to the decisions below in [ADR 0011](decisions/0011-specification-findings.md) and [ADR 0012](decisions/0012-arm64-packages.md).
3. Create branch `phase-1-foundation` from the newest `main`.
4. Repeat the [version and security check](version-check.md), including its "Could not be checked" list.
5. First task of Phase 1: prove the ARM64 build of FreeRADIUS, then the CI pipeline, then the installer.

## Phases

| Phase | Branch | Status |
|---|---|---|
| 0 Architecture, data model and design | `phase-0-architecture` | Complete, pull request open |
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
- [Architecture](architecture.md) with the complete data model (74 tables, also as [SQL](data-model.sql)), brand definition format, API outline and test strategy
- [Design](design): [glossary](design/glossary.md), [design system](design/design-system.md), [page map](design/page-map.md) and [26 layouts](design/layouts/README.md) in English and Arabic
- [13 decision records](decisions)
- [Requirements checklist](requirements-checklist.md) (394 lines), 9 milestones and 85 issues

## Checks run

| Check | Result |
|---|---|
| Design coverage: every requirement has a design reference that exists; a script compared the texts, and the 54 weak matches were read by hand | Pass, after four gaps were found and closed (guides and README, installer error messages, cloud and virtual servers, known limits) |
| Data model loaded into PostgreSQL 18.7; foreign keys indexed; behavior tests | Pass |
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

## Needed from the owner later

- The repository is private. `curl … install.sh | sudo bash` and the release downloads work for others only when it is public (before the pilot).
- A native Arabic speaker should review the glossary (before Phase 2 ends).
- One real router and a few phones and laptops for the pilot (Phase 3.5).
