from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from fastfix.config import Settings
from fastfix.db import connection
from fastfix.web import create_app
from scripts.demo_fixtures import example_image
from scripts.setup_db import demo_seed, install


PHOTO = example_image("Projector test", "Electrical")
PASSWORD = "ClassroomWorkflow26!"


class WorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = os.getenv("TEST_DATABASE_URL")
        if not database:
            raise RuntimeError("Set TEST_DATABASE_URL to a PostgreSQL 15+ test database.")
        schema = "fastfix_test_" + uuid4().hex
        with psycopg.connect(database, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def drop_schema():
            with psycopg.connect(database, autocommit=True) as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        cls.addClassCleanup(drop_schema)
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.settings = Settings(make_conninfo(database, options=f"-c search_path={schema}"),
                                "testing-only-session-secret-used-for-test-workflow", False, True,
                                "local", Path(directory.name))
        install(cls.settings)
        demo_seed(cls.settings)
        cls.app = create_app(cls.settings)

    def setUp(self):
        self.reporter = self.user("reporter")
        self.admin = self.user("admin")
        self.responder = self.user("responder")

    def user(self, role):
        client = TestClient(self.app)
        self.addCleanup(client.close)
        response = self.post(client, "/demo", {"role": role}, page="/login")
        self.assertEqual(response.status_code, 303, response.text[:1000])
        return client

    def csrf(self, client, path):
        page = client.get(path)
        self.assertEqual(page.status_code, 200, page.text[:1000])
        return self.hidden(page, "csrf")

    def hidden(self, response, name):
        return re.search(fr'name="{name}" value="([^"]+)"', response.text).group(1)

    def post(self, client, path, data, page="/reports", files=None, token=None):
        token = token or self.csrf(client, page)
        return client.post(path, data={**data, "csrf": token}, files=files, follow_redirects=False)

    def rows(self, query, arguments=()):
        with connection(self.settings) as conn:
            return conn.execute(query, arguments).fetchall()

    def fields(self, title):
        return {
            "title": title, "description": "The fixture appeared to fail during a scheduled class.",
            "category": str(self.rows("SELECT id FROM categories WHERE name = 'Electrical'")[0]["id"]),
            "building": str(self.rows("SELECT id FROM buildings WHERE name = 'Academic Block'")[0]["id"]),
            "pin_x": "240", "pin_y": "390", "floor": "First floor", "room": "Room B-121",
        }

    def upload_report(self, title, client=None):
        response = self.post(client or self.reporter, "/reports/new", self.fields(title),
                             page="/reports/new", files={"photo": ("report.jpg", PHOTO, "image/jpeg")})
        self.assertEqual(response.status_code, 303, response.text)
        return response.headers["location"]

    def responder_id(self, email="responder@fastfix.example"):
        return self.rows("SELECT id FROM users WHERE email = %s", (email,))[0]["id"]

    def assign(self, path, email="responder@fastfix.example"):
        return self.post(self.admin, path + "/assign",
                         {"priority": "high", "responder": str(self.responder_id(email))}, page=path)

    def repair(self, path, note="The damaged power connector was replaced.", token=None, client=None):
        return self.post(client or self.responder, path + "/repair", {"repair_note": note}, page=path, token=token,
                         files={"photo": ("after.jpg", PHOTO, "image/jpeg")})

    def status_of(self, path):
        return self.rows("SELECT status FROM fault_reports WHERE id = %s", (int(path.split("/")[-1]),))[0]["status"]

    def test_complete_lifecycle_with_return_and_reopen(self):
        path = self.upload_report("Socket fails during class")
        fault = int(path.split("/")[-1])
        self.assertIn("Socket fails during class", self.reporter.get("/reports?q=Socket%20fails").text)
        self.assertEqual(self.responder.get(path).status_code, 404)
        self.assertEqual(self.assign(path).status_code, 303)
        self.assertEqual(self.status_of(path), "assigned")
        self.assertEqual(self.post(self.responder, path + "/progress",
                                  {"progress_note": "Checked the circuit."}, page=path).status_code, 303)
        self.assertEqual(self.status_of(path), "in_progress")
        missing = self.post(self.responder, path + "/repair", {"repair_note": "No proof attached."}, page=path)
        self.assertEqual(missing.status_code, 400)
        self.assertIn("Attach a photo", missing.text)
        self.assertEqual(self.repair(path).status_code, 303)
        review_page = self.admin.get(path)
        first_id = self.hidden(review_page, "repair_id")
        returned = self.post(self.admin, path + "/review",
                             {"repair_id": first_id, "decision": "returned", "review_note": "Test both sockets."},
                             page=path)
        self.assertEqual(returned.status_code, 303)
        self.assertEqual(self.status_of(path), "returned")
        self.assertIn("Test both sockets.", self.responder.get(path).text)
        self.assertEqual(self.repair(path, "Replaced both sockets and checked circuit continuity.").status_code, 303)
        second_id = self.hidden(self.admin.get(path), "repair_id")
        self.assertNotEqual(first_id, second_id)
        stale = self.post(self.admin, path + "/review", {"decision": "verified", "repair_id": first_id}, page=path)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.status_of(path), "awaiting_verification")
        self.assertEqual(self.post(self.admin, path + "/review", {"decision": "verified", "repair_id": second_id},
                                   page=path).status_code, 303)
        self.assertEqual(self.status_of(path), "verified")
        timing = self.rows("""
            SELECT t.repair_hours > 0 AND t.repair_hours < t.verified_hours AS milestones_in_order,
                   t.repair_hours = extract(epoch FROM (r.submitted_at - a.assigned_at)) / 3600.0
                       AS follows_accepted_repair
            FROM v_report_timing t JOIN assignments a ON a.fault_id = t.fault_id
            JOIN repair_records r ON r.assignment_id = a.id
            WHERE t.fault_id = %s AND r.id = %s
        """, (fault, int(second_id)))[0]
        self.assertEqual(timing, {"milestones_in_order": True, "follows_accepted_repair": True})
        photo_id = self.rows("SELECT before_photo_id FROM fault_reports WHERE id = %s", (fault,))[0]["before_photo_id"]
        media = self.reporter.get(path + f"/photos/{photo_id}")
        self.assertEqual(media.status_code, 200)
        self.assertEqual(media.headers["content-type"], "image/jpeg")
        self.assertEqual(self.post(self.reporter, path + "/flag",
                                   {"reason": "The fault occurred again in class."}, page=path).status_code, 303)
        flag_id = self.hidden(self.admin.get(path), "flag_id")
        self.assertEqual(self.post(self.admin, path + "/flag-review",
                                   {"flag_id": flag_id, "resolution": "reopened",
                                    "resolution_note": "Reopen for further investigation."}, page=path).status_code, 303)
        self.assertEqual(self.status_of(path), "submitted")
        events = self.rows("SELECT event FROM status_history WHERE fault_id = %s ORDER BY id", (fault,))
        self.assertEqual([row["event"] for row in events],
                         ["reported", "assigned", "progress", "repair_submitted", "returned",
                          "repair_submitted", "verified", "flagged", "reopened"])
        self.assertEqual(len(self.rows("SELECT 1 FROM assignments WHERE fault_id = %s AND ended_at IS NULL", (fault,))), 0)

    def test_access_and_photo_validation(self):
        client = TestClient(self.app)
        self.addCleanup(client.close)
        self.assertEqual(client.get("/reports", follow_redirects=False).headers["location"], "/login")
        self.assertEqual(self.admin.get("/reports/new").status_code, 403)
        self.assertEqual(self.responder.get("/settings/accounts").status_code, 403)
        self.assertEqual(self.reporter.get("/insights").status_code, 403)
        self.assertEqual(self.reporter.get("/reports/9223372036854775808").status_code, 404)
        self.assertEqual(client.post("/login", data={"email": "a@example.org"}).status_code, 403)

        registration = self.post(client, "/register", {"full_name": "Teacher Test", "email": "teacher@example.org",
                                 "password": PASSWORD, "affiliation": "Teacher", "role": "admin"}, page="/register")
        self.assertEqual(registration.status_code, 303)
        account = self.rows("SELECT role_code, affiliation, password_hash FROM users WHERE email = 'teacher@example.org'")[0]
        self.assertEqual((account["role_code"], account["affiliation"]), ("reporter", "Teacher"))
        self.assertTrue(account["password_hash"].startswith("$argon2id$"))
        path = self.upload_report("Reporter-only test record")
        fault = int(path.split("/")[-1])
        self.assertEqual(client.get(path).status_code, 404)
        photo_id = self.rows("SELECT before_photo_id FROM fault_reports WHERE id = %s", (fault,))[0]["before_photo_id"]
        self.assertEqual(client.get(path + f"/photos/{photo_id}").status_code, 404)
        self.assertEqual(self.post(client, "/logout", {}).status_code, 303)
        login = self.post(client, "/login", {"email": "teacher@example.org", "password": PASSWORD}, page="/login")
        self.assertEqual(login.status_code, 303)

        title = "Wrong pin must not save"
        before = self.rows("SELECT count(*) AS n FROM photos")[0]["n"]
        bad_pin = self.post(self.reporter, "/reports/new", {**self.fields(title), "pin_y": "1"}, page="/reports/new",
                            files={"photo": ("before.jpg", PHOTO, "image/jpeg")})
        self.assertEqual(bad_pin.status_code, 400)
        self.assertIn("inside the selected building", bad_pin.text)
        for image, expected in [(b"not a photo", 400), (b"x" * (4 * 1024 * 1024), 413)]:
            response = self.post(self.reporter, "/reports/new", self.fields(title), page="/reports/new",
                                 files={"photo": ("before.jpg", image, "image/jpeg")})
            self.assertEqual(response.status_code, expected)
        self.assertEqual(self.rows("SELECT count(*) AS n FROM photos")[0]["n"], before)
        self.assertEqual(self.post(self.reporter, "/reports/new", self.fields(title), token="invalid").status_code, 403)

    def test_nullable_location_identity(self):
        for title in ("First report on the same pin", "Second report on the same pin"):
            values = {**self.fields(title), "pin_x": "203", "pin_y": "382", "floor": "", "room": ""}
            result = self.post(self.reporter, "/reports/new", values, page="/reports/new",
                               files={"photo": ("before.jpg", PHOTO, "image/jpeg")})
            self.assertEqual(result.status_code, 303)
        locations = self.rows("SELECT id FROM locations WHERE pin_x = 203 AND pin_y = 382")
        self.assertEqual(len(locations), 1)
        count = self.rows("SELECT count(*) AS n FROM fault_reports WHERE location_id = %s", (locations[0]["id"],))
        self.assertEqual(count[0]["n"], 2)

    def test_admin_location_correction_is_scoped_and_audited(self):
        path = self.upload_report("Report with a room correction")
        other_path = self.upload_report("Different report from the original room")
        page = self.admin.get(path)
        saved_location = self.hidden(page, "previous_location_id")
        self.assertIn("Correct location", page.text)
        updated = {**self.fields("Report with a room correction"), "previous_location_id": saved_location,
                   "pin_x": "252", "room": "Room B-122", "location_reason": "Facilities confirmed the room number."}
        self.assertEqual(self.post(self.reporter, path + "/location", updated, page=path).status_code, 403)
        outside = {**updated, "pin_y": "300"}
        self.assertEqual(self.post(self.admin, path + "/location", outside, page=path).status_code, 400)
        self.assertEqual(self.post(self.admin, path + "/location", updated, page=path).status_code, 303)
        self.assertEqual(self.status_of(path), "submitted")
        self.assertIn("Room B-122", self.reporter.get(path).text)
        self.assertNotIn("Room B-122", self.reporter.get(other_path).text)
        self.assertEqual(self.post(self.admin, path + "/location", updated, page=path).status_code, 409)
        event = self.rows("""
            SELECT old_status, new_status, note FROM status_history
            WHERE fault_id = %s AND event = 'location_corrected'
        """, (int(path.split("/")[-1]),))
        self.assertEqual(len(event), 1)
        self.assertEqual((event[0]["old_status"], event[0]["new_status"]), ("submitted", "submitted"))
        self.assertIn("Room B-121", event[0]["note"])
        self.assertIn("Room B-122", event[0]["note"])
        self.assertIn(updated["location_reason"], event[0]["note"])

    def test_admin_controls_and_reporting(self):
        self.assertEqual(self.admin.get("/insights").status_code, 200)
        self.assertIn("Recurring faults", self.admin.get("/insights").text)
        self.assertIn("Avg. to repair", self.admin.get("/insights").text)
        for section in ("accounts", "categories", "buildings"):
            self.assertEqual(self.admin.get("/settings/" + section).status_code, 200)
        self.assertEqual(self.post(self.admin, "/settings/categories/new",
                                  {"name": "Safety", "state": "active"}, page="/settings/categories").status_code, 303)
        category = self.rows("SELECT id FROM categories WHERE name = 'Safety'")[0]["id"]
        self.assertEqual(self.post(self.admin, f"/settings/categories/{category}",
                                   {"name": "Safety", "state": "inactive"}, page="/settings/categories").status_code, 303)
        self.assertNotIn(">Safety</option>", self.reporter.get("/reports/new").text)
        new_building = {"name": "Annex", "state": "active", "x_min": "20", "y_min": "20",
                        "x_max": "60", "y_max": "60"}
        self.assertEqual(self.post(self.admin, "/settings/buildings/new", new_building,
                                   page="/settings/buildings").status_code, 303)
        self.assertIn(">Annex</option>", self.reporter.get("/reports/new").text)
        self.assertEqual(self.post(self.admin, "/settings/accounts/new",
                                   {"full_name": "Extra Staff", "email": "extra@example.org",
                                    "role": "responder", "password": PASSWORD}, page="/settings/accounts").status_code, 303)
        extra = self.responder_id("extra@example.org")
        self.assertEqual(self.post(self.admin, f"/settings/accounts/{extra}",
                                   {"role": "reporter", "state": "inactive"}, page="/settings/accounts").status_code, 303)
        self.assertEqual(self.rows("SELECT role_code FROM users WHERE id = %s", (extra,))[0]["role_code"], "reporter")
        active = self.responder_id()
        self.assertEqual(self.post(self.admin, f"/settings/accounts/{active}",
                                   {"role": "responder", "state": "inactive"}, page="/settings/accounts").status_code, 409)

    def test_concurrent_repair_and_assignment_history(self):
        path = self.upload_report("Concurrent repair verification")
        self.assertEqual(self.assign(path, "facilities@fastfix.example").status_code, 303)
        self.assertEqual(self.responder.get(path).status_code, 404)
        self.assertEqual(self.assign(path).status_code, 303)
        fault = int(path.split("/")[-1])
        self.assertEqual(len(self.rows("SELECT 1 FROM assignments WHERE fault_id = %s AND ended_at IS NULL", (fault,))), 1)
        second = self.user("responder")
        work = [(self.responder, self.csrf(self.responder, path)), (second, self.csrf(second, path))]
        with ThreadPoolExecutor(max_workers=2) as executor:
            jobs = [executor.submit(self.repair, path, token=token, client=client) for client, token in work]
            results = [job.result() for job in jobs]
        self.assertEqual(sorted(r.status_code for r in results), [303, 409])
        self.assertEqual(len(self.rows("""
            SELECT r.id FROM repair_records r JOIN assignments a ON a.id = r.assignment_id WHERE a.fault_id = %s
        """, (fault,))), 1)
        events = self.rows("SELECT event FROM status_history WHERE fault_id = %s ORDER BY id", (fault,))
        self.assertEqual([row["event"] for row in events], ["reported", "assigned", "reassigned", "repair_submitted"])


if __name__ == "__main__":
    unittest.main()
