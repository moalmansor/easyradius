# Page map

"Phase" is the phase that builds the page. Layout numbers refer to [layouts](layouts/README.md). Every page has the language switch, in-app help, an empty state and a phone layout.

```mermaid
flowchart TD
  L[Sign in] --> H[Home]
  W[Setup wizard] --> H
  H --> U[Users] --> UD[User details]
  H --> P[Plans] --> PE[Edit plan]
  H --> S[Live sessions] --> SH[History]
  H --> D[Routers and access points] --> DD[Device details]
  H --> G[Guests] --> V[Vouchers]
  H --> R[Reports]
  H --> T[Help and tools]
  H --> X[Settings]
```

## 1 Dashboard for admins

| Menu | Page | Address | What it does | Phase | Layout |
|---|---|---|---|---|---|
| — | Setup wizard | `/setup` | 10 steps (section 2 of the specification) | 2 | L01–L10 |
| — | Sign in, second step, forgot password | `/login` | Also Microsoft and Google sign-in | 1 (single sign-on: 6) | L11 |
| Home | Home | `/` | Online now, usage today, health, failed logins, unknown devices, Getting started | 3 (frame: 1, checklist: 2) | L12 |
| — | Search | top bar | Users, devices, plans, sessions | 2 | L12 |
| Users | Users | `/users` | List, filters, bulk actions | 2 | L13 |
| | User details | `/users/{id}` | Usage, devices, history, quick actions | 2 (usage: 3) | L14 |
| | Import | `/users/import` | Template, preview with errors, import | 2 | L15 |
| | Devices without a password | `/users/devices` | Printers, cameras, TVs and other IoT by MAC address: simple form and bulk import | 5 | L27 |
| | Device group | `/users/devices/groups/{id}` | Plan, separate network, internet, Wi-Fi password for a group | 5 | L28 |
| | Block list | `/users/blocked` | People and devices that may never connect; add, remove, reason | 5 | L13 pattern |
| Plans | Plans | `/plans` | Cards with the number of users on each plan, order by dragging or with buttons, copy | 2 | L16 |
| | Edit plan | `/plans/{id}` | All limits, what each brand supports | 2 | L16 |
| Live | Live sessions | `/sessions` | Who is online, disconnect, change speed | 3 | L17 |
| | History and failed logins | `/sessions/history` | Search, plain reasons | 3 | L17 |
| Routers | Routers & access points | `/devices` | List, unknown devices | 2 | L18 |
| | Add a device | `/devices/new` | Small wizard: brand, address, instructions, check | 2 | L07 |
| | Device details | `/devices/{id}` | Status, features, brand, instructions | 2 | L18 |
| | Block internet on a network | `/devices/{id}/block-internet` | Router steps for this brand, with a tick when done | 5 | L29 |
| | Wi-Fi names | `/devices/wifi` | Which Wi-Fi names exist and how devices connect to each | 5 | L13 pattern |
| Guests | Vouchers | `/guests/vouchers` | Create, print, status | 2 | L19 |
| | Guest login page | `/guests/page` | Look, texts, methods, open sites | 5 | L20 |
| | Requests | `/guests/requests` | Sponsor approval | 5 | L13 pattern |
| | Sales | `/guests/sales` | Prices, sales report | 6 | L21 pattern |
| Reports | Reports | `/reports` | Charts, tables, export, by email | 3 | L21 |
| Help & tools | Why can't this person connect? | `/tools/why` | Plain answer and fix | 6 (reasons: 3) | L22 |
| | Test a login | `/tools/test` | Try a user name and password, see the reason | 2 | L09 |
| | Self-test, logs, support bundle | `/tools/system` | Check everything, live log, download for support | 6 | L22 |
| | What this system can and can't do | `/help/limits` | Known limits | 2, completed in 7 | text page |
| Settings | Overview | `/settings` | Groups as cards | 1 | L23 |

**Settings pages**: Organization, language and time zone (1) · Admins and roles (1) · My account and two-factor (1) · Audit log (1) · Security (1) · Web page certificate (1) · Email (1 for password reset; test button) · Sites (6) · Company directory (4) · Wi-Fi certificate and certificate authority (4) · Text messages, WhatsApp, Telegram (5 and 6) · Message texts (3) · Alerts (6) · Backup and restore (6) · Updates (6) · Backup server (6) · Remote sites (6) · Privacy and legal records (6) · API keys and webhooks (6) · Import from an old system (6) · Organizations (6) · Demo mode (6) · Advanced: login methods (4), forwarding by domain (6), custom settings (6) · Run the setup wizard again (2).

## 2 For users and guests

| Page | Address | Phase | Layout |
|---|---|---|---|
| My account: usage, plan, devices, password | `/my` | 5 | L24 |
| Forgot password | `/my/forgot` | 5 | L11 pattern |
| Guest login page | `/guest` | 5 | L25 |
| Sign up with a code, or ask an employee | `/guest/join` | 5 | L25 |
| You're connected, with sign out | `/guest/status` | 5 | L25 |
| Approve a guest (employee) | `/sponsor/{token}` | 5 | L25 pattern |
| Connect your device | `/connect` | 4 | L26 |

## 3 The first 15 minutes

Install (about 5 minutes, mostly waiting) → open the page, setup code and account (1) → organization (1) → "I'll create users here" (½) → how people connect (½) → certificate, automatic (½) → router: choose brand, copy 3 values (3) → plan from a template (½) → test a login (1) → finish → Getting started: create a guest voucher (1). Total about 14 minutes. The tightest part is the router step, so it is measured with real people in the pilot.
