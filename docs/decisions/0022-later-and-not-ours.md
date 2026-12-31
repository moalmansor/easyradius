# 0022 What comes after 1.0.0, and what other products do

Status: **accepted by the owner on 31 December 2026**

**Context.** Five gaps are useful but not needed for version 1.0.0. Two belong to other products.

**Decision.** The five have issues labelled `later`:

| Gap | What | First idea |
|---|---|---|
| G13 | Automatic certificates for printers and phones | SCEP service on the built-in authority |
| G21 | eduroam for universities | Ready-made forwarding, guide, checks of eduroam's rules |
| G25 | Online payment by guests and customers | Payment plug-ins, see below |
| G29 | Faster at night | Second speed for chosen hours in a plan |
| G31 | Local copy of the server for a branch | Builds on the second server (Phase 6) |

**Payment providers for G25.** Cards, and the providers used in Iraq: **ZainCash, FastPay and Qi Card**. A first look on 31 December 2026, from search results only:

| Provider | Found | To clarify |
|---|---|---|
| ZainCash | [Official guide](https://docs.zaincash.iq/): payment page by redirect, webhook, check and reversal, test system, amounts in dinar (IQD) | Contract, sign-in details |
| FastPay | Several community packages: payment page, check, refund, test system. One author says its messages are not signed, so each payment must be checked with FastPay | Official developer documents |
| Qi Card | [Official developer pages](https://developers-gate.qi.iq/docs/): REST interface, card and wallet payments, test system | Contract through a bank, signature check |

The rules for all: the payment page of the provider is used, so card data never touches this server; access is given only after the server itself has checked the payment; the same payment never counts twice; the merchant's own contract is needed.

**Not ours, explained on the help page** ([text](../design/limits-page.md)): G20 filtering websites for children (router, firewall or DNS filter service) and G30 monthly invoices, reminders and resellers (billing program, connected through our API).

**Alternatives.** Payments before 1.0.0: contracts and tests with each provider would delay the release.

**Consequences.** The sales page (Phase 6) stores the payment method as text, so providers can be added without changing old sales.
