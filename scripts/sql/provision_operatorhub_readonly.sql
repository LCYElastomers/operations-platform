-- DOCCTRL-090: dedicated read-only OperatorHub role for Document Control import.
-- Run as a PostgreSQL superuser on host 192.168.50.12, database operator_exam.
-- Example (Ubuntu): sudo -u postgres psql -d operator_exam -f provision_operatorhub_readonly.sql
--
-- Replace __PASSWORD__ before running. Never reuse operator_exam_app credentials.
-- This script does NOT modify OperatorHub application objects beyond GRANTs.

BEGIN;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'operations_platform_oh_readonly') THEN
    CREATE ROLE operations_platform_oh_readonly
      LOGIN
      PASSWORD '__PASSWORD__'
      NOSUPERUSER
      NOCREATEDB
      NOCREATEROLE
      NOINHERIT
      NOREPLICATION;
  ELSE
    ALTER ROLE operations_platform_oh_readonly
      WITH LOGIN PASSWORD '__PASSWORD__'
      NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
  END IF;
END
$$;

GRANT CONNECT ON DATABASE operator_exam TO operations_platform_oh_readonly;
GRANT USAGE ON SCHEMA public TO operations_platform_oh_readonly;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM operations_platform_oh_readonly;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM operations_platform_oh_readonly;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM operations_platform_oh_readonly;

GRANT SELECT ON TABLE "Sop" TO operations_platform_oh_readonly;
GRANT SELECT ON TABLE "SopPlantArea" TO operations_platform_oh_readonly;
GRANT SELECT ON TABLE "PlantArea" TO operations_platform_oh_readonly;

-- DOCCTRL-090C: Document Control employee roster import (minimum SELECT set).
-- Do not auto-apply in application code; a DBA must run this on operator_exam.
GRANT SELECT ON TABLE "Employee" TO operations_platform_oh_readonly;

-- Future tables must be granted explicitly; do not enable default privileges for this role.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  REVOKE ALL ON TABLES FROM operations_platform_oh_readonly;

COMMIT;

-- Verification (expect SELECT=true, INSERT/UPDATE/DELETE=false):
-- SET ROLE operations_platform_oh_readonly;
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Sop"', 'SELECT');
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Sop"', 'INSERT');
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Employee"', 'SELECT');
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Employee"', 'INSERT');
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Employee"', 'UPDATE');
-- SELECT has_table_privilege('operations_platform_oh_readonly', '"Employee"', 'DELETE');
