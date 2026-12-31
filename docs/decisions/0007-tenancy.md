# 0007 Organizations share one database, separated by Row-Level Security

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** Multi-tenant mode comes in Phase 6, but adding it later to a finished data model is risky.

**Decision.** Every tenant-owned table has `tenant_id` from Phase 1, and PostgreSQL Row-Level Security enforces it from the start. A normal installation has one organization and never sees the word. Demo mode is simply a second organization.

**Alternatives.** One database or schema per organization (harder upgrades and backups, and FreeRADIUS would need many connections).

**Consequences.** User names are unique per organization. The device decides which organization a login belongs to, so one device cannot serve two organizations.
