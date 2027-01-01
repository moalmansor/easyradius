# connect

Checked: Not confirmed by vendor documents

In SmartZone, Unleashed or Ruckus One.

1. Unleashed: Admin & Services → Services → AAA Servers → Create New. SmartZone: Security → Authentication → Proxy or Non-Proxy → Create.
   - Name: `EasyRADIUS`
   - Type: `RADIUS`
   - Auth Method: `PAP`
2. Enter this server.
   - IP Address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Port: `1812`
3. Create a second entry of the type “RADIUS Accounting”.
   - IP Address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Port: `1813`
   - Interim-Update Interval: `{interim_minutes} min`
4. In your Wi-Fi name choose both entries.
5. Save, then come back here and press “Check device”.

# guest_login

Do this if guests sign in on a page (Ruckus calls it Hotspot or WISPr).

1. Create a hotspot service, and choose “EasyRADIUS” as authentication server and accounting server.
2. Choose this service in your guest Wi-Fi.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. This brand has no setting for this that we know of, so you don't have to change anything. Write down here that it refuses.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
