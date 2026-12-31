# 0002 Minimum versions

Status: proposed (Phase 0)

**Context.** The version check found security problems in FreeRADIUS before 3.2.11 and PostgreSQL before 18.7. PostgreSQL 19 came out only weeks ago.

**Decision.** FreeRADIUS 3.2.11 or newer (3.2 series), PostgreSQL 18.7 or newer (18 series), Caddy 2.11.9 or newer. The installer checks this at the end and on upgrade. Major versions change only by a new decision.

**Alternatives.** Distribution packages: too old (Ubuntu 24.04 has FreeRADIUS 3.2.3). PostgreSQL 19: too new for a product aimed at people who cannot debug it. MariaDB: no Row-Level Security.

**Consequences.** Three outside package sources must be reachable during installation. If one has no package for a system, that system cannot be supported; see the open points in [version-check](../version-check.md).
