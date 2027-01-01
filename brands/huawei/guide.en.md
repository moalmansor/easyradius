# connect

Checked: From FreeRADIUS and general Huawei documents; speed limit not confirmed

On a Huawei controller, switch or access point. Sign in to its command line and paste the lines.

1. Tell the device where this server is.
   ```
   system-view
   radius-server template easyradius
    radius-server shared-key cipher {device_password}
    radius-server authentication {server_address} 1812
    radius-server accounting {server_address} 1813
    quit
   ```
2. Use it for people.
   ```
   aaa
    authentication-scheme easyradius
     authentication-mode radius
     quit
    accounting-scheme easyradius
     accounting-mode radius
     accounting realtime {interim_minutes}
     quit
    quit
   ```
3. Choose both schemes and the template in the authentication profile of your Wi-Fi or port.
4. Save, then come back here and press “Check device”.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. Don't add “authentication event authen-server-down action authorize” for guests.
2. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
