-- 1. Pending queue using the joined queue view and priority ordering.
SELECT id, title, category, building, room, priority, status, responder
FROM v_fault_queue
WHERE status <> 'verified'
ORDER BY CASE priority WHEN 'urgent' THEN 1 WHEN 'high' THEN 2
             WHEN 'normal' THEN 3 WHEN 'low' THEN 4 ELSE 5 END, created_at;

-- 2. A correlated subquery for responders who have active work.
SELECT u.full_name, u.email
FROM users u
WHERE u.role_code = 'responder' AND u.active AND EXISTS (
    SELECT 1 FROM assignments a WHERE a.responder_id = u.id AND a.ended_at IS NULL
)
ORDER BY u.full_name;

-- 3. Grouped timing report. NULL means the milestone has not been reached.
SELECT c.name, count(t.assignment_hours) AS assigned, count(t.first_response_hours) AS responded,
       count(t.repair_hours) AS repaired, count(t.verified_hours) AS verified,
       round(avg(t.assignment_hours), 2) AS avg_assignment_hr,
       round(avg(t.first_response_hours), 2) AS avg_first_response_hr,
       round(avg(t.repair_hours), 2) AS avg_assignment_to_repair_hr,
       round(avg(t.verified_hours), 2) AS avg_to_verified_hr
FROM categories c LEFT JOIN v_report_timing t ON t.category_id = c.id
GROUP BY c.id, c.name ORDER BY c.name;

-- 4. Recurrence by category and building using a GROUP BY/HAVING view.
SELECT category, building, total, pending FROM v_recurring_faults
ORDER BY total DESC, building, category;

-- 5. Latest evidence and admin decision by report, including reports without evidence.
SELECT f.id, f.title, repair.submitted_at, rr.decision, rr.reviewed_at
FROM fault_reports f
LEFT JOIN LATERAL (
    SELECT r.id, r.submitted_at FROM repair_records r
    JOIN assignments a ON a.id = r.assignment_id
    WHERE a.fault_id = f.id ORDER BY r.id DESC LIMIT 1
) repair ON true
LEFT JOIN repair_reviews rr ON rr.repair_id = repair.id
ORDER BY f.id;
