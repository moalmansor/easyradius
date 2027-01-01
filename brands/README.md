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

Two kinds of devices of one brand that want different answers are written under `models`; `pfsense` is an example.

## Be honest in `features`

`yes` means that the maker describes it, `partial` that it has limits, `no` that it is impossible, and `unverified` that nobody has tried it. Everything except `yes` is shown to the admin with your `note`. Write where you found it under `evidence`.

Before you send us a brand, run `uv run pytest tests/test_network.py -k brand` in the folder `backend`.
