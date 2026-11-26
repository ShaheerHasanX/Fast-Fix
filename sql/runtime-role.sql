-- Apply as the owner with psql -v app_role=fastfix_web -f sql/runtime-role.sql.
-- The login must already exist. These permissions target the default public schema.
\set ON_ERROR_STOP on
BEGIN;
GRANT USAGE ON SCHEMA public TO :"app_role";
GRANT SELECT ON roles, users, categories, buildings, locations, photos, fault_reports,
    assignments, repair_records, repair_reviews, report_flags, status_history TO :"app_role";
GRANT SELECT ON v_fault_queue, v_responder_workload, v_report_timing, v_recurring_faults TO :"app_role";
GRANT INSERT ON users, categories, buildings, locations, photos, fault_reports, assignments,
    repair_records, repair_reviews, report_flags, status_history TO :"app_role";
GRANT UPDATE (role_code, active) ON users TO :"app_role";
GRANT UPDATE (name, active) ON categories TO :"app_role";
GRANT UPDATE (name, active, x_min, y_min, x_max, y_max) ON buildings TO :"app_role";
GRANT UPDATE (status, priority, location_id) ON fault_reports TO :"app_role";
GRANT UPDATE (ended_at) ON assignments TO :"app_role";
GRANT UPDATE (handled_by, handled_at, resolution, resolution_note) ON report_flags TO :"app_role";
GRANT USAGE ON SEQUENCE users_id_seq, categories_id_seq, buildings_id_seq, locations_id_seq,
    photos_id_seq, fault_reports_id_seq, assignments_id_seq, repair_records_id_seq,
    report_flags_id_seq, status_history_id_seq TO :"app_role";
COMMIT;
