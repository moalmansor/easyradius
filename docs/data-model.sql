-- EasyRADIUS reference data model (Phase 0 design).
-- This file is the single source of the ERD in docs/architecture.md. It loads cleanly on PostgreSQL 18.
-- It is a design document: Phase 1 turns it into Alembic migrations, phase by phase.
-- Conventions:
--   * id            uuid (v7, time-ordered) unless the table is written by FreeRADIUS.
--   * tenant_id     on every tenant-owned table; Row-Level Security limits each request to one tenant.
--   * *_enc         encrypted at rest (see architecture section 7.3), never returned by the API.
--   * data          always bytes (bigint); speed always kbit/s (integer); durations always seconds.
--   * NO ACTION     blocks deleting a row that is in use, but still lets a whole organization be deleted.
--   * "no FK"       history tables keep plain ids on purpose, so history survives deletes.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE SCHEMA app;
CREATE SCHEMA radius;
SET search_path = app, radius, public;

---------------------------------------------------------------- organizations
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

---------------------------------------------------------------- admins and access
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

CREATE TABLE api_keys (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  prefix text NOT NULL UNIQUE,
  key_hash bytea NOT NULL,
  permissions text[] NOT NULL,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  last_used_at timestamptz,
  expires_at timestamptz,
  revoked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX api_keys_tenant_idx ON api_keys (tenant_id);
CREATE INDEX api_keys_creator_idx ON api_keys (created_by);
COMMENT ON TABLE api_keys IS 'Keys for other systems. Shown once at creation; only a hash is kept.';

CREATE TABLE webhooks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  url text NOT NULL,
  events text[] NOT NULL,
  signing_secret_enc bytea NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX webhooks_tenant_idx ON webhooks (tenant_id);
COMMENT ON TABLE webhooks IS 'Addresses that are called when something happens, for example user.created or allowance.reached.';

CREATE TABLE webhook_deliveries (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  webhook_id uuid NOT NULL REFERENCES webhooks ON DELETE CASCADE,
  event text NOT NULL,
  payload jsonb NOT NULL,
  attempts integer NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','delivered','failed')),
  response_code integer,
  next_attempt_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX webhook_deliveries_hook_idx ON webhook_deliveries (webhook_id, created_at DESC);
CREATE INDEX webhook_deliveries_due_idx ON webhook_deliveries (next_attempt_at) WHERE status = 'pending';
COMMENT ON TABLE webhook_deliveries IS 'Delivery history and retries for webhooks.';

---------------------------------------------------------------- settings and system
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

CREATE TABLE custom_snippets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  location text NOT NULL,
  name text NOT NULL UNIQUE,
  content text NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  updated_by uuid REFERENCES admins ON DELETE SET NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX custom_snippets_updated_by_idx ON custom_snippets (updated_by);
COMMENT ON TABLE custom_snippets IS 'Advanced: extra FreeRADIUS settings written by experts. Survive upgrades and are tested before use. Super admin only.';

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

CREATE TABLE self_test_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('full','login','device','directory')),
  input jsonb NOT NULL DEFAULT '{}',
  result text NOT NULL DEFAULT 'running' CHECK (result IN ('running','passed','failed')),
  steps jsonb NOT NULL DEFAULT '[]',
  started_by uuid REFERENCES admins ON DELETE SET NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX self_test_runs_tenant_idx ON self_test_runs (tenant_id, started_at DESC);
CREATE INDEX self_test_runs_admin_idx ON self_test_runs (started_by);
COMMENT ON TABLE self_test_runs IS 'Results of Test a login, Check device, Test connection and the full self-test. Passwords are never stored in input.';

CREATE TABLE backup_targets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  kind text NOT NULL CHECK (kind IN ('local','s3','sftp')),
  name text NOT NULL,
  config jsonb NOT NULL DEFAULT '{}',
  credentials_enc bytea,
  enabled boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE backup_targets IS 'Where backups are copied: this server, S3-compatible storage or another server.';

CREATE TABLE backups (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  target_id uuid REFERENCES backup_targets ON DELETE SET NULL,
  trigger text NOT NULL CHECK (trigger IN ('schedule','manual','before_update','before_restore')),
  app_version text NOT NULL,
  file_name text NOT NULL,
  size_bytes bigint,
  sha256 bytea,
  status text NOT NULL CHECK (status IN ('running','done','failed')),
  error text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX backups_target_idx ON backups (target_id, created_at DESC);
COMMENT ON TABLE backups IS 'List of encrypted backups. The backup password is never stored in clear.';

CREATE TABLE update_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  from_version text NOT NULL,
  to_version text NOT NULL,
  backup_id uuid REFERENCES backups ON DELETE SET NULL,
  status text NOT NULL CHECK (status IN ('running','done','failed','rolled_back')),
  log text,
  started_by uuid REFERENCES admins ON DELETE SET NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX update_runs_backup_idx ON update_runs (backup_id);
CREATE INDEX update_runs_admin_idx ON update_runs (started_by);
COMMENT ON TABLE update_runs IS 'One-click updates, each linked to the backup taken before it.';

---------------------------------------------------------------- plans
CREATE TABLE ip_pools (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  first_address inet NOT NULL,
  last_address inet NOT NULL,
  lease_seconds integer NOT NULL DEFAULT 3600,
  UNIQUE (tenant_id, name),
  CHECK (family(first_address) = family(last_address) AND first_address <= last_address)
);
COMMENT ON TABLE ip_pools IS 'IP address ranges that a plan can hand out.';

CREATE TABLE networks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  template_key text,
  vlan_id integer NOT NULL CHECK (vlan_id BETWEEN 1 AND 4094),
  internet_access text NOT NULL DEFAULT 'allowed' CHECK (internet_access IN ('allowed','local_only')),
  for_desk_phones boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, name)
);
COMMENT ON TABLE networks IS 'Separate networks with a name, for example Staff or Cameras. Plans, device groups, devices and people choose a network, never a number. vlan_id is the usual number; network_site_numbers holds the sites that differ. internet_access belongs here because the router blocks a whole network. for_desk_phones = the switch port gets it as the voice network.';

CREATE TABLE network_site_numbers (
  network_id uuid NOT NULL REFERENCES networks ON DELETE CASCADE,
  site_id uuid NOT NULL REFERENCES sites ON DELETE CASCADE,
  vlan_id integer CHECK (vlan_id BETWEEN 1 AND 4094),
  PRIMARY KEY (network_id, site_id)
);
CREATE INDEX network_site_numbers_site_idx ON network_site_numbers (site_id);
COMMENT ON TABLE network_site_numbers IS 'The number of a network at a site where it is not the usual one. NULL = this network does not exist there, so a login that needs it is refused with a plain reason instead of landing in the wrong network.';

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
  data_limit_bytes bigint CHECK (data_limit_bytes > 0),
  data_period text CHECK (data_period IN ('day','week','month','total')),
  time_limit_seconds bigint CHECK (time_limit_seconds > 0),
  time_period text CHECK (time_period IN ('day','month','total')),
  reset_day smallint NOT NULL DEFAULT 1 CHECK (reset_day BETWEEN 1 AND 31),
  reset_weekday smallint NOT NULL DEFAULT 1 CHECK (reset_weekday BETWEEN 1 AND 7),
  reset_hour smallint NOT NULL DEFAULT 0 CHECK (reset_hour BETWEEN 0 AND 23),
  max_devices integer CHECK (max_devices > 0),
  on_limit text NOT NULL DEFAULT 'block' CHECK (on_limit IN ('block','slow','page')),
  slow_down_kbps integer CHECK (slow_down_kbps > 0),
  slow_up_kbps integer CHECK (slow_up_kbps > 0),
  valid_for_seconds bigint CHECK (valid_for_seconds > 0),
  valid_from text NOT NULL DEFAULT 'first_login' CHECK (valid_from IN ('first_login','creation')),
  idle_timeout_seconds integer CHECK (idle_timeout_seconds > 0),
  max_session_seconds integer CHECK (max_session_seconds > 0),
  network_id uuid REFERENCES networks ON DELETE NO ACTION,
  personal_devices_network_id uuid REFERENCES networks ON DELETE NO ACTION,
  page_network_id uuid REFERENCES networks ON DELETE NO ACTION,
  max_registered_devices integer CHECK (max_registered_devices > 0),
  vpn_second_step boolean NOT NULL DEFAULT false,
  ip_pool_id uuid REFERENCES ip_pools ON DELETE NO ACTION,
  dns_filter_profile text,
  price_minor bigint CHECK (price_minor >= 0),
  archived_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, priority) DEFERRABLE INITIALLY DEFERRED,
  CHECK ((data_limit_bytes IS NULL) = (data_period IS NULL)),
  CHECK ((time_limit_seconds IS NULL) = (time_period IS NULL)),
  CHECK (on_limit <> 'slow' OR (slow_down_kbps IS NOT NULL AND slow_up_kbps IS NOT NULL))
);
CREATE UNIQUE INDEX plans_name_idx ON plans (tenant_id, lower(name)) WHERE archived_at IS NULL;
CREATE UNIQUE INDEX plans_one_default ON plans (tenant_id) WHERE is_default;
CREATE INDEX plans_pool_idx ON plans (ip_pool_id);
CREATE INDEX plans_network_idx ON plans (network_id);
CREATE INDEX plans_personal_network_idx ON plans (personal_devices_network_id);
CREATE INDEX plans_page_network_idx ON plans (page_network_id);
COMMENT ON TABLE plans IS 'Everything a plan gives its members. NULL means unlimited. A reset_day of 29 to 31 falls on the last day of shorter months. personal_devices_network_id = network for devices without a company certificate. on_limit page = the customer reaches only the "your plan has ended" page; page_network_id is used where the brand has no rule name for it.';

CREATE TABLE device_groups (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  template_key text,
  plan_id uuid REFERENCES plans ON DELETE NO ACTION,
  network_id uuid REFERENCES networks ON DELETE NO ACTION,
  wifi_password_enc bytea,
  wifi_password_changed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, name)
);
CREATE INDEX device_groups_plan_idx ON device_groups (plan_id);
CREATE INDEX device_groups_network_idx ON device_groups (network_id);
COMMENT ON TABLE device_groups IS 'Groups of devices without a password, for example Printers or Cameras, with their own plan, separate network and personal Wi-Fi password. NULL = not decided here, so the plan decides.';

CREATE TABLE plan_hours (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  plan_id uuid NOT NULL REFERENCES plans ON DELETE CASCADE,
  weekdays smallint[] NOT NULL,
  start_time time NOT NULL,
  end_time time NOT NULL
);
CREATE INDEX plan_hours_plan_idx ON plan_hours (plan_id);
COMMENT ON TABLE plan_hours IS 'Allowed hours, in the site or organization time zone. No rows means any time. end_time before start_time crosses midnight.';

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

CREATE TABLE pauses (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  plan_id uuid REFERENCES plans ON DELETE CASCADE,
  device_group_id uuid REFERENCES device_groups ON DELETE CASCADE,
  starts_at timestamptz NOT NULL DEFAULT now(),
  ends_at timestamptz NOT NULL,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(plan_id, device_group_id) = 1),
  CHECK (ends_at > starts_at)
);
CREATE INDEX pauses_plan_idx ON pauses (plan_id, ends_at);
CREATE INDEX pauses_group_idx ON pauses (device_group_id, ends_at);
CREATE INDEX pauses_admin_idx ON pauses (created_by);
CREATE INDEX pauses_tenant_idx ON pauses (tenant_id);
COMMENT ON TABLE pauses IS 'Internet paused for a plan or device group, for example by a teacher. Always with an end. Resume sets ends_at to now.';

CREATE TABLE admin_scopes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  admin_id uuid NOT NULL REFERENCES admins ON DELETE CASCADE,
  plan_id uuid REFERENCES plans ON DELETE CASCADE,
  device_group_id uuid REFERENCES device_groups ON DELETE CASCADE,
  UNIQUE NULLS NOT DISTINCT (admin_id, plan_id, device_group_id),
  CHECK (num_nonnulls(plan_id, device_group_id) = 1)
);
CREATE INDEX admin_scopes_plan_idx ON admin_scopes (plan_id);
CREATE INDEX admin_scopes_group_idx ON admin_scopes (device_group_id);
COMMENT ON TABLE admin_scopes IS 'The plans and device groups that an admin with the role Teacher may see and pause.';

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
COMMENT ON TABLE brands IS 'Brand definition files (brands/<key>/brand.yaml) loaded at start-up. The files are the source of truth.';

CREATE TABLE brand_profiles (
  key text PRIMARY KEY,
  brand_key text NOT NULL REFERENCES brands ON DELETE CASCADE,
  vpn_looks_like_login boolean NOT NULL DEFAULT false,
  can_disconnect boolean NOT NULL DEFAULT true,
  can_change_speed boolean NOT NULL DEFAULT true,
  data_limit jsonb NOT NULL DEFAULT '[]'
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
  connection text NOT NULL DEFAULT 'udp' CHECK (connection IN ('udp','radsec')),
  address inet,
  secret_enc bytea,
  radsec_certificate_id uuid,
  coa_address inet,
  coa_port integer CHECK (coa_port BETWEEN 1 AND 65535),
  allow_older boolean NOT NULL DEFAULT false,
  allow_older_confirmed_by uuid REFERENCES admins ON DELETE SET NULL,
  sends_message_authenticator boolean,
  feature_overrides jsonb NOT NULL DEFAULT '{}',
  interim_seconds integer NOT NULL DEFAULT 300 CHECK (interim_seconds BETWEEN 60 AND 3600),
  when_server_down text CHECK (when_server_down IN ('refuse','known_devices','everyone')),
  enabled boolean NOT NULL DEFAULT true,
  last_seen_at timestamptz,
  last_accounting_at timestamptz,
  last_boot_at timestamptz,
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((connection = 'udp' AND address IS NOT NULL AND secret_enc IS NOT NULL)
      OR (connection = 'radsec' AND radsec_certificate_id IS NOT NULL))
);
CREATE UNIQUE INDEX devices_address_idx ON devices (address) WHERE connection = 'udp' AND deleted_at IS NULL;
CREATE UNIQUE INDEX devices_name_idx ON devices (tenant_id, lower(name)) WHERE deleted_at IS NULL;
CREATE INDEX devices_site_idx ON devices (site_id);
CREATE INDEX devices_brand_idx ON devices (brand_key);
CREATE INDEX devices_admin_idx ON devices (allow_older_confirmed_by);
COMMENT ON TABLE devices IS 'Network devices: routers, access points and switches (RADIUS clients). The address is unique in the whole installation because it is how FreeRADIUS recognizes a UDP device. when_server_down = what the admin says the router does when this server is off (NULL = not said yet).';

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
  part text NOT NULL DEFAULT 'normal' CHECK (part IN ('normal','slow','page')),
  position smallint NOT NULL,
  attribute text NOT NULL,
  op text NOT NULL DEFAULT ':=',
  value text NOT NULL,
  PRIMARY KEY (plan_id, profile, part, position)
);
CREATE INDEX plan_reply_items_profile_idx ON plan_reply_items (profile);
COMMENT ON TABLE plan_reply_items IS 'Compiled from plan + brand definition whenever either changes, in the same transaction. FreeRADIUS only reads it.';

CREATE TABLE network_reply_items (
  network_id uuid NOT NULL REFERENCES networks ON DELETE CASCADE,
  vlan_id integer NOT NULL CHECK (vlan_id BETWEEN 1 AND 4094),
  brand_key text NOT NULL REFERENCES brands ON DELETE CASCADE,
  position smallint NOT NULL,
  attribute text NOT NULL,
  op text NOT NULL DEFAULT ':=',
  value text NOT NULL,
  replaces_plan_role boolean NOT NULL DEFAULT false,
  PRIMARY KEY (network_id, vlan_id, brand_key, position)
);
CREATE INDEX network_reply_items_brand_idx ON network_reply_items (brand_key);
COMMENT ON TABLE network_reply_items IS 'Compiled answer for each network, per number in use and brand. Kept apart from the plan, because a device, group or person can have another network. replaces_plan_role = this brand accepts only one role, so the plan''s role is not sent as well.';

CREATE TABLE wifi_networks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  site_id uuid REFERENCES sites ON DELETE CASCADE,
  ssid text,
  kind text NOT NULL CHECK (kind IN ('secure','personal_password','shared_password','guest','cable')),
  unknown_devices_group_id uuid REFERENCES device_groups ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (tenant_id, site_id, ssid),
  CHECK (unknown_devices_group_id IS NULL OR kind IN ('personal_password','shared_password','cable')),
  CHECK ((kind = 'cable') = (ssid IS NULL))
);
CREATE INDEX wifi_networks_site_idx ON wifi_networks (site_id);
CREATE INDEX wifi_networks_group_idx ON wifi_networks (unknown_devices_group_id);
COMMENT ON TABLE wifi_networks IS 'The Wi-Fi names of the organization, plus one entry for cables per site, and how people and devices connect to each. A device that connects by its address is accepted only on personal_password, shared_password and guest networks and on cables, never on secure ones. unknown_devices_group_id = devices not on the list join this group (off by default).';

CREATE TABLE wifi_network_access (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  wifi_network_id uuid NOT NULL REFERENCES wifi_networks ON DELETE CASCADE,
  plan_id uuid REFERENCES plans ON DELETE CASCADE,
  directory_group_id uuid,
  UNIQUE NULLS NOT DISTINCT (wifi_network_id, plan_id, directory_group_id),
  CHECK (num_nonnulls(plan_id, directory_group_id) = 1)
);
CREATE INDEX wifi_network_access_plan_idx ON wifi_network_access (plan_id);
CREATE INDEX wifi_network_access_group_idx ON wifi_network_access (directory_group_id);
COMMENT ON TABLE wifi_network_access IS 'Who may use a Wi-Fi name: members of these plans or directory groups. No rows = everyone.';

CREATE TABLE router_steps (
  device_id uuid NOT NULL REFERENCES devices ON DELETE CASCADE,
  step text NOT NULL CHECK (step IN ('block_internet','ended_page','server_down')),
  vlan_id integer NOT NULL DEFAULT 0 CHECK (vlan_id BETWEEN 0 AND 4094),
  confirmed_by uuid REFERENCES admins ON DELETE SET NULL,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (device_id, step, vlan_id)
);
CREATE INDEX router_steps_admin_idx ON router_steps (confirmed_by);
COMMENT ON TABLE router_steps IS 'Steps that only a person can do in the router, ticked as done. The system cannot check them, so the screen says "Confirmed by Mona on 3 May", never "Internet is blocked". vlan_id 0 = not about one network. If the number of a network changes, its tick no longer matches and the warning returns.';

---------------------------------------------------------------- directories
CREATE TABLE directories (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('active_directory','google','entra_ds','entra_certificate','ldap')),
  name text NOT NULL,
  servers text[] NOT NULL DEFAULT '{}',
  base_dn text,
  bind_dn text,
  bind_password_enc bytea,
  client_certificate_enc bytea,
  client_key_enc bytea,
  ca_certificate text,
  domain_joined boolean NOT NULL DEFAULT false,
  allowed_domains text[] NOT NULL DEFAULT '{}',
  attribute_map jsonb NOT NULL DEFAULT '{}',
  sync_interval_seconds integer NOT NULL DEFAULT 3600,
  cache_seconds integer NOT NULL DEFAULT 300,
  enabled boolean NOT NULL DEFAULT true,
  last_sync_at timestamptz,
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, name)
);
COMMENT ON TABLE directories IS 'Connections to Active Directory, Google Workspace, Microsoft Entra ID and other LDAP servers.';

CREATE TABLE directory_groups (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  directory_id uuid NOT NULL REFERENCES directories ON DELETE CASCADE,
  external_id text NOT NULL,
  dn text,
  name text NOT NULL,
  is_ou boolean NOT NULL DEFAULT false,
  allowed boolean NOT NULL DEFAULT false,
  plan_id uuid REFERENCES plans ON DELETE SET NULL,
  UNIQUE (directory_id, external_id)
);
CREATE INDEX directory_groups_plan_idx ON directory_groups (plan_id);
COMMENT ON TABLE directory_groups IS 'Groups and OUs found in a directory, the plan each one gives, and whether it is on the allowed list. If a user matches several, plans.priority decides.';

CREATE TABLE directory_sync_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  directory_id uuid NOT NULL REFERENCES directories ON DELETE CASCADE,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','done','failed')),
  added integer NOT NULL DEFAULT 0,
  updated integer NOT NULL DEFAULT 0,
  removed integer NOT NULL DEFAULT 0,
  error text
);
CREATE INDEX directory_sync_runs_idx ON directory_sync_runs (directory_id, started_at DESC);
COMMENT ON TABLE directory_sync_runs IS 'History behind Last sync and Sync now.';

---------------------------------------------------------------- users
ALTER TABLE wifi_network_access ADD FOREIGN KEY (directory_group_id) REFERENCES directory_groups ON DELETE CASCADE;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL DEFAULT 'person' CHECK (kind IN ('person','guest','voucher')),
  username citext NOT NULL,
  full_name text,
  email citext,
  phone text,
  language text,
  site_id uuid REFERENCES sites ON DELETE SET NULL,
  directory_id uuid REFERENCES directories ON DELETE CASCADE,
  external_id text,
  reference_number text,
  fixed_ipv4 inet CHECK (family(fixed_ipv4) = 4),
  fixed_ipv6_prefix cidr CHECK (family(fixed_ipv6_prefix) = 6),
  directory_state text CHECK (directory_state IN ('ok','disabled','locked','expired','password_expired','missing')),
  plan_id uuid REFERENCES plans ON DELETE NO ACTION,
  plan_source text NOT NULL DEFAULT 'manual' CHECK (plan_source IN ('manual','directory','default')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','disabled')),
  paused_until timestamptz,
  expires_at timestamptz,
  first_login_at timestamptz,
  last_login_at timestamptz,
  failed_logins integer NOT NULL DEFAULT 0,
  locked_until timestamptz,
  notes text,
  deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS DISTINCT (directory_id, external_id)
);
CREATE UNIQUE INDEX users_username_idx ON users (tenant_id, username) WHERE deleted_at IS NULL;
CREATE INDEX users_plan_idx ON users (plan_id);
CREATE INDEX users_site_idx ON users (site_id);
CREATE INDEX users_expiry_idx ON users (expires_at) WHERE deleted_at IS NULL;
CREATE INDEX users_search_idx ON users USING gin ((username::text || ' ' || coalesce(full_name,'') || ' ' || coalesce(email::text,'')) gin_trgm_ops);
COMMENT ON TABLE users IS 'Everyone and everything that can connect. Vouchers and password-less devices are users too, so plans, usage and history work the same for all. deleted_at supports Undo; rows are purged after 24 hours.';

CREATE UNIQUE INDEX users_reference_idx ON users (tenant_id, reference_number) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX users_ipv4_idx ON users (tenant_id, fixed_ipv4) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX users_ipv6_idx ON users (tenant_id, fixed_ipv6_prefix) WHERE deleted_at IS NULL;

CREATE TABLE departures (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  leaves_at timestamptz NOT NULL,
  reason text NOT NULL DEFAULT 'admin' CHECK (reason IN ('admin','directory')),
  keep_device_ids uuid[] NOT NULL DEFAULT '{}',
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  done_at timestamptz,
  result jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX departures_due_idx ON departures (leaves_at) WHERE done_at IS NULL;
CREATE INDEX departures_admin_idx ON departures (created_by);
COMMENT ON TABLE departures IS 'This person is leaving: at leaves_at the account is disabled, connections are ended, certificates cancelled, devices paused and Wi-Fi passwords changed. keep_device_ids stay, without an owner. result lists what was done.';

CREATE TABLE user_second_factors (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  totp_secret_enc bytea NOT NULL,
  confirmed_at timestamptz,
  last_used_step bigint,
  created_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE user_second_factors IS 'Authenticator app for VPN logins (plans.vpn_second_step). last_used_step stops a code from being used twice.';

CREATE TABLE user_credentials (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  nt_hash_enc bytea,
  pbkdf2_sha256 text,
  generated_secret_enc bytea,
  must_change boolean NOT NULL DEFAULT false,
  changed_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE user_credentials IS 'Login secrets for local users. A chosen password is stored only as a hash. generated_secret_enc holds system-made codes (vouchers, VPN password for older CHAP devices), encrypted.';

CREATE TABLE user_overrides (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  down_kbps integer CHECK (down_kbps > 0),
  up_kbps integer CHECK (up_kbps > 0),
  data_limit_bytes bigint CHECK (data_limit_bytes > 0),
  time_limit_seconds bigint CHECK (time_limit_seconds > 0),
  max_devices integer CHECK (max_devices > 0),
  network_id uuid REFERENCES networks ON DELETE NO ACTION,
  unlimited text[] NOT NULL DEFAULT '{}',
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX user_overrides_network_idx ON user_overrides (network_id);
COMMENT ON TABLE user_overrides IS 'Personal limits that replace the plan''s limits. NULL means use the plan; names in unlimited remove that limit.';

CREATE TABLE user_reply_items (
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  profile text NOT NULL REFERENCES brand_profiles ON DELETE CASCADE,
  part text NOT NULL DEFAULT 'normal' CHECK (part IN ('normal','slow','page')),
  position smallint NOT NULL,
  attribute text NOT NULL,
  op text NOT NULL DEFAULT ':=',
  value text NOT NULL,
  PRIMARY KEY (user_id, profile, part, position)
);
CREATE INDEX user_reply_items_profile_idx ON user_reply_items (profile);
COMMENT ON TABLE user_reply_items IS 'Same as plan_reply_items, only for users with personal limits.';

CREATE TABLE allowance_adjustments (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  user_id uuid REFERENCES users ON DELETE CASCADE,
  client_device_id uuid,
  kind text NOT NULL CHECK (kind IN ('extra_data','extra_time','reset_data','reset_time')),
  amount bigint NOT NULL CHECK (amount > 0),
  period_start timestamptz NOT NULL,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(user_id, client_device_id) = 1)
);
CREATE INDEX allowance_adjustments_user_idx ON allowance_adjustments (user_id, period_start);
CREATE INDEX allowance_adjustments_admin_idx ON allowance_adjustments (created_by);
COMMENT ON TABLE allowance_adjustments IS 'Add 1 GB more, and Reset usage. Valid only for the period that starts at period_start (-infinity for a one-time allowance). A reset keeps what was used until then in amount and takes it off, so the history of usage stays true.';

CREATE TABLE client_devices (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  user_id uuid REFERENCES users ON DELETE CASCADE,
  device_group_id uuid REFERENCES device_groups ON DELETE NO ACTION,
  plan_id uuid REFERENCES plans ON DELETE NO ACTION,
  site_id uuid REFERENCES sites ON DELETE SET NULL,
  mac macaddr NOT NULL,
  label text,
  device_type text,
  location_note text,
  source text NOT NULL CHECK (source IN ('admin','import','self_registered','seen')),
  may_skip_login boolean NOT NULL DEFAULT false,
  network_id uuid REFERENCES networks ON DELETE NO ACTION,
  wifi_password_enc bytea,
  wifi_password_changed_at timestamptz,
  fixed_ipv4 inet CHECK (family(fixed_ipv4) = 4),
  fixed_ipv6_prefix cidr CHECK (family(fixed_ipv6_prefix) = 6),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused')),
  paused_reason text CHECK (paused_reason IN ('admin','not_seen','owner_left')),
  expires_at timestamptz,
  is_random_mac boolean GENERATED ALWAYS AS ((('x' || substr(mac::text,1,2))::bit(8) & B'00000010') <> B'00000000') STORED,
  remembered_until timestamptz,
  first_seen_at timestamptz,
  last_seen_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, mac),
  CHECK (user_id IS NOT NULL OR may_skip_login),
  CHECK (paused_reason IS NULL OR status = 'paused'),
  CHECK (may_skip_login OR (device_group_id IS NULL AND plan_id IS NULL AND network_id IS NULL
         AND wifi_password_enc IS NULL))
);
CREATE UNIQUE INDEX client_devices_login_idx ON client_devices (tenant_id, mac) WHERE may_skip_login;
CREATE INDEX client_devices_mac_idx ON client_devices (tenant_id, mac);
CREATE INDEX client_devices_group_idx ON client_devices (device_group_id);
CREATE INDEX client_devices_plan_idx ON client_devices (plan_id);
CREATE INDEX client_devices_network_idx ON client_devices (network_id);
CREATE UNIQUE INDEX client_devices_ipv4_idx ON client_devices (tenant_id, fixed_ipv4);
CREATE UNIQUE INDEX client_devices_ipv6_idx ON client_devices (tenant_id, fixed_ipv6_prefix);
CREATE INDEX client_devices_site_idx ON client_devices (site_id);
COMMENT ON TABLE client_devices IS 'Phones, laptops, printers and so on. A device without an owner (user_id NULL) must be allowed to connect by its address. may_skip_login = connects without a typed login. plan_id and network_id are optional and win over the group. For a code that many people share (voucher_batches.people_per_code), each device is one person: it belongs to the code and its usage is counted for itself.';
ALTER TABLE allowance_adjustments ADD FOREIGN KEY (client_device_id) REFERENCES client_devices ON DELETE CASCADE;
CREATE INDEX allowance_adjustments_device_idx ON allowance_adjustments (client_device_id);

CREATE TABLE blocks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  user_id uuid REFERENCES users ON DELETE CASCADE,
  mac macaddr,
  reason text,
  blocked_until timestamptz,
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(user_id, mac) = 1)
);
CREATE UNIQUE INDEX blocks_mac_idx ON blocks (tenant_id, mac) WHERE mac IS NOT NULL;
CREATE UNIQUE INDEX blocks_user_idx ON blocks (user_id) WHERE user_id IS NOT NULL;
CREATE INDEX blocks_admin_idx ON blocks (created_by);
COMMENT ON TABLE blocks IS 'Block list for users and devices.';

CREATE TABLE login_throttle (
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  subject text NOT NULL,
  window_start timestamptz NOT NULL,
  failures integer NOT NULL DEFAULT 0,
  blocked_until timestamptz,
  PRIMARY KEY (tenant_id, subject)
);
COMMENT ON TABLE login_throttle IS 'Recent wrong passwords per user name and per device address (subject = user:… or mac:…). Slows down password guessing.';

CREATE TABLE portal_sessions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE,
  csrf_hash bytea NOT NULL,
  ip inet,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX portal_sessions_user_idx ON portal_sessions (user_id);
COMMENT ON TABLE portal_sessions IS 'Sign-ins to the My account pages.';

CREATE TABLE one_time_tokens (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  purpose text NOT NULL CHECK (purpose IN ('password_reset','admin_password_reset','admin_invite','guest_code','sponsor_approval','device_setup')),
  user_id uuid REFERENCES users ON DELETE CASCADE,
  admin_id uuid REFERENCES admins ON DELETE CASCADE,
  guest_request_id uuid,
  token_hash bytea NOT NULL UNIQUE,
  attempts smallint NOT NULL DEFAULT 0,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX one_time_tokens_tenant_idx ON one_time_tokens (tenant_id);
CREATE INDEX one_time_tokens_user_idx ON one_time_tokens (user_id);
CREATE INDEX one_time_tokens_admin_idx ON one_time_tokens (admin_id);
CREATE INDEX one_time_tokens_guest_idx ON one_time_tokens (guest_request_id);
COMMENT ON TABLE one_time_tokens IS 'Short-lived links and codes sent by email or SMS. Only hashes are stored.';

---------------------------------------------------------------- vouchers and sales
CREATE TABLE voucher_batches (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  plan_id uuid NOT NULL REFERENCES plans ON DELETE NO ACTION,
  site_id uuid REFERENCES sites ON DELETE SET NULL,
  name text NOT NULL,
  quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 5000),
  code_length smallint NOT NULL DEFAULT 8 CHECK (code_length BETWEEN 6 AND 16),
  valid_for_seconds bigint,
  valid_from text NOT NULL DEFAULT 'first_login' CHECK (valid_from IN ('first_login','creation')),
  use_before timestamptz,
  people_per_code integer NOT NULL DEFAULT 1 CHECK (people_per_code BETWEEN 1 AND 10000),
  created_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX voucher_batches_tenant_idx ON voucher_batches (tenant_id, created_at DESC);
CREATE INDEX voucher_batches_plan_idx ON voucher_batches (plan_id);
CREATE INDEX voucher_batches_site_idx ON voucher_batches (site_id);
CREATE INDEX voucher_batches_admin_idx ON voucher_batches (created_by);
COMMENT ON TABLE voucher_batches IS 'One Create vouchers action.';

CREATE TABLE vouchers (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  batch_id uuid NOT NULL REFERENCES voucher_batches ON DELETE CASCADE,
  serial integer NOT NULL,
  status text NOT NULL DEFAULT 'unused' CHECK (status IN ('unused','in_use','expired','cancelled')),
  printed_at timestamptz,
  UNIQUE (batch_id, serial)
);
CREATE INDEX vouchers_status_idx ON vouchers (batch_id, status);
COMMENT ON TABLE vouchers IS 'Voucher details. The code is the user name of the linked users row.';

CREATE TABLE sales (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  plan_id uuid REFERENCES plans ON DELETE SET NULL,
  user_id uuid REFERENCES users ON DELETE SET NULL,
  site_id uuid REFERENCES sites ON DELETE SET NULL,
  description text NOT NULL,
  amount_minor bigint NOT NULL,
  currency char(3) NOT NULL,
  method text NOT NULL DEFAULT 'cash',
  refunds_sale_id uuid REFERENCES sales ON DELETE NO ACTION,
  sold_by uuid REFERENCES admins ON DELETE SET NULL,
  sold_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sales_tenant_idx ON sales (tenant_id, sold_at DESC);
CREATE INDEX sales_plan_idx ON sales (plan_id);
CREATE INDEX sales_user_idx ON sales (user_id);
CREATE INDEX sales_site_idx ON sales (site_id);
CREATE INDEX sales_admin_idx ON sales (sold_by);
CREATE INDEX sales_refund_idx ON sales (refunds_sale_id);
COMMENT ON TABLE sales IS 'Prepaid sales for the sales report. Amounts are in the smallest currency unit. A refund is a negative sale.';

---------------------------------------------------------------- guests
CREATE TABLE guest_pages (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  site_id uuid REFERENCES sites ON DELETE CASCADE,
  host_name text,
  logo_file_id uuid REFERENCES files ON DELETE SET NULL,
  background_file_id uuid REFERENCES files ON DELETE SET NULL,
  primary_color text NOT NULL DEFAULT '#0F766E',
  methods text[] NOT NULL DEFAULT '{account,voucher}',
  signup_plan_id uuid REFERENCES plans ON DELETE SET NULL,
  sponsor_domains text[] NOT NULL DEFAULT '{}',
  remember_device_days integer,
  require_terms boolean NOT NULL DEFAULT true,
  require_consent boolean NOT NULL DEFAULT true,
  redirect_url text,
  UNIQUE NULLS NOT DISTINCT (tenant_id, site_id)
);
CREATE INDEX guest_pages_site_idx ON guest_pages (site_id);
CREATE INDEX guest_pages_logo_idx ON guest_pages (logo_file_id);
CREATE INDEX guest_pages_bg_idx ON guest_pages (background_file_id);
CREATE INDEX guest_pages_plan_idx ON guest_pages (signup_plan_id);
COMMENT ON TABLE guest_pages IS 'Look and rules of the guest login page. site_id NULL is the default page.';

CREATE TABLE guest_page_texts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  guest_page_id uuid NOT NULL REFERENCES guest_pages ON DELETE CASCADE,
  language text NOT NULL,
  version integer NOT NULL DEFAULT 1,
  title text NOT NULL,
  welcome text,
  terms text,
  privacy_notice text,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (guest_page_id, language, version)
);
COMMENT ON TABLE guest_page_texts IS 'Editable texts per language. A change creates a new version, so each consent points to the exact text that was shown.';

CREATE TABLE allowed_sites (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  guest_page_id uuid NOT NULL REFERENCES guest_pages ON DELETE CASCADE,
  host text NOT NULL,
  reason text NOT NULL,
  is_automatic boolean NOT NULL DEFAULT true,
  UNIQUE (guest_page_id, host)
);
COMMENT ON TABLE allowed_sites IS 'Sites guests may reach before logging in (walled garden).';

CREATE TABLE guest_stays (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  site_id uuid NOT NULL REFERENCES sites ON DELETE CASCADE,
  room text NOT NULL,
  last_name text NOT NULL,
  user_id uuid NOT NULL UNIQUE REFERENCES users ON DELETE CASCADE,
  arrives_at timestamptz NOT NULL,
  leaves_at timestamptz NOT NULL,
  source text NOT NULL CHECK (source IN ('admin','import','api')),
  external_id text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, site_id, external_id),
  CHECK (leaves_at > arrives_at)
);
CREATE INDEX guest_stays_room_idx ON guest_stays (site_id, lower(room), leaves_at);
COMMENT ON TABLE guest_stays IS 'Hotel guests who sign in with room number and last name. One guest account per stay holds the plan, so the room shares one allowance. It expires at leaves_at.';

CREATE TABLE guest_requests (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  guest_page_id uuid NOT NULL REFERENCES guest_pages ON DELETE CASCADE,
  method text NOT NULL CHECK (method IN ('sms','email','sponsor')),
  full_name text,
  contact text NOT NULL,
  sponsor_email citext,
  mac macaddr,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','expired')),
  user_id uuid REFERENCES users ON DELETE SET NULL,
  decided_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX guest_requests_tenant_idx ON guest_requests (tenant_id, status, created_at DESC);
CREATE INDEX guest_requests_page_idx ON guest_requests (guest_page_id);
CREATE INDEX guest_requests_user_idx ON guest_requests (user_id);
ALTER TABLE one_time_tokens ADD CONSTRAINT one_time_tokens_guest_fk FOREIGN KEY (guest_request_id) REFERENCES guest_requests ON DELETE CASCADE;
COMMENT ON TABLE guest_requests IS 'Guests asking for access by SMS code, email code or employee approval.';

CREATE TABLE consents (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  text_id uuid NOT NULL REFERENCES guest_page_texts ON DELETE NO ACTION,
  user_id uuid REFERENCES users ON DELETE SET NULL,
  mac macaddr,
  ip inet,
  accepted_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX consents_tenant_idx ON consents (tenant_id, accepted_at DESC);
CREATE INDEX consents_user_idx ON consents (user_id);
CREATE INDEX consents_text_idx ON consents (text_id);
COMMENT ON TABLE consents IS 'Proof that a guest accepted the terms and the privacy notice.';

---------------------------------------------------------------- certificates
CREATE TABLE certificate_authorities (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('builtin','external')),
  name text NOT NULL,
  certificate_pem text NOT NULL,
  private_key_enc bytea,
  crl_pem text,
  crl_url text,
  ocsp_url text,
  next_serial numeric NOT NULL DEFAULT 1,
  not_after timestamptz NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (kind = 'external' OR private_key_enc IS NOT NULL)
);
CREATE INDEX certificate_authorities_tenant_idx ON certificate_authorities (tenant_id);
COMMENT ON TABLE certificate_authorities IS 'The built-in certificate authority, and outside ones we trust for logins (AD Certificate Services, Intune, Google).';

CREATE TABLE certificates (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  ca_id uuid REFERENCES certificate_authorities ON DELETE NO ACTION,
  purpose text NOT NULL CHECK (purpose IN ('wifi_server','web','guest_page','radsec_server','radsec_device','user','device')),
  source text NOT NULL CHECK (source IN ('builtin','self_signed','lets_encrypt','uploaded')),
  user_id uuid REFERENCES users ON DELETE CASCADE,
  client_device_id uuid REFERENCES client_devices ON DELETE SET NULL,
  common_name text NOT NULL,
  alt_names text[] NOT NULL DEFAULT '{}',
  serial numeric,
  fingerprint_sha256 bytea NOT NULL UNIQUE,
  certificate_pem text NOT NULL,
  private_key_enc bytea,
  not_before timestamptz NOT NULL,
  not_after timestamptz NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  revoked_at timestamptz,
  revoke_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS DISTINCT (ca_id, serial)
);
CREATE INDEX certificates_tenant_idx ON certificates (tenant_id, purpose);
CREATE INDEX certificates_user_idx ON certificates (user_id);
CREATE INDEX certificates_device_idx ON certificates (client_device_id);
CREATE INDEX certificates_expiry_idx ON certificates (not_after) WHERE is_active AND revoked_at IS NULL;
ALTER TABLE devices ADD CONSTRAINT devices_radsec_cert_fk FOREIGN KEY (radsec_certificate_id) REFERENCES certificates ON DELETE NO ACTION;
CREATE UNIQUE INDEX devices_radsec_idx ON devices (radsec_certificate_id) WHERE radsec_certificate_id IS NOT NULL;
COMMENT ON TABLE certificates IS 'All certificates. The Wi-Fi certificate and the web page certificate are always separate rows. private_key_enc of user certificates is erased after download.';

---------------------------------------------------------------- remote sites and routing
CREATE TABLE realm_routes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  realm citext NOT NULL,
  protocol text NOT NULL CHECK (protocol IN ('udp','radsec')),
  host text NOT NULL,
  port integer NOT NULL,
  secret_enc bytea,
  certificate_id uuid REFERENCES certificates ON DELETE NO ACTION,
  strip_realm boolean NOT NULL DEFAULT false,
  priority smallint NOT NULL DEFAULT 1,
  enabled boolean NOT NULL DEFAULT true,
  UNIQUE (realm, priority)
);
CREATE INDEX realm_routes_tenant_idx ON realm_routes (tenant_id);
CREATE INDEX realm_routes_cert_idx ON realm_routes (certificate_id);
COMMENT ON TABLE realm_routes IS 'Advanced: forward logins of other domains to another RADIUS server.';

---------------------------------------------------------------- RADIUS data (written by FreeRADIUS)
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
  user_id uuid,
  client_device_id uuid,
  plan_id uuid,
  speed_mode text NOT NULL DEFAULT 'normal' CHECK (speed_mode IN ('normal','slow','custom')),
  closed_by text CHECK (closed_by IN ('router','restart','silence')),
  told_down_kbps integer,
  told_up_kbps integer
);
CREATE INDEX radacct_active_idx ON radius.radacct (tenant_id, user_id) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_bulk_close ON radius.radacct (nasipaddress, acctstarttime) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_stale_idx ON radius.radacct (acctupdatetime) WHERE acctstoptime IS NULL;
CREATE INDEX radacct_user_idx ON radius.radacct (user_id, acctstarttime DESC);
CREATE INDEX radacct_tenant_idx ON radius.radacct (tenant_id, acctstarttime DESC);
CREATE INDEX radacct_mac_idx ON radius.radacct (tenant_id, callingstationid, acctstarttime DESC);
COMMENT ON TABLE radius.radacct IS 'Live and recent sessions: the standard FreeRADIUS table plus our ids, stamped at login. Octets are 64-bit (Gigawords already added). No FK, so an accounting packet is never refused. Closed sessions move to radacct_archive after 62 days.';

CREATE TABLE radius.radacct_archive (
  LIKE radius.radacct INCLUDING DEFAULTS,
  PRIMARY KEY (radacctid, acctstarttime)
) PARTITION BY RANGE (acctstarttime);
CREATE TABLE radius.radacct_archive_default PARTITION OF radius.radacct_archive DEFAULT;
CREATE INDEX radacct_archive_user_idx ON radius.radacct_archive (user_id, acctstarttime DESC);
CREATE INDEX radacct_archive_tenant_idx ON radius.radacct_archive (tenant_id, acctstarttime DESC);
CREATE INDEX radacct_archive_mac_idx ON radius.radacct_archive (tenant_id, callingstationid, acctstarttime DESC);
COMMENT ON TABLE radius.radacct_archive IS 'Older sessions in monthly partitions. Clean-up drops whole partitions.';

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
CREATE TABLE radius.usage_hourly_default PARTITION OF radius.usage_hourly DEFAULT;
CREATE INDEX usage_hourly_tenant_idx ON radius.usage_hourly (tenant_id, hour_start);
COMMENT ON TABLE radius.usage_hourly IS 'Usage added per local hour each time a device reports. subject_id = the user, or the client device when it has no owner or has its own plan. Allowances are summed from here, so a session that crosses a reset is split correctly. Kept 93 days.';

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
CREATE INDEX usage_daily_tenant_idx ON radius.usage_daily (tenant_id, day);
COMMENT ON TABLE radius.usage_daily IS 'Daily totals for reports and long history, in the organization time zone. Written together with usage_hourly. A plan_id of zeros = no plan.';

CREATE TABLE radius.usage_totals (
  subject_id uuid PRIMARY KEY,
  subject_kind text NOT NULL CHECK (subject_kind IN ('user','device')),
  bytes_total bigint NOT NULL DEFAULT 0,
  seconds_total bigint NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE radius.usage_totals IS 'Lifetime totals of a user or client device, for plans with a one-time (total) allowance. No FK; rows are removed when the user or device is really deleted. Not affected by history clean-up.';

CREATE TABLE radius.login_events (
  id bigint GENERATED ALWAYS AS IDENTITY,
  at timestamptz NOT NULL DEFAULT now(),
  tenant_id uuid,
  site_id uuid,
  device_id uuid,
  user_id uuid,
  client_device_id uuid,
  username text,
  mac text,
  method text,
  accepted boolean NOT NULL,
  reason_code text NOT NULL,
  technical_detail text,
  source text NOT NULL DEFAULT 'radius',
  PRIMARY KEY (id, at)
) PARTITION BY RANGE (at);
CREATE TABLE radius.login_events_default PARTITION OF radius.login_events DEFAULT;
CREATE INDEX login_events_tenant_idx ON radius.login_events (tenant_id, at DESC);
CREATE INDEX login_events_failed_idx ON radius.login_events (tenant_id, at DESC) WHERE NOT accepted;
CREATE INDEX login_events_user_idx ON radius.login_events (user_id, at DESC);
CREATE INDEX login_events_name_idx ON radius.login_events (tenant_id, username, at DESC);
CREATE INDEX login_events_mac_idx ON radius.login_events (tenant_id, mac, at DESC);
COMMENT ON TABLE radius.login_events IS 'Every sign-in attempt with a reason code that the interface turns into plain words. Replaces radpostauth and never stores passwords. No FK. Monthly partitions.';

CREATE UNLOGGED TABLE radius.eap_attempts (
  device_id uuid NOT NULL,
  mac text NOT NULL,
  tenant_id uuid NOT NULL,
  username text,
  started_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (device_id, mac)
);
CREATE INDEX eap_attempts_started_idx ON radius.eap_attempts (started_at);
COMMENT ON TABLE radius.eap_attempts IS 'Secure Wi-Fi logins that have started but not finished. A row older than 60 seconds becomes a failed login "The device did not trust the Wi-Fi certificate" (probable). Short-lived, so not logged to disk.';

CREATE TABLE radius.radippool (
  id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
  pool_name text NOT NULL,
  framedipaddress inet NOT NULL,
  nasipaddress text NOT NULL DEFAULT '',
  pool_key text NOT NULL DEFAULT '',
  calledstationid text NOT NULL DEFAULT '',
  callingstationid text NOT NULL DEFAULT '',
  expiry_time timestamp(0) NOT NULL DEFAULT now(),
  username text DEFAULT ''
);
CREATE INDEX radippool_poolname_expire ON radius.radippool (pool_name, expiry_time);
CREATE INDEX radippool_framedipaddress ON radius.radippool (framedipaddress);
CREATE INDEX radippool_nasip_poolkey_ipaddress ON radius.radippool (nasipaddress, pool_key, framedipaddress);
COMMENT ON TABLE radius.radippool IS 'Standard FreeRADIUS table for rlm_sqlippool. Filled from ip_pools (pool_name = ip_pools.id).';

CREATE TABLE radius.device_commands (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES app.tenants ON DELETE CASCADE,
  device_id uuid NOT NULL REFERENCES app.devices ON DELETE CASCADE,
  radacctid bigint NOT NULL,
  kind text NOT NULL CHECK (kind IN ('disconnect','change_speed')),
  cause text NOT NULL,
  down_kbps integer,
  up_kbps integer,
  requested_by uuid REFERENCES app.admins ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sending','done','refused','no_answer','failed','not_supported','over')),
  error_cause text,
  attempts smallint NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX device_commands_pending_idx ON radius.device_commands (created_at) WHERE status = 'pending';
CREATE INDEX device_commands_tenant_idx ON radius.device_commands (tenant_id, created_at DESC);
CREATE INDEX device_commands_device_idx ON radius.device_commands (device_id);
CREATE INDEX device_commands_admin_idx ON radius.device_commands (requested_by);
COMMENT ON TABLE radius.device_commands IS 'Disconnect and Change speed now, with the answer of the router. cause = who or what wanted it.';

CREATE TABLE radius.connection_records (
  id bigint GENERATED ALWAYS AS IDENTITY,
  started_at timestamptz NOT NULL,
  ended_at timestamptz,
  tenant_id uuid NOT NULL,
  username text,
  person_label text,
  contact text,
  mac text,
  client_device_id uuid,
  ip inet,
  ipv6 inet,
  device_name text,
  site_name text,
  previous_hash bytea NOT NULL,
  record_hash bytea NOT NULL,
  PRIMARY KEY (id, started_at)
) PARTITION BY RANGE (started_at);
CREATE TABLE radius.connection_records_default PARTITION OF radius.connection_records DEFAULT;
CREATE INDEX connection_records_ip_idx ON radius.connection_records (tenant_id, ip, started_at);
CREATE INDEX connection_records_user_idx ON radius.connection_records (tenant_id, username, started_at);
COMMENT ON TABLE radius.connection_records IS 'Legal record of who used which IP address, from which device and when. Insert-only and hash-chained, so edits are detected. Text is copied in, because users may be deleted later. No FK.';

---------------------------------------------------------------- messages, alerts and reports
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

CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  user_id uuid REFERENCES users ON DELETE CASCADE,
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
CREATE INDEX messages_user_idx ON messages (user_id);
COMMENT ON TABLE messages IS 'Log of sent messages, without their content. dedupe_key stops the 80% notice from being sent twice in one period.';

CREATE TABLE log_targets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  name text NOT NULL,
  host text NOT NULL,
  port integer NOT NULL DEFAULT 6514 CHECK (port BETWEEN 1 AND 65535),
  protocol text NOT NULL DEFAULT 'tls' CHECK (protocol IN ('tls','tcp','udp')),
  ca_certificate text,
  events text[] NOT NULL DEFAULT '{logins,audit,alerts}',
  enabled boolean NOT NULL DEFAULT true,
  last_sent_at timestamptz,
  last_error text
);
CREATE INDEX log_targets_tenant_idx ON log_targets (tenant_id);
COMMENT ON TABLE log_targets IS 'Central log servers (syslog, RFC 5424) that receive logins, changes by admins and alerts. NULL tenant = whole installation.';

CREATE TABLE alert_rules (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  alert_key text NOT NULL,
  channels text[] NOT NULL DEFAULT '{email}',
  recipients text[] NOT NULL DEFAULT '{}',
  threshold jsonb,
  enabled boolean NOT NULL DEFAULT true,
  UNIQUE NULLS NOT DISTINCT (tenant_id, alert_key)
);
COMMENT ON TABLE alert_rules IS 'Which problems are reported, to whom and how.';

CREATE TABLE alerts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  alert_key text NOT NULL,
  subject text NOT NULL DEFAULT '',
  severity text NOT NULL CHECK (severity IN ('info','warning','critical')),
  detail jsonb NOT NULL DEFAULT '{}',
  opened_at timestamptz NOT NULL DEFAULT now(),
  notified_at timestamptz,
  resolved_at timestamptz
);
CREATE UNIQUE INDEX alerts_open_idx ON alerts (tenant_id, alert_key, subject) NULLS NOT DISTINCT WHERE resolved_at IS NULL;
COMMENT ON TABLE alerts IS 'Open and past problems. One open alert per problem, so nobody is flooded.';

CREATE TABLE push_subscriptions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  admin_id uuid NOT NULL REFERENCES admins ON DELETE CASCADE,
  endpoint text NOT NULL UNIQUE,
  keys_enc bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX push_subscriptions_admin_idx ON push_subscriptions (admin_id);
COMMENT ON TABLE push_subscriptions IS 'Phones and browsers of admins that receive alert notifications (PWA).';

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

---------------------------------------------------------------- imports, bulk work and privacy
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
COMMENT ON TABLE bulk_operations IS 'CSV and Excel imports, moves from FreeRADIUS SQL or daloRADIUS, and bulk changes: preview, progress and Undo.';

CREATE TABLE privacy_requests (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  tenant_id uuid NOT NULL REFERENCES tenants ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('export','delete')),
  user_id uuid REFERENCES users ON DELETE SET NULL,
  subject_label text NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','done','failed')),
  requested_by uuid REFERENCES admins ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);
CREATE INDEX privacy_requests_tenant_idx ON privacy_requests (tenant_id, created_at DESC);
CREATE INDEX privacy_requests_user_idx ON privacy_requests (user_id);
CREATE INDEX privacy_requests_admin_idx ON privacy_requests (requested_by);
COMMENT ON TABLE privacy_requests IS 'Export or deletion of one person''s data, kept as proof that it was done.';
