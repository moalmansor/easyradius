# EasyRADIUS

[العربية](README.ar.md)

Secure Wi-Fi logins for schools, offices, cafés and hotels, without networking knowledge. One command installs [FreeRADIUS](https://www.freeradius.org/) and a simple web page to manage it, in English and Arabic.

> **Early version.** Finished so far: the installer, the setup, users, plans, routers and guest vouchers. Live sessions, data allowances and secure Wi-Fi with certificates come next: see [the progress](docs/progress.md).

## Install

You need a server (a small computer, a virtual machine or a cloud server) with **Ubuntu 24.04 or 26.04, or Debian 12 or 13**, 2 processors, 2 GB memory and 20 GB disk. Both usual processors work: x86-64 and ARM64.

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash
```

After some minutes it shows an address and a setup code. Open the address in your browser and type the code.

- Server at a cloud provider? Read the [cloud guide](docs/guides/cloud-server.md) first.
- Everything after that is in the [user guide](docs/guides/user-guide.md).
- You prefer Docker? Follow the four steps at the top of [docker-compose.yml](docker-compose.yml).

Every download is signed by this project. The installer checks the signature and refuses anything else.

## Help on the server

| Command | What it does |
|---|---|
| `sudo easyradius status` | Checks that everything works and says what to do if not |
| `sudo easyradius reset-admin-password` | Makes a new password for an admin |
| `sudo easyradius backup` | Saves everything in one encrypted file |
| `sudo easyradius --help` | Shows all commands |

Upgrade, and uninstall (it asks before it deletes your data):

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash -s -- --upgrade
```

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash -s -- --uninstall
```

## For developers

- [Requirements](docs/specification.md), [their status](docs/requirements-checklist.md) and [the progress](docs/progress.md)
- [Architecture and data model](docs/architecture.md), [decisions](docs/decisions), [design](docs/design), [working rules](CLAUDE.md)
- [How to add a brand of router](brands/README.md)
- [How to run and test it on your computer](docs/development.md)

License: [GPL-2.0-or-later](LICENSE).
