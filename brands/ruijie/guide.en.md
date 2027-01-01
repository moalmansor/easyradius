# connect

Checked: No public vendor document found; menu names can differ

In Ruijie Cloud or on the router's own page.

1. Look for the authentication settings of your Wi-Fi name and choose “RADIUS” or “802.1X (Enterprise)”.
2. Enter this server.
   - Server IP: `{server_address}`
   - Shared key: `{device_password}`
   - Authentication port: `1812`
3. Turn on accounting too, with the same address and password. Without it this system can't see who is online, and “Devices at once” works less exactly.
   - Accounting port: `1813`
4. Save, then come back here and press “Check device”.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. If the page offers “escape” or “keep network when the server fails”, leave it off.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
