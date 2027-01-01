# 0025 Details that changed while building Phase 2

Status: proposed (accepted when the owner merges Phase 2)

No requirement was dropped. These points differ from the architecture written in Phase 0, each because building or testing it showed a better or a necessary way. The architecture is updated.

## Logins

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 1 | A router that uses the older, unprotected method is refused by FreeRADIUS itself (`require_message_authenticator` in its file) | Our own rule refuses it: it gets no answer, and the router page says why. "Allow older devices" stays a choice per router | When FreeRADIUS refuses by itself, nobody learns which router it was. The result is the same: no answer |
| 2 | Every problem ends in a refusal | If the database does not answer, or the router was just removed, FreeRADIUS stays silent | A refusal would tell every phone that its password is wrong. After silence, the router asks again |
| 3 | The list of routers is read from the database at each request | One small file per router, written by our helper. FreeRADIUS reads it within 5 seconds, without a restart | Passwords of routers never have to be readable for the login database user. Adding, changing and removing was tested |
| 4 | Ready answers are kept per brand | Kept per *profile*: a brand, or one kind of device of a brand. New table `brand_profiles` | Some brands need different answers for two kinds of devices, for example pfSense and OPNsense |
| 5 | Voucher codes need a password field | The code alone is enough. An empty password is filled with the code | Some login pages have only one field |

Login passwords are stored in one of two ways, depending on "How will people connect?". If only the guest page is used, it is the slow, strong hash (PBKDF2, 100,000 rounds; measured at 15 ms per login on one processor core, so about 250 logins per second on four). Secure Wi-Fi, VPN and cables need the NT hash, which is additionally encrypted with a key that neither the database nor a backup of the database contains in readable form.

## Web interface (API)

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 6 | One address for each of pause, enable, disable and restore | `POST /users/bulk` for one or many people | One way means one Undo that always works |
| 7 | `/undo/{token}` | `/undo/{operation}` with the rights of the signed-in admin | No secret in an address |
| 8 | Deleting a plan with `DELETE` | `POST /plans/{id}/remove` with the plan for its users | Nobody is left without a plan by accident |
| 9 | "Check device" as a live stream | The page asks every two seconds | Simpler, and works behind every proxy |
| 10 | `/setup/apply` | `/setup/finish` runs the self-test; each step is saved and used at once | There is nothing left to apply at the end |
| 11 | Router passwords need the admin's password again | An admin types their own password once. For 15 minutes after that, this session may see router passwords; then the page hides them and asks again. The sign-in counts as typing. Each view is recorded. A *new* router password still needs the admin's password from the last 5 minutes | Decided by the owner on 1 January 2027, as a lighter form of the rule: the instructions have values to copy, and setting up a router takes several minutes |

## Moved inside the plan, not dropped

- **Secure Wi-Fi certificate and company directories** in the wizard belong to Phase 4, as planned. The wizard says so in one sentence, and passwords made today will already work with secure Wi-Fi.
- **Ending open connections** when somebody is paused, disabled or deleted comes with Phase 3 (Disconnect). Until then the pages say: open connections stay until they end.
- **Putting plans in order** belongs to Phase 4: the order only matters when somebody is in two company groups with different plans. The page map named it too early.
- **Counting data and time** comes with Phase 3. Phase 2 records who is connected, because the limit "devices at once" needs it.
- **Pictures in the router instructions** (requirement S2-42, "where possible"): we have no devices to take them from, and the makers' pictures are protected. The steps name each menu and give every value to copy.
- The help page [What this system can and can't do](../design/limits-page.md) describes only what exists now. What comes later is called "a later update".

## What the tests can't show

No real router took part. Each brand file says where its values come from, and the page of each router says "not tested yet" where we only have documents. The pilot (Phase 3.5) tries them with real devices.

## PostgreSQL stays on 18

Decided by the owner on 1 January 2027: PostgreSQL 19 is not used before servers that are already installed have a tested upgrade path. Version 19 can't open the data of version 18, and our checks start with an empty database, so they don't show the problem. The plan is [issue 137](https://github.com/moalmansor/easyradius/issues/137), proposed for Phase 6. Until then Dependabot does not offer PostgreSQL 19, nor a newer Ubuntu for the ARM64 container of FreeRADIUS, whose packages are built for 24.04 ([dependabot.yml](../../.github/dependabot.yml)).
