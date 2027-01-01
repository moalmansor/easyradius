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
3. The setup asks whether you want **two-factor sign-in**; you can also turn it on later. You need a code app on your phone. Save the recovery codes in a safe place: they help if the phone is lost.
4. Add a second admin under **Settings → Admins**, in case you lose access.

## The setup

After your account, a few small steps lead you through the rest: language, account, organization, users, how people connect, router, first plan, a test, and a summary. Steps that can wait have a skip button. You can close the page at any time; **Home** continues where you stopped. You can also start the setup again under **Settings**.

## Connect a router or access point

1. Open **Routers** and press **Add a router**. Choose the brand and type the address of the device. If yours is not in the list, take "Other / not sure".
2. The next page shows what to type into the router. Every value has a copy button. The password is made for you. To keep it safe, the page hides it after 15 minutes and asks for your own password before it shows it again.
3. Press **Check device** and connect once to the Wi-Fi. The page tells you whether the router reached us, and if not, why.
4. Answer the question **If this server can't be reached** on the page of the router. For guests, "It lets nobody new in" is the safe choice.

A router that knocks without being in the list appears on the home page, with a button to add it. Only add devices that you know.

If a router uses an older, less safe method, update its software first. **Allow the older method** is the last choice.

## Plans

A plan says how fast people are, at which hours they may connect, on how many devices, and for how long. Start from a template: Staff, Students, Guests, Management or Unlimited. The page of each plan shows what your routers can do with it. A new speed reaches people who are connected within about a minute, if the router can do it. Otherwise it works from the next sign-in on.

### Data and time allowances

Open the plan and fill in **Data** or **Time**: for example 10 GB per month, or 2 hours per day. Choose the day and the hour at which it starts again. A month that has no 31st uses its last day.

When it is used up, choose one of two:

- **Stop the connection:** it ends, and the next sign-in is refused until the new period starts.
- **Slow down:** people stay connected at the slow speed that you type in. Some routers need a group with the name of the plan and the word "slow"; the page of the plan tells you.

Most routers report the used data every five minutes. So somebody can use a little more than the allowance before we notice it.

### Special days

Under **Plans → Special days** you enter holidays and days with other hours, for one plan or all, and for one site or all. The most exact entry counts. You can also import a calendar file (.ics) and see everything before it is saved. Special days only change plans that have allowed hours, so cameras and staff without hours keep working.

## Users

- **Add one person** under **Users**. The password is shown once; give it to the person.
- **Many people:** press **Import from a file**, download the template, fill it in Excel, and upload it. You see every mistake first. Nothing is saved before you agree.
- **Select several** to move them to another plan, extend, pause, disable or delete them. **Undo** takes it back.
- **New school year:** upload the new list with student numbers. You see who moves to another plan, who is extended, and who is not in the list any more.
- On a person's page you find a new password, 7 more days, personal limits, and why a sign-in was refused.
- The same page shows how much data and time is used. **Add 1 GB more** or **Add 1 hour more** helps at once, and **Start the allowance again** counts what was used in this period as zero. **Disconnect now** ends the person's open connections.

If you pause, disable or delete somebody, open connections end within about a minute. This needs a router that takes commands from here; its page says so.

## Who is connected

**Live** shows who is connected, since when, where, and how much data was used. It refreshes by itself. For each connection you can **Disconnect** or **Change speed**. The page tells you what the router answered: done, refused, no answer, or that this brand can't do it. If the new speed is not possible, disconnect the person; the next sign-in has the right speed.

**History** holds all connections and sign-ins, with search and filters, and a plain reason for each refused one.

## Reports

Open **Reports** to see the usage by user, plan, site and day, the busiest hours, and failed sign-ins. Save each one as Excel, CSV or PDF. With **Send by email** it arrives by itself, for example every Monday at 8:00.

## Messages to users

Under **Settings → Messages to users** you turn on messages at 80% and 100% of the allowance, and before an account ends. They go out by email, and if you want also by SMS. You can change every text in English and Arabic and see how it looks. SMS needs an account at a provider, which you enter under **Settings → SMS**. Each SMS costs money there.

## Guest vouchers

Open **Guests**, choose a plan and how many codes you need, and print the cards on A4 or receipt paper. Capital letters, spaces and dashes don't matter when a guest types the code. One code can also be for several people, for example for a meeting.

## Somebody can't connect

Open **Help & tools → Test a login** and type the user name and the password. The page says yes or no, the reason, and what to do. The test changes nothing. If the test works but the phone doesn't connect, the reason is usually on the router's page under **Check device**.

## Home

Here you see who is online, the data used today and at which hour, the people who used the most, failed sign-ins, whether everything works, and what to do next. Each line that needs your attention says what to do.

## Settings

| Page | What you do there |
|---|---|
| Organization and language | Name, time zone, usual language and the digits in Arabic pages (123 or ١٢٣) |
| How people connect | Secure Wi-Fi, guest page, VPN or network cables. It decides how new passwords are kept |
| Address of this server | The address that routers use to reach this server |
| Voucher cards | The sentence and the Wi-Fi name on printed cards |
| Admins | Add people. They get a link and choose their own password. You can also disable or delete an account, or make a new password link |
| Sign-in rules for admins | Make two-factor sign-in required for everyone, and choose when people are signed out |
| Web page certificate | Remove the browser warning, with a free certificate or your own |
| Email | Connect your mailbox, so that password links arrive by email. **Send a test email** shows at once whether it works |
| Messages to users | Turn on the messages about allowances and ends, and change their texts |
| SMS | The provider for text messages, with a test button |
| Who changed what | See every change: who, what and when |

Four roles exist:

- **Super admin** can do everything.
- **Admin** does the daily work (users, plans, routers, vouchers), but can't open the important settings.
- **Help desk** looks up users, gives new passwords and more time, and tests logins.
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
