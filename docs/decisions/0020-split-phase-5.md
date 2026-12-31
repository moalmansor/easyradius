# 0020 Phase 5 is split into 5a and 5b

Status: **accepted by the owner on 31 December 2026**

**Context.** With the additions, Phase 5 would be the largest pull request and hard to review.

**Decision.**

| Phase | Content | Branch |
|---|---|---|
| 5a Guests and self-service | Guest page, codes, sponsor, room and name, My account, account safety | `phase-5a-guests` |
| 5b Devices and networks | Networks per site, devices and groups, local network only, personal Wi-Fi passwords, desk phones, home lines | `phase-5b-devices` |

Each has its own milestone and pull request. 5b starts after 5a is merged.

**Alternatives.** 5b first: guests are asked for more often and do not need 5b.

**Consequences.** `CLAUDE.md` and section 8.5 of the specification still name one Phase 5 and the branch `phase-5-guests`. Both are the owner's documents and were not changed. This record and [progress](../progress.md) apply until the owner updates them.
