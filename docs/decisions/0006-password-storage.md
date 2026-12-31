# 0006 Password storage

Status: proposed (Phase 0). **Needs the owner's attention: finding F3.**

**Context.** PEAP needs the NT hash. CHAP needs a readable password. The specification asks for CHAP and forbids plaintext passwords.

**Decision.**
| Password | Stored as | Works with |
|---|---|---|
| Chosen by a person, Secure Wi-Fi or VPN | NT hash, encrypted with a key only FreeRADIUS has | PEAP, TTLS, MS-CHAPv2, PAP |
| Chosen by a person, web/hotspot login only | PBKDF2-SHA256 | PAP, TTLS/PAP |
| Made by the system: vouchers, "VPN password" | Encrypted, readable by the system | Everything, including CHAP |
| Admins | Argon2id | Dashboard |

The user page says which login methods work for the account.

**Alternatives.** Refuse CHAP completely (some older VPN devices need it); store everyone's password readable (forbidden, and rightly so).

**Consequences.** People who need CHAP get a second, system-made password. An NT hash is weak if stolen, so it is encrypted, and long passwords are recommended.
