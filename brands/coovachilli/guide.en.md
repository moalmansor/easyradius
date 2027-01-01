# connect

Checked: CoovaChilli 1.6, from the program's source code

On the machine that runs CoovaChilli.

1. Write these lines into /etc/chilli/config.
   ```
   HS_RADIUS={server_address}
   HS_RADIUS2={server_address}
   HS_RADSECRET={device_password}
   HS_COAPORT=3799
   HS_DEFINTERIMINTERVAL={interim_seconds}
   ```
2. Start it again.
   ```
   service chilli restart
   ```
3. Save, then come back here and press “Check device”.

> Two lines name the same server, because CoovaChilli doesn't start with only one.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. For guests, always leave it at “refuse”. Otherwise anybody nearby gets in without a code whenever this server restarts.
2. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
