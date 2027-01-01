# connect

Checked: Meraki dashboard, from the vendor's documents

In the Meraki dashboard.

1. Open Wireless → Access control and choose your Wi-Fi name.
2. Under “RADIUS servers” choose “Add server”.
   - Host IP or FQDN: `{server_address}`
   - Auth port: `1812`
   - Secret: `{device_password}`
3. Under “RADIUS accounting servers” add it again.
   - Host IP or FQDN: `{server_address}`
   - Acct port: `1813`
   - Secret: `{device_password}`
4. Save, then come back here and press “Check device”.

> Every access point asks by itself, so add each one here with its own address. For the guest page the Meraki cloud asks over the internet: this server must then be reachable from the addresses listed in the dashboard under Help → Firewall info.

# guest_login

Do this if guests sign in on a page (Meraki calls it splash page).

1. In Wireless → Access control, under “Splash page”, choose “Sign-on with” → “my RADIUS server”.
2. Enter this server in the list that appears.
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1812`

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. Secure Wi-Fi: in Wireless → Access control → RADIUS, look for “Failover policy” and leave it at “Deny access”.
2. Guest page: set “Controller disconnection behavior” to “Restricted”.
3. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
4. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
