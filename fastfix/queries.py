from math import ceil

from .workflow import PRIORITIES, STATUSES


PAGE_SIZE = 10


def scope(actor):
    if actor["role_code"] == "reporter":
        return "reporter_id = %s", (actor["id"],)
    if actor["role_code"] == "responder":
        return "responder_id = %s AND status <> 'submitted'", (actor["id"],)
    return "true", ()


def queue(conn, actor, query):
    where, args = scope(actor)
    counts = conn.execute(f"""
        SELECT count(*) AS total,
               count(*) FILTER (WHERE status = 'submitted') AS submitted,
               count(*) FILTER (WHERE status IN ('assigned', 'in_progress', 'returned')) AS working,
               count(*) FILTER (WHERE status = 'awaiting_verification') AS review,
               count(*) FILTER (WHERE status = 'verified') AS verified,
               count(*) FILTER (WHERE has_open_flag) AS flagged
        FROM v_fault_queue WHERE {where}
    """, args).fetchone()
    filters = {key: query.get(key, "") for key in ("q", "status", "priority", "building", "flagged")}
    filters["q"] = filters["q"].replace("\x00", "").strip()[:100]
    filters["status"] = filters["status"] if filters["status"] in STATUSES or filters["status"] == "working" else ""
    filters["priority"] = filters["priority"] if filters["priority"] in PRIORITIES else ""
    filters["building"] = filters["building"] if filters["building"].isascii() and (
        filters["building"].isdigit() and 1 <= len(filters["building"]) <= 18) else ""
    filters["flagged"] = "1" if filters["flagged"] == "1" else ""
    if filters["q"]:
        where += """ AND strpos(lower(concat_ws(' ', 'FF-' || lpad(id::text, greatest(4, length(id::text)), '0'),
                  title, description, category, building, floor, room, reporter, responder)), lower(%s)) > 0"""
        args += (filters["q"],)
    if filters["status"] == "working":
        where += " AND status IN ('assigned', 'in_progress', 'returned')"
    elif filters["status"]:
        where += " AND status = %s"
        args += (filters["status"],)
    if filters["priority"]:
        where += " AND priority = %s"
        args += (filters["priority"],)
    if filters["building"]:
        where += " AND building_id = %s"
        args += (int(filters["building"]),)
    if filters["flagged"]:
        where += " AND has_open_flag"

    total = conn.execute(f"SELECT count(*) AS total FROM v_fault_queue WHERE {where}", args).fetchone()["total"]
    pages = max(1, ceil(total / PAGE_SIZE))
    raw_page = query.get("page", "1")
    page = min(pages, max(1, int(raw_page))) if raw_page.isascii() and raw_page.isdigit() and len(raw_page) <= 9 else 1
    reports = conn.execute(f"""
        SELECT * FROM v_fault_queue WHERE {where} ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s
    """, (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    return {"reports": reports, "counts": counts, "filters": filters, "page": page,
            "pages": pages, "total": total, "page_size": PAGE_SIZE}


def report_detail(conn, report):
    fault_id = report["id"]
    return {
        "buildings": conn.execute("SELECT * FROM buildings ORDER BY name").fetchall(),
        "repairs": conn.execute("""
            SELECT r.*, responder.full_name AS responder, review.decision, review.note AS review_note,
                   review.reviewed_at, admin.full_name AS reviewer
            FROM repair_records r JOIN assignments a ON a.id = r.assignment_id
            JOIN users responder ON responder.id = a.responder_id
            LEFT JOIN repair_reviews review ON review.repair_id = r.id
            LEFT JOIN users admin ON admin.id = review.admin_id
            WHERE a.fault_id = %s ORDER BY r.id DESC
        """, (fault_id,)).fetchall(),
        "events": conn.execute("""
            SELECT h.*, u.full_name AS actor FROM status_history h JOIN users u ON u.id = h.actor_id
            WHERE h.fault_id = %s ORDER BY h.id DESC
        """, (fault_id,)).fetchall(),
        "flag": conn.execute("""
            SELECT * FROM report_flags WHERE fault_id = %s AND handled_at IS NULL
        """, (fault_id,)).fetchone(),
    }


def insights(conn):
    return {
        "metrics": conn.execute("""
            SELECT count(*) FILTER (WHERE status <> 'verified') AS pending,
                   count(*) FILTER (WHERE status = 'submitted') AS unassigned,
                   count(*) FILTER (WHERE status = 'awaiting_verification') AS review,
                   round(avg(assignment_hours), 1) AS assignment,
                   round(avg(first_response_hours), 1) AS response,
                   round(avg(repair_hours), 1) AS repair
            FROM v_fault_queue q JOIN v_report_timing t ON t.fault_id = q.id
        """).fetchone(),
        "workload": conn.execute("SELECT * FROM v_responder_workload ORDER BY open_jobs DESC, full_name").fetchall(),
        "recurring": conn.execute("SELECT * FROM v_recurring_faults ORDER BY total DESC, building, category").fetchall(),
        "locations": conn.execute("""
            SELECT building, count(*) FILTER (WHERE status <> 'verified') AS pending,
                   count(*) FILTER (WHERE status = 'awaiting_verification') AS review,
                   count(*) FILTER (WHERE has_open_flag) AS flagged
            FROM v_fault_queue GROUP BY building ORDER BY pending DESC, building
        """).fetchall(),
        "timings": conn.execute("""
            SELECT category, count(assignment_hours) AS assigned, count(first_response_hours) AS responded,
                   count(repair_hours) AS repaired, count(verified_hours) AS verified,
                   round(avg(assignment_hours), 1) AS assignment, round(avg(first_response_hours), 1) AS response,
                   round(avg(repair_hours), 1) AS repair, round(avg(verified_hours), 1) AS verification
            FROM v_fault_queue q JOIN v_report_timing t ON t.fault_id = q.id
            GROUP BY category ORDER BY category
        """).fetchall(),
    }
