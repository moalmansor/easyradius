# 0021 The accepted gaps, and how each is covered

Status: **accepted by the owner on 31 December 2026** (G1 to G4 and all 21 items marked "Add")

**Context.** The [gap check](../gap-check.md) proposed them. This record holds the choices made while designing them.

**Decision.**

| Gap | Phase | Design | Choice worth knowing |
|---|---|---|---|
| G1 Numbers per site | 5b | [3.21](../architecture.md#321-networks-with-a-number-per-site) | [ADR 0018](0018-named-networks.md) |
| G2 Router admin logins | 2 | [3.22](../architecture.md#322-logins-to-the-router-itself-are-refused) | [ADR 0019](0019-router-admin-logins.md) |
| G3 Switches and cables | 4, device address part 5b | [3.23](../architecture.md#323-cables-switches-and-desk-phones) | The order "certificate, then address" is set in the switch |
| G4 Who may use a Wi-Fi name | 4 | [3.24](../architecture.md#324-who-may-use-which-wi-fi-name-and-private-devices) | Empty list = everyone |
| G5 Server off | 2 and 6 | [3.25](../architecture.md#325-if-this-server-cant-be-reached) | The system never stops itself for a test |
| G6 Private devices | **5b instead of 4** | [3.24](../architecture.md#324-who-may-use-which-wi-fi-name-and-private-devices) | Needs networks, which come in 5b. Company device = company certificate |
| G7 Person is leaving | 4 | [8.20](../architecture.md#820-people-and-devices-that-leave) | Devices and Wi-Fi passwords join in 5b |
| G8 Old devices, G10 limit per person, G16 labels | 5b | [8.20](../architecture.md#820-people-and-devices-that-leave) | Pause, never delete |
| G9 Two alerts, G12 central log | 6 | [8.23](../architecture.md#823-more-alerts-and-a-central-log) | Syslog over TLS by default |
| G11 VPN second step | 6 | [3.27](../architecture.md#327-second-step-for-vpn) | Password and code in one field; not possible with MS-CHAPv2 |
| G14 Desk phones | 5b | [3.23](../architecture.md#323-cables-switches-and-desk-phones) | Mark on the network, not on the device |
| G15 Printing across networks, G24 rooms | 5b | [8.24](../architecture.md#824-printers-and-screens-across-networks), [8.22](../architecture.md#822-guests-in-rooms-and-one-code-for-many) | Guides only |
| G17 Calendar | 3 | [8.21](../architecture.md#821-school-days-and-teachers) | Most exact entry wins |
| G18 Teacher | 6 | [8.21](../architecture.md#821-school-days-and-teachers) | A pause always ends, at midnight at the latest |
| G19 Yearly change, G23 one code for many | 2 | [8.20](../architecture.md#820-people-and-devices-that-leave), [8.22](../architecture.md#822-guests-in-rooms-and-one-code-for-many) | One device counts as one person |
| G22 Room and name | 5a | [8.22](../architecture.md#822-guests-in-rooms-and-one-code-for-many) | One allowance per room |
| G26 Home lines, G27 fixed address, G28 ended page | 5b | [3.26](../architecture.md#326-fixed-addresses-home-lines-and-ended-plans) | Ended page falls back to "stop", never to open internet |
| G32 Help page | 2 | [limits page](../design/limits-page.md) | Text written now, in both languages |

**Alternatives.** Named in each design section.

**Consequences.** The data model grows from 78 to 88 tables. The requirements in `specification.md` are unchanged; section X of the [checklist](../requirements-checklist.md) holds the new requirements.
