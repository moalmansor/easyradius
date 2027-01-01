# connect

These settings work with most devices. The names can be a little different in yours.

1. Open your router's page and look for “RADIUS”. It is often under Wi-Fi security, authentication or AAA.
2. Enter this server.
   - Server address: `{server_address}`
   - Shared secret: `{device_password}`
   - Authentication port: `1812`
3. Turn on accounting too, with the same address and password. Without it this system can't see who is online, and “Devices at once” works less exactly.
   - Accounting port: `1813`
   - Interim interval: `{interim_seconds}`
4. Save, then come back here and press “Check device”.

> If the page has a field “Message-Authenticator”, turn it on.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. Look for a setting like “if the server doesn't answer” or “fail open”.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
