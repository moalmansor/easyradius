# connect

Checked: OpenWrt 24.10, from the project's documents

In the OpenWrt page (LuCI).

1. The small version of the Wi-Fi program can't do company logins. Replace it in the command line.
   ```
   opkg update && opkg remove wpad-basic-mbedtls && opkg install wpad-mbedtls
   ```
2. Open Network → Wireless → Edit → Wireless Security, and choose WPA2-EAP or WPA3-EAP.
3. Enter this server twice: for logins and for accounting.
   - RADIUS Authentication Server: `{server_address}`
   - RADIUS Authentication Port: `1812`
   - RADIUS Authentication Secret: `{device_password}`
   - RADIUS Accounting Server: `{server_address}`
   - RADIUS Accounting Port: `1813`
   - RADIUS Accounting Secret: `{device_password}`
4. Save, then come back here and press “Check device”.

> The newest versions use the command apk instead of opkg.

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. This brand has no setting for this that we know of, so you don't have to change anything. Write down here that it refuses.
2. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
