# connect

Checked: GWN series, from the vendor's documents

On the GWN page, in GWN Manager or in GDMS Networking.

1. Open your Wi-Fi name (SSIDs) and choose WPA2 or WPA3 Enterprise, or open the RADIUS profile page if your version has one.
2. Enter this server.
   - RADIUS Server Address: `{server_address}`
   - RADIUS Server Secret: `{device_password}`
   - RADIUS Server Port: `1812`
3. Turn on accounting too, with the same address and password. Without it this system can't see who is online, and “Devices at once” works less exactly.
   - RADIUS Accounting Server Port: `1813`
   - Accounting update interval: `{interim_seconds}`
4. Save, then come back here and press “Check device”.

# guest_login

Do this if guests sign in on a page (Captive Portal).

1. Open Captive Portal → Policy, and add a policy.
   - Authentication Type: `RADIUS Authentication`
   - RADIUS Server Address: `{server_address}`
   - RADIUS Server Port: `1812`
   - RADIUS Server Secret: `{device_password}`
   - RADIUS Authentication Method: `PAP`
2. Choose this policy in your guest Wi-Fi.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. In the captive portal policy, leave “Failsafe Mode” off. Otherwise guests get in when this server is off.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
