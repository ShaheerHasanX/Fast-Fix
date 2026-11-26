-- PostgreSQL / psql walkthrough using existing seed data.
-- Always rolls back. The corresponding application transaction is in workflow.py.
BEGIN;
SELECT id, status FROM fault_reports
WHERE status = 'submitted' ORDER BY id LIMIT 1 FOR UPDATE;

DO $demo$
DECLARE
    target_id bigint;
    staff_id bigint;
    admin_id bigint;
BEGIN
    SELECT id INTO target_id FROM fault_reports WHERE status = 'submitted'
        ORDER BY id LIMIT 1 FOR UPDATE;
    SELECT id INTO staff_id FROM users WHERE role_code = 'responder' AND active ORDER BY id LIMIT 1;
    SELECT id INTO admin_id FROM users WHERE role_code = 'admin' AND active ORDER BY id LIMIT 1;
    IF target_id IS NULL OR staff_id IS NULL OR admin_id IS NULL THEN
        RAISE NOTICE 'Seed an unassigned fault, an admin, and a responder first.';
        RETURN;
    END IF;
    INSERT INTO assignments (fault_id, responder_id, assigned_by) VALUES (target_id, staff_id, admin_id);
    UPDATE fault_reports SET priority = 'normal', status = 'assigned' WHERE id = target_id;
    INSERT INTO status_history (fault_id, actor_id, old_status, new_status, event, note)
    VALUES (target_id, admin_id, 'submitted', 'assigned', 'assigned', 'Transaction demonstration.');
END;
$demo$;

SELECT f.id, f.status, a.responder_id, h.event
FROM fault_reports f JOIN assignments a ON a.fault_id = f.id
JOIN status_history h ON h.fault_id = f.id
WHERE h.note = 'Transaction demonstration.' AND a.ended_at IS NULL;
ROLLBACK;
