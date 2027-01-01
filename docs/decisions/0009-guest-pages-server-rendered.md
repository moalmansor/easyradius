# 0009 Guest pages are plain server-rendered HTML

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** Phones open the guest page in a small "Sign in to network" window with limited features and often without storage.

**Decision.** The guest login page is HTML made by the server, under 100 KB, and works without JavaScript. The dashboard and "My account" use React.

**Alternatives.** The same React app (large, and fragile in these windows).

**Consequences.** Two ways to build pages, but one glossary, one set of translation files and the same colors.
