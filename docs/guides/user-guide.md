# User guide

[العربية](user-guide.ar.md)

This guide covers what this version can do. Every page also has its own help: press the question mark at the top of the page, or next to a field.

## Install

1. Use a server with Ubuntu 24.04 or 26.04, or Debian 12 or 13. At a cloud provider, read the [cloud guide](cloud-server.md) first.
2. Run this on the server:

   ```bash
   curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash
   ```

3. The installer checks the server first and changes nothing if something is missing. It asks before it turns on the firewall, and it keeps your remote access open.
4. At the end it shows an address, a setup code and a fingerprint.

Did it stop? It says why and what to do. Then run the same command again: it continues from there.

## The first visit

1. Open the address in your browser. The browser warns you, because the server made its own certificate. Compare the fingerprint in the browser with the one from the installer, then continue.
2. Type the setup code, your name, your email and a password. Three or four random words make a good password.
3. On the home page, press **Turn on two-factor sign-in**. You need a code app on your phone. Save the recovery codes in a safe place: they help if the phone is lost.
4. Add a second admin under **Settings → Admins**, in case you lose access.

## Home

Here you see whether everything works. Each line that needs your attention says what to do.

## Settings

| Page | What you do there |
|---|---|
| Organization and language | Name, time zone, usual language and the digits in Arabic pages (123 or ١٢٣) |
| Admins | Add people. They get a link and choose their own password. You can also disable or delete an account, or make a new password link |
| Sign-in rules for admins | Make two-factor sign-in required for everyone, and choose when people are signed out |
| Web page certificate | Remove the browser warning, with a free certificate or your own |
| Email | Connect your mailbox, so that password links arrive by email. **Send a test email** shows at once whether it works |
| Who changed what | See every change: who, what and when |

Four roles exist:

- **Super admin** can do everything.
- **Admin** does the daily work, but can't open the important settings.
- **Help desk** sees the state of the server.
- **View only** can look, but not change anything.

### The free certificate

You need a name for your server, for example `wifi.example.com`, that points to its public address. Port 80 must be open to the internet. The certificate renews itself. Without a name or without internet, keep the certificate made by the server: the connection is protected, and only the warning stays.

## Commands for emergencies

Run them on the server.

| You want to … | Command |
|---|---|
| see what is wrong | `sudo easyradius status` |
| get back in after a forgotten password | `sudo easyradius reset-admin-password` |
| … and the phone with the code app is lost, too | `sudo easyradius reset-admin-password --two-factor-off` |
| end the waiting time after wrong passwords | `sudo easyradius unlock-admin` |
| get a new setup code | `sudo easyradius setup-code` |
| save a backup | `sudo easyradius backup` |
| bring a backup back | `sudo easyradius restore FILE` |
| replace a broken web page certificate | `sudo easyradius web-certificate --force` |
| go back to the earlier login configuration | `sudo easyradius config rollback` |
| read the newest log lines | `sudo easyradius logs` |

A backup is encrypted with a password that you choose. Without it, nobody can open the file. Copy the file to another place.

With Docker, write `docker compose exec api easyradius …` instead of `sudo easyradius …`. To see the log lines, use `docker compose logs`.

## Upgrade

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash -s -- --upgrade
```

It saves a backup first. If the new version does not work on your server, it goes back to the old one by itself.

With Docker: save a backup, then run `docker compose pull` and `docker compose up -d`.

## Uninstall

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash -s -- --uninstall
```

It offers a last backup and asks separately whether to delete your data. A FreeRADIUS that was there before is used again.
