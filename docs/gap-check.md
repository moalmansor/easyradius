# Gap check

Requested by the owner on 31 December 2026. Question: what would a real organization need that neither the [specification](specification.md) nor the design covers?

**Decided on 31 December 2026.** The owner accepted G1 to G4 and all 21 items marked "Add" ([ADR 0021](decisions/0021-accepted-gaps.md)). The five "Later" items have issues, and G20 and G30 are explained on the [help page](design/limits-page.md) ([ADR 0022](decisions/0022-later-and-not-ours.md)). Phase 5 is split into 5a and 5b ([ADR 0020](decisions/0020-split-phase-5.md)). The text below is the proposal as it was accepted; only the phases are updated.

How it was done: the specification was read again from start to end, then a normal week was played through for a small office, a school, a hotel, an internet provider (ISP) and a company with branches, each with printers, cameras, phones, desk phones and guests.

**Advice** means: **Now** = changes the data model or closes a security hole, so decide before Phase 1. **Add** = put it into the phase named. **Later** = after version 1.0.0, issue labelled `later`. **Not ours** = say clearly that another device does it.

## The four to decide first

| No. | Gap | Why now |
|---|---|---|
| G1 | A plan has one network number for all branches | Branches rarely use the same numbers. Changing it later means changing every plan, group and device |
| G2 | Normal accounts might open a router's own admin page | Security hole on some routers, and cheap to close |
| G3 | Cabled devices and switches are hardly covered | Most cameras, desk phones and many printers use a cable |
| G4 | Nothing says which people may use which Wi-Fi name | A student could join the staff Wi-Fi |

## All gaps

### Every organization

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G1 | "Staff" may be network 10 in the main office and 110 in a branch. Today a plan holds just one number. | A short list of named networks ("Staff", "Cameras"), each with a number per site and its internet setting. Plans, groups and devices choose a name instead of a number. | **Now** (Phase 5b screen, data model before Phase 1) |
| G2 | Some routers can ask the same server who may log in to the router itself. A normal user's Wi-Fi password could then open the router's admin page. | Refuse every such request by default, with its own plain reason. | **Now** (Phase 2) |
| G4 | Every active person is accepted on every Wi-Fi name. | Per Wi-Fi name: who may use it (plans or directory groups). Default: everyone, as now. | **Now** (Phase 4) |
| G5 | If this server is off or the line to it is cut, new logins stop. Routers can be told what to do then, but no guide says so. | One guide section per brand: "If this server can't be reached", with safe choices (for example let known devices in, never guests). A test button in the self-test explains the current choice. | **Add** (Phase 2 guides, Phase 6 test) |
| G6 | A person's private phone and their company laptop get the same access. | A plan can have a second network for "personal devices". The system recognizes company devices by their certificate. | **Add** (Phase 5b, because it needs G1) |
| G7 | When someone leaves, the admin must think of the account, open sessions, certificates, remembered devices and Wi-Fi passwords. | One button "This person is leaving" that does all of it at once or on a date, and shows what will happen. The same runs when the directory disables the person. | **Add** (Phase 4) |
| G8 | Old devices stay allowed forever. A forgotten printer address is an open door. | "Not seen for 90 days" list, with optional automatic pause and a message first. | **Add** (Phase 5b) |
| G9 | No alert when a router or access point goes silent, or when a listed address suddenly appears at another site (a sign of copying). | Two more alerts in the existing alert system. | **Add** (Phase 6) |
| G10 | The limit "devices at once" exists, but not how many devices one person may register. | A number per plan. | **Add** (Phase 5b) |
| G11 | VPN logins from outside rely on a password alone. | Second step by authenticator app for VPN users, as admins already have. | **Add** (Phase 6) |
| G12 | Larger companies collect logs in a central place. | Send login and audit events to a syslog server. | **Add** (Phase 6) |
| G13 | Printers and phones that can use certificates need them installed by hand. | Automatic pick-up of certificates from the built-in authority (SCEP). | **Later** |

### Printers, cameras, desk phones

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G3 | The wizard offers "wired network", but the brand list has routers and access points, no switches. The order "certificate first, then device address" and a network for unknown devices are not described. | Switches as a device type in the brand list, with guides for Cisco, Aruba/HPE, UniFi, Omada, MikroTik, Huawei and "Other". | **Now** to decide, built in Phase 4 and 5b |
| G14 | A desk phone and a computer often share one cable. The phone needs a special "voice" network, and both must be allowed on the same socket. | A "voice" setting on the group Desk phones; the brand file sends the right attribute; guide per switch brand. | **Add** (Phase 5b, needs G3) |
| G15 | If printers are on their own network, laptops may no longer find them, and phones may not find a TV to show pictures on. | Guide per brand: "Let staff print, but keep printers separate". The system cannot do this itself; the help page says so. | **Add** guide (Phase 5b); function is **not ours** |
| G16 | Printing a label with the Wi-Fi password as QR code for the installer. | Same print layout as vouchers. | **Add** (Phase 5b, small) |

### Schools

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G17 | Allowed hours know weekdays, but not holidays, exam days or Ramadan hours. | Calendar with exceptions: closed days and different hours for a date range, per site. | **Add** (Phase 3) |
| G18 | A teacher cannot pause the internet for one class. Helpdesk rights are too wide. | Role "Teacher": pause and resume chosen plans or groups, always with an end time. | **Add** (Phase 6) |
| G19 | At the end of the school year, whole classes move up or leave. | Yearly change by file: move, extend, disable, with preview and Undo. Mostly exists; needs matching by student number. | **Add** (Phase 2, small) |
| G20 | Schools must often filter websites for children, by law. | Not possible here. Help page: which router or DNS service does it. The "later" item in [ADR 0013](decisions/0013-dns-filter-later.md) could connect both. | **Not ours**, explain (Phase 2) |
| G21 | Universities use eduroam, where visitors log in with their home university. Forwarding exists, but not eduroam's rules. | A ready-made eduroam set-up with guide. | **Later** |

### Hotels, cafés, events

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G22 | Guests expect "room number and last name", and access should end at check-out. | Login method "Room and name", fed by hand, by file or through the interface for other programs. Direct connections to hotel software come later, one per product. | **Add** (Phase 5a); connections **Later** |
| G23 | A voucher belongs to one guest. A conference needs one code for 200 people. | Voucher with "how many people may use it". | **Add** (Phase 2, small) |
| G24 | A family in one room wants its phones, TV and speaker to see each other, but not the neighbour's. | Personal Wi-Fi password per room (now possible as a device group). Needs access points that separate by password; guide per brand. | **Add** guide (Phase 5b) |
| G25 | Guests cannot pay online for internet. The specification mentions payment pages but no payment. | Payment plug-ins (cards, and in Iraq ZainCash, FastPay and Qi Card). Involves contracts and rules on card data. | **Later** |

### Internet providers and landlords

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G26 | Many providers connect homes by PPPoE. The wizard has no such choice, though the technical base exists. | Fifth way to connect: "Home internet lines (PPPoE)", with guides for MikroTik and Huawei. | **Add** (Phase 5b) |
| G27 | A customer or a server needs the same IP address every time. | Field "Fixed address" on a user and a device, for connections where the router lets the server give addresses. IPv6 ranges for homes included. | **Add** (Phase 5b) |
| G28 | When a prepaid customer runs out, they are only blocked, and call to ask why. | Third choice next to "block" and "slow down": "Show a page". The customer can reach only that page. Needs a rule on the router, like local-only. | **Add** (Phase 5b) |
| G29 | Faster at night, slower in the evening. | Second speed for chosen hours in a plan. | **Later** |
| G30 | Monthly invoices, reminders, resellers. | A billing program does this better. Our interface for other programs is the connection. | **Not ours**, explain (Phase 6) |

### Branch offices

| No. | Gap in plain words | Proposal | Advice |
|---|---|---|---|
| G31 | If a branch loses its internet line, nobody there can log in, even to the local printer. | A small local copy of the server for a branch: logins continue, usage is sent later. Builds on the planned second server. | **Later**; until then G5 helps |

### Things people will expect that this system does not do

Add to the page "What this system can and can't do" (Phase 2, advice **Add**, one item **G32**):

- It does not hand out normal Wi-Fi addresses (DHCP) or names (DNS). The router does.
- It does not create networks on your router or switch. It only tells them which one to use.
- It does not check whether a device has antivirus or updates.
- It does not set up access points or change their channels.

## Summary

| Advice | Count | Items |
|---|---|---|
| Now | 4 | G1, G2, G3, G4 |
| Add | 21 | G5 to G12, G14 to G19, G22 to G24, G26 to G28, G32 |
| Later | 5 | G13, G21, G25, G29, G31 |
| Not ours, but explain | 2 | G20, G30 |

Phase 5 grew most and is therefore split: 5a for guests and self-service, 5b for devices and networks.
