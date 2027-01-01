-- Phase 2: the rules of a login. FreeRADIUS (role er_radius) may only call these functions, never read a table.
SET LOCAL search_path = app, radius, public;

-- FreeRADIUS writes unusual characters as =27; this gives the real text back.
CREATE FUNCTION radius.plain(t text) RETURNS text LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF t IS NULL OR position('=' IN t) = 0 THEN RETURN nullif(t, ''); END IF;
  RETURN (SELECT convert_from(decode(string_agg(
            CASE WHEN m[1] ~ '^=[0-9A-F]{2}$' THEN substr(m[1], 2) ELSE encode(convert_to(m[1], 'UTF8'), 'hex') END, '' ORDER BY n), 'hex'), 'UTF8')
          FROM regexp_matches(t, '=[0-9A-F]{2}|.', 'gs') WITH ORDINALITY AS x(m, n));
EXCEPTION WHEN data_exception THEN RETURN t;  -- not valid text: keep what came
END $$;

-- Any common way to write a device address; NULL when it is not one.
CREATE FUNCTION radius.to_mac(t text) RETURNS macaddr LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
  SELECT CASE WHEN h ~ '^[0-9a-f]{12}$' AND h <> '000000000000' THEN h::macaddr END
  FROM (SELECT regexp_replace(lower(t), '[^0-9a-f]', '', 'g') h WHERE t ~* '^[0-9a-f]{2}([-:.]?[0-9a-f]{2}){5}$') x
$$;

-- No report for three intervals plus one minute: the router forgot to say goodbye.
CREATE FUNCTION radius.is_online(stopped timestamptz, updated timestamptz, interim integer) RETURNS boolean
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp
AS $$ SELECT stopped IS NULL AND updated > now() - make_interval(secs => coalesce(interim, 300) * 3 + 60) $$;

-- Is the plan open now, and until when? NULL = without end. Works in local time, so a clock change is handled.
CREATE FUNCTION app.plan_open(plan uuid, zone text, at timestamptz, OUT open boolean, OUT until timestamptz)
LANGUAGE plpgsql STABLE SET search_path = app, pg_temp AS $$
DECLARE
  moment timestamp := at AT TIME ZONE zone;
  next_end timestamp;
BEGIN
  open := NOT EXISTS (SELECT 1 FROM plan_hours WHERE plan_id = plan);
  IF open THEN RETURN; END IF;
  FOR i IN 1..15 LOOP
    SELECT max(ends) INTO next_end FROM (
      SELECT d + h.start_time AS starts,
             d + h.end_time + CASE WHEN h.end_time <= h.start_time THEN interval '1 day' ELSE interval '0' END AS ends
      FROM plan_hours h, generate_series(moment::date - 1, moment::date, interval '1 day') d
      WHERE h.plan_id = plan AND extract(isodow FROM d)::smallint = ANY (h.weekdays)) w
      WHERE w.starts <= moment AND moment < w.ends;
    EXIT WHEN next_end IS NULL;
    open := true;
    moment := next_end;
    IF i = 15 THEN RETURN; END IF;  -- open all week long
  END LOOP;
  IF open THEN until := moment AT TIME ZONE zone; END IF;
END $$;

---------------------------------------------------------------- who asks
CREATE TYPE radius.origin AS (device uuid, tenant uuid, site uuid, zone text, brand text, interim integer, test boolean);

-- `client` is the short name of the router in the FreeRADIUS files: our device id. Our own server may ask
-- in the name of any router ("Test a login"); only it knows the password of that entry.
CREATE FUNCTION radius.find_origin(client text, nas text) RETURNS radius.origin
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
DECLARE
  found radius.origin;
  test boolean := client = 'easyradius-self' AND nas LIKE 'easyradius-test:%';
  device_id text := CASE WHEN client = 'easyradius-self' THEN split_part(nas, ':', 3) ELSE client END;
BEGIN
  IF device_id ~ '^[0-9a-f-]{36}$' THEN
    SELECT d.id, d.tenant_id, d.site_id, coalesce(s.time_zone, t.time_zone), d.brand_key, d.interim_seconds, test INTO found
      FROM devices d JOIN tenants t ON t.id = d.tenant_id JOIN sites s ON s.id = d.site_id
      WHERE d.id = device_id::uuid AND d.deleted_at IS NULL AND d.enabled AND t.status = 'active'
        AND (NOT test OR d.tenant_id::text = split_part(nas, ':', 2));
  ELSIF test THEN
    SELECT NULL, t.id, NULL, t.time_zone, 'other', 300, true INTO found
      FROM tenants t WHERE t.id::text = split_part(nas, ':', 2) AND t.status = 'active';
  END IF;
  RETURN found;
END $$;

CREATE FUNCTION radius.seen(device uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = app, pg_temp AS $$
  UPDATE devices SET last_seen_at = now(), last_problem = NULL, last_problem_at = NULL
  WHERE id = device AND (last_seen_at IS NULL OR last_seen_at < now() - interval '15 seconds' OR last_problem IS NOT NULL)
$$;

-- The router spoke without the protection against forged answers and got no answer.
CREATE FUNCTION radius.older_method(client text) RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = app, pg_temp AS $$
  UPDATE devices SET last_problem = 'older_method', last_problem_at = now()
    WHERE id::text = client AND deleted_at IS NULL
      AND (last_problem IS DISTINCT FROM 'older_method' OR last_problem_at < now() - interval '5 seconds');
  SELECT 'noted'
$$;

-- A user name, or a voucher code typed with or without its dash.
CREATE FUNCTION radius.find_user(tenant uuid, typed text) RETURNS app.users
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, public, pg_temp AS $$
  SELECT u FROM users u WHERE u.tenant_id = tenant AND u.deleted_at IS NULL
    AND (u.username = typed::citext OR (u.kind = 'voucher' AND u.username = replace(replace(typed, '-', ''), ' ', '')::citext))
  ORDER BY u.username = typed::citext DESC LIMIT 1
$$;

-- Secrets that FreeRADIUS needs. The key comes with its connection and is stored nowhere in the database.
-- The first 16 bytes name the user, so a value copied to another person does not work.
CREATE FUNCTION radius.unlock(sealed bytea, owner uuid) RETURNS bytea
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $$
DECLARE opened bytea;
BEGIN
  opened := decrypt_iv(substr(sealed, 17), decode(current_setting('er.login_key', true), 'hex'), substr(sealed, 1, 16), 'aes-cbc/pad:pkcs');
  RETURN CASE WHEN substr(opened, 1, 16) = uuid_send(owner) THEN substr(opened, 17) END;
EXCEPTION WHEN OTHERS THEN RETURN NULL;
END $$;

---------------------------------------------------------------- step 1: may this name sign in at all?
CREATE FUNCTION radius.refusal(who app.users, o radius.origin, mac macaddr) RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
DECLARE
  batch voucher_batches;
  cancelled timestamptz;
BEGIN
  IF who.id IS NULL THEN RETURN 'unknown_user'; END IF;
  IF who.kind = 'voucher' THEN
    SELECT v.cancelled_at INTO cancelled FROM vouchers v WHERE v.user_id = who.id;
    IF cancelled IS NOT NULL THEN RETURN 'voucher_cancelled'; END IF;
    SELECT b.* INTO batch FROM voucher_batches b JOIN vouchers v ON v.batch_id = b.id WHERE v.user_id = who.id;
    IF who.expires_at <= now() THEN RETURN 'voucher_expired'; END IF;
    IF batch.people_per_code > 1 THEN
      IF mac IS NULL AND NOT o.test THEN RETURN 'device_address_missing'; END IF;
      IF EXISTS (SELECT 1 FROM client_devices c WHERE c.user_id = who.id AND c.mac = refusal.mac) THEN
        IF EXISTS (SELECT 1 FROM client_devices c WHERE c.user_id = who.id AND c.mac = refusal.mac AND c.expires_at <= now()) THEN
          RETURN 'voucher_expired';
        END IF;
      ELSIF batch.use_before <= now() THEN RETURN 'voucher_expired';
      ELSIF (SELECT count(*) FROM client_devices c WHERE c.user_id = who.id) >= batch.people_per_code THEN RETURN 'code_full';
      END IF;
    ELSIF who.first_login_at IS NULL AND batch.use_before <= now() THEN RETURN 'voucher_expired';
    END IF;
  END IF;
  IF who.status = 'disabled' THEN RETURN 'disabled'; END IF;
  IF who.status = 'paused' AND (who.paused_until IS NULL OR who.paused_until > now()) THEN RETURN 'paused'; END IF;
  IF who.expires_at <= now() THEN RETURN 'expired'; END IF;
  RETURN 'ok';
END $$;

-- The answer fills the "control" list of FreeRADIUS: the decision, and what the password is compared with.
CREATE FUNCTION radius.precheck(client text, nas text, login text, mac text, service text, method text)
RETURNS TABLE (id integer, username text, attribute text, value text, op text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  typed text := radius.plain(login);
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users;
  has user_credentials;
  reason text := 'ok';
  secret_name text;
  secret_value text;
BEGIN
  IF client = 'easyradius-self' AND NOT coalesce(o.test, false) THEN  -- the server tests itself
    secret_value := radius.system_login(typed);
    reason := CASE WHEN secret_value IS NULL OR method <> 'pap' THEN 'unknown_user' ELSE 'self' END;
    secret_name := 'PBKDF2-Password';
  ELSIF o.tenant IS NULL THEN
    reason := 'unknown_device';
  ELSE
    IF NOT o.test THEN PERFORM radius.seen(o.device); END IF;
    who := radius.find_user(o.tenant, typed);
    -- Somebody wants to open the page of the router itself. Hotspots also say "Login-User", but name the phone.
    IF service IN ('Administrative-User', 'NAS-Prompt-User')
       OR (service = 'Login-User' AND radius.to_mac(radius.plain(mac)) IS NULL) THEN
      reason := CASE WHEN coalesce((SELECT (b.definition #>> '{router_login,vpn_looks_like_login}')::boolean
        FROM brands b WHERE b.key = o.brand), false) AND service = 'Login-User' THEN 'ok' ELSE 'router_admin_login' END;
    END IF;
    IF reason = 'ok' THEN reason := radius.refusal(who, o, radius.to_mac(radius.plain(mac))); END IF;
    IF reason = 'ok' THEN
      IF who.kind = 'voucher' THEN
        -- CHAP hides what was typed, so compare with the form that was typed as the user name.
        secret_name := 'Cleartext-Password';
        secret_value := CASE WHEN method = 'pap' THEN who.username::text
          ELSE regexp_replace(typed, '[^A-Za-z0-9 -]', '', 'g') END;
      ELSE
        SELECT * INTO has FROM user_credentials c WHERE c.user_id = who.id;
        IF has.nt_hash_enc IS NOT NULL AND method IN ('pap', 'mschap') THEN
          secret_name := 'NT-Password';
          secret_value := '0x' || encode(radius.unlock(has.nt_hash_enc, who.id), 'hex');
        ELSIF has.pbkdf2_sha256 IS NOT NULL AND method = 'pap' THEN
          secret_name := 'PBKDF2-Password';
          secret_value := has.pbkdf2_sha256;
        ELSIF has.generated_secret_enc IS NOT NULL AND method IN ('pap', 'mschap', 'chap') THEN
          secret_name := 'Cleartext-Password';
          secret_value := convert_from(radius.unlock(has.generated_secret_enc, who.id), 'UTF8');
        END IF;
      END IF;
      IF secret_name IS NULL OR method NOT IN ('pap', 'chap', 'mschap') THEN reason := 'method_not_supported';
      ELSIF secret_value IS NULL THEN reason := 'unknown_error';
      END IF;
    END IF;
  END IF;
  RETURN QUERY VALUES (1, login, 'Tmp-String-0', reason, ':=');
  IF reason IN ('ok', 'self') THEN
    RETURN QUERY VALUES (2, login, secret_name, secret_value, ':='),
                        (3, login, 'Tmp-String-2', coalesce(who.kind, 'self'), ':=');
  END IF;
END $$;

---------------------------------------------------------------- step 2: the password was right
CREATE FUNCTION radius.log_login(o radius.origin, who uuid, login text, mac text, method text, reason text, detail text)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = radius, pg_temp AS $$
  INSERT INTO radius.login_events (tenant_id, site_id, device_id, user_id, username, mac, method, accepted, reason_code, technical_detail, source)
  VALUES (o.tenant, o.site, o.device, who, left(login, 253), coalesce(radius.to_mac(mac)::text, left(mac, 64)), method,
          reason = 'ok', reason, left(detail, 500), CASE WHEN o.test THEN 'test' ELSE 'radius' END)
$$;

CREATE FUNCTION radius.decide(who app.users, o radius.origin, address macaddr, OUT reason text, OUT until timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  plan plans;
  own user_overrides;
  batch voucher_batches;
  hours record;
  most integer;
  lasts bigint;
  starts text;
  new_end timestamptz;
  device_end timestamptz;
BEGIN
  SELECT * INTO plan FROM plans p WHERE p.id = who.plan_id;
  SELECT * INTO own FROM user_overrides x WHERE x.user_id = who.id;
  SELECT b.* INTO batch FROM voucher_batches b JOIN vouchers v ON v.batch_id = b.id WHERE v.user_id = who.id;
  reason := radius.refusal(who, o, address);  -- again: another device may have been faster
  IF reason <> 'ok' THEN RETURN; END IF;

  SELECT * INTO hours FROM app.plan_open(plan.id, o.zone, now());
  IF NOT hours.open THEN reason := 'outside_hours'; RETURN; END IF;
  until := hours.until;

  -- A shared code: each device is one person, so its limit is people, not devices.
  most := CASE WHEN coalesce(batch.people_per_code, 1) > 1 OR 'devices' = ANY (own.unlimited) THEN NULL
               ELSE coalesce(own.max_devices, plan.max_devices) END;
  IF most IS NOT NULL AND most <= (
    SELECT count(*) FROM (
      SELECT coalesce(a.callingstationid, a.acctuniqueid) AS which FROM radius.radacct a LEFT JOIN devices d ON d.id = a.device_id
        WHERE a.user_id = who.id AND a.tenant_id = who.tenant_id AND a.acctstoptime IS NULL
          AND radius.is_online(a.acctstoptime, a.acctupdatetime, d.interim_seconds)
      UNION  -- accepted a moment ago, but the router has not reported the connection yet
      SELECT e.mac FROM radius.login_events e WHERE e.user_id = who.id AND e.accepted AND e.source = 'radius'
          AND e.mac IS NOT NULL AND e.at > now() - interval '20 seconds'
          AND NOT EXISTS (SELECT 1 FROM radius.radacct a WHERE a.user_id = who.id AND a.callingstationid = e.mac
                            AND a.acctupdatetime >= e.at)) busy
    WHERE busy.which IS DISTINCT FROM address::text)
  THEN reason := 'too_many_devices'; RETURN; END IF;

  lasts := CASE WHEN batch.id IS NULL THEN plan.valid_for_seconds ELSE batch.valid_for_seconds END;
  starts := CASE WHEN batch.id IS NULL THEN plan.valid_from ELSE batch.valid_from END;
  IF starts = 'first_login' THEN new_end := now() + make_interval(secs => lasts); END IF;
  IF coalesce(batch.people_per_code, 1) > 1 THEN
    SELECT c.expires_at INTO device_end FROM client_devices c WHERE c.user_id = who.id AND c.mac = address;
    device_end := CASE WHEN FOUND THEN device_end ELSE new_end END;
    until := least(until, device_end, who.expires_at);
  ELSE
    IF who.first_login_at IS NOT NULL THEN new_end := NULL; END IF;
    until := least(until, who.expires_at, new_end);
  END IF;
  IF o.test THEN RETURN; END IF;  -- a test must not start a voucher

  UPDATE users u SET last_login_at = now(), first_login_at = coalesce(u.first_login_at, now()),
      expires_at = CASE WHEN coalesce(batch.people_per_code, 1) > 1 THEN u.expires_at ELSE least(u.expires_at, new_end) END
    WHERE u.id = who.id;
  IF address IS NOT NULL THEN
    INSERT INTO client_devices (tenant_id, user_id, mac, expires_at) VALUES (who.tenant_id, who.id, address, device_end)
      ON CONFLICT (user_id, mac) DO UPDATE SET last_seen_at = now();
  END IF;
END $$;

-- The answer fills the "reply" list. Tmp-String-0 says "ok" or why not; it never leaves the server.
CREATE FUNCTION radius.authorize(client text, nas text, login text, mac text, method text)
RETURNS TABLE (id integer, username text, attribute text, value text, op text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users := radius.find_user(o.tenant, radius.plain(login));
  decided record;
BEGIN
  IF who.id IS NOT NULL AND NOT o.test THEN  -- one at a time per user, so that two devices can't slip in together
    SELECT u.* INTO who FROM users u WHERE u.id = who.id FOR UPDATE;
  END IF;
  SELECT * INTO decided FROM radius.decide(who, o, radius.to_mac(radius.plain(mac)));
  RETURN QUERY VALUES (0, login, 'Tmp-String-0', decided.reason, ':=');
  IF decided.reason <> 'ok' THEN RETURN; END IF;
  PERFORM radius.log_login(o, who.id, radius.plain(login), radius.plain(mac), method, 'ok', NULL);
  IF EXISTS (SELECT 1 FROM user_overrides x WHERE x.user_id = who.id) THEN
    RETURN QUERY SELECT i.position + 10, login, i.attribute, i.value, i.op FROM user_reply_items i
      WHERE i.user_id = who.id AND i.brand_key = o.brand ORDER BY i.position;
  ELSE
    RETURN QUERY SELECT i.position + 10, login, i.attribute, i.value, i.op FROM plan_reply_items i
      WHERE i.plan_id = who.plan_id AND i.brand_key = o.brand ORDER BY i.position;
  END IF;
  IF decided.until IS NOT NULL THEN
    RETURN QUERY VALUES (1, login, 'Session-Timeout',
      least(greatest(ceil(extract(epoch FROM decided.until - now())), 1), 2147483647)::bigint::text, ':=');
  END IF;
  RETURN QUERY VALUES (2, login, 'Acct-Interim-Interval', o.interim::text, ':='),
                      (3, login, 'Class', 'er:' || who.id, ':=');
END $$;

-- Every refusal is written down with its reason.
CREATE FUNCTION radius.refused(client text, nas text, login text, mac text, method text, reason text, detail text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users;
BEGIN
  IF o.tenant IS NULL THEN RETURN reason; END IF;
  who := radius.find_user(o.tenant, radius.plain(login));
  PERFORM radius.log_login(o, who.id, radius.plain(login), radius.plain(mac), method, reason, radius.plain(detail));
  IF reason = 'router_admin_login' AND 3 <= (SELECT count(*) FROM radius.login_events e
       WHERE e.device_id = o.device AND e.reason_code = reason AND e.at > now() - interval '1 hour') THEN
    INSERT INTO alerts (tenant_id, alert_key, subject, severity, detail)
      SELECT o.tenant, reason, o.device::text, 'warning', jsonb_build_object('device_id', o.device, 'name', d.name, 'username', radius.plain(login))
      FROM devices d WHERE d.id = o.device
      ON CONFLICT DO NOTHING;
  END IF;
  RETURN reason;
END $$;

---------------------------------------------------------------- reports of the routers about connections
CREATE FUNCTION radius.account(client text, nas inet, kind text, session text, unique_id text, login text, mac text, class text,
  port_type text, called text, framed text, seconds bigint, bytes_in bigint, bytes_out bigint, cause text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, NULL);
  address macaddr := radius.to_mac(radius.plain(mac));
  phone_ip inet;
  owner uuid;
  ended timestamptz := CASE WHEN kind = 'Stop' THEN now() END;
BEGIN
  IF o.device IS NULL THEN RETURN 'ignored'; END IF;
  PERFORM radius.seen(o.device);
  UPDATE devices SET last_accounting_at = now()
    WHERE id = o.device AND (last_accounting_at IS NULL OR last_accounting_at < now() - interval '15 seconds');
  IF kind IN ('Accounting-On', 'Accounting-Off') THEN  -- the router restarts: nobody is connected any more
    UPDATE radacct SET acctstoptime = now(), acctterminatecause = 'NAS-Reboot' WHERE device_id = o.device AND acctstoptime IS NULL;
    RETURN 'ok';
  END IF;
  IF kind NOT IN ('Start', 'Interim-Update', 'Stop') OR coalesce(session, '') = '' THEN RETURN 'ignored'; END IF;
  -- The router sends back the "Class" of our answer: 0x + "er:" + user id. Otherwise the name decides.
  IF class ~* '^0x65723a([0-9a-f]{2}){36}$' THEN
    SELECT u.id INTO owner FROM users u WHERE u.tenant_id = o.tenant
      AND u.id::text = convert_from(decode(substr(class, 9), 'hex'), 'UTF8');
  END IF;
  -- As steps of their own: the planner works out '' ::inet before it looks at a CASE around it.
  IF pg_input_is_valid(framed, 'inet') THEN phone_ip := framed::inet; END IF;
  owner := coalesce(owner, (radius.find_user(o.tenant, radius.plain(login))).id);
  INSERT INTO radacct AS a (acctsessionid, acctuniqueid, username, nasipaddress, nasporttype, acctstarttime, acctupdatetime, acctstoptime,
      acctsessiontime, acctinputoctets, acctoutputoctets, calledstationid, callingstationid, acctterminatecause, framedipaddress,
      tenant_id, site_id, device_id, user_id)
    VALUES (radius.plain(session), unique_id, radius.plain(login), nas, nullif(port_type, ''), now() - make_interval(secs => coalesce(seconds, 0)),
      now(), ended, coalesce(seconds, 0), coalesce(bytes_in, 0), coalesce(bytes_out, 0), radius.plain(called),
      coalesce(address::text, radius.plain(mac)), CASE WHEN ended IS NOT NULL THEN nullif(cause, '') END,
      phone_ip, o.tenant, o.site, o.device, owner)
    ON CONFLICT (acctuniqueid) DO UPDATE SET
      acctupdatetime = now(), acctstoptime = CASE WHEN kind = 'Stop' THEN coalesce(a.acctstoptime, now()) WHEN kind = 'Start' THEN a.acctstoptime END,
      acctsessiontime = greatest(a.acctsessiontime, excluded.acctsessiontime),
      acctinputoctets = greatest(a.acctinputoctets, excluded.acctinputoctets),
      acctoutputoctets = greatest(a.acctoutputoctets, excluded.acctoutputoctets),
      acctterminatecause = excluded.acctterminatecause,
      framedipaddress = coalesce(excluded.framedipaddress, a.framedipaddress),
      callingstationid = coalesce(excluded.callingstationid, a.callingstationid),
      user_id = coalesce(a.user_id, excluded.user_id);
  RETURN 'ok';
END $$;

-- An address that is not in the list tried to talk to us. FreeRADIUS lets at most one new address per second through.
CREATE FUNCTION radius.unknown_device(source text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, pg_temp AS $$
BEGIN
  IF NOT pg_input_is_valid(source, 'inet') THEN RETURN 'ignored'; END IF;
  IF EXISTS (SELECT 1 FROM devices WHERE address = source::inet AND deleted_at IS NULL) THEN
    RETURN 'ignored';
  END IF;
  INSERT INTO unknown_devices AS u (address) VALUES (source::inet)
    ON CONFLICT (address) DO UPDATE SET last_seen_at = now(), attempts = u.attempts + 1;
  DELETE FROM unknown_devices WHERE address IN (SELECT address FROM unknown_devices ORDER BY last_seen_at DESC OFFSET 1000);
  RETURN 'noted';
END $$;

---------------------------------------------------------------- rights
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app, radius FROM PUBLIC;
GRANT EXECUTE ON FUNCTION radius.system_login(text), radius.precheck(text, text, text, text, text, text),
  radius.authorize(text, text, text, text, text), radius.refused(text, text, text, text, text, text, text),
  radius.account(text, inet, text, text, text, text, text, text, text, text, text, bigint, bigint, bigint, text),
  radius.unknown_device(text), radius.older_method(text) TO er_radius;
GRANT EXECUTE ON FUNCTION app.ensure_partitions(integer), app.is_system(), app.current_tenant(),
  radius.is_online(timestamptz, timestamptz, integer), app.plan_open(uuid, text, timestamptz) TO er_app;
