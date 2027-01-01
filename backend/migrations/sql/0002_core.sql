-- Phase 2: plans, brands, network devices, users, vouchers and the login functions. Source: docs/data-model.sql.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SET LOCAL search_path = app, radius, public;

CREATE TABLE setup_progress (
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  item text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('wizard','checklist')),
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','skipped')),
  draft jsonb,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, kind, item)
);
COMMENT ON TABLE setup_progress IS 'Saved wizard steps (so it can be closed and resumed) and the Getting started checklist. Drafts never contain passwords.';

---------------------------------------------------------------- plans
-- Data and time allowances are added with the counting of usage (Phase 3), networks in Phase 5b.
CREATE TABLE plans (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  description text,
  template_key text,
  priority integer NOT NULL,
  is_default boolean NOT NULL DEFAULT false,
  down_kbps integer CHECK (down_kbps > 0),
  up_kbps integer CHECK (up_kbps > 0),
  max_devices integer CHECK (max_devices > 0),
  valid_for_seconds bigint CHECK (valid_for_seconds > 0),
  valid_from text NOT NULL DEFAULT 'first_login' CHECK (valid_from IN ('first_login','creation')),
  archived_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, priority) DEFERRABLE INITIALLY DEFERRED,
  CHECK (archived_at IS NULL OR NOT is_default)
);
CREATE UNIQUE INDEX plans_name_idx ON plans (tenant_id, lower(name)) WHERE archived_at IS NULL;
CREATE UNIQUE INDEX plans_one_default ON plans (tenant_id) WHERE is_default;
COMMENT ON TABLE plans IS 'Everything a plan gives its members. NULL means unlimited.';

CREATE TABLE plan_hours (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  plan_id uuid NOT NULL REFERENCES plans ON DELETE CASCADE,
  weekdays smallint[] NOT NULL CHECK (cardinality(weekdays) BETWEEN 1 AND 7 AND weekdays <@ '{1,2,3,4,5,6,7}'),
  start_time time NOT NULL,
  end_time time NOT NULL
);
CREATE INDEX plan_hours_plan_idx ON plan_hours (plan_id);
COMMENT ON TABLE plan_hours IS 'Allowed hours, in the site or organization time zone. No rows means any time. end_time before start_time crosses midnight. Day 1 is Monday.';

---------------------------------------------------------------- brands and network devices
CREATE TABLE brands (
  key text PRIMARY KEY,
  name text NOT NULL,
  schema_version integer NOT NULL,
  definition jsonb NOT NULL,
  checksum bytea NOT NULL,
  source text NOT NULL DEFAULT 'builtin' CHECK (source IN ('builtin','custom')),
  sort_order integer NOT NULL DEFAULT 100,
  loaded_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE brands IS 'Brand definition files (brands/<key>/) with their guides and logo, loaded at start-up. The files are the source of truth.';

CREATE TABLE brand_profiles (
  key text PRIMARY KEY,
  brand_key text NOT NULL REFERENCES brands ON DELETE CASCADE,
  vpn_looks_like_login boolean NOT NULL DEFAULT false
);
CREATE INDEX brand_profiles_brand_idx ON brand_profiles (brand_key);
COMMENT ON TABLE brand_profiles IS 'How the answers for a router are written. Usually one per brand; a model that wants other answers has its own (key brand/model).';

CREATE TABLE devices (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  site_id uuid NOT NULL REFERENCES sites ON DELETE NO ACTION,
  brand_key text NOT NULL REFERENCES brands,
  profile text NOT NULL REFERENCES brand_profiles,
  kind text NOT NULL DEFAULT 'router' CHECK (kind IN ('router','access_point','controller','switch')),
  model text,
  name text NOT NULL,
  location_note text,
  address inet NOT NULL,
  secret_enc bytea NOT NULL,
  allow_older boolean NOT NULL DEFAULT false,
  allow_older_confirmed_by uuid REFERENCES admins ON DELETE SET NULL,
  interim_seconds integer NOT NULL DEFAULT 300 CHECK (interim_seconds BETWEEN 60 AND 3600),
  when_server_down text CHECK (when_server_down IN ('refuse','known_devices','everyone')),
  enabled boolean NOT NULL DEFAULT true,
  last_seen_at timestamptz,
  last_problem text CHECK (last_problem IN ('password_wrong','older_method')),
  last_problem_at timestamptz,
  last_accounting_at timestamptz,
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX devices_address_idx ON devices (address) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX devices_name_idx ON devices (tenant_id, lower(name)) WHERE deleted_at IS NULL;
CREATE INDEX devices_site_idx ON devices (site_id);
CREATE INDEX devices_brand_idx ON devices (brand_key);
CREATE INDEX devices_profile_idx ON devices (profile);
CREATE INDEX devices_admin_idx ON devices (allow_older_confirmed_by);
COMMENT ON TABLE devices IS 'Network devices: routers, access points and switches (RADIUS clients). The address is unique in the whole installation because it is how FreeRADIUS recognizes a device. last_problem comes from the FreeRADIUS log. when_server_down = what the admin says the router does when this server is off (NULL = not said yet).';

CREATE TABLE unknown_devices (
  address inet PRIMARY KEY,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  attempts bigint NOT NULL DEFAULT 1,
  dismissed_at timestamptz
);
COMMENT ON TABLE unknown_devices IS 'Addresses that tried to talk to the server but are not added yet. Capped at 1000 rows, oldest removed first.';

CREATE TABLE plan_reply_items (
  plan_id uuid NOT NULL REFERENCES plans ON DELETE CASCADE,
  profile text NOT NULL REFERENCES brand_profiles ON DELETE CASCADE,
  position smallint NOT NULL,
  attribute text NOT NULL,
  op text NOT NULL DEFAULT ':=',
  value text NOT NULL,
  PRIMARY KEY (plan_id, profile, position)
);
CREATE INDEX plan_reply_items_profile_idx ON plan_reply_items (profile);
COMMENT ON TABLE plan_reply_items IS 'Compiled from plan + brand definition whenever either changes, in the same transaction. FreeRADIUS only reads it.';

CREATE TABLE router_steps (
  device_id uuid NOT NULL REFERENCES devices ON DELETE CASCADE,
  step text NOT NULL CHECK (step IN ('server_down')),
  confirmed_by uuid REFERENCES admins ON DELETE SET NULL,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (device_id, step)
);
CREATE INDEX router_steps_admin_idx ON router_steps (confirmed_by);
COMMENT ON TABLE router_steps IS 'Steps that only a person can do in the router, ticked as done. The system cannot check them, so the screen says who confirmed it and when.';

---------------------------------------------------------------- users
CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL DEFAULT 'person' CHECK (kind IN ('person','voucher')),
  username citext NOT NULL,
  full_name text,
  email citext,
  phone text,
  reference_number text,
  plan_id uuid REFERENCES plans ON DELETE NO ACTION,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','disabled')),
  paused_until timestamptz,
  expires_at timestamptz,
  first_login_at timestamptz,
  last_login_at timestamptz,
  notes text,
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_username_idx ON users (tenant_id, username) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX users_reference_idx ON users (tenant_id, reference_number) WHERE deleted_at IS NULL;
CREATE INDEX users_list_idx ON users (tenant_id, kind, id) WHERE deleted_at IS NULL;
CREATE INDEX users_plan_idx ON users (plan_id);
CREATE INDEX users_expiry_idx ON users (expires_at) WHERE deleted_at IS NULL;
CREATE INDEX users_search_idx ON users USING gin ((username::text || ' ' || coalesce(full_name,'') || ' ' ||
  coalesce(email::text,'') || ' ' || coalesce(phone,'') || ' ' || coalesce(reference_number,'')) gin_trgm_ops);
COMMENT ON TABLE users IS 'Everyone who can connect. Vouchers are users too, so plans and history work the same for all. expires_at is the one end date: a plan with a validity writes it at creation or at the first login. deleted_at supports Undo; rows are purged after 24 hours.';

CREATE TABLE user_credentials (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  nt_hash_enc bytea,
  pbkdf2_sha256 text,
  generated_secret_enc bytea,
  changed_at timestamptz NOT NULL DEFAULT now(),
  CHECK (nt_hash_enc IS NULL OR pbkdf2_sha256 IS NULL)
);
COMMENT ON TABLE user_credentials IS 'Login secrets for local users. A chosen password is stored only as a hash. generated_secret_enc holds the system-made VPN password for older CHAP devices. The *_enc columns are encrypted with a key of their own that FreeRADIUS gives to the database for each connection.';

CREATE TABLE user_overrides (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  down_kbps integer CHECK (down_kbps > 0),
  up_kbps integer CHECK (up_kbps > 0),
  max_devices integer CHECK (max_devices > 0),
  unlimited text[] NOT NULL DEFAULT '{}' CHECK (unlimited <@ '{speed,devices}'),
  updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE user_overrides IS 'Personal limits that replace the plan''s limits. NULL means use the plan; names in unlimited remove that limit.';

CREATE TABLE user_reply_items (
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  profile text NOT NULL REFERENCES brand_profiles ON DELETE CASCADE,
  position smallint NOT NULL,
  attribute text NOT NULL,
  op text NOT NULL DEFAULT ':=',
  value text NOT NULL,
  PRIMARY KEY (user_id, profile, position)
);
CREATE INDEX user_reply_items_profile_idx ON user_reply_items (profile);
COMMENT ON TABLE user_reply_items IS 'Same as plan_reply_items, only for users with personal limits.';

-- Devices without a password, groups and personal Wi-Fi passwords are added in Phase 5b.
CREATE TABLE client_devices (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  mac macaddr NOT NULL,
  expires_at timestamptz,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, mac)
);
CREATE INDEX client_devices_mac_idx ON client_devices (tenant_id, mac);
COMMENT ON TABLE client_devices IS 'Phones and laptops that signed in. For a code that many people share (voucher_batches.people_per_code), each device is one person with its own end.';

---------------------------------------------------------------- vouchers
CREATE TABLE voucher_batches (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  plan_id uuid NOT NULL REFERENCES plans ON DELETE NO ACTION,
  name text NOT NULL,
  quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 5000),
  valid_for_seconds bigint CHECK (valid_for_seconds > 0),
  valid_from text NOT NULL DEFAULT 'first_login' CHECK (valid_from IN ('first_login','creation')),
  use_before timestamptz,
  people_per_code integer NOT NULL DEFAULT 1 CHECK (people_per_code BETWEEN 1 AND 10000),
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX voucher_batches_tenant_idx ON voucher_batches (tenant_id, created_at DESC);
CREATE INDEX voucher_batches_plan_idx ON voucher_batches (plan_id);
CREATE INDEX voucher_batches_admin_idx ON voucher_batches (created_by);
COMMENT ON TABLE voucher_batches IS 'One Create vouchers action. use_before = the last moment to start using a code.';

CREATE TABLE vouchers (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  batch_id uuid NOT NULL REFERENCES voucher_batches ON DELETE CASCADE,
  serial integer NOT NULL,
  cancelled_at timestamptz,
  printed_at timestamptz,
  UNIQUE (batch_id, serial)
);
COMMENT ON TABLE vouchers IS 'Voucher details. The code is the user name of the linked users row. Unused, in use and expired follow from first_login_at and expires_at, so they are always right.';

---------------------------------------------------------------- alerts and bulk work
CREATE TABLE alerts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  alert_key text NOT NULL,
  subject text NOT NULL DEFAULT '',
  severity text NOT NULL CHECK (severity IN ('info','warning','critical')),
  detail jsonb NOT NULL DEFAULT '{}',
  opened_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz
);
CREATE UNIQUE INDEX alerts_open_idx ON alerts (tenant_id, alert_key, subject) NULLS NOT DISTINCT WHERE resolved_at IS NULL;
COMMENT ON TABLE alerts IS 'Open and past problems. One open alert per problem, so nobody is flooded.';

CREATE TABLE bulk_operations (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL,
  status text NOT NULL CHECK (status IN ('preview','running','done','failed','undone')),
  source_file_id uuid REFERENCES files ON DELETE SET NULL,
  parameters jsonb NOT NULL DEFAULT '{}',
  total integer NOT NULL DEFAULT 0,
  succeeded integer NOT NULL DEFAULT 0,
  problems jsonb NOT NULL DEFAULT '[]',
  undo_data jsonb,
  undo_until timestamptz,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX bulk_operations_tenant_idx ON bulk_operations (tenant_id, created_at DESC);
CREATE INDEX bulk_operations_file_idx ON bulk_operations (source_file_id);
CREATE INDEX bulk_operations_admin_idx ON bulk_operations (created_by);
COMMENT ON TABLE bulk_operations IS 'Imports, bulk changes and deletes: preview, progress and Undo.';

---------------------------------------------------------------- data written by FreeRADIUS
-- Phase 2 needs live sessions for "devices at once" and "online". Usage totals and the archive come in Phase 3.
CREATE TABLE radius.radacct (
  radacctid bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  acctsessionid text NOT NULL,
  acctuniqueid text NOT NULL UNIQUE,
  username text,
  nasipaddress inet NOT NULL,
  nasporttype text,
  acctstarttime timestamptz,
  acctupdatetime timestamptz,
  acctstoptime timestamptz,
  acctsessiontime bigint,
  acctinputoctets bigint,
  acctoutputoctets bigint,
  calledstationid text,
  callingstationid text,
  acctterminatecause text,
  framedipaddress inet,
  tenant_id uuid,
  site_id uuid,
  device_id uuid,
  user_id uuid
);
CREATE INDEX radacct_active_idx ON radius.radacct (tenant_id, user_id) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_device_idx ON radius.radacct (device_id) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_user_idx ON radius.radacct (user_id, acctstarttime DESC);
CREATE INDEX radacct_mac_idx ON radius.radacct (tenant_id, callingstationid, acctstarttime DESC);
COMMENT ON TABLE radius.radacct IS 'Live and recent sessions: the standard FreeRADIUS table plus our ids. Octets are 64-bit (Gigawords already added). No FK, so an accounting packet is never refused.';

CREATE TABLE radius.login_events (
  id bigint GENERATED ALWAYS AS IDENTITY,
  at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid,
  site_id uuid,
  device_id uuid,
  user_id uuid,
  username text,
  mac text,
  method text,
  accepted boolean NOT NULL,
  reason_code text NOT NULL,
  technical_detail text,
  source text NOT NULL DEFAULT 'radius' CHECK (source IN ('radius','test')),
  PRIMARY KEY (id, at)
) PARTITION BY RANGE (at);
CREATE TABLE radius.login_events_default PARTITION OF radius.login_events DEFAULT;
CREATE INDEX login_events_tenant_idx ON radius.login_events (tenant_id, at DESC);
CREATE INDEX login_events_user_idx ON radius.login_events (user_id, at DESC);
CREATE INDEX login_events_device_idx ON radius.login_events (device_id, at DESC);
COMMENT ON TABLE radius.login_events IS 'Every sign-in attempt with a reason code that the interface turns into plain words. Never stores passwords. No FK. Monthly partitions.';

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
    FOR found IN SELECT * FROM (VALUES ('app', 'audit_log'), ('radius', 'login_events')) v(place, parent) LOOP
      CONTINUE WHEN to_regclass(format('%I.%I', found.place, found.parent || to_char(first_day, '"_"YYYY_MM'))) IS NOT NULL;
      -- A month that already has rows in the default part stays there.
      EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I.%I WHERE at >= $1 AND at < $2)', found.place, found.parent || '_default')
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

---------------------------------------------------------------- one organization can never see another
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['app.setup_progress','app.plans','app.devices','app.users','app.client_devices','app.voucher_batches',
    'app.alerts','app.bulk_operations','radius.radacct','radius.login_events'] LOOP
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %s USING (app.is_system() OR tenant_id = app.current_tenant())', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['plan_hours','plan_reply_items'] LOOP
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON app.%I USING (app.is_system() OR EXISTS
      (SELECT 1 FROM app.plans p WHERE p.id = plan_id AND p.tenant_id = app.current_tenant()))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['user_credentials','user_overrides','user_reply_items','vouchers'] LOOP
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON app.%I USING (app.is_system() OR EXISTS
      (SELECT 1 FROM app.users u WHERE u.id = user_id AND u.tenant_id = app.current_tenant()))', t);
  END LOOP;
END $$;
ALTER TABLE router_steps ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant ON router_steps USING (app.is_system() OR EXISTS
  (SELECT 1 FROM app.devices d WHERE d.id = device_id AND d.tenant_id = app.current_tenant()));

---------------------------------------------------------------- rights
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app TO er_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log, audit_log_default FROM er_app;
REVOKE INSERT, UPDATE, DELETE ON roles, role_permissions FROM er_app;
GRANT USAGE ON SCHEMA radius TO er_app, er_backup;
GRANT SELECT ON radius.radacct, radius.login_events TO er_app;
GRANT SELECT ON ALL TABLES IN SCHEMA radius TO er_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA radius TO er_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA radius GRANT SELECT ON TABLES TO er_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA radius GRANT SELECT ON SEQUENCES TO er_backup;
