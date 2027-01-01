# connect

Checked: Omada controller 5 and 6, from the vendor's documents

In the Omada controller, in your site.

1. Open Settings → Profiles → RADIUS Profile and choose “Create New RADIUS Profile”.
   - Name: `EasyRADIUS`
2. Enter this server.
   - Authentication Server IP: `{server_address}`
   - Authentication Port: `1812`
   - Authentication Password: `{device_password}`
3. Turn on “RADIUS Accounting” and “Interim Update”.
   - Accounting Server IP: `{server_address}`
   - Accounting Port: `1813`
   - Accounting Password: `{device_password}`
   - Interim Update Interval: `{interim_seconds}`
4. Save, then come back here and press “Check device”.

> Every access point asks by itself. Add each access point here with its own address. They share one password, because Omada has only one field for it.

# guest_login

Do this if guests sign in on a page (Omada calls it Portal).

1. Open Settings → Authentication → Portal, and choose “Create New Portal” for your guest Wi-Fi.
2. Choose how guests sign in.
   - Authentication Type: `Hotspot`
   - Type: `RADIUS`
   - RADIUS Profile: `EasyRADIUS`
   - Authentication Mode: `PAP`
3. Here the controller itself asks. Add the controller as a device here, too.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. Open your portal again and look for “Portal Logout / RADIUS fail” options of your version. Leave them off.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
