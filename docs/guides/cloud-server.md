# EasyRADIUS on a cloud server

[العربية](cloud-server.ar.md)

The installer is the same as on a server in your office. Three things are different.

## 1. Two firewalls

Your provider has its own firewall in front of the server. It is called "firewall", "security group" or "network security group". The installer can't change it, so please do it on the provider's web page.

| Open | For whom | Why |
|---|---|---|
| TCP 443 | Best: only your own address. Otherwise everyone | The EasyRADIUS web page |
| TCP 80 | Everyone | Leads visitors to the secure page, and is needed for the free certificate |
| The port you use for SSH, usually TCP 22 | Only your own address | So that you can reach the server |

Leave everything else closed. **Don't open UDP 1812 and 1813 to the internet** (see part 3).

## 2. Two addresses

A cloud server often has a private address inside (for example `10.0.0.4`) and a public one outside (for example `203.0.113.7`). You always use the public one.

The installer finds the public address by itself at Amazon, Google, Microsoft Azure, DigitalOcean and Hetzner. Elsewhere, look it up on your provider's web page and add it to the command:

```bash
curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash -s -- --address 203.0.113.7
```

Ask your provider for an address that stays the same after a restart. It is called "static", "reserved" or "elastic" IP.

## 3. Your Wi-Fi devices talk to the server over the internet

Routers normally ask the server with an old language (RADIUS over UDP) that is made for local networks. On the internet, others could read parts of it. So use one of these ways:

- **A server in the same building** as your Wi-Fi devices. This is the simplest way.
- **A VPN** between your router and the cloud server. To the router, the server is then in the local network.
- **An encrypted connection (RADIUS over TLS)**. EasyRADIUS will set this up for you in a later version, under "Remote sites".

If the internet connection fails, a cloud server can't answer, and nobody can log in to the Wi-Fi during that time.

## Afterwards

Open `https://` and your public address, and type the setup code. Then go to **Settings → Web page certificate** and choose the free certificate, so that the browser warning goes away.
