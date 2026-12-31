# 0016 Personal Wi-Fi password per device or group

Status: **requested by the owner in the review of the Phase 0 pull request**

**Context.** Many devices cannot use secure company Wi-Fi. Vendors offer several passwords on one Wi-Fi name (PPSK, iPSK, DPSK, MPSK), each in its own way.

**Decision.**
- The server looks up the MAC address and answers with the password of that device or group. The attribute comes from the brand file.
- Passwords are always made by the system and stored encrypted but readable, like device passwords.
- Fallback for other brands: MAC login on a normal-password network, marked "less safe".
- Each brand is marked Supported, Documented, To test or No. Only our own test with real equipment gives "Supported".

**Alternatives.** Recognizing the device by its password alone (`rlm_dpsk`): the FreeRADIUS authors write "We STRONGLY RECOMMEND THAT NO ONE USE THIS MODULE", because the server must try every password. Passwords chosen by people: they would be stored readable, which the specification forbids.

**Consequences.** Addresses must be listed first; the list "Tried to connect" makes that easy. Cisco and MikroTik carry the password readable in the answer, so they need a local or protected connection. This extends [ADR 0006](0006-password-storage.md) to a third kind of system-made password. Checked in Phase 0: FreeRADIUS 3.2.11 sends all attribute forms used here. Details: [architecture 3.20](../architecture.md#320-personal-wi-fi-password-for-a-device-or-group).
