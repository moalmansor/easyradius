# 0005 How allowances are counted

Status: accepted (Phase 0 merged on 31 December 2026)

**Context.** Plans reset on a chosen day and time in the organization's time zone. `rlm_sqlcounter` uses the server's time zone and accepts days 1 to 28 only. Its usual query also counts a whole session in the period in which it started or ended.

**Decision.** Each usage report adds the increase to an hourly total (`usage_hourly`). A SQL function works out the period (time zone, daylight saving, short months) and the amount left. `rlm_sqlcounter` stays in the login path with `reset = never` and calls this function. Resets happen on full hours.

**Alternatives.** One `sqlcounter` per reset day and time zone (many copies, and wrong for sessions that cross a reset); summing `radacct` at each login (slow with much history).

**Consequences.** A little more work per report, but fast logins and correct splits. Usage can be up to one report interval late.
