# connect

Checked: FortiOS 7, from the vendor's documents

On the FortiGate.

1. Open User & Authentication → RADIUS Servers → Create New.
   - Name: `EasyRADIUS`
   - Authentication method: `Specify → MS-CHAP-v2`
   - IP/Name: `{server_address}`
   - Secret: `{device_password}`
2. Turn on accounting in the command line (the >_ sign at the top).
   ```
   config user radius
    edit "EasyRADIUS"
     set acct-interim-interval {interim_seconds}
     config accounting-server
      edit 1
       set status enable
       set server "{server_address}"
       set secret {device_password}
      next
     end
    next
   end
   ```
3. Open User Groups → Create New, and add EasyRADIUS under “Remote Groups”. For a group per plan, write the plan's name as group name.
4. Use this group in your Wi-Fi, VPN or firewall rule.
5. Save, then come back here and press “Check device”.

# vpn

Do this if people connect with FortiClient.

1. In the settings of your VPN, choose the group you made.
2. Give people up to 30 seconds to answer.
   ```
   config system global
    set remoteauthtimeout 30
   end
   ```

# server_down

If this server can't be reached, nobody new can sign in. People who are already connected normally stay connected until their time ends.

1. This brand has no setting for this that we know of, so you don't have to change anything. Write down here that it refuses.
2. Keep one account for yourself in the router, so that you can always open its own page. Never use this server for the router's own admins.
3. Test it once: switch this server off for a minute, and try to connect with a phone that was not connected before.
