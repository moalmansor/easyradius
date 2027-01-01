# connect

Checked: RouterOS 7, from the vendor's documents

In WinBox or the router's web page. The fastest way: open “New Terminal” and paste these lines.

1. Tell the router where this server is.
   ```
   /radius add address={server_address} secret="{device_password}" service=hotspot,ppp,wireless,dot1x timeout=3s
   ```
2. Or by hand: menu RADIUS, button +. Tick hotspot, ppp, wireless and dot1x. Don't tick login.
   - Address: `{server_address}`
   - Secret: `{device_password}`
   - Authentication Port: `1812`
   - Accounting Port: `1813`
   - Timeout: `3000 ms`
3. Let this server disconnect people when needed.
   ```
   /radius incoming set accept=yes port=3799
   ```
4. Save, then come back here and press “Check device”.

> Use RouterOS 7.15 or newer. Older versions can't send the protected kind of request.

# guest_login

Do this if guests sign in on a page (MikroTik calls it HotSpot).

1. If there is no HotSpot yet: menu IP → Hotspot → button “Hotspot Setup”, and follow its questions.
2. Let the HotSpot ask this server, and report every 5 minutes.
   ```
   /ip hotspot profile set [find] use-radius=yes radius-accounting=yes radius-interim-update={interim_seconds}s login-by=http-pap,https
   ```
3. Or by hand: IP → Hotspot → Server Profiles → your profile → tab RADIUS → tick “Use RADIUS”.

# vpn

Do this if people connect with a VPN (L2TP, SSTP, PPTP, OpenVPN).

1. Let the VPN ask this server.
   ```
   /ppp aaa set use-radius=yes accounting=yes interim-update={interim_seconds}s
   ```
2. Allow only the safer login method.
   ```
   /ppp profile set [find] use-encryption=yes
   /interface l2tp-server server set authentication=mschap2
   ```

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
2. Don't add ordinary users to the router's own list (IP → Hotspot → Users, or PPP → Secrets). The router looks there first, so these people would pass without your rules.
3. Keep one account for yourself in the router, so that you can always open its own page. Never use this server for the router's own admins.
