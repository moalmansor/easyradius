-- Phase 1: organizations, admins, settings, system. Source: docs/data-model.sql.
CREATE EXTENSION IF NOT EXISTS citext;
CREATE SCHEMA IF NOT EXISTS app;
CREATE SCHEMA IF NOT EXISTS radius;
SET LOCAL search_path = app, public;

CREATE TABLE tenants (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  name text NOT NULL,
  slug citext NOT NULL UNIQUE,
  logo_file_id uuid,
  time_zone text NOT NULL DEFAULT 'UTC',
  default_language text NOT NULL DEFAULT 'en',
  guest_language text NOT NULL DEFAULT 'en',
  message_language text NOT NULL DEFAULT 'en',
  digits text NOT NULL DEFAULT 'western' CHECK (digits IN ('western','arabic')),
  currency char(3),
  is_demo boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
  created_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE tenants IS 'Organizations. A normal install has exactly one; multi-tenant mode adds more. Demo mode is a tenant with is_demo = true, so clearing it is one delete.';

CREATE TABLE files (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  purpose text NOT NULL,
  media_type text NOT NULL,
  size_bytes bigint NOT NULL,
  sha256 bytea NOT NULL,
  content bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX files_tenant_idx ON files (tenant_id, purpose);
COMMENT ON TABLE files IS 'Small uploads (logos, guest page images). Kept in the database so that backup and replication cover them.';

ALTER TABLE tenants ADD CONSTRAINT tenants_logo_fk FOREIGN KEY (logo_file_id) REFERENCES files ON DELETE SET NULL;
CREATE INDEX tenants_logo_idx ON tenants (logo_file_id);

CREATE TABLE sites (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  address text,
  time_zone text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, name)
);
COMMENT ON TABLE sites IS 'Branches or locations of an organization. One default site is created by the wizard.';

CREATE TABLE roles (
  key text PRIMARY KEY,
  rank smallint NOT NULL UNIQUE
);
COMMENT ON TABLE roles IS 'Fixed roles: super_admin, admin, helpdesk, teacher, read_only. A teacher sees only what admin_scopes lists.';

CREATE TABLE role_permissions (
  role_key text NOT NULL REFERENCES roles ON DELETE CASCADE,
  permission text NOT NULL,
  PRIMARY KEY (role_key, permission)
);
COMMENT ON TABLE role_permissions IS 'What each role may do. Permission names are listed in architecture section 6.2.';

CREATE TABLE admins (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  role_key text NOT NULL REFERENCES roles,
  name text NOT NULL,
  email citext NOT NULL UNIQUE,
  password_hash text,
  totp_secret_enc bytea,
  totp_enabled_at timestamptz,
  totp_last_step bigint,
  sso_provider text CHECK (sso_provider IN ('microsoft','google')),
  sso_subject text,
  language text NOT NULL DEFAULT 'en',
  theme text NOT NULL DEFAULT 'system' CHECK (theme IN ('light','dark','system')),
  advanced_mode boolean NOT NULL DEFAULT false,
  all_sites boolean NOT NULL DEFAULT true,
  failed_logins integer NOT NULL DEFAULT 0,
  locked_until timestamptz,
  last_login_at timestamptz,
  disabled_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (sso_provider, sso_subject)
);
CREATE INDEX admins_tenant_idx ON admins (tenant_id);
CREATE INDEX admins_role_idx ON admins (role_key);
COMMENT ON TABLE admins IS 'People who use the dashboard. tenant_id is NULL only for the installation owner in multi-tenant mode. password_hash is Argon2id.';

CREATE TABLE admin_sites (
  admin_id uuid NOT NULL REFERENCES admins ON DELETE CASCADE,
  site_id uuid NOT NULL REFERENCES sites ON DELETE CASCADE,
  PRIMARY KEY (admin_id, site_id)
);
CREATE INDEX admin_sites_site_idx ON admin_sites (site_id);
COMMENT ON TABLE admin_sites IS 'Limits an admin to chosen sites when admins.all_sites is false.';

CREATE TABLE admin_sessions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  admin_id uuid NOT NULL REFERENCES admins ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE,
  csrf_hash bytea NOT NULL,
  ip inet,
  user_agent text,
  reauthenticated_at timestamptz,
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX admin_sessions_admin_idx ON admin_sessions (admin_id);
CREATE INDEX admin_sessions_expiry_idx ON admin_sessions (expires_at);
COMMENT ON TABLE admin_sessions IS 'Server-side dashboard sessions, so sign-out and time-out are immediate.';

CREATE TABLE admin_recovery_codes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  admin_id uuid NOT NULL REFERENCES admins ON DELETE CASCADE,
  code_hash text NOT NULL,
  used_at timestamptz
);
CREATE INDEX admin_recovery_codes_admin_idx ON admin_recovery_codes (admin_id);
COMMENT ON TABLE admin_recovery_codes IS 'One-time codes for two-factor login when the phone is lost.';

CREATE TABLE audit_log (
  id bigint GENERATED ALWAYS AS IDENTITY,
  at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid,
  actor_type text NOT NULL CHECK (actor_type IN ('admin','api_key','system','cli','user')),
  actor_id uuid,
  actor_label text NOT NULL,
  action text NOT NULL,
  object_type text NOT NULL,
  object_id text,
  object_label text,
  changes jsonb,
  ip inet,
  PRIMARY KEY (id, at)
) PARTITION BY RANGE (at);
CREATE TABLE audit_log_default PARTITION OF audit_log DEFAULT;
CREATE INDEX audit_log_tenant_idx ON audit_log (tenant_id, at DESC);
CREATE INDEX audit_log_object_idx ON audit_log (object_type, object_id, at DESC);
COMMENT ON TABLE audit_log IS 'Who changed what and when. Insert-only: the application role has no UPDATE or DELETE. Secrets are masked in changes. No FK, history survives deletes. Monthly partitions.';

CREATE TABLE settings (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  key text NOT NULL,
  value jsonb NOT NULL,
  updated_by uuid REFERENCES admins ON DELETE SET NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (tenant_id, key)
);
CREATE INDEX settings_updated_by_idx ON settings (updated_by);
COMMENT ON TABLE settings IS 'Validated settings. tenant_id NULL means the whole installation. Every key has a schema and a default in code; secrets are not stored here.';

CREATE TABLE secrets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  value_enc bytea NOT NULL,
  key_version integer NOT NULL DEFAULT 1,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (tenant_id, name)
);
COMMENT ON TABLE secrets IS 'Encrypted secrets for settings: email password, SMS keys, Telegram token, backup destination keys and so on.';

CREATE TABLE config_versions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  reason text NOT NULL,
  checksum bytea NOT NULL,
  archive_enc bytea NOT NULL,
  status text NOT NULL CHECK (status IN ('testing','active','superseded','rejected','rolled_back')),
  test_output text,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  activated_at timestamptz
);
CREATE UNIQUE INDEX config_versions_one_active ON config_versions (status) WHERE status = 'active';
CREATE INDEX config_versions_creator_idx ON config_versions (created_by);
COMMENT ON TABLE config_versions IS 'Every generated FreeRADIUS configuration, with its test result. Used for automatic rollback.';

CREATE TABLE nodes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  name text NOT NULL UNIQUE,
  role text NOT NULL CHECK (role IN ('primary','standby')),
  address inet NOT NULL,
  app_version text,
  freeradius_version text,
  replication_lag_seconds integer,
  last_seen_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE nodes IS 'The servers of this installation: one, or two with high availability.';

CREATE TABLE health_checks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  node_id uuid NOT NULL REFERENCES nodes ON DELETE CASCADE,
  check_key text NOT NULL,
  subject text NOT NULL DEFAULT '',
  status text NOT NULL CHECK (status IN ('ok','warning','problem','unknown')),
  detail jsonb,
  checked_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (node_id, check_key, subject)
);
COMMENT ON TABLE health_checks IS 'Latest result of each health check: services, database, directory, disk, certificates, clock, security updates.';

CREATE TABLE message_providers (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  channel text NOT NULL CHECK (channel IN ('email','sms','whatsapp','telegram')),
  provider_key text NOT NULL,
  config jsonb NOT NULL DEFAULT '{}',
  credentials_enc bytea,
  enabled boolean NOT NULL DEFAULT true,
  last_test_at timestamptz,
  last_test_ok boolean
);
CREATE UNIQUE INDEX message_providers_one ON message_providers (tenant_id, channel) NULLS NOT DISTINCT WHERE enabled;
COMMENT ON TABLE message_providers IS 'Email (SMTP), SMS, WhatsApp and Telegram connections. provider_key picks the plug-in.';

-- The columns for users and guests are added with those tables (Phases 2 and 5a).
CREATE TABLE one_time_tokens (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  purpose text NOT NULL CHECK (purpose IN ('password_reset','admin_password_reset','admin_invite','guest_code','sponsor_approval','device_setup')),
  admin_id uuid REFERENCES admins ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE,
  attempts smallint NOT NULL DEFAULT 0,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX one_time_tokens_tenant_idx ON one_time_tokens (tenant_id);
CREATE INDEX one_time_tokens_admin_idx ON one_time_tokens (admin_id);
COMMENT ON TABLE one_time_tokens IS 'Short-lived links and codes sent by email or SMS. Only hashes are stored.';

-- The columns for users and guests are added with those tables (Phases 2 and 5a).
CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  event text NOT NULL,
  channel text NOT NULL,
  recipient text NOT NULL,
  dedupe_key text,
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sent','failed')),
  error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz
);
CREATE UNIQUE INDEX messages_dedupe_idx ON messages (dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX messages_tenant_idx ON messages (tenant_id, created_at DESC);
COMMENT ON TABLE messages IS 'Log of sent messages, without their content. dedupe_key stops the 80% notice from being sent twice in one period.';

---------------------------------------------------------------- rows every installation needs
INSERT INTO roles (key, rank) VALUES ('read_only', 1), ('teacher', 2), ('helpdesk', 3), ('admin', 4), ('super_admin', 5);

INSERT INTO tenants (name, slug) VALUES ('My organization', 'main');
INSERT INTO sites (tenant_id, name) SELECT id, 'Main site' FROM tenants;

---------------------------------------------------------------- helpers
-- The application may create the next monthly parts of large tables, but not change tables in general.
CREATE FUNCTION app.ensure_partitions(months_ahead integer DEFAULT 3) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, pg_temp AS $$
DECLARE
  first_day date;
  part text;
  made integer := 0;
BEGIN
  FOR i IN 0..least(greatest(months_ahead, 0), 12) LOOP
    first_day := (date_trunc('month', now() AT TIME ZONE 'UTC') + make_interval(months => i))::date;
    part := format('audit_log_%s', to_char(first_day, 'YYYY_MM'));
    CONTINUE WHEN to_regclass('app.' || part) IS NOT NULL;
    -- A month that already has rows in the default part stays there.
    CONTINUE WHEN EXISTS (SELECT 1 FROM audit_log_default
      WHERE at >= first_day::timestamp AT TIME ZONE 'UTC'
        AND at < (first_day + interval '1 month') AT TIME ZONE 'UTC');
    EXECUTE format('CREATE TABLE app.%I PARTITION OF app.audit_log FOR VALUES FROM (%L) TO (%L)', part,
      first_day::timestamp AT TIME ZONE 'UTC', (first_day + interval '1 month') AT TIME ZONE 'UTC');
    made := made + 1;
  END LOOP;
  RETURN made;
END $$;
SELECT app.ensure_partitions(3);

-- True inside sign-in, background jobs and the command line, which work before an organization is known.
CREATE FUNCTION app.is_system() RETURNS boolean LANGUAGE sql STABLE
AS $$ SELECT coalesce(current_setting('app.system', true), '') = 'on' $$;
CREATE FUNCTION app.current_tenant() RETURNS uuid LANGUAGE sql STABLE
AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

---------------------------------------------------------------- one organization can never see another
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['files','sites','admins','audit_log','settings','secrets','message_providers','one_time_tokens','messages'] LOOP
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON app.%I USING (app.is_system() OR tenant_id = app.current_tenant())', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['admin_sites','admin_sessions','admin_recovery_codes'] LOOP
    EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON app.%I USING (app.is_system() OR EXISTS
      (SELECT 1 FROM app.admins a WHERE a.id = admin_id AND a.tenant_id = app.current_tenant()))', t);
  END LOOP;
END $$;
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant ON tenants USING (app.is_system() OR id = app.current_tenant());

---------------------------------------------------------------- FreeRADIUS
-- The server signs in to itself to prove that logins work (installer, "easyradius status", health page).
-- FreeRADIUS may only call this function. It gives the password hash of that one account, never a table.
CREATE FUNCTION radius.system_login(login text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, pg_temp AS $$
  SELECT value ->> 'password_hash' FROM settings
  WHERE tenant_id IS NULL AND key = 'radius.system_login' AND value ->> 'username' = login
$$;

---------------------------------------------------------------- rights
REVOKE ALL ON SCHEMA app, radius FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA app, radius FROM PUBLIC;
GRANT USAGE ON SCHEMA app TO er_app, er_backup;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app TO er_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA app TO er_app;
GRANT EXECUTE ON FUNCTION app.ensure_partitions(integer), app.is_system(), app.current_tenant() TO er_app;
GRANT SELECT ON ALL TABLES IN SCHEMA app TO er_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA app TO er_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA app GRANT SELECT ON TABLES TO er_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA app GRANT SELECT ON SEQUENCES TO er_backup;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log, audit_log_default FROM er_app;
REVOKE INSERT, UPDATE, DELETE ON roles, role_permissions FROM er_app;
GRANT USAGE ON SCHEMA radius TO er_radius;
GRANT EXECUTE ON FUNCTION radius.system_login(text) TO er_radius;
