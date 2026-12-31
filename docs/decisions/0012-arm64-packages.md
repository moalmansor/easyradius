# 0012 FreeRADIUS on ARM64

Status: **proposed; approved when the owner merges the Phase 0 pull request**

**Context.** The specification asks for ARM64 and for the official InkBridge Networks packages. Their repository has FreeRADIUS 3.2.11 for Ubuntu 24.04 and 26.04 and Debian 12 and 13, but only for x86-64 (checked on 31 December 2026: its index lists `all amd64`). PostgreSQL, Caddy and the official FreeRADIUS Docker image do have ARM64.

**Decision.** On x86-64 the installer uses the official packages. For ARM64 our release pipeline builds packages from the official FreeRADIUS release tag, unchanged, with the project's own packaging (`make deb`), once per supported system. They are published with our GitHub release together with checksums, which the installer verifies before installing. If InkBridge publishes ARM64 packages, the installer switches to them.

**Alternatives.**
- Distribution packages: too old, and below the secure minimum ([ADR 0002](0002-versions.md)).
- Building on the user's server during installation: slow on small ARM machines, and fails in ways a beginner cannot fix.
- No ARM64: drops a requirement.
- Docker only on ARM64: a different product for those users, without domain join and with different help.

**Consequences.** We carry the duty to rebuild quickly after every FreeRADIUS security release; a scheduled job watches for new release tags and opens an issue. The first build is proven in Phase 1, before the installer relies on it. The build itself has not been tried in Phase 0.
