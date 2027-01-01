# 0027 Details that changed while building Phase 3

Status: proposed (accepted when the owner merges Phase 3)

No requirement was dropped. These points differ from the architecture written in Phase 0, each because building or testing it showed a better or a necessary way. The architecture and the data model are updated.

## Counting and allowances

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 1 | Daily totals are built every night from the hourly ones | Hourly, daily and lifetime totals are written together, with each report of a router | The dashboard and the reports are right at any moment, and there is no nightly job that can fail |
| 2 | "Reset this month's usage" is one entry for data and time | Two entries, and each keeps the amount that was used until then | The history of usage stays true: the reset is taken off, nothing is erased. Undo simply removes the entry |
| 3 | An allowance belongs to a person | With a voucher code for several people, each phone has its own | The first guest would otherwise use up the data of all others |
| 4 | Not written down | A one-time allowance starts when the person gets the plan | Somebody who moves to "10 GB once" should not find it used up already. Taking back a move with Undo also starts it again |
| 5 | `sqlcounter` calculates what is left | `sqlcounter` is the gate that refuses; the database calculates the limit, the use and the time left | "Slow down" refuses nobody, and a connection may last beyond a reset. `sqlcounter` alone can't express either |
| 6 | One reason "data used up" | One reason per period: today, this week, this month, or once | The text can say when it starts again |
| 7 | Limits on the router: speed and time | MikroTik, Cambium, CoovaChilli and pfSense also hear how much data is left, and stop at the exact byte (the last two only when less than 4 GB is left) | Otherwise somebody can use more until the next report. Other brands have no documented way; the help says so |

## Commands to routers

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 8 | The background service sends the commands | The root helper sends them with `radclient`, next to FreeRADIUS | `radclient` knows the attribute names of all brands, and the router sees the address that it knows. The helper checks every value; the router's password goes straight into `radclient`, never onto the command line or the disk |
| 9 | Accepted, refused, no answer, not supported | Also "the connection was already over" and "could not be sent" | An admin needs to know whether the router or our server is the problem |
| 10 | If a speed can't be changed live, the admin chooses | The admin still chooses. When an *allowance* asks for it, the connection is ended, and the next sign-in has the right speed | Nobody is there to ask |
| 11 | A router group needs a name for the slow speed: not written down | `<plan> slow` | For brands that take a group name instead of a number. The plan page says it |
| 12 | A changed speed works from the next sign-in on | Every open connection remembers the speed that the router was told. If the plan or the person has another one now, the router is told within a minute. If it refuses, the connection goes on with the old speed | Otherwise the page would promise something that does not happen. An admin who changes a number does not expect everybody to be disconnected |

After a command, the same connection is not asked again for the same reason within five minutes, so that a router that does not listen is not flooded.

## When the database is away

Reports wait in a file and are saved later, in order, with the time they waited. A report that the working database refuses goes to a second file, so that it neither blocks the others nor disappears. Both were tested, also on installed systems.

## Messages, reports and pages

| # | Phase 0 plan | Now | Why |
|---|---|---|---|
| 13 | The page "SMS" comes in Phase 5a | The SMS provider with its test button exists now | "The same messages optionally by SMS" (S5-40) belongs to this phase and can't work without it. Sign-up by SMS stays in Phase 5a |
| 14 | PDF with WeasyPrint | `fpdf2`, already used for voucher cards | No second PDF library with many system packages. Arabic letters are joined correctly |
| 15 | SMS over Twilio, Unifonic, Vonage and others | The same. "Another provider" takes a web address and field names. Redirects are not followed, and addresses inside the server are refused | A secret key must not be sent to an address that nobody typed |
| 16 | Time in charts: open | Left to right in both languages | That is how charts are read in Arabic software, too; mirrored time was confusing |

## Moved inside the plan, not dropped

- **Health of the company directory and expiry of the Wi-Fi certificate** on the home page (part of S3-05) appear with Phase 4, which brings both. Today it shows FreeRADIUS, the database, disk space and the web page certificate.
- **Failure reasons for secure Wi-Fi** ("certificate not trusted", "not a member", part of S3-44) come with secure Wi-Fi and the company directories in Phase 4, because they can't happen before. Every refusal that can happen today has its plain reason and its fix.
- **A report that could not be sent** is shown as failed in the list of sent messages. Alerts to admins belong to Phase 6.

## Limits that stay

- A router reports every few minutes. Without point 7, somebody can use a little more than allowed until the next report.
- Who gets more data while connected to a MikroTik keeps the old exact limit of the router until the next sign-in.
- No real router took part. A small program played the router: it checked our signature and answered yes, no or nothing. The pilot (Phase 3.5) tries real ones.
