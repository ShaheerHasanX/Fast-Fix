from dataclasses import dataclass

from .storage import save_photo


STATUSES = {
    "submitted": "Submitted",
    "assigned": "Assigned",
    "in_progress": "In progress",
    "awaiting_verification": "Awaiting verification",
    "returned": "Returned",
    "verified": "Verified",
}
PRIORITIES = {"low": "Low", "normal": "Normal", "high": "High", "urgent": "Urgent"}
EVENTS = {
    "reported": "Report submitted", "assigned": "Responder assigned", "reassigned": "Responder changed",
    "priority": "Priority updated", "progress": "Progress updated", "repair_submitted": "Repair submitted",
    "verified": "Repair verified", "returned": "Repair returned", "flagged": "Issue flagged",
    "flag_reviewed": "Flag reviewed", "reopened": "Report reopened", "location_corrected": "Location corrected",
}


@dataclass
class Problem(Exception):
    message: str
    code: int = 400


def field(form, name, minimum=0, maximum=100):
    value = form.get(name, "")
    if not isinstance(value, str):
        raise Problem("A form field is invalid.")
    value = value.strip()
    if not minimum <= len(value) <= maximum or "\x00" in value:
        label = name.replace("_", " ").capitalize()
        raise Problem(f"{label} must contain {minimum}–{maximum} characters.")
    return value


def number(form, name, minimum=1, maximum=2**63 - 1):
    try:
        result = int(field(form, name, 1, 19))
    except ValueError as exc:
        raise Problem(f"Choose a valid {name.replace('_', ' ')}.") from exc
    if not minimum <= result <= maximum:
        raise Problem(f"Choose a valid {name.replace('_', ' ')}.")
    return result


def account_guard(conn, actor, exclusive=False):
    # User maintenance and report workflow must agree on active roles and assignments.
    sql = ("SELECT pg_advisory_xact_lock(80349)" if exclusive
           else "SELECT pg_advisory_xact_lock_shared(80349)")
    conn.execute(sql)
    current = conn.execute("SELECT role_code, active FROM users WHERE id = %s", (actor["id"],)).fetchone()
    if not current or not current["active"] or current["role_code"] != actor["role_code"]:
        raise Problem("Your account access changed. Sign in again.", 403)


def history(conn, fault_id, actor_id, old, new, event, note=None):
    conn.execute("""
        INSERT INTO status_history (fault_id, actor_id, old_status, new_status, event, note)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (fault_id, actor_id, old, new, event, note))


def change_status(conn, report, actor, new, event, note=None):
    if new != report["status"]:
        conn.execute("UPDATE fault_reports SET status = %s WHERE id = %s", (new, report["id"]))
    history(conn, report["id"], actor["id"], report["status"], new, event, note)


def report_location(conn, form):
    building_id = number(form, "building")
    x, y = number(form, "pin_x", 0, 1000), number(form, "pin_y", 0, 550)
    floor, room = field(form, "floor", maximum=24) or None, field(form, "room", maximum=40) or None
    building = conn.execute("SELECT * FROM buildings WHERE id = %s AND active FOR SHARE",
                            (building_id,)).fetchone()
    if not building:
        raise Problem("Choose an active building.")
    if not (building["x_min"] <= x <= building["x_max"] and building["y_min"] <= y <= building["y_max"]):
        raise Problem("Place the pin inside the selected building.")

    # Wait for a concurrent insert of the same location, then reuse its key.
    location = conn.execute("""
        INSERT INTO locations (building_id, pin_x, pin_y, floor, room) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (building_id, pin_x, pin_y, floor, room) DO NOTHING RETURNING id
    """, (building_id, x, y, floor, room)).fetchone()
    if not location:
        location = conn.execute("""
            SELECT id FROM locations WHERE building_id = %s AND pin_x = %s AND pin_y = %s
              AND floor IS NOT DISTINCT FROM %s AND room IS NOT DISTINCT FROM %s
        """, (building_id, x, y, floor, room)).fetchone()
    return {"location_id": location["id"], "building": building["name"], "pin_x": x, "pin_y": y,
            "floor": floor, "room": room}


def create_report(conn, actor, form, storage, photo, pending):
    account_guard(conn, actor)
    title = field(form, "title", 5, 100)
    description = field(form, "description", 12, 2000)
    category_id = number(form, "category")
    category = conn.execute("SELECT id FROM categories WHERE id = %s AND active FOR SHARE",
                            (category_id,)).fetchone()
    if not category:
        raise Problem("Choose an active category.")
    location = report_location(conn, form)
    photo_id = save_photo(conn, storage, photo, pending)
    fault_id = conn.execute("""
        INSERT INTO fault_reports (reporter_id, category_id, location_id, before_photo_id, title, description)
        VALUES (%s, %s, %s, %s, %s, %s) RETURNING id
    """, (actor["id"], category_id, location["location_id"], photo_id, title, description)).fetchone()["id"]
    history(conn, fault_id, actor["id"], None, "submitted", "reported")
    return fault_id


def location_caption(location):
    coordinates = f"X {location['pin_x']}, Y {location['pin_y']}"
    return " · ".join(part for part in (location["building"], location["floor"], location["room"], coordinates) if part)


def correct_location(conn, report, actor, form):
    if report["status"] == "verified":
        raise Problem("Reopen this verified report before correcting its location.", 409)
    if number(form, "previous_location_id") != report["location_id"]:
        raise Problem("The report location changed. Review the current details before trying again.", 409)
    reason = field(form, "location_reason", 5, 500)
    location = report_location(conn, form)
    if location["location_id"] == report["location_id"]:
        raise Problem("The location is already up to date.", 409)
    conn.execute("UPDATE fault_reports SET location_id = %s WHERE id = %s", (location["location_id"], report["id"]))
    note = f"Previous location: {location_caption(report)}\nCorrected location: {location_caption(location)}\n{reason}"
    change_status(conn, report, actor, report["status"], "location_corrected", note)


def visible(report, actor):
    return report and (
        actor["role_code"] == "admin"
        or (actor["role_code"] == "reporter" and report["reporter_id"] == actor["id"])
        or (actor["role_code"] == "responder" and report["responder_id"] == actor["id"]
            and report["status"] != "submitted")
    )


def get_report(conn, fault_id, actor, lock=False):
    if lock:
        conn.execute("SELECT id FROM fault_reports WHERE id = %s FOR UPDATE", (fault_id,))
    report = conn.execute("SELECT * FROM v_fault_queue WHERE id = %s", (fault_id,)).fetchone()
    if not visible(report, actor):
        raise Problem("That report could not be found.", 404)
    return report


def assign(conn, report, actor, form):
    if report["status"] not in {"submitted", "assigned", "in_progress", "returned"}:
        raise Problem("This report cannot be assigned in its current status.", 409)
    priority = field(form, "priority", 1, 10)
    if priority not in PRIORITIES:
        raise Problem("Choose a priority.")
    responder_id = number(form, "responder")
    responder = conn.execute("""
        SELECT full_name FROM users WHERE id = %s AND role_code = 'responder' AND active
    """, (responder_id,)).fetchone()
    if not responder:
        raise Problem("Choose an active responder.")
    current_assignment = report["assignment_id"] if report["ended_at"] is None else None
    if current_assignment and report["responder_id"] == responder_id and report["priority"] == priority:
        raise Problem("The assignment and priority are already up to date.", 409)

    conn.execute("UPDATE fault_reports SET priority = %s WHERE id = %s", (priority, report["id"]))
    if current_assignment and report["responder_id"] == responder_id:
        change_status(conn, report, actor, report["status"], "priority", f"{PRIORITIES[priority]} priority.")
        return
    if current_assignment:
        conn.execute("UPDATE assignments SET ended_at = clock_timestamp() WHERE id = %s",
                     (current_assignment,))
    conn.execute("INSERT INTO assignments (fault_id, responder_id, assigned_by) VALUES (%s, %s, %s)",
                 (report["id"], responder_id, actor["id"]))
    event = "reassigned" if current_assignment else "assigned"
    note = f"{responder['full_name']} · {PRIORITIES[priority]} priority."
    change_status(conn, report, actor, "assigned", event, note)


def start_work(conn, report, actor, form):
    if report["status"] not in {"assigned", "returned", "in_progress"}:
        raise Problem("Progress can only be recorded for an active assignment.", 409)
    note = field(form, "progress_note", maximum=1000)
    if report["status"] == "in_progress" and not note:
        raise Problem("Add a note to record another progress update.")
    change_status(conn, report, actor, "in_progress", "progress", note or None)


def submit_repair(conn, report, actor, form, storage, photo, pending):
    if report["status"] not in {"assigned", "in_progress", "returned"} or report["ended_at"] is not None:
        raise Problem("This report is currently unavailable for a repair submission.", 409)
    note = field(form, "repair_note", 10, 2000)
    photo_id = save_photo(conn, storage, photo, pending)
    conn.execute("INSERT INTO repair_records (assignment_id, after_photo_id, note) VALUES (%s, %s, %s)",
                 (report["assignment_id"], photo_id, note))
    change_status(conn, report, actor, "awaiting_verification", "repair_submitted")


def review_repair(conn, report, actor, form):
    if report["status"] != "awaiting_verification":
        raise Problem("This repair is no longer awaiting verification.", 409)
    decision = field(form, "decision", 1, 10)
    if decision not in {"verified", "returned"}:
        raise Problem("Choose whether to verify the repair or return it.")
    if report["has_open_flag"] and decision == "verified":
        raise Problem("Review the reporter's open flag before verifying the repair.", 409)
    note = field(form, "review_note", 1 if decision == "returned" else 0, 2000) or None
    repair = conn.execute("""
        SELECT id FROM repair_records WHERE assignment_id = %s ORDER BY id DESC LIMIT 1
    """, (report["assignment_id"],)).fetchone()
    if not repair or repair["id"] != number(form, "repair_id"):
        raise Problem("The repair evidence changed. Review the latest submission.", 409)
    conn.execute("INSERT INTO repair_reviews (repair_id, admin_id, decision, note) VALUES (%s, %s, %s, %s)",
                 (repair["id"], actor["id"], decision, note))
    if decision == "verified":
        conn.execute("UPDATE assignments SET ended_at = clock_timestamp() WHERE id = %s",
                     (report["assignment_id"],))
    change_status(conn, report, actor, decision, decision, note)


def flag_report(conn, report, actor, form):
    if report["has_open_flag"]:
        raise Problem("There is already an open flag on this report.", 409)
    reason = field(form, "reason", 10, 1000)
    conn.execute("INSERT INTO report_flags (fault_id, reason) VALUES (%s, %s)", (report["id"], reason))
    change_status(conn, report, actor, report["status"], "flagged", reason)


def review_flag(conn, report, actor, form):
    flag = conn.execute("""
        SELECT id FROM report_flags WHERE fault_id = %s AND handled_at IS NULL
    """, (report["id"],)).fetchone()
    if not flag or flag["id"] != number(form, "flag_id"):
        raise Problem("This flag has already been reviewed.", 409)
    resolution = field(form, "resolution", 1, 15)
    valid = {"reopened", "dismissed"} if report["status"] == "verified" else {"acknowledged", "dismissed"}
    if resolution not in valid:
        raise Problem("Choose an available flag resolution.")
    note = field(form, "resolution_note", 10, 1000)
    conn.execute("""
        UPDATE report_flags SET handled_by = %s, handled_at = clock_timestamp(),
            resolution = %s, resolution_note = %s WHERE id = %s
    """, (actor["id"], resolution, note, flag["id"]))
    status = "submitted" if resolution == "reopened" else report["status"]
    if resolution == "reopened":
        conn.execute("UPDATE fault_reports SET status = 'submitted', priority = NULL WHERE id = %s",
                     (report["id"],))
        history(conn, report["id"], actor["id"], report["status"], status, "reopened", note)
    else:
        change_status(conn, report, actor, status, "flag_reviewed", f"{resolution.capitalize()}. {note}")
