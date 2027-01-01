-- Phase 3: periods, allowances, special days, the counting of usage, and what follows when a limit is reached.
SET LOCAL search_path = app, radius, public;

---------------------------------------------------------------- periods
-- The period around a moment, in local time. Clock changes and short months are handled: "31" means the last day.
CREATE FUNCTION app.period(kind text, reset_day integer, reset_weekday integer, reset_hour integer, zone text, at timestamptz,
  OUT starts timestamptz, OUT ends timestamptz)
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  today date := (at AT TIME ZONE zone)::date;
  candidate timestamptz;
BEGIN
  IF kind IS NULL THEN RETURN; END IF;
  IF kind = 'total' THEN starts := '-infinity'; RETURN; END IF;
  -- From earlier to later resets around today; the last one that is not in the future starts the period.
  FOR candidate IN
    SELECT (d + make_interval(hours => reset_hour)) AT TIME ZONE zone AS moment FROM (
      SELECT today + n AS d FROM generate_series(-1, 2) n WHERE kind = 'day'
      UNION ALL SELECT today - extract(isodow FROM today)::integer + reset_weekday + n * 7 FROM generate_series(-1, 2) n WHERE kind = 'week'
      UNION ALL SELECT least(m + reset_day - 1, (m + interval '1 month')::date - 1)
        FROM (SELECT (date_trunc('month', today::timestamp) + make_interval(months => n))::date AS m FROM generate_series(-1, 2) n) x WHERE kind = 'month') days
    ORDER BY moment LOOP
    IF candidate <= at THEN starts := candidate; ELSE ends := candidate; RETURN; END IF;
  END LOOP;
END $$;

---------------------------------------------------------------- allowed hours and special days
CREATE FUNCTION app.special_day(plan uuid, site uuid, day date) RETURNS app.calendar_exceptions
LANGUAGE sql STABLE SET search_path = app, pg_temp AS $$
  SELECT e FROM calendar_exceptions e
    WHERE e.tenant_id = (SELECT p.tenant_id FROM plans p WHERE p.id = special_day.plan)
      AND special_day.day BETWEEN e.first_day AND e.last_day
      AND (e.plan_id IS NULL OR e.plan_id = special_day.plan) AND (e.site_id IS NULL OR e.site_id = special_day.site)
    ORDER BY e.plan_id IS NOT NULL DESC, e.site_id IS NOT NULL DESC, e.last_day - e.first_day, e.id DESC LIMIT 1
$$;

-- Is the plan open now, and until when? NULL = without end. Hours that cross midnight belong to the day they begin.
DROP FUNCTION app.plan_open(uuid, text, timestamptz);
CREATE FUNCTION app.plan_open(plan uuid, site uuid, zone text, at timestamptz, OUT open boolean, OUT until timestamptz, OUT closed_day text)
LANGUAGE plpgsql STABLE SET search_path = app, pg_temp AS $$
DECLARE
  moment timestamp := at AT TIME ZONE zone;
  next_end timestamp;
  special calendar_exceptions;
BEGIN
  open := NOT EXISTS (SELECT 1 FROM plan_hours h WHERE h.plan_id = plan);
  IF open THEN RETURN; END IF;
  FOR i IN 1..15 LOOP
    SELECT max(w.ends) INTO next_end FROM (
      SELECT d.day + h.start_time AS starts,
             d.day + h.end_time + CASE WHEN h.end_time <= h.start_time THEN interval '1 day' ELSE interval '0' END AS ends
      FROM (VALUES (moment::date - 1), (moment::date)) d(day)
      CROSS JOIN LATERAL app.special_day(plan, site, d.day) e
      CROSS JOIN LATERAL (
        SELECT p.start_time, p.end_time FROM plan_hours p
          WHERE e.id IS NULL AND p.plan_id = plan AND extract(isodow FROM d.day)::smallint = ANY (p.weekdays)
        UNION ALL SELECT e.start_time, e.end_time WHERE e.kind = 'other_hours') h) w
      WHERE w.starts <= moment AND moment < w.ends;
    EXIT WHEN next_end IS NULL;
    open := true;
    moment := next_end;
    IF i = 15 THEN RETURN; END IF;  -- open all week long
  END LOOP;
  IF open THEN until := moment AT TIME ZONE zone; RETURN; END IF;
  special := app.special_day(plan, site, moment::date);
  IF special.kind = 'closed' THEN closed_day := special.name; END IF;
END $$;

---------------------------------------------------------------- allowances
-- Whose usage counts? With a voucher code for many people, each phone is one person.
CREATE FUNCTION radius.phone_of(who uuid, mac macaddr) RETURNS uuid
LANGUAGE sql STABLE SET search_path = app, pg_temp AS $$
  SELECT c.id FROM client_devices c JOIN vouchers v ON v.user_id = c.user_id JOIN voucher_batches b ON b.id = v.batch_id
    WHERE c.user_id = who AND c.mac = phone_of.mac AND b.people_per_code > 1
$$;

-- state: ok, data (used up) or time (used up). Empty limits mean: unlimited.
CREATE TYPE radius.allowance AS (
  data_limit bigint, data_used bigint, data_period text, data_starts timestamptz, data_ends timestamptz,
  time_limit bigint, time_used bigint, time_period text, time_starts timestamptz, time_ends timestamptz,
  plan_data bigint, plan_time bigint, on_limit text, state text
);

CREATE FUNCTION radius.allowance(who uuid, phone uuid, at timestamptz DEFAULT now()) RETURNS radius.allowance
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
DECLARE
  a radius.allowance;
  plan plans;
  own user_overrides;
  zone text;
  subject uuid := coalesce(phone, who);
BEGIN
  SELECT p.* INTO plan FROM plans p JOIN users u ON u.plan_id = p.id WHERE u.id = who;
  SELECT x.* INTO own FROM user_overrides x WHERE x.user_id = who;
  SELECT t.time_zone INTO zone FROM tenants t JOIN users u ON u.tenant_id = t.id WHERE u.id = who;
  a.on_limit := coalesce(plan.on_limit, 'block');
  a.state := 'ok';
  IF NOT 'data' = ANY (coalesce(own.unlimited, '{}')) THEN a.plan_data := coalesce(own.data_limit_bytes, plan.data_limit_bytes); END IF;
  IF NOT 'time' = ANY (coalesce(own.unlimited, '{}')) THEN a.plan_time := coalesce(own.time_limit_seconds, plan.time_limit_seconds); END IF;
  -- A personal limit in a plan without one counts per month.
  a.data_period := coalesce(plan.data_period, 'month');
  a.time_period := coalesce(plan.time_period, 'month');
  SELECT p.starts, p.ends INTO a.data_starts, a.data_ends
    FROM app.period(a.data_period, coalesce(plan.reset_day, 1), coalesce(plan.reset_weekday, 1), coalesce(plan.reset_hour, 0), zone, at) p;
  SELECT p.starts, p.ends INTO a.time_starts, a.time_ends
    FROM app.period(a.time_period, coalesce(plan.reset_day, 1), coalesce(plan.reset_weekday, 1), coalesce(plan.reset_hour, 0), zone, at) p;
  IF a.data_period = 'total' THEN
    SELECT t.bytes_total INTO a.data_used FROM usage_totals t WHERE t.subject_id = subject;
  ELSE
    SELECT sum(h.bytes_in + h.bytes_out) INTO a.data_used FROM usage_hourly h
      WHERE h.subject_id = subject AND h.hour_start >= a.data_starts AND h.hour_start < a.data_ends;
  END IF;
  IF a.time_period = 'total' THEN
    SELECT t.seconds_total INTO a.time_used FROM usage_totals t WHERE t.subject_id = subject;
  ELSE
    SELECT sum(h.seconds) INTO a.time_used FROM usage_hourly h
      WHERE h.subject_id = subject AND h.hour_start >= a.time_starts AND h.hour_start < a.time_ends;
  END IF;
  SELECT greatest(coalesce(a.data_used, 0) - coalesce(sum(j.amount) FILTER (WHERE j.kind = 'reset_data' AND j.period_start = a.data_starts), 0), 0),
         greatest(coalesce(a.time_used, 0) - coalesce(sum(j.amount) FILTER (WHERE j.kind = 'reset_time' AND j.period_start = a.time_starts), 0), 0),
         a.plan_data + coalesce(sum(j.amount) FILTER (WHERE j.kind = 'extra_data' AND j.period_start = a.data_starts), 0),
         a.plan_time + coalesce(sum(j.amount) FILTER (WHERE j.kind = 'extra_time' AND j.period_start = a.time_starts), 0)
    INTO a.data_used, a.time_used, a.data_limit, a.time_limit
    FROM allowance_adjustments j WHERE j.user_id = who AND phone IS NULL;
  a.state := CASE WHEN a.data_used >= a.data_limit THEN 'data' WHEN a.time_used >= a.time_limit THEN 'time' ELSE 'ok' END;
  RETURN a;
END $$;

-- Seconds that a connection may last. When the next period starts sooner, its time counts as well.
CREATE FUNCTION radius.time_left(a radius.allowance) RETURNS bigint
LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp AS $$
  SELECT CASE WHEN a.time_limit - a.time_used >= extract(epoch FROM a.time_ends - now())
    THEN ceil(extract(epoch FROM a.time_ends - now()))::bigint + a.plan_time ELSE a.time_limit - a.time_used END
$$;

-- Changes the one-time allowance of a new plan: what was used before does not count.
CREATE FUNCTION app.new_plan_starts_empty() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
BEGIN
  DELETE FROM allowance_adjustments WHERE user_id = NEW.id AND period_start = '-infinity';
  INSERT INTO allowance_adjustments (user_id, kind, amount, period_start)
    SELECT NEW.id, v.kind, v.amount, '-infinity' FROM usage_totals t,
      LATERAL (VALUES ('reset_data', t.bytes_total), ('reset_time', t.seconds_total)) v(kind, amount)
      WHERE t.subject_id = NEW.id AND v.amount > 0;
  RETURN NULL;
END $$;
CREATE TRIGGER new_plan_starts_empty AFTER UPDATE OF plan_id ON users
  FOR EACH ROW WHEN (OLD.plan_id IS DISTINCT FROM NEW.plan_id) EXECUTE FUNCTION app.new_plan_starts_empty();

---------------------------------------------------------------- sign-in
-- For rlm_sqlcounter: how much is used. Its limit comes from precheck.
CREATE FUNCTION radius.counter(client text, nas text, login text, mac text, what text) RETURNS bigint
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users := radius.find_user(o.tenant, radius.plain(login));
  a radius.allowance := radius.allowance(who.id, radius.phone_of(who.id, radius.to_mac(radius.plain(mac))));
BEGIN
  RETURN CASE what WHEN 'data' THEN a.data_used ELSE a.time_used END;
END $$;

ALTER FUNCTION radius.precheck(text, text, text, text, text, text) RENAME TO precheck_password;
REVOKE ALL ON FUNCTION radius.precheck_password(text, text, text, text, text, text) FROM er_radius;
CREATE FUNCTION radius.precheck(client text, nas text, login text, mac text, service text, method text)
RETURNS TABLE (id integer, username text, attribute text, value text, op text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin;
  who app.users;
  a radius.allowance;
  fine boolean := false;
BEGIN
  FOR id, username, attribute, value, op IN SELECT * FROM radius.precheck_password(client, nas, login, mac, service, method) LOOP
    fine := fine OR (attribute = 'Tmp-String-0' AND value = 'ok');
    RETURN NEXT;
  END LOOP;
  IF NOT fine THEN RETURN; END IF;
  o := radius.find_origin(client, radius.plain(nas));
  who := radius.find_user(o.tenant, radius.plain(login));
  a := radius.allowance(who.id, radius.phone_of(who.id, radius.to_mac(radius.plain(mac))));
  IF a.on_limit <> 'block' THEN RETURN; END IF;  -- "slow down" never refuses anybody
  IF a.data_limit IS NOT NULL THEN
    RETURN QUERY VALUES (4, login, 'ER-Data-Limit', a.data_limit::text, ':='),
                        (5, login, 'Tmp-String-4', 'data_used_up_' || a.data_period, ':=');
  END IF;
  IF a.time_limit IS NOT NULL THEN
    RETURN QUERY VALUES (6, login, 'ER-Time-Limit', (a.time_used + radius.time_left(a))::text, ':='),
                        (7, login, 'Tmp-String-5', 'time_used_up_' || a.time_period, ':=');
  END IF;
END $$;

DROP FUNCTION radius.authorize(text, text, text, text, text);
DROP FUNCTION radius.decide(app.users, radius.origin, macaddr);
CREATE FUNCTION radius.decide(who app.users, o radius.origin, address macaddr, OUT reason text, OUT until timestamptz,
  OUT slow boolean, OUT data_left bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  plan plans;
  own user_overrides;
  batch voucher_batches;
  hours record;
  a radius.allowance;
  most integer;
  lasts bigint;
  starts text;
  new_end timestamptz;
  device_end timestamptz;
BEGIN
  SELECT * INTO plan FROM plans p WHERE p.id = who.plan_id;
  SELECT * INTO own FROM user_overrides x WHERE x.user_id = who.id;
  SELECT b.* INTO batch FROM voucher_batches b JOIN vouchers v ON v.batch_id = b.id WHERE v.user_id = who.id;
  slow := false;
  reason := radius.refusal(who, o, address);  -- again: another device may have been faster
  IF reason <> 'ok' THEN RETURN; END IF;

  SELECT * INTO hours FROM app.plan_open(plan.id, o.site, o.zone, now());
  IF NOT hours.open THEN reason := CASE WHEN hours.closed_day IS NULL THEN 'outside_hours' ELSE 'closed_day' END; RETURN; END IF;
  until := hours.until;

  a := radius.allowance(who.id, radius.phone_of(who.id, address));
  IF a.on_limit = 'slow' THEN slow := a.state <> 'ok';
  ELSIF a.state = 'data' THEN reason := 'data_used_up_' || a.data_period; RETURN;
  ELSIF a.state = 'time' THEN reason := 'time_used_up_' || a.time_period; RETURN;
  ELSE
    data_left := a.data_limit - a.data_used;
    until := least(until, now() + make_interval(secs => radius.time_left(a)));
  END IF;

  -- A shared code: each device is one person, so its limit is people, not devices.
  most := CASE WHEN coalesce(batch.people_per_code, 1) > 1 OR 'devices' = ANY (own.unlimited) THEN NULL
               ELSE coalesce(own.max_devices, plan.max_devices) END;
  IF most IS NOT NULL AND most <= (
    SELECT count(*) FROM (
      SELECT coalesce(s.callingstationid, s.acctuniqueid) AS which FROM radius.radacct s LEFT JOIN devices d ON d.id = s.device_id
        WHERE s.user_id = who.id AND s.tenant_id = who.tenant_id AND s.acctstoptime IS NULL
          AND radius.is_online(s.acctstoptime, s.acctupdatetime, d.interim_seconds)
      UNION  -- accepted a moment ago, but the router has not reported the connection yet
      SELECT e.mac FROM radius.login_events e WHERE e.user_id = who.id AND e.accepted AND e.source = 'radius'
          AND e.mac IS NOT NULL AND e.at > now() - interval '20 seconds'
          AND NOT EXISTS (SELECT 1 FROM radius.radacct s WHERE s.user_id = who.id AND s.callingstationid = e.mac
                            AND s.acctupdatetime >= e.at)) busy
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

-- {data_left}, {data_left % 4294967296} or {data_left // 4294967296}, as the brand file wrote it.
CREATE FUNCTION radius.fill_in(template text, data_left bigint) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
  SELECT CASE m[1] WHEN '%' THEN data_left % m[2]::bigint WHEN '//' THEN data_left / m[2]::bigint ELSE data_left END::text
  FROM (SELECT regexp_match(template, '^\{data_left(?: (%|//) ([1-9]\d{0,17}))?\}$') m) x WHERE m IS NOT NULL
$$;

-- The answer fills the "reply" list. Tmp-String-0 says "ok" or why not; it never leaves the server.
CREATE FUNCTION radius.authorize(client text, nas text, login text, mac text, method text)
RETURNS TABLE (id integer, username text, attribute text, value text, op text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users := radius.find_user(o.tenant, radius.plain(login));
  decided record;
  speed text;
BEGIN
  IF who.id IS NOT NULL AND NOT o.test THEN  -- one at a time per user, so that two devices can't slip in together
    SELECT u.* INTO who FROM users u WHERE u.id = who.id FOR UPDATE;
  END IF;
  SELECT * INTO decided FROM radius.decide(who, o, radius.to_mac(radius.plain(mac)));
  RETURN QUERY VALUES (0, login, 'Tmp-String-0', decided.reason, ':=');
  IF decided.reason <> 'ok' THEN RETURN; END IF;
  PERFORM radius.log_login(o, who.id, radius.plain(login), radius.plain(mac), method, 'ok', NULL);
  speed := CASE WHEN decided.slow THEN 'slow' ELSE 'normal' END;
  IF EXISTS (SELECT 1 FROM user_overrides x WHERE x.user_id = who.id) THEN
    RETURN QUERY SELECT i.position + 10, login, i.attribute, i.value, i.op FROM user_reply_items i
      WHERE i.user_id = who.id AND i.profile = o.profile AND i.part = speed ORDER BY i.position;
  ELSE
    RETURN QUERY SELECT i.position + 10, login, i.attribute, i.value, i.op FROM plan_reply_items i
      WHERE i.plan_id = who.plan_id AND i.profile = o.profile AND i.part = speed ORDER BY i.position;
  END IF;
  IF decided.data_left IS NOT NULL THEN
    RETURN QUERY SELECT 50 + x.n::integer, login, x.item ->> 'attribute', radius.fill_in(x.item ->> 'value', decided.data_left), ':='
      FROM brand_profiles p, jsonb_array_elements(p.data_limit) WITH ORDINALITY x(item, n) WHERE p.key = o.profile
        AND decided.data_left <= coalesce((x.item ->> 'max')::bigint, decided.data_left);
  END IF;
  IF decided.until IS NOT NULL THEN
    RETURN QUERY VALUES (1, login, 'Session-Timeout',
      least(greatest(ceil(extract(epoch FROM decided.until - now())), 1), 2147483647)::bigint::text, ':=');
  END IF;
  RETURN QUERY VALUES (2, login, 'Acct-Interim-Interval', o.interim::text, ':='),
                      (3, login, 'Class', 'er:' || who.id || CASE WHEN decided.slow THEN ':slow' ELSE '' END, ':=');
END $$;

-- Every refusal is written down with its reason. A closed day also with its name.
CREATE OR REPLACE FUNCTION radius.refused(client text, nas text, login text, mac text, method text, reason text, detail text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, radius.plain(nas));
  who app.users;
  more text := radius.plain(detail);
BEGIN
  IF o.tenant IS NULL THEN RETURN reason; END IF;
  who := radius.find_user(o.tenant, radius.plain(login));
  IF reason = 'closed_day' THEN SELECT h.closed_day INTO more FROM app.plan_open(who.plan_id, o.site, o.zone, now()) h; END IF;
  PERFORM radius.log_login(o, who.id, radius.plain(login), radius.plain(mac), method, reason, more);
  IF reason = 'router_admin_login' AND 3 <= (SELECT count(*) FROM radius.login_events e
       WHERE e.device_id = o.device AND e.reason_code = reason AND e.at > now() - interval '1 hour') THEN
    INSERT INTO alerts (tenant_id, alert_key, subject, severity, detail)
      SELECT o.tenant, reason, o.device::text, 'warning', jsonb_build_object('device_id', o.device, 'name', d.name, 'username', radius.plain(login))
      FROM devices d WHERE d.id = o.device
      ON CONFLICT DO NOTHING;
  END IF;
  RETURN reason;
END $$;

---------------------------------------------------------------- commands to routers
-- Asks for a command and wakes the worker. Not again within 5 minutes; a router that can't end connections is left alone.
CREATE FUNCTION radius.command(session bigint, wanted text, why text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, jobs, pg_temp AS $$
DECLARE
  s record;
  made uuid;
BEGIN
  SELECT a.tenant_id, a.device_id, p.can_disconnect, p.can_change_speed INTO s
    FROM radacct a JOIN devices d ON d.id = a.device_id JOIN brand_profiles p ON p.key = d.profile
    WHERE a.radacctid = session AND d.deleted_at IS NULL AND d.enabled;
  IF NOT FOUND THEN RETURN NULL; END IF;
  IF wanted = 'change_speed' AND NOT s.can_change_speed THEN wanted := 'disconnect'; END IF;  -- the new speed starts at the next sign-in
  IF wanted = 'disconnect' AND NOT s.can_disconnect THEN RETURN NULL; END IF;
  IF EXISTS (SELECT 1 FROM device_commands c WHERE c.radacctid = session AND c.cause = why
               AND c.created_at > now() - interval '5 minutes'
               AND NOT (why = 'changed' AND c.status = 'done')) THEN RETURN NULL; END IF;
  INSERT INTO device_commands (tenant_id, device_id, radacctid, kind, cause) VALUES (s.tenant_id, s.device_id, session, wanted, why)
    RETURNING id INTO made;
  PERFORM jobs.procrastinate_defer_jobs_v2(ARRAY[ROW('commands', 'send_command', 0, NULL, NULL,
    jsonb_build_object('command_id', made), NULL, NULL)::jobs.procrastinate_job_to_defer_v2]);
  RETURN made;
END $$;

-- The speed that somebody should have now. The same rules as access.speeds and access.slow_speeds.
CREATE FUNCTION radius.speed_of(who uuid, mode text, OUT down integer, OUT up integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, pg_temp AS $$
  SELECT CASE WHEN mode = 'slow' THEN least(p.slow_down_kbps, n.down) ELSE n.down END,
         CASE WHEN mode = 'slow' THEN least(p.slow_up_kbps, n.up) ELSE n.up END
    FROM users u LEFT JOIN plans p ON p.id = u.plan_id LEFT JOIN user_overrides x ON x.user_id = u.id,
      LATERAL (SELECT 'speed' = ANY (coalesce(x.unlimited, '{}')) AS free) f,
      LATERAL (SELECT CASE WHEN NOT f.free THEN coalesce(x.down_kbps, p.down_kbps) END AS down,
                      CASE WHEN NOT f.free THEN coalesce(x.up_kbps, p.up_kbps) END AS up) n
    WHERE u.id = who
$$;

-- The router took the new speed (or refused it for good: then it is not asked again).
CREATE FUNCTION radius.speed_changed(session bigint, mode text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = radius, pg_temp AS $$
  UPDATE radacct r SET speed_mode = mode, told_down_kbps = n.down, told_up_kbps = n.up
    FROM radacct s LEFT JOIN LATERAL radius.speed_of(s.user_id, mode) n ON true WHERE s.radacctid = session AND r.radacctid = s.radacctid
$$;

-- Brings the open connections of one person in line with what is left of the allowance.
CREATE FUNCTION radius.enforce(who uuid, phone uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
DECLARE
  a radius.allowance := radius.allowance(who, phone);
  s record;
BEGIN
  FOR s IN SELECT r.radacctid, r.speed_mode FROM radacct r LEFT JOIN devices d ON d.id = r.device_id
      WHERE r.user_id = who AND r.acctstoptime IS NULL AND r.client_device_id IS NOT DISTINCT FROM phone
        AND radius.is_online(r.acctstoptime, r.acctupdatetime, d.interim_seconds) LOOP
    IF a.state <> 'ok' AND a.on_limit = 'block' THEN
      PERFORM radius.command(s.radacctid, 'disconnect', a.state || '_used_up');
    ELSIF a.state <> 'ok' AND s.speed_mode <> 'slow' THEN
      PERFORM radius.command(s.radacctid, 'change_speed', 'slow');
    ELSIF a.state = 'ok' AND s.speed_mode = 'slow' THEN
      PERFORM radius.command(s.radacctid, 'change_speed', 'normal');
    END IF;
  END LOOP;
END $$;

-- Ends the connections of people who may not be online any more. Without `people`: everybody, every minute.
CREATE FUNCTION radius.check_connections(people uuid[] DEFAULT NULL) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
DECLARE
  found record;
  asked integer := 0;
BEGIN
  FOR found IN
    WITH live AS MATERIALIZED (
      SELECT r.radacctid, r.user_id, r.site_id, r.client_device_id, r.speed_mode,
          b.can_change_speed AND r.speed_mode <> 'custom' AND (r.told_down_kbps, r.told_up_kbps) IS DISTINCT FROM (n.down, n.up) AS other_speed
        FROM radacct r JOIN devices d ON d.id = r.device_id JOIN brand_profiles b ON b.key = d.profile
          LEFT JOIN LATERAL radius.speed_of(r.user_id, r.speed_mode) n ON true
        WHERE r.acctstoptime IS NULL AND r.user_id IS NOT NULL AND (people IS NULL OR r.user_id = ANY (people))
          AND radius.is_online(r.acctstoptime, r.acctupdatetime, d.interim_seconds)),
    hours AS MATERIALIZED (
      SELECT x.plan_id, x.site_id, o.open, o.closed_day FROM (
          SELECT DISTINCT u.plan_id, l.site_id FROM live l JOIN users u ON u.id = l.user_id
            WHERE EXISTS (SELECT 1 FROM plan_hours h WHERE h.plan_id = u.plan_id)) x
        JOIN sites s ON s.id = x.site_id JOIN tenants t ON t.id = s.tenant_id,
        LATERAL app.plan_open(x.plan_id, x.site_id, coalesce(s.time_zone, t.time_zone), now()) o)
    SELECT l.*, CASE
        WHEN u.deleted_at IS NOT NULL THEN 'deleted'
        WHEN u.status = 'disabled' THEN 'disabled'
        WHEN u.status = 'paused' AND (u.paused_until IS NULL OR u.paused_until > now()) THEN 'paused'
        WHEN v.cancelled_at IS NOT NULL THEN 'voucher_cancelled'
        WHEN u.expires_at <= now() OR c.expires_at <= now() THEN 'expired'
        WHEN h.closed_day IS NOT NULL THEN 'closed_day'
        WHEN NOT h.open THEN 'outside_hours' END AS why
      FROM live l JOIN users u ON u.id = l.user_id LEFT JOIN vouchers v ON v.user_id = u.id
        LEFT JOIN client_devices c ON c.id = l.client_device_id
        LEFT JOIN hours h ON h.plan_id = u.plan_id AND h.site_id = l.site_id LOOP
    IF found.why IS NOT NULL THEN
      IF radius.command(found.radacctid, 'disconnect', found.why) IS NOT NULL THEN asked := asked + 1; END IF;
    ELSIF found.speed_mode = 'slow' OR people IS NOT NULL THEN
      PERFORM radius.enforce(found.user_id, found.client_device_id);  -- a new period, or more data was given
    END IF;
    IF found.why IS NULL AND found.other_speed THEN  -- the plan, or the limits of the person, were changed
      PERFORM radius.command(found.radacctid, 'change_speed', 'changed');
    END IF;
  END LOOP;
  RETURN asked;
END $$;

-- No report for three intervals and a minute: the connection is over. It opens again when the router reports again.
CREATE FUNCTION radius.close_silent() RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = app, radius, pg_temp AS $$
  WITH closed AS (
    UPDATE radacct r SET acctstoptime = r.acctupdatetime, acctterminatecause = 'Lost-Service', closed_by = 'silence'
      WHERE r.acctstoptime IS NULL AND r.acctupdatetime < now() - interval '4 minutes' AND NOT radius.is_online(
        r.acctstoptime, r.acctupdatetime, (SELECT d.interim_seconds FROM devices d WHERE d.id = r.device_id)) RETURNING 1)
  SELECT count(*)::integer FROM closed
$$;

---------------------------------------------------------------- reports of the routers about connections
DROP FUNCTION radius.account(text, inet, text, text, text, text, text, text, text, text, text, bigint, bigint, bigint, text);
-- `late`: seconds since it happened, when the report waited in the router or on our disk.
CREATE FUNCTION radius.account(client text, nas inet, kind text, session text, unique_id text, login text, mac text, class text,
  port_type text, called text, framed text, seconds bigint, bytes_in bigint, bytes_out bigint, cause text, late bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, radius, public, pg_temp AS $$
DECLARE
  o radius.origin := radius.find_origin(client, NULL);
  address macaddr := radius.to_mac(radius.plain(mac));
  phone_ip inet;
  owner app.users;
  phone uuid;
  about text[];
  happened timestamptz := now() - make_interval(secs => least(greatest(coalesce(late, 0), 0), 30 * 86400));
  ended timestamptz := CASE WHEN kind = 'Stop' THEN happened END;
  old radacct;
  used_in bigint; used_out bigint; used_seconds bigint;
  fresh boolean := false;
  home text; here timestamp;
BEGIN
  IF o.device IS NULL THEN RETURN 'ignored'; END IF;
  IF coalesce(late, 0) < 60 THEN
    PERFORM radius.seen(o.device);
    UPDATE devices SET last_accounting_at = now()
      WHERE id = o.device AND (last_accounting_at IS NULL OR last_accounting_at < now() - interval '15 seconds');
  END IF;
  IF kind IN ('Accounting-On', 'Accounting-Off') THEN  -- the router restarts: nobody is connected any more
    UPDATE radacct SET acctstoptime = greatest(happened, acctstarttime), acctterminatecause = 'NAS-Reboot', closed_by = 'restart'
      WHERE device_id = o.device AND acctstoptime IS NULL AND acctstarttime <= happened;
    RETURN 'ok';
  END IF;
  IF kind NOT IN ('Start', 'Interim-Update', 'Stop') OR coalesce(session, '') = '' THEN RETURN 'ignored'; END IF;
  seconds := least(greatest(coalesce(seconds, 0), 0), 2147483647);
  bytes_in := least(greatest(coalesce(bytes_in, 0), 0), 1000000000000000);
  bytes_out := least(greatest(coalesce(bytes_out, 0), 0), 1000000000000000);

  -- The router sends back the "Class" of our answer: 0x + "er:" + user id (+ ":slow"). Otherwise the name decides.
  IF class ~* '^0x65723a([0-9a-f]{2}){36}(3a736c6f77)?$' THEN
    about := string_to_array(convert_from(decode(substr(class, 3), 'hex'), 'LATIN1'), ':');
    SELECT u.* INTO owner FROM users u WHERE u.tenant_id = o.tenant AND u.id::text = about[2];
  END IF;
  IF owner.id IS NULL THEN owner := radius.find_user(o.tenant, radius.plain(login)); END IF;
  phone := radius.phone_of(owner.id, address);
  -- As steps of their own: the planner works out '' ::inet before it looks at a CASE around it.
  IF pg_input_is_valid(framed, 'inet') THEN phone_ip := framed::inet; END IF;

  SELECT r.* INTO old FROM radacct r WHERE r.acctuniqueid = unique_id FOR UPDATE;
  IF old.acctstoptime IS NOT NULL AND happened - make_interval(secs => seconds) > old.acctstoptime + interval '30 seconds' THEN
    -- The router uses a number again, for example after a restart: this is another connection.
    UPDATE radacct SET acctuniqueid = unique_id || ':' || radacctid WHERE radacctid = old.radacctid;
    old := NULL;
  END IF;
  IF old.radacctid IS NULL THEN
    fresh := true;
    INSERT INTO radacct (acctsessionid, acctuniqueid, username, nasipaddress, nasporttype, acctstarttime, acctupdatetime, acctsessiontime,
        acctinputoctets, acctoutputoctets, calledstationid, callingstationid, framedipaddress, tenant_id, site_id, device_id, user_id,
        client_device_id, plan_id, speed_mode, told_down_kbps, told_up_kbps)
      SELECT radius.plain(session), unique_id, radius.plain(login), nas, nullif(port_type, ''), happened - make_interval(secs => seconds),
        happened, 0, 0, 0, radius.plain(called), coalesce(address::text, radius.plain(mac)), phone_ip, o.tenant, o.site, o.device, owner.id,
        phone, owner.plan_id, m.mode, n.down, n.up
        FROM (VALUES (CASE WHEN about[3] = 'slow' THEN 'slow' ELSE 'normal' END)) m(mode)
          LEFT JOIN LATERAL radius.speed_of(owner.id, m.mode) n ON true
      ON CONFLICT (acctuniqueid) DO UPDATE SET acctupdatetime = greatest(radacct.acctupdatetime, excluded.acctupdatetime)
      RETURNING * INTO old;
  END IF;
  -- Only what is new counts, so a report that comes twice changes nothing.
  used_in := greatest(bytes_in - old.acctinputoctets, 0);
  used_out := greatest(bytes_out - old.acctoutputoctets, 0);
  used_seconds := greatest(seconds - old.acctsessiontime, 0);
  UPDATE radacct r SET
      acctupdatetime = greatest(r.acctupdatetime, happened),
      acctstoptime = CASE WHEN ended IS NOT NULL THEN CASE WHEN r.closed_by = 'router' THEN r.acctstoptime ELSE ended END
        WHEN r.closed_by = 'router' AND used_seconds = 0 THEN r.acctstoptime  -- an old report that came late
        WHEN r.closed_by = 'restart' AND happened <= r.acctstoptime THEN r.acctstoptime END,
      closed_by = CASE WHEN ended IS NOT NULL THEN 'router'
        WHEN r.closed_by = 'router' AND used_seconds = 0 THEN 'router'
        WHEN r.closed_by = 'restart' AND happened <= r.acctstoptime THEN 'restart' END,
      acctterminatecause = CASE WHEN ended IS NOT NULL THEN nullif(cause, '') WHEN r.closed_by = 'silence' THEN NULL ELSE r.acctterminatecause END,
      acctsessiontime = greatest(r.acctsessiontime, seconds),
      acctinputoctets = r.acctinputoctets + used_in,
      acctoutputoctets = r.acctoutputoctets + used_out,
      framedipaddress = coalesce(phone_ip, r.framedipaddress),
      callingstationid = coalesce(address::text, radius.plain(mac), r.callingstationid),
      user_id = coalesce(r.user_id, owner.id), client_device_id = coalesce(r.client_device_id, phone)
    WHERE r.radacctid = old.radacctid;
  IF owner.id IS NULL THEN RETURN 'ok'; END IF;

  IF used_in + used_out + used_seconds > 0 OR fresh THEN
    SELECT t.time_zone INTO home FROM tenants t WHERE t.id = o.tenant;
    here := happened AT TIME ZONE home;
    INSERT INTO usage_hourly AS h (subject_id, subject_kind, hour_start, device_id, tenant_id, site_id, plan_id, bytes_in, bytes_out, seconds)
      VALUES (coalesce(phone, owner.id), CASE WHEN phone IS NULL THEN 'user' ELSE 'device' END, happened - (here - date_trunc('hour', here)),
        o.device, o.tenant, o.site, owner.plan_id, used_in, used_out, used_seconds)
      ON CONFLICT (subject_id, hour_start, device_id) DO UPDATE SET bytes_in = h.bytes_in + excluded.bytes_in,
        bytes_out = h.bytes_out + excluded.bytes_out, seconds = h.seconds + excluded.seconds;
    INSERT INTO usage_daily AS d (subject_id, subject_kind, day, site_id, plan_id, tenant_id, user_id, bytes_in, bytes_out, seconds, sessions)
      VALUES (coalesce(phone, owner.id), CASE WHEN phone IS NULL THEN 'user' ELSE 'device' END, here::date, o.site,
        coalesce(owner.plan_id, '00000000-0000-0000-0000-000000000000'), o.tenant, owner.id, used_in, used_out, used_seconds,
        CASE WHEN fresh THEN 1 ELSE 0 END)
      ON CONFLICT (subject_id, day, site_id, plan_id) DO UPDATE SET bytes_in = d.bytes_in + excluded.bytes_in,
        bytes_out = d.bytes_out + excluded.bytes_out, seconds = d.seconds + excluded.seconds, sessions = d.sessions + excluded.sessions;
    INSERT INTO usage_totals AS t (subject_id, subject_kind, bytes_total, seconds_total)
      VALUES (coalesce(phone, owner.id), CASE WHEN phone IS NULL THEN 'user' ELSE 'device' END, used_in + used_out, used_seconds)
      ON CONFLICT (subject_id) DO UPDATE SET bytes_total = t.bytes_total + excluded.bytes_total,
        seconds_total = t.seconds_total + excluded.seconds_total, updated_at = now();
  END IF;
  IF coalesce(late, 0) < 3600 THEN PERFORM radius.enforce(owner.id, phone); END IF;
  RETURN 'ok';
END $$;

---------------------------------------------------------------- rights
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app, radius FROM PUBLIC;
GRANT EXECUTE ON FUNCTION radius.precheck(text, text, text, text, text, text), radius.counter(text, text, text, text, text),
  radius.authorize(text, text, text, text, text),
  radius.account(text, inet, text, text, text, text, text, text, text, text, text, bigint, bigint, bigint, text, bigint) TO er_radius;
GRANT EXECUTE ON FUNCTION app.plan_open(uuid, uuid, text, timestamptz), app.special_day(uuid, uuid, date),
  app.period(text, integer, integer, integer, text, timestamptz), radius.allowance(uuid, uuid, timestamptz),
  radius.command(bigint, text, text), radius.speed_changed(bigint, text), radius.check_connections(uuid[]), radius.close_silent(), radius.tidy() TO er_app;
