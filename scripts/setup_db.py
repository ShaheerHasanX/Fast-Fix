import argparse
from datetime import timedelta
from getpass import getpass
import os
import sys
import warnings

import psycopg

from fastfix import workflow
from fastfix.config import ROOT, Settings
from fastfix.db import connection
from fastfix.security import hash_password, valid_email
from fastfix.storage import make_storage
from fastfix.web import DEMO_ACCOUNTS, DEMO_PASSWORD, abandon_unreferenced

from .demo_fixtures import FAULTS, REPAIR_NOTES, example_image


def install(settings):
    # Each file is an independent SQL transaction with its own BEGIN and COMMIT.
    with psycopg.connect(settings.database_url, autocommit=True, connect_timeout=7) as conn:
        for filename in ("schema.sql", "views.sql", "data.sql"):
            conn.execute((ROOT / "sql" / filename).read_text(encoding="utf-8"), prepare=False)
            print(f"Applied {filename}")


def create_admin(settings, email, name):
    email = email.lower().strip()
    name = name.strip()
    if not valid_email(email) or not 2 <= len(name) <= 100:
        raise SystemExit("Enter a valid email and a name of 2–100 characters.")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        password = getpass("Admin password (10–128 characters): ")
        confirm = getpass("Confirm password: ")
    if password != confirm or not 10 <= len(password) <= 128:
        raise SystemExit("Passwords must match and contain 10–128 characters.")
    with connection(settings) as conn:
        result = conn.execute("""
            INSERT INTO users (role_code, full_name, email, password_hash, affiliation)
            VALUES ('admin', %s, %s, %s, 'Staff') ON CONFLICT (email) DO NOTHING RETURNING id
        """, (name, email, hash_password(password))).fetchone()
        if result is None:
            raise SystemExit("An account already uses that email.")
    print(f"Created FASTFix admin {email}")


def demo_seed(settings):
    if not settings.demo_mode or settings.storage != "local" or settings.secure_cookie or os.getenv("VERCEL") == "1":
        raise SystemExit("Demo seeding requires DEMO_MODE=true, local photo storage, and a local app.")
    storage = make_storage(settings)
    pending = []
    try:
        with connection(settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(80349)")
            if conn.execute("SELECT id FROM users WHERE email = %s", (DEMO_ACCOUNTS["admin"],)).fetchone():
                print("Demo admin already exists. Sample data was left as is.")
                return
            staff = []
            shared_hash = hash_password(DEMO_PASSWORD)
            for name, role, email, affiliation in (
                ("Mariam Khan", "reporter", DEMO_ACCOUNTS["reporter"], "Student"),
                ("Hamza Ali", "responder", DEMO_ACCOUNTS["responder"], "Staff"),
                ("Bilal Ahmed", "responder", "facilities@fastfix.example", "Staff"),
                ("Sara Siddiqui", "admin", DEMO_ACCOUNTS["admin"], "Staff"),
            ):
                staff.append(conn.execute("""
                    INSERT INTO users (role_code, full_name, email, password_hash, affiliation)
                    VALUES (%s, %s, %s, %s, %s) RETURNING *
                """, (role, name, email, shared_hash, affiliation)).fetchone())
            reporter, it, facilities, admin = staff
            for index, fixture in enumerate(FAULTS):
                add_demo_report(conn, storage, pending, fixture, reporter, (it, facilities), admin,
                                timedelta(hours=(len(FAULTS) - index) * 25))
    except Exception:
        abandon_unreferenced(settings, storage, pending)
        raise
    print("Added four demo users and eight sample reports.")


def add_demo_report(conn, storage, pending, fixture, reporter, responders, admin, age):
    title, category, building, x, y, floor, room, description, priority, state, staff_index = fixture
    responder = responders[staff_index]
    fault_id = workflow.create_report(conn, reporter, {
        "title": title, "description": description, "category": str(conn.execute(
            "SELECT id FROM categories WHERE name = %s", (category,)).fetchone()["id"]),
        "building": str(conn.execute("SELECT id FROM buildings WHERE name = %s", (building,)).fetchone()["id"]),
        "pin_x": str(x), "pin_y": str(y), "floor": floor, "room": room,
    }, storage, example_image(title, category), pending)
    report = lambda: workflow.get_report(conn, fault_id, admin)
    if state == "flagged":
        workflow.flag_report(conn, report(), reporter, {"reason": "The access point is still offline today."})
    if priority:
        workflow.assign(conn, report(), admin, {"responder": str(responder["id"]), "priority": priority})
        if state != "assigned":
            workflow.start_work(conn, report(), responder, {"progress_note": "Inspected the reported fault on site."})
        if state in {"awaiting_verification", "verified", "returned"}:
            workflow.submit_repair(conn, report(), responder, {"repair_note": REPAIR_NOTES[category]},
                                   storage, example_image(title, category, after=True), pending)
        if state in {"verified", "returned"}:
            review_note = ("Confirmed the repair and closed the report." if state == "verified"
                           else "The room still stays warm. Check the thermostat before resubmitting.")
            repair_id = conn.execute(
                "SELECT max(id) AS id FROM repair_records WHERE assignment_id = %s",
                (report()["assignment_id"],),
            ).fetchone()["id"]
            workflow.review_repair(conn, report(), admin, {
                "decision": state, "review_note": review_note, "repair_id": str(repair_id),
            })
    backdate(conn, report(), age)


def backdate(conn, report, age):
    created = report["created_at"] - age
    fault_id = report["id"]
    conn.execute("UPDATE fault_reports SET created_at = %s WHERE id = %s", (created, fault_id))
    events = conn.execute("SELECT id, event FROM status_history WHERE fault_id = %s ORDER BY id", (fault_id,)).fetchall()
    milestones = {}
    for index, event in enumerate(events):
        timestamp = created + timedelta(hours=index * (1.25 + fault_id % 4))
        conn.execute("UPDATE status_history SET occurred_at = %s WHERE id = %s", (timestamp, event["id"]))
        milestones[event["event"]] = timestamp
    conn.execute("UPDATE photos SET uploaded_at = %s WHERE id = %s", (created, report["before_photo_id"]))
    if "flagged" in milestones:
        conn.execute("UPDATE report_flags SET created_at = %s WHERE fault_id = %s", (milestones["flagged"], fault_id))
    assignment = report["assignment_id"]
    if assignment:
        conn.execute("UPDATE assignments SET assigned_at = %s, ended_at = %s WHERE id = %s",
                     (milestones["assigned"], milestones.get("verified"), assignment))
    if "repair_submitted" in milestones:
        timestamp = milestones["repair_submitted"]
        repair = conn.execute("""
            UPDATE repair_records SET submitted_at = %s WHERE assignment_id = %s RETURNING id, after_photo_id
        """, (timestamp, assignment)).fetchone()
        conn.execute("UPDATE photos SET uploaded_at = %s WHERE id = %s", (timestamp, repair["after_photo_id"]))
        reviewed = milestones.get("verified") or milestones.get("returned")
        if reviewed:
            conn.execute("UPDATE repair_reviews SET reviewed_at = %s WHERE repair_id = %s", (reviewed, repair["id"]))


def main():
    parser = argparse.ArgumentParser(description="Initialize the FASTFix database.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install", help="Install the SQL schema, views, and catalog.")
    commands.add_parser("demo", help="Add fictional demo accounts, reports, and evidence.")
    admin = commands.add_parser("admin", help="Create the first real admin.")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "install":
        install(settings)
    elif args.command == "demo":
        demo_seed(settings)
    else:
        create_admin(settings, args.email, args.name)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, psycopg.Error) as exc:
        sys.exit(str(exc))
