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

**Consequences.** With the owner's approval of the same day, the owner's two documents now name both phases:

- `CLAUDE.md`: the phase list and the branch list.
- [Specification](../specification.md) section 8.5: "Phase 5" became "Phase 5a" and "Phase 5b" with their branch names. Its existing points were divided between them; none was added, removed or reworded.
- Specification section 8.1: the branch list, so that it does not contradict section 8.5.

Nothing else in the specification changed.
