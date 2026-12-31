# 0003 Technology stack

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** The specification suggests a stack and asks for reasons for changes.

**Decision.** As suggested: PostgreSQL, Python with FastAPI, React with TypeScript, Tailwind and shadcn/ui, Caddy. Three additions:
1. **Jobs in PostgreSQL** (Procrastinate) instead of Redis and Celery: fewer parts, less memory on a 2 GB server, and one backup covers everything.
2. **Python 3.14 is shipped with the release.** The four supported systems bring 3.11, 3.12, 3.13 and 3.14; one version means one set of tests.
3. **A separate small root helper** (the agent) with a fixed list of actions, so that the web application never runs as root.

**Alternatives.** Node.js backend (weaker libraries for LDAP, certificates and Arabic PDF); the system's own Python (four versions to test, 3.11 ends in October 2027).

**Consequences.** We must publish an update when Python has a security fix. The release feed (architecture 7.7) covers it.
