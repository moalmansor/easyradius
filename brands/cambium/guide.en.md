# connect

Checked: From the vendor's forum

In cnMaestro or on the access point's own page.

1. Open the settings of your Wi-Fi name (WLAN) → AAA Servers.
2. Under “Authentication Server” enter this server.
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1812`
3. Under “Accounting Server” enter it again, and choose “Start-Interim-Stop”.
   - Host: `{server_address}`
   - Secret: `{device_password}`
   - Port: `1813`
   - Interim Update Interval: `{interim_seconds}`
4. Save, then come back here and press “Check device”.

# guest_login

Do this if guests sign in on a page (Guest Access).

1. In the same WLAN open “Guest Access”, turn it on, and choose “RADIUS” as access policy.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. In “Guest Access”, leave “Success/Fail open when the server is unreachable” off if your version shows it.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
