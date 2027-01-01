# 0026 CodeQL: weak hashes in the two RADIUS files

Status: decided by the owner on 1 January 2027

**Context.** The repository is public, so GitHub's code scan CodeQL runs now. It reports MD5 and SHA-1 in two files, five times, as "high". Both files play the part of a router and talk to FreeRADIUS. The standards leave no choice:

| File | Use | Standard |
|---|---|---|
| `backend/agent/probe.py` | Hides the password in a request and signs the answer (MD5) | RFC 2865 |
| | Signs a usage report (MD5), and in the tests a command to a router | RFC 2866, RFC 5176 |
| | Message-Authenticator, the protection against BlastRADIUS (HMAC-MD5) | RFC 3579 |
| `backend/easyradius/radius/fr3/client.py` | CHAP (MD5) | RFC 1994 |
| | MS-CHAPv2 (SHA-1) | RFC 2759 |

No password is stored with these hashes ([ADR 0006](0006-password-storage.md)).

**Decision.** The rule `py/weak-sensitive-data-hashing` is left out for these two files only. It stays active for every other file, and all other rules still check these two.

CodeQL's configuration file can only switch off a rule for the whole project, or skip a file for all rules. Therefore [codeql-exceptions.py](../../tools/codeql-exceptions.py) takes exactly these results out of the report between the scan and the upload to GitHub. The log of the check lists each one, and a [test](../../backend/tests/test_codeql_exceptions.py) makes sure that nothing else disappears.

**Consequences.** A weak hash that is added to one of these two files later is not reported by CodeQL either. So the files must only hold the RADIUS protocol. Ruff and Semgrep still check them.

**Alternatives.** Dismissing the alerts on GitHub: the owner can't do it. Switching the rule off everywhere: a real mistake, such as a password stored with MD5, would stay unseen. Skipping the two files: all other rules would be lost there.

## The other results of the first scan

CodeQL also found five places in older code. Four are changed: three encrypted connections now name TLS 1.2 as the minimum (Python already refused older versions), and the check for easy passwords no longer uses a pattern that gets slow with long input. One is intended and stays: `easyradius reset-admin-password` shows the new password on the screen of the person who typed the command on the server.
