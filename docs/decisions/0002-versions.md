# 0002 Minimum versions

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** The version check found security problems in FreeRADIUS before 3.2.11 and PostgreSQL before 18.7. PostgreSQL 19 came out only weeks ago.

**Decision.** FreeRADIUS 3.2.11 or newer (3.2 series), PostgreSQL 18.7 or newer (18 series), Caddy 2.11.9 or newer. The installer checks this at the end and on upgrade. Major versions change only by a new decision.

**Alternatives.** Distribution packages: too old (Ubuntu 24.04 has FreeRADIUS 3.2.3). PostgreSQL 19: too new for a product aimed at people who cannot debug it. MariaDB: no Row-Level Security.

**Consequences.** Three outside package sources must be reachable during installation. All three have packages for every supported system, except FreeRADIUS on ARM64, which [ADR 0012](0012-arm64-packages.md) solves.
