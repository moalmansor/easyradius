# 0008 Second server: replication with a deliberate take-over

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** Optional high availability with database replication, for people without database knowledge.

**Decision.** PostgreSQL streaming replication to one standby. Both servers answer logins; the standby stores usage reports on disk until the main server is back. Take-over is a button, not automatic.

**Alternatives.** Automatic fail-over (needs a third machine to be safe); two writable databases (conflicts in counters).

**Consequences.** If the main server fails, people can still log in at once. The dashboard is unavailable, and usage counts stand still, until someone presses the button.
