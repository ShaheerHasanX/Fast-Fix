BEGIN;

CREATE OR REPLACE VIEW v_fault_queue AS
SELECT f.*, c.name AS category, l.building_id, b.name AS building, l.floor, l.room, l.pin_x, l.pin_y,
       reporter.full_name AS reporter, a.id AS assignment_id, a.responder_id, a.assigned_at, a.ended_at,
       responder.full_name AS responder, EXISTS (
           SELECT 1 FROM report_flags fl WHERE fl.fault_id = f.id AND fl.handled_at IS NULL
       ) AS has_open_flag
FROM fault_reports f
JOIN categories c ON c.id = f.category_id
JOIN locations l ON l.id = f.location_id
JOIN buildings b ON b.id = l.building_id
JOIN users reporter ON reporter.id = f.reporter_id
LEFT JOIN LATERAL (
    SELECT id, responder_id, assigned_at, ended_at
    FROM assignments WHERE fault_id = f.id ORDER BY id DESC LIMIT 1
) a ON true
LEFT JOIN users responder ON responder.id = a.responder_id;

CREATE OR REPLACE VIEW v_responder_workload AS
SELECT u.id, u.full_name, u.active,
       count(a.id) FILTER (WHERE a.ended_at IS NULL) AS open_jobs,
       count(a.id) FILTER (WHERE a.ended_at IS NULL AND f.status = 'awaiting_verification') AS awaiting_verification,
       count(a.id) FILTER (WHERE a.ended_at IS NULL AND f.status = 'returned') AS returned_jobs
FROM users u
LEFT JOIN assignments a ON a.responder_id = u.id
LEFT JOIN fault_reports f ON f.id = a.fault_id
WHERE u.role_code = 'responder'
GROUP BY u.id, u.full_name, u.active;

CREATE OR REPLACE VIEW v_report_timing AS
SELECT f.id AS fault_id, f.category_id, f.created_at,
       extract(epoch FROM (milestones.first_assignment - f.created_at)) / 3600.0 AS assignment_hours,
       extract(epoch FROM (milestones.first_response - milestones.first_assignment)) / 3600.0 AS first_response_hours,
       extract(epoch FROM (milestones.latest_verification - f.created_at)) / 3600.0 AS verified_hours,
       extract(epoch FROM accepted_repair.elapsed) / 3600.0 AS repair_hours
FROM fault_reports f
JOIN LATERAL (
    SELECT min(h.occurred_at) FILTER (WHERE h.event = 'assigned') AS first_assignment,
           min(h.occurred_at) FILTER (WHERE h.event IN ('progress', 'repair_submitted')) AS first_response,
           max(h.occurred_at) FILTER (WHERE h.event = 'verified' AND f.status = 'verified') AS latest_verification
    FROM status_history h WHERE h.fault_id = f.id
) milestones ON true
LEFT JOIN LATERAL (
    SELECT r.submitted_at - a.assigned_at AS elapsed
    FROM assignments a
    JOIN repair_records r ON r.assignment_id = a.id
    JOIN repair_reviews review ON review.repair_id = r.id AND review.decision = 'verified'
    WHERE a.fault_id = f.id AND f.status = 'verified'
    ORDER BY review.reviewed_at DESC, r.id DESC
    LIMIT 1
) accepted_repair ON true;

CREATE OR REPLACE VIEW v_recurring_faults AS
SELECT category_id, category, building_id, building, count(*) AS total,
       count(*) FILTER (WHERE status <> 'verified') AS pending
FROM v_fault_queue
GROUP BY category_id, category, building_id, building
HAVING count(*) > 1;

COMMIT;
