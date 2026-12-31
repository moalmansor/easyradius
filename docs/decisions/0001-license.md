# 0001 License: GPL-2.0-or-later

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** The specification asks for an open-source license compatible with FreeRADIUS (GPLv2). Some useful libraries use Apache-2.0 or LGPL-3.0 (psycopg), which do not fit "GPL version 2 only".

**Decision.** GPL-2.0-or-later. EasyRADIUS talks to FreeRADIUS through files, processes and the database, and does not copy its code. Configuration templates are written for this project.

**Alternatives.** GPL-2.0-only (conflicts with Apache-2.0 and LGPL-3.0 libraries); MIT (allowed, but the owner asked for a GPLv2-style license); AGPL-3.0 (not compatible with GPLv2-only code).

**Consequences.** CI checks the license of every dependency. The combined work may in practice be distributed under GPLv3.
