# Design system

Calm, large and readable. The same tokens are used by the dashboard, "My account", the guest page, emails and PDFs. Phase 1 turns them into code.

## 1 Colors

All text pairs reach at least 4.5:1 and all control borders and icons at least 3:1 (WCAG 2.1 AA). The numbers were calculated by a script, not estimated.

| Token | Use | Light | Lowest contrast | Dark | Lowest contrast |
|---|---|---|---|---|---|
| `background` | Page | `#F7F8F8` | — | `#0F1615` | — |
| `surface` | Cards | `#FFFFFF` | — | `#182220` | — |
| `text` | Main text | `#17211F` | 15.5:1 | `#EAF0EE` | 14.1:1 |
| `muted` | Secondary text | `#53625F` | 6.0:1 | `#A3B3AF` | 7.5:1 |
| `border` | Divider lines (decorative) | `#D8DEDC` | — | `#2C3936` | — |
| `control` | Control borders, icons | `#7A8986` | 3.4:1 | `#73847F` | 4.1:1 |
| `primary` | Main button, links | `#0F766E` | 5.1:1 | `#4FD1C1` | 8.7:1 |
| `on-primary` | Text on main button | `#FFFFFF` | 5.5:1 | `#06201D` | 9.1:1 |
| `success` | Good | `#17703A` | 5.8:1 | `#6BD58F` | 9.0:1 |
| `warning` | Attention | `#8A4B00` | 6.4:1 | `#F2B45C` | 8.9:1 |
| `danger` | Problem, delete | `#B42318` | 6.2:1 | `#FF9A8F` | 8.0:1 |
| `info` | Information | `#1D5FA8` | 6.1:1 | `#8DBDF5` | 8.3:1 |
| `on-danger` | Text on delete button | `#FFFFFF` | 6.6:1 | `#2A0906` | 9.0:1 |

- Color is never the only sign: every state also has an icon and a word.
- The guest page lets an admin choose a main color. If it is too light for white text, the text turns dark automatically.

## 2 Type

IBM Plex Sans (Latin) and IBM Plex Sans Arabic, both under the Open Font License and bundled. They are drawn as one family, so mixed text looks even.

| Style | Size / line | Weight | Use |
|---|---|---|---|
| Page title | 28 / 36 | 600 | One per page |
| Section title | 20 / 28 | 600 | Cards |
| Body | 16 / 26 | 400 | Everything; never smaller in forms |
| Small | 14 / 22 | 400 | Help, table details |
| Number | 32 / 40 | 600, equal-width digits | Dashboard |
| Code | 18 / 28 monospace | 500 | Passwords, vouchers, addresses |

Arabic uses the same sizes with 1.7 line height, no letter spacing, no italics and no capital-style emphasis.

## 3 Space and shape

4-pixel grid: 4, 8, 12, 16, 24, 32, 48. Corners: 8 for controls, 12 for cards. Touch targets at least 44 × 44. Content up to 1200 wide, forms up to 640. Borders instead of heavy shadows. Movement at most 200 ms, and none when the person prefers reduced motion.

| Screen | Layout |
|---|---|
| Phone, under 640 | One column; bottom bar with Home, Users, Live, More; tables become cards; main button fixed at the bottom |
| Tablet, 640–1023 | Menu opens from the side |
| Computer, 1024 and up | Fixed side menu 248 wide |

## 4 Components

| Component | Rules |
|---|---|
| Top bar | Search, language switch (**English / العربية**, always visible, never hidden in a menu), help, alerts, account |
| Side menu | Icon and word; at most 8 main items |
| Page header | Title, one sentence, at most one main button |
| Field | Label above, "What is this?" icon beside it, optional example, error below with the fix |
| "What is this?" | Opens by click, tap or keyboard (not only hover); one or two sentences and an example |
| Unit field | Number plus unit (Mbps, GB, hours), with "Unlimited" as a choice |
| Schedule picker | Day buttons and from/to times, with ready choices such as "Weekdays 8:00–17:00" |
| Advanced toggle | Per page, closed by default, remembers the choice. A note appears if a closed section has non-default values |
| Table | Search, filters as removable chips, sort, select, bulk bar at the bottom; loads more in pages |
| Progress bar | Used / allowed, with words: "3.2 GB of 5 GB used, resets on 1 May" |
| Status badge | Icon, word and color |
| Feature chips | Yes / Partly / No / Not tested yet, per brand |
| Empty state | Picture, what this is for, one big button |
| Confirm dialog | Title is the question, text says exactly what will happen, button repeats the action. Dangerous ones ask for the number or a word |
| Undo message | At the bottom, 10 seconds, stops counting while pointed at or focused, read out by screen readers |
| Error box | What went wrong, how to fix it, a fix button when possible, "Details" closed |
| Wizard | Steps with names, progress bar, Back, Next, "Skip for now" on optional steps, "Saved" note |
| Copy field | Value, Copy button, confirmation "Copied" |
| Live steps | A list that ticks itself off (install, Check device, self-test) |
| Charts | Bars and lines, at most 5 series, direct labels, and "Show as table" on each |
| Loading | Grey shapes after 300 ms; never an empty page |

## 5 Right-to-left

| Turns around | Stays the same |
|---|---|
| Page layout, side menu, text alignment | Numbers, phone numbers, IP and MAC addresses, codes, user names |
| Back and Next arrows, breadcrumbs, progress bars | Play and refresh icons, check marks, logos |
| Tables: first column on the right | Time charts: time runs left to right in both languages, stated in the chart's description |
| Side panels and messages | Copy fields for passwords |

Mixed text is isolated with `<bdi>`, so that "10 Mbps" or an address never jumps to the wrong side. The language switch keeps the page, the scroll position and typed text.

## 6 Light and dark

Follows the device by default and can be changed in the account menu. Printed pages and QR codes are always black on white. The guest page follows the phone.

## 7 Accessibility checklist for every screen

Works with the keyboard only; visible focus ring (2 pixels, 3:1); correct order of focus; headings in order; every field has a label; errors are connected to their field and read out; live lists announce politely and can be paused; 200% zoom and 320-pixel width without sideways scrolling; language and direction set on the page and on mixed parts; tested with axe, and by hand with NVDA and VoiceOver in Phase 7.
