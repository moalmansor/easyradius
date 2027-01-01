# connect

Checked: From the program's source code

On the pfSense page.

1. Open System → User Manager → Authentication Servers → Add.
   - Descriptive name: `EasyRADIUS`
   - Type: `RADIUS`
   - Protocol: `PAP`
   - Hostname or IP address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Services offered: `Authentication and Accounting`
   - Authentication port: `1812`
   - Accounting port: `1813`
2. Save, then come back here and press “Check device”.

> You need pfSense Plus 26.03 or newer for the protected kind of request. With an older version this page will show “older, less safe method”.

# connect@opnsense

Checked: From the program's source code

On the OPNsense page.

1. Open System → Access → Servers → Add.
   - Descriptive name: `EasyRADIUS`
   - Type: `Radius`
   - Hostname or IP address: `{server_address}`
   - Shared Secret: `{device_password}`
   - Services offered: `Authentication and Accounting`
   - Authentication port: `1812`
   - Accounting port: `1813`
2. Save, then come back here and press “Check device”.

> You need OPNsense 25.1.5 or newer for the protected kind of request. Don't choose EasyRADIUS under System → Settings → Administration: OPNsense asks in the same way for its own admins and for VPN users, so this server can't tell them apart.

# guest_login

Do this if guests sign in on a page (Captive Portal).

1. Open Services → Captive Portal → your zone. Choose “Use an Authentication backend” and EasyRADIUS.
2. Turn on “Reauthenticate connected users every minute”, accounting with “Interim”, and “Per-user bandwidth restrictions”.

# guest_login@opnsense

Do this if guests sign in on a page (Captive Portal).

1. Open Services → Captive Portal → Administration → your zone, and choose EasyRADIUS under “Authenticate using” and “Accounting”.

# vpn

Do this if people connect with OpenVPN.

1. In the settings of your OpenVPN server, choose EasyRADIUS as “Backend for authentication”.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
2. Keep one account for yourself in the router, so that you can always open its own page. Never use this server for the router's own admins.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
