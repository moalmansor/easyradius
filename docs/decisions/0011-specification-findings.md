# 0011 Findings about the specification

Status: **proposed; approved when the owner merges the Phase 0 pull request**

**Context.** Section 7 asks to report anything that is out of date or technically wrong. The full list is in [version-check, section 3](../version-check.md#3-what-is-out-of-date-or-technically-wrong-in-the-specification).

**Decision.** `specification.md` stays unchanged. Where a finding affects the work, the project follows the proposal. No requirement is dropped or postponed. Four change what the words of the specification literally say:

| Finding | Literal text | What will be built |
|---|---|---|
| F2 | Open UDP 3799 on the server | Outgoing only; the disconnect feature itself is complete |
| F3 | CHAP, and hashes only | CHAP with system-made passwords |
| F5 | Reload | No reload for daily changes; a 1–2 second tested restart for rare ones |
| F7 | Allow TLS 1.3 with a compatibility switch | The switch exists; TLS 1.3 is off until turned on |

**Alternatives.** Following the text literally would open a useless port, store readable passwords, or break logins on common phones.

**Consequences.** If the owner prefers another solution for one of them, it is changed before the phase that builds it (F2: Phase 1; F3 and F5: Phase 2; F7: Phase 4).
