-- Accounts inside PostgreSQL, each with the fewest rights that work (docs/architecture.md, 7.5).
-- Run by a PostgreSQL superuser. Safe to run again. The passwords come from the environment.
\set ON_ERROR_STOP on
\getenv owner_password ER_OWNER_PASSWORD
\getenv app_password ER_APP_PASSWORD
\getenv radius_password ER_RADIUS_PASSWORD
\getenv backup_password ER_BACKUP_PASSWORD
SELECT format('CREATE ROLE %I LOGIN', r) FROM unnest(ARRAY['er_owner','er_app','er_radius','er_backup']) r
  WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec
ALTER ROLE er_owner PASSWORD :'owner_password';
ALTER ROLE er_app PASSWORD :'app_password';
ALTER ROLE er_radius PASSWORD :'radius_password' CONNECTION LIMIT 60;
ALTER ROLE er_backup PASSWORD :'backup_password' BYPASSRLS;
SELECT 'CREATE DATABASE easyradius OWNER er_owner ENCODING ''UTF8'' TEMPLATE template0'
  WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'easyradius') \gexec
REVOKE ALL ON DATABASE easyradius FROM PUBLIC;
GRANT CONNECT ON DATABASE easyradius TO er_app, er_radius, er_backup;
