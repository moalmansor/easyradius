# 0019 Logins to the router itself are refused

Status: **accepted by the owner on 31 December 2026** (gap G2)

**Context.** Routers can ask a RADIUS server who may open their admin page. MikroTik's manual advises servers that also hold hotspot users to accept such logins only for administrators. Our users are never router administrators.

**Decision.** Refuse them, always. The kind of request is read from `Service-Type`. "Login-User" needs care: hotspots use it too. It passes only when a device address (MAC) is in the request. Attributes that give rights on a router are never sent.

**Alternatives.** Refusing every "Login-User": breaks hotspots. A role "router administrator": makes this server the key to the whole network; may be discussed after 1.0.0. A warning in the guide only: nobody reads it.

**Consequences.** Brands whose VPN looks like a router login need an exception and a warning. Tried with FreeRADIUS 3.2.11 (three kinds of router login refused, hotspot and VPN accepted); the values real routers send are to be tested in Phase 2 and the pilot. Details: [architecture 3.22](../architecture.md#322-logins-to-the-router-itself-are-refused).
