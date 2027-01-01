# 0024 How releases are signed

Status: accepted by the owner on 1 January 2027, by merging Phase 1

**Context.** People run our installer with full rights on their server, straight from the internet. A changed download would give an attacker the whole server.

**Decision.**
- Every release has a list of checksums (`SHA256SUMS`) signed with an Ed25519 key. The installer carries the public key, checks the signature with OpenSSL, and then the checksum of every file it uses.
- The first installation stores the public key in `/etc/easyradius/release.pub`. Later upgrades are checked with that stored key, even if somebody replaces `install.sh` on the download page.
- The private key is made by the owner on their own computer ([new-key.sh](../../packaging/release/new-key.sh)) and stored in the GitHub secret `RELEASE_SIGNING_KEY`. It is never in the repository.
- `install.sh` in the source code has no key and refuses to download anything. It works only with `--bundle`.
- The keys of the three package sources (FreeRADIUS, PostgreSQL, Caddy) are compared with fingerprints written in the installer.

**Alternatives.** GitHub's build attestations need the `gh` program or an extra tool on the server. GPG works too, but is easier to use wrongly.

**Consequences.** The owner keeps an offline copy of the key. If it is lost, installed servers can't upgrade until their stored key is replaced by hand. If it is stolen, a new key is announced and replaced in the same way.
