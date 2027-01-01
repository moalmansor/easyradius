# connect

Checked: Instant On portal; not confirmed by vendor documents

In the Instant On app or portal.instant-on.hpe.com.

1. Open Networks, choose your employee network, and under Security choose “Network access control (RADIUS)”.
2. Enter this server as primary server.
   - Server IP address: `{server_address}`
   - Shared secret: `{device_password}`
   - Authentication port: `1812`
3. Turn on accounting too, with the same address and password. Without it this system can't see who is online, and “Devices at once” works less exactly.
   - Accounting port: `1813`
4. Save, then come back here and press “Check device”.

> Every access point asks by itself. Add each one here with its own address. They share one password.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. This brand has no setting for this that we know of, so you don't have to change anything. Write down here that it refuses.
2. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
