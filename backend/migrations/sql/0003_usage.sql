-- Phase 3: counting of data and time, allowances, special days, commands to routers, messages and reports.
SET LOCAL search_path = app, radius, public;

---------------------------------------------------------------- what a plan allows
ALTER TABLE plans
  ADD COLUMN data_limit_bytes bigint CHECK (data_limit_bytes > 0),
  ADD COLUMN data_period text CHECK (data_period IN ('day','week','month','total')),
  ADD COLUMN time_limit_seconds bigint CHECK (time_limit_seconds > 0),
  ADD COLUMN time_period text CHECK (time_period IN ('day','month','total')),
  ADD COLUMN reset_day smallint NOT NULL DEFAULT 1 CHECK (reset_day BETWEEN 1 AND 31),
  ADD COLUMN reset_weekday smallint NOT NULL DEFAULT 1 CHECK (reset_weekday BETWEEN 1 AND 7),
  ADD COLUMN reset_hour smallint NOT NULL DEFAULT 0 CHECK (reset_hour BETWEEN 0 AND 23),
  ADD COLUMN on_limit text NOT NULL DEFAULT 'block' CHECK (on_limit IN ('block','slow')),
  ADD COLUMN slow_down_kbps integer CHECK (slow_down_kbps > 0),
  ADD COLUMN slow_up_kbps integer CHECK (slow_up_kbps > 0),
  ADD CHECK (data_limit_bytes IS NULL OR data_period IS NOT NULL),
  ADD CHECK (time_limit_seconds IS NULL OR time_period IS NOT NULL),
  ADD CHECK (on_limit <> 'slow' OR (slow_down_kbps IS NOT NULL AND slow_up_kbps IS NOT NULL));

ALTER TABLE user_overrides
  ADD COLUMN data_limit_bytes bigint CHECK (data_limit_bytes > 0),
  ADD COLUMN time_limit_seconds bigint CHECK (time_limit_seconds > 0),
  DROP CONSTRAINT user_overrides_unlimited_check,
  ADD CHECK (unlimited <@ '{speed,devices,data,time}');

ALTER TABLE plan_reply_items
  ADD COLUMN part text NOT NULL DEFAULT 'normal' CHECK (part IN ('normal','slow')),
  DROP CONSTRAINT plan_reply_items_pkey, ADD PRIMARY KEY (plan_id, profile, part, position);
ALTER TABLE user_reply_items
  ADD COLUMN part text NOT NULL DEFAULT 'normal' CHECK (part IN ('normal','slow')),
  DROP CONSTRAINT user_reply_items_pkey, ADD PRIMARY KEY (user_id, profile, part, position);

ALTER TABLE brand_profiles
  ADD COLUMN can_disconnect boolean NOT NULL DEFAULT true,
  ADD COLUMN can_change_speed boolean NOT NULL DEFAULT true,
  ADD COLUMN data_limit jsonb NOT NULL DEFAULT '[]';
COMMENT ON COLUMN brand_profiles.data_limit IS 'Attributes that tell the router how much data is left, so that it stops by itself at the exact byte.';
UPDATE brands SET checksum = '';  -- read all brand files again at the next start
ALTER TABLE devices ADD COLUMN coa_port integer CHECK (coa_port BETWEEN 1 AND 65535);
COMMENT ON COLUMN devices.coa_port IS 'Where the router listens for Disconnect and Change speed. NULL = the usual port of its brand.';

CREATE TABLE calendar_exceptions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  site_id uuid REFERENCES sites ON DELETE CASCADE,
  plan_id uuid REFERENCES plans ON DELETE CASCADE,
  name text NOT NULL,
  first_day date NOT NULL,
  last_day date NOT NULL,
  kind text NOT NULL CHECK (kind IN ('closed','other_hours')),
  start_time time,
  end_time time,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (first_day <= last_day),
  CHECK ((kind = 'other_hours') = (start_time IS NOT NULL AND end_time IS NOT NULL)),
  CHECK (kind = 'other_hours' OR (start_time IS NULL AND end_time IS NULL))
);
CREATE INDEX calendar_exceptions_tenant_idx ON calendar_exceptions (tenant_id, first_day);
CREATE INDEX calendar_exceptions_site_idx ON calendar_exceptions (site_id);
CREATE INDEX calendar_exceptions_plan_idx ON calendar_exceptions (plan_id);
COMMENT ON TABLE calendar_exceptions IS 'Special days: closed, or other hours. Only for plans with allowed hours. The most exact entry wins: plan and site, then plan, then site, then all.';

CREATE TABLE allowance_adjustments (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('extra_data','extra_time','reset_data','reset_time')),
  amount bigint NOT NULL CHECK (amount > 0),
  period_start timestamptz NOT NULL,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX allowance_adjustments_user_idx ON allowance_adjustments (user_id, period_start);
CREATE INDEX allowance_adjustments_admin_idx ON allowance_adjustments (created_by);
COMMENT ON TABLE allowance_adjustments IS 'Add 1 GB more, and Reset usage. Valid only for the period that starts at period_start (-infinity for a one-time allowance). A reset keeps what was used until then in amount and takes it off, so the history of usage stays true.';

---------------------------------------------------------------- what was used
ALTER TABLE radacct
  ADD COLUMN client_device_id uuid,
  ADD COLUMN plan_id uuid,
  ADD COLUMN speed_mode text NOT NULL DEFAULT 'normal' CHECK (speed_mode IN ('normal','slow','custom')),
  ADD COLUMN closed_by text CHECK (closed_by IN ('router','restart','silence')),
  ADD COLUMN told_down_kbps integer,
  ADD COLUMN told_up_kbps integer;
COMMENT ON COLUMN radacct.told_down_kbps IS 'The speed that the router was told last. If the plan or the person now has another one, the router is told again. NULL = no limit.';
CREATE INDEX radacct_stale_idx ON radacct (acctupdatetime) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_tenant_idx ON radacct (tenant_id, acctstarttime DESC);
CREATE INDEX radacct_stopped_idx ON radacct (acctstoptime) WHERE acctstoptime IS NOT NULL;
COMMENT ON TABLE radacct IS 'Live and recent sessions: the standard FreeRADIUS table plus our ids. Octets are 64-bit (Gigawords already added). No FK, so an accounting packet is never refused. Closed sessions move to radacct_archive after 62 days.';

CREATE TABLE radius.radacct_archive (
  LIKE radacct INCLUDING DEFAULTS,
  PRIMARY KEY (radacctid, acctstarttime)
) PARTITION BY RANGE (acctstarttime);
CREATE TABLE radius.radacct_archive_default PARTITION OF radacct_archive DEFAULT;
CREATE INDEX radacct_archive_user_idx ON radacct_archive (user_id, acctstarttime DESC);
CREATE INDEX radacct_archive_tenant_idx ON radacct_archive (tenant_id, acctstarttime DESC);
CREATE INDEX radacct_archive_mac_idx ON radacct_archive (tenant_id, callingstationid, acctstarttime DESC);
COMMENT ON TABLE radacct_archive IS 'Older sessions in monthly partitions. Clean-up drops whole partitions.';
CREATE VIEW radius.sessions WITH (security_invoker = true) AS SELECT * FROM radacct UNION ALL SELECT * FROM radacct_archive;
COMMENT ON VIEW sessions IS 'All sessions, recent and old.';

CREATE TABLE radius.usage_hourly (
  subject_id uuid NOT NULL,
  subject_kind text NOT NULL CHECK (subject_kind IN ('user','device')),
  hour_start timestamptz NOT NULL,
  device_id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  site_id uuid,
  plan_id uuid,
  bytes_in bigint NOT NULL DEFAULT 0,
  bytes_out bigint NOT NULL DEFAULT 0,
  seconds bigint NOT NULL DEFAULT 0,
  PRIMARY KEY (subject_id, hour_start, device_id)
) PARTITION BY RANGE (hour_start);
CREATE TABLE radius.usage_hourly_default PARTITION OF usage_hourly DEFAULT;
CREATE INDEX usage_hourly_tenant_idx ON usage_hourly (tenant_id, hour_start);
COMMENT ON TABLE usage_hourly IS 'Usage added per local hour each time a router reports. subject_id = the user, or the phone when many people share one voucher code. Allowances are summed from here, so a session that crosses a reset is split correctly. Kept 93 days.';

CREATE TABLE radius.usage_daily (
  subject_id uuid NOT NULL,
  subject_kind text NOT NULL CHECK (subject_kind IN ('user','device')),
  day date NOT NULL,
  site_id uuid NOT NULL,
  plan_id uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000000',
  tenant_id uuid NOT NULL,
  user_id uuid NOT NULL,
  bytes_in bigint NOT NULL DEFAULT 0,
  bytes_out bigint NOT NULL DEFAULT 0,
  seconds bigint NOT NULL DEFAULT 0,
  sessions integer NOT NULL DEFAULT 0,
  PRIMARY KEY (subject_id, day, site_id, plan_id)
);
CREATE INDEX usage_daily_tenant_idx ON usage_daily (tenant_id, day);
CREATE INDEX usage_daily_user_idx ON usage_daily (user_id, day);
COMMENT ON TABLE usage_daily IS 'Daily totals for reports and long history, in the organization time zone. Written together with usage_hourly. A plan_id of zeros = no plan.';

CREATE TABLE radius.usage_totals (
  subject_id uuid PRIMARY KEY,
  subject_kind text NOT NULL CHECK (subject_kind IN ('user','device')),
  bytes_total bigint NOT NULL DEFAULT 0,
  seconds_total bigint NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE usage_totals IS 'Lifetime totals, for plans with a one-time (total) allowance. No FK; rows are removed when the user is really deleted. Not affected by history clean-up.';

CREATE TABLE radius.device_commands (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  device_id uuid NOT NULL REFERENCES devices ON DELETE CASCADE,
  radacctid bigint NOT NULL,
  kind text NOT NULL CHECK (kind IN ('disconnect','change_speed')),
  cause text NOT NULL,
  down_kbps integer,
  up_kbps integer,
  requested_by uuid REFERENCES admins ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sending','done','refused','no_answer','failed','not_supported','over')),
  error_cause text,
  attempts smallint NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX device_commands_session_idx ON device_commands (radacctid, created_at DESC);
CREATE INDEX device_commands_tenant_idx ON device_commands (tenant_id, created_at DESC);
CREATE INDEX device_commands_device_idx ON device_commands (device_id);
CREATE INDEX device_commands_admin_idx ON device_commands (requested_by);
COMMENT ON TABLE device_commands IS 'Disconnect and Change speed now, with the answer of the router. cause = who or what wanted it.';

---------------------------------------------------------------- messages and reports
ALTER TABLE messages ADD COLUMN user_id uuid REFERENCES users ON DELETE CASCADE;
CREATE INDEX messages_user_idx ON messages (user_id);

CREATE TABLE message_templates (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  event text NOT NULL,
  channel text NOT NULL CHECK (channel IN ('email','sms')),
  language text NOT NULL CHECK (language IN ('en','ar')),
  subject text,
  body text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, event, channel, language)
);
COMMENT ON TABLE message_templates IS 'Message texts the admin has edited. If there is no row, the built-in text is used.';

CREATE TABLE scheduled_reports (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  report_key text NOT NULL,
  filters jsonb NOT NULL DEFAULT '{}',
  format text NOT NULL CHECK (format IN ('csv','xlsx','pdf')),
  frequency text NOT NULL CHECK (frequency IN ('daily','weekly','monthly')),
  send_on smallint,
  send_time time NOT NULL DEFAULT '08:00',
  language text NOT NULL DEFAULT 'en' CHECK (language IN ('en','ar')),
  recipients text[] NOT NULL CHECK (cardinality(recipients) BETWEEN 1 AND 20),
  enabled boolean NOT NULL DEFAULT true,
  next_run_at timestamptz NOT NULL,
  last_sent_at timestamptz,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX scheduled_reports_due_idx ON scheduled_reports (next_run_at) WHERE enabled;
CREATE INDEX scheduled_reports_tenant_idx ON scheduled_reports (tenant_id);
CREATE INDEX scheduled_reports_admin_idx ON scheduled_reports (created_by);
COMMENT ON TABLE scheduled_reports IS 'Reports sent by email, for example every Monday.';

---------------------------------------------------------------- monthly parts of large tables
CREATE OR REPLACE FUNCTION app.ensure_partitions(months_ahead integer DEFAULT 3) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, pg_temp AS $$
DECLARE
  first_day date;
  found record;
  occupied boolean;
  made integer := 0;
BEGIN
  FOR i IN 0..least(greatest(months_ahead, 0), 12) LOOP
    first_day := (date_trunc('month', now() AT TIME ZONE 'UTC') + make_interval(months => i))::date;
    FOR found IN SELECT * FROM (VALUES ('app', 'audit_log', 'at'), ('radius', 'login_events', 'at'),
        ('radius', 'usage_hourly', 'hour_start'), ('radius', 'radacct_archive', 'acctstarttime')) v(place, parent, key) LOOP
      CONTINUE WHEN to_regclass(format('%I.%I', found.place, found.parent || to_char(first_day, '"_"YYYY_MM'))) IS NOT NULL;
      -- A month that already has rows in the default part stays there.
      EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I.%I WHERE %I >= $1 AND %3$I < $2)', found.place, found.parent || '_default', found.key)
        INTO occupied
        USING first_day::timestamp AT TIME ZONE 'UTC', (first_day + interval '1 month') AT TIME ZONE 'UTC';
      CONTINUE WHEN occupied;
      EXECUTE format('CREATE TABLE %1$I.%2$I PARTITION OF %1$I.%3$I FOR VALUES FROM (%4$L) TO (%5$L)', found.place,
        found.parent || to_char(first_day, '"_"YYYY_MM'), found.parent,
        first_day::timestamp AT TIME ZONE 'UTC', (first_day + interval '1 month') AT TIME ZONE 'UTC');
      made := made + 1;
    END LOOP;
  END LOOP;
  RETURN made;
END $$;
SELECT app.ensure_partitions(3);

-- Every night: old sessions move to the archive, and hourly numbers that no allowance needs any more go away.
CREATE FUNCTION radius.tidy() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = radius, app, pg_temp AS $$
DECLARE
  part text;
  moved integer;
BEGIN
  WITH old AS (DELETE FROM radacct WHERE acctstoptime < now() - interval '62 days' RETURNING *)
    INSERT INTO radacct_archive SELECT * FROM old;
  GET DIAGNOSTICS moved = ROW_COUNT;
  FOR part IN SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
      WHERE i.inhparent = 'radius.usage_hourly'::regclass AND c.relname ~ '^usage_hourly_\d{4}_\d\d$'
        AND to_date(right(c.relname, 7), 'YYYY_MM') + interval '1 month' < now() - interval '93 days' LOOP
    EXECUTE format('DROP TABLE radius.%I', part);
  END LOOP;
  DELETE FROM usage_hourly WHERE hour_start < now() - interval '93 days';
  DELETE FROM device_commands WHERE created_at < now() - interval '90 days';
  DELETE FROM usage_totals t WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.id = t.subject_id)
    AND NOT EXISTS (SELECT 1 FROM client_devices c WHERE c.id = t.subject_id);
  RETURN moved;
END $$;

---------------------------------------------------------------- one organization can never see another
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.calendar_exceptions','app.message_templates','app.scheduled_reports','radius.radacct_archive',
    'radius.usage_hourly','radius.usage_daily','radius.device_commands'] LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %s USING (app.is_system() OR tenant_id = app.current_tenant())', t);
  END LOOP;
END $$;
ALTER TABLE allowance_adjustments ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant ON allowance_adjustments USING (app.is_system() OR EXISTS
  (SELECT 1 FROM app.users u WHERE u.id = user_id AND u.tenant_id = app.current_tenant()));
ALTER TABLE usage_totals ENABLE ROW LEVEL SECURITY;
CREATE POLICY system ON usage_totals USING (app.is_system());

GRANT SELECT, INSERT, UPDATE, DELETE ON calendar_exceptions, allowance_adjustments, message_templates, scheduled_reports TO er_app;
GRANT SELECT ON radacct_archive, sessions, usage_hourly, usage_daily, usage_totals TO er_app;
GRANT SELECT, INSERT, UPDATE ON device_commands TO er_app;
GRANT UPDATE (speed_mode) ON radacct TO er_app;
