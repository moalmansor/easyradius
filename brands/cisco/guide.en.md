# connect

Checked: IOS XE 17, from the vendor's documents

For a Catalyst 9800 controller or a Catalyst switch. Sign in to its command line and paste the lines.

1. Tell the device where this server is.
   ```
   configure terminal
   aaa new-model
   radius server EASYRADIUS
    address ipv4 {server_address} auth-port 1812 acct-port 1813
    key {device_password}
    exit
   aaa group server radius EASYRADIUS-GROUP
    server name EASYRADIUS
    exit
   ```
2. Use it for people, and report every few minutes.
   ```
   aaa authentication dot1x EASYRADIUS group EASYRADIUS-GROUP
   aaa authorization network EASYRADIUS group EASYRADIUS-GROUP
   aaa accounting identity EASYRADIUS start-stop group EASYRADIUS-GROUP
   aaa accounting update newinfo periodic {interim_minutes}
   end
   write memory
   ```
3. On a Wi-Fi controller, open Configuration → Tags & Profiles → Policy → your policy → Advanced, and turn on “Allow AAA Override”.
4. Save, then come back here and press “Check device”.

> Never add this server to “aaa authentication login”. That list decides who may open the device itself.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. On switches, don't add “authentication event server dead action authorize” to the ports of guests.
2. For staff computers you can choose that line with a limited network, so that they keep working.
3. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
4. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
