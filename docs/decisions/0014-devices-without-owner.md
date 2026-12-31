# 0014 Devices without a password can stand alone, in groups

Status: **requested by the owner in the review of the Phase 0 pull request**

**Context.** Printers, cameras, TVs and other devices need their own plan and separate network, independent of any person. The first design stored such a device as a hidden user account.

**Decision.** They are records of their own (`client_devices`), with an optional owner. Device groups (`device_groups`) carry a plan, a separate network, an internet setting and a Wi-Fi password. The first of device, group, plan that sets a value wins. Usage of a device without an owner, or with its own plan, is counted for the device.

**Alternatives.** Keeping hidden user accounts: they appear in counts, reports and exports as people, and are deleted with the wrong confirmation. Groups for people too: plans already do that.

**Consequences.** Usage tables use `subject_id` and `subject_kind` instead of `user_id`. A device that connects by address is refused on secure Wi-Fi, because addresses can be copied. Built in Phase 5b. Since [ADR 0018](0018-named-networks.md) the separate network is chosen by name and carries the internet setting. Details: [architecture 3.18](../architecture.md#318-devices-without-a-password-with-or-without-an-owner).
