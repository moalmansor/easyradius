# connect

Checked: UniFi Network 10, from public guides

In the UniFi Network application.

1. Open Settings → Profiles → RADIUS and choose “Create New”.
   - Name: `EasyRADIUS`
2. Under “Authentication Servers” enter this server, then press Add.
   - IP Address: `{server_address}`
   - Port: `1812`
   - Shared Secret: `{device_password}`
3. Turn on “Accounting”, and enter it again.
   - IP Address: `{server_address}`
   - Port: `1813`
   - Shared Secret: `{device_password}`
   - Interim Update Interval: `{interim_seconds}`
4. Save, then come back here and press “Check device”.

> Every access point asks by itself. Add each access point here with its own address, and use the same password for all of them, because UniFi has only one field for it.

# guest_login

Do this if guests sign in on a page (UniFi calls it Hotspot).

1. Open Hotspot → Landing Page → Authentication, and turn on “RADIUS”.
2. Choose the profile you made before, and the login method.
   - Profile: `EasyRADIUS`
   - Authentication Type: `MS-CHAPv2`
3. Here the UniFi application itself asks. Add the computer or console it runs on as a device here, too.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. This brand has no setting for this that we know of, so you don't have to change anything. Write down here that it refuses.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
