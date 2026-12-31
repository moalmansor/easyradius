# 0018 Networks have a name, and a number per site

Status: **accepted by the owner on 31 December 2026** (gap G1)

**Context.** Plans, device groups, devices and personal limits each held one network number. Branches rarely use the same numbers, so "Staff" would have needed a copy of every plan per branch.

**Decision.**
- New tables `networks` (name, usual number, internet or not, for desk phones) and `network_site_numbers` (number at one site, or "does not exist here").
- `network_id` replaces `vlan_id` in plans, device groups, devices and personal limits. The number is found at login from the site of the router.
- The internet setting moves from plan, group and device to the network, because a router blocks a whole network, not one member. "Local network only" can still be chosen in all three places: it picks a network without internet.
- A network that does not exist at a site is a refusal with a plain reason.

**Alternatives.** A number per plan and site: the same table repeated for plans, groups and devices. Sending network names to the router: only some brands accept names. Falling back to the usual number at every site: may put cameras into a stranger's network.

**Consequences.** Changes [ADR 0014](0014-devices-without-owner.md) and [ADR 0015](0015-local-network-only.md) in the storage only, not in what people see. Tried in PostgreSQL 18.7. Built in Phase 5b. Details: [architecture 3.21](../architecture.md#321-networks-with-a-number-per-site).
