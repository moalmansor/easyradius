# Brands

Each folder here describes one brand of router or access point. A new brand needs only such a folder, no change of the program.

| File | What is in it |
|---|---|
| `brand.yaml` | Name, what the brand can do, and how a plan is written for it |
| `guide.en.md`, `guide.ar.md` | The setup steps, in both languages |
| `logo.svg` | A simple picture of our own. Don't use the maker's logo without permission |

## Add a brand on your own server

1. Copy the folder `other` to `/etc/easyradius/brands/<key>`. The key has only small letters, digits and `_`, and is also the name of the folder.
2. Change `key`, `name` and the rest of `brand.yaml`.
3. Run `sudo easyradius migrate`. If a file has a mistake, the brand is left out and the command says what is wrong.

Your own folder wins over ours with the same key, and an upgrade doesn't touch it.

## How a speed is written

```yaml
reply:
  speed_limit:
    - { attribute: WISPr-Bandwidth-Max-Down, value: "{down_bps}" }
```

Inside `{ }` you can use `down_kbps`, `up_kbps`, `down_bps`, `up_bps` and `plan_name`, whole numbers, `+ - * // %` and `min()`. An entry is left out when the plan has no such limit. Attributes that give rights on the router are refused.

When a plan slows people down after their allowance, the same lines are used with the slow speed, and `plan_name` gets the word `slow` at its end: a group `Staff slow` must then exist on the router.

`data_limit` tells the router how much data is left, so that it stops at the exact byte. Its values are `{data_left}`, `{data_left % 4294967296}` and `{data_left // 4294967296}`. `max` leaves the entry out when more is left than the router can count.

## How a connection is ended

```yaml
command:
  port: 3799
  identify: [User-Name, Acct-Session-Id]
```

The port on which the router listens for “Disconnect” and “Change speed now”, and how it recognizes the connection. Possible are `User-Name`, `Acct-Session-Id`, `Framed-IP-Address`, `Calling-Station-Id` and `NAS-IP-Address`. The new speed is sent with the lines of `speed_limit`.

Two kinds of devices of one brand that want different answers are written under `models`; `pfsense` is an example.

## Be honest in `features`

`yes` means that the maker describes it, `partial` that it has limits, `no` that it is impossible, and `unverified` that nobody has tried it. Everything except `yes` is shown to the admin with your `note`. Write where you found it under `evidence`.

Before you send us a brand, run `uv run pytest tests/test_network.py -k brand` in the folder `backend`.
