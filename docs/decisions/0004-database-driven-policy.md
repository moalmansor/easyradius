# 0004 Users and plans live in the database, devices in small files

Status: proposed (Phase 0). The device part was tested with FreeRADIUS 3.2.11.

**Context.** Changes must apply without dropping users. The FreeRADIUS 3.2 source shows that the reload signal skips the SQL, EAP, LDAP and client settings.

**Decision.**
- Users, plans, limits and blocks are read from PostgreSQL at each login, through SQL functions. No reload is needed.
- Every UDP device is one file in a folder that FreeRADIUS reads on demand ("dynamic clients" with a directory).
- Only rare changes (certificates, directories, custom settings) create a new configuration, which is tested, activated by a restart, checked, and rolled back if needed.

**What was tested.** In a container: an unknown address was recorded; after adding its file, login worked; after changing the password in the file, the new one worked and the old one was refused, all in one running process. **Not tested:** removing a device; that is a Phase 2 test. Two traps were found: the folder setting must end with `/`, and FreeRADIUS does not start if it is told to listen on IPv6 on a machine without IPv6.

**Alternatives.** Classic `radcheck`/`radreply` rows for every user (must be kept in step with plans, slow for bulk changes); clients in SQL (read only at start, and they ignore the BlastRADIUS settings by default); an HTTP call to the API for each login (slower, and no login while the API is down).

**Consequences.** Important logic is in SQL functions, so they are versioned by migrations and have their own tests.
