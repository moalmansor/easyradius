# connect

Checked: Aruba Central 2.5, from the vendor's documents

In Aruba Central.

1. Choose your group, then Devices → Access Points → Config → Security → Authentication Servers, and press +.
2. Choose RADIUS and enter this server.
   - IP Address: `{server_address}`
   - Shared Key: `{device_password}`
   - Auth Port: `1812`
   - Accounting Port: `1813`
   - Dynamic Authorization: `On`
3. In WLANs → your Wi-Fi name → Security, choose it as primary server and turn on accounting.
   - Accounting Interval: `{interim_minutes} min`
4. For speed limits: under Security → Roles make one role per plan, with the same name as the plan, and add a bandwidth contract.
5. Save, then come back here and press “Check device”.

# guest_login

Do this if guests sign in on a page (captive portal).

1. In WLANs → your guest Wi-Fi → Security choose “Visitors” and “Internal – Authenticated”, with this server as primary server.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. In the security settings of the guest Wi-Fi, leave “Allow internet if the server is down” off.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
