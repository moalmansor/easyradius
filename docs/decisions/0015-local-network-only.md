# 0015 "Local network only (no internet)"

Status: **requested by the owner in the review of the Phase 0 pull request**

**Context.** Cameras and printers often should not reach the internet. A RADIUS server is not in the path of the traffic, so it cannot block anything itself.

**Decision.** The option exists on a device, a device group and a plan, and needs a separate network. The system chooses the network and, where a brand supports it, also sends a role or rule name (`easyradius-local-only`). Every brand has step-by-step instructions for the rule on the router. The admin ticks "I have done this on the router". Until then the screen says that internet is not blocked yet.

**Alternatives.** Showing the option only for brands with a role attribute: excludes the most common brands. Saying "blocked" after saving: false, and dangerous for cameras. Changing the router automatically through its own interface: needs router admin passwords and one integration per brand.

**Consequences.** Since [ADR 0018](0018-named-networks.md) the setting is stored on the network. Each brand definition must contain this instruction in both languages, or it does not pass CI. Known limit for the help page: the system cannot check the router's rule. Details: [architecture 3.19](../architecture.md#319-local-network-only-no-internet) and [4.4](../architecture.md#44-personal-wi-fi-password-and-blocking-internet).
