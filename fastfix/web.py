from datetime import datetime
import logging
from secrets import compare_digest, token_urlsafe
from typing import Annotated
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
import psycopg
from starlette.datastructures import MutableHeaders, UploadFile
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.staticfiles import StaticFiles

from . import accounts, catalog, queries, workflow
from .config import ROOT, Settings
from .db import connection
from .security import verify_password
from .storage import (
    InvalidPhoto, KEY_PATTERN, PHOTO_HEADERS, StorageUnavailable,
    cleanup_photos, make_storage, normalize_photo,
)


logger = logging.getLogger(__name__)
PACKAGE = ROOT / "fastfix"
CAMPUS_TZ = ZoneInfo("Asia/Karachi")
MAX_REQUEST = 4 * 1024 * 1024
DEMO_ACCOUNTS = {
    "reporter": "student@fastfix.example",
    "responder": "responder@fastfix.example",
    "admin": "admin@fastfix.example",
}
DEMO_PASSWORD = "FastFixDemo2026!"
Identifier = Annotated[int, Path(ge=1, le=2**63 - 1)]


class RequestLimits:
    def __init__(self, app, secure):
        self.app = app
        self.image_sources = "'self' data: blob: https:" + ("" if secure else " http:")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_REQUEST:
                    raise HTTPException(413, "The request is too large. Choose a photo under 3 MB.")
            return message

        async def secured_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault(
                    "Content-Security-Policy",
                    f"default-src 'self'; img-src {self.image_sources}; script-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
                )
                if not scope["path"].startswith("/static/"):
                    headers.setdefault("Cache-Control", "private, no-store")
            await send(message)

        await self.app(scope, limited_receive, secured_send)


def report_code(value):
    return f"FF-{value:04d}"


def date_display(value: datetime, time=False):
    date = value.astimezone(CAMPUS_TZ)
    return date.strftime("%d %b %Y, %I:%M %p" if time else "%d %b %Y")


def duration_display(hours):
    if hours is None:
        return "—"
    return f"{hours:.1f} h"


def href(path, **params):
    query = urlencode({key: value for key, value in params.items() if value})
    return f"{path}?{query}" if query else path


templates = Environment(loader=FileSystemLoader(PACKAGE / "templates"),
                        autoescape=select_autoescape(("html",)), trim_blocks=True, lstrip_blocks=True)
templates.filters.update(report_code=report_code, date=date_display, duration=duration_display)
templates.globals.update(href=href, statuses=workflow.STATUSES, priorities=workflow.PRIORITIES,
                         roles=accounts.ROLES, event_labels=workflow.EVENTS)


def render(request, template_name, status=200, **context):
    csrf = request.session.setdefault("csrf", token_urlsafe(24))
    html = templates.get_template(template_name + ".html").render(
        request=request, actor=getattr(request.state, "actor", None), csrf=csrf,
        flash=request.session.pop("flash", None), **context,
    )
    return HTMLResponse(html, status_code=status)


def go(path):
    return RedirectResponse(path, status_code=303)


def session_for(request, user_id):
    request.session.clear()
    request.session.update(uid=user_id, csrf=token_urlsafe(24))


class SignInRequired(Exception):
    pass


def require(request, *roles):
    user_id = request.session.get("uid")
    if not user_id:
        raise SignInRequired
    with connection(request.app.state.settings) as conn:
        actor = conn.execute("""
            SELECT id, full_name, email, role_code, affiliation FROM users WHERE id = %s AND active
        """, (user_id,)).fetchone()
    if not actor:
        request.session.clear()
        raise SignInRequired
    request.state.actor = actor
    if roles and actor["role_code"] not in roles:
        raise workflow.Problem("Your account cannot access this page.", 403)
    return actor


async def submitted(request: Request):
    async with request.form(max_files=1, max_fields=20, max_part_size=16 * 1024) as form:
        expected = request.session.get("csrf")
        provided = form.get("csrf")
        if not isinstance(provided, str) or not expected or not compare_digest(provided.encode(), expected.encode()):
            raise workflow.Problem("This form expired. Reload the page and try again.", 403)
        yield form


def photo_data(form):
    file = form.get("photo")
    try:
        return normalize_photo(file.file if isinstance(file, UploadFile) else None)
    except InvalidPhoto as exc:
        raise workflow.Problem(str(exc)) from exc


def abandon_unreferenced(settings, storage, keys):
    if not keys:
        return
    # If commit was acknowledged ambiguously, preserve referenced evidence.
    try:
        with connection(settings) as conn:
            committed = {row["object_key"] for row in conn.execute(
                "SELECT object_key FROM photos WHERE object_key = ANY(%s)", (keys,)
            )}
    except psycopg.Error:
        logger.exception("Could not check uploaded photo references after a database failure")
        return
    cleanup_photos(storage, [key for key in keys if key not in committed])


def create_app(settings=None):
    settings = settings or Settings.from_env()
    storage = make_storage(settings)
    app = FastAPI(title="FASTFix", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, session_cookie="fastfix_session",
                       max_age=12 * 60 * 60, same_site="lax", https_only=settings.secure_cookie)
    app.add_middleware(RequestLimits, secure=settings.secure_cookie)
    app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")

    @app.exception_handler(SignInRequired)
    async def sign_in_required(request, exc):
        return go("/login")

    @app.exception_handler(workflow.Problem)
    async def problem_page(request, exc):
        return render(request, "error", exc.code, error=exc.message, code=exc.code)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        detail = "This page could not be found." if exc.status_code == 404 else str(exc.detail)
        return render(request, "error", exc.status_code, error=detail, code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_route(request, exc):
        return render(request, "error", 404, error="This page could not be found.", code=404)

    @app.exception_handler(psycopg.Error)
    async def database_error(request, exc):
        logger.error("Database operation failed", exc_info=exc)
        return render(request, "error", 503, error="FASTFix could not reach the database. Please try again.", code=503)

    @app.exception_handler(StorageUnavailable)
    async def storage_error(request, exc):
        logger.error("Photo storage operation failed", exc_info=exc)
        return render(request, "error", 503, error=str(exc), code=503)

    @app.get("/")
    def home(request: Request):
        return go("/reports" if request.session.get("uid") else "/login")

    @app.get("/login")
    def login(request: Request):
        if request.session.get("uid"):
            return go("/reports")
        return render(request, "login", demo=settings.demo_mode)

    @app.post("/login")
    def authenticate(request: Request, form=Depends(submitted)):
        email = workflow.field(form, "email", 1, 254).lower()
        password = form.get("password", "")
        with connection(settings) as conn:
            account = conn.execute("SELECT * FROM users WHERE email = %s AND active", (email,)).fetchone()
        if not isinstance(password, str) or not verify_password(account["password_hash"] if account else None, password):
            return render(request, "login", 400, demo=settings.demo_mode,
                          error="The email or password is incorrect.", email=email)
        session_for(request, account["id"])
        return go("/reports")

    @app.post("/demo")
    def demo_login(request: Request, form=Depends(submitted)):
        if not settings.demo_mode:
            raise workflow.Problem("This page could not be found.", 404)
        email = DEMO_ACCOUNTS.get(workflow.field(form, "role", 1, 10))
        with connection(settings) as conn:
            account = conn.execute("SELECT * FROM users WHERE email = %s AND active", (email,)).fetchone()
        if not account or not verify_password(account["password_hash"], DEMO_PASSWORD):
            return render(request, "login", 409, demo=True,
                          error="Demo accounts are unavailable. Run the demo data setup.")
        session_for(request, account["id"])
        return go("/reports")

    @app.get("/register")
    def register_page(request: Request):
        if request.session.get("uid"):
            return go("/reports")
        return render(request, "register")

    @app.post("/register")
    def register(request: Request, form=Depends(submitted)):
        try:
            with connection(settings) as conn:
                user_id = accounts.create_user(conn, form)
        except workflow.Problem as exc:
            return render(request, "register", exc.code, error=exc.message, values=form)
        session_for(request, user_id)
        request.session["flash"] = "Your account is ready."
        return go("/reports")

    @app.post("/logout")
    def logout(request: Request, form=Depends(submitted)):
        request.session.clear()
        return go("/login")

    @app.get("/reports")
    def reports(request: Request):
        actor = require(request)
        with connection(settings) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            result = queries.queue(conn, actor, request.query_params)
            buildings = conn.execute("SELECT id, name FROM buildings ORDER BY name").fetchall()
        return render(request, "queue", nav="reports", buildings=buildings, **result)

    def report_form(request, error=None, values=None, status=200):
        with connection(settings) as conn:
            categories = conn.execute("SELECT id, name FROM categories WHERE active ORDER BY name").fetchall()
            buildings = conn.execute("SELECT * FROM buildings WHERE active ORDER BY name").fetchall()
        return render(request, "new_report", status, nav="new", error=error, values=values or {},
                      categories=categories, buildings=buildings)

    @app.get("/reports/new")
    def new_report(request: Request):
        require(request, "reporter")
        return report_form(request)

    @app.post("/reports/new")
    def submit_report(request: Request, form=Depends(submitted)):
        actor = require(request, "reporter")
        pending = []
        try:
            photo = photo_data(form)
            with connection(settings) as conn:
                fault_id = workflow.create_report(conn, actor, form, storage, photo, pending)
        except workflow.Problem as exc:
            cleanup_photos(storage, pending)
            return report_form(request, exc.message, form, exc.code)
        except (psycopg.Error, StorageUnavailable):
            abandon_unreferenced(settings, storage, pending)
            raise
        request.session["flash"] = f"{report_code(fault_id)} was submitted."
        return go(f"/reports/{fault_id}")

    def detail_page(request, actor, fault_id, *, error=None, values=None, status=200):
        with connection(settings) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            report = workflow.get_report(conn, fault_id, actor)
            details = queries.report_detail(conn, report)
            responders = []
            if actor["role_code"] == "admin":
                responders = conn.execute("""
                    SELECT id, full_name, open_jobs FROM v_responder_workload WHERE active
                    ORDER BY full_name
                """).fetchall()
        return render(request, "detail", status, nav="reports", report=report, responders=responders,
                      error=error, values=values or {}, **details)

    @app.get("/reports/{fault_id}")
    def report_page(request: Request, fault_id: Identifier):
        actor = require(request)
        return detail_page(request, actor, fault_id)

    actions = {
        "assign": ("admin", workflow.assign, "Assignment saved."),
        "location": ("admin", workflow.correct_location, "Location corrected."),
        "progress": ("responder", workflow.start_work, "Progress recorded."),
        "repair": ("responder", workflow.submit_repair, "Repair sent for verification."),
        "review": ("admin", workflow.review_repair, "Repair review recorded."),
        "flag": ("reporter", workflow.flag_report, "Your flag was sent to the admin team."),
        "flag-review": ("admin", workflow.review_flag, "Flag review recorded."),
    }

    @app.post("/reports/{fault_id}/{action}")
    def report_action(request: Request, fault_id: Identifier, action: str, form=Depends(submitted)):
        if action not in actions:
            raise workflow.Problem("This action could not be found.", 404)
        role, handler, message = actions[action]
        actor = require(request, role)
        pending = []
        try:
            with connection(settings) as conn:
                workflow.account_guard(conn, actor)
                report = workflow.get_report(conn, fault_id, actor, lock=True)
                if action == "repair":
                    handler(conn, report, actor, form, storage, photo_data(form), pending)
                else:
                    handler(conn, report, actor, form)
        except workflow.Problem as exc:
            cleanup_photos(storage, pending)
            if exc.code in {403, 404}:
                raise
            return detail_page(request, actor, fault_id, error=exc.message, values=form, status=exc.code)
        except (psycopg.Error, StorageUnavailable):
            abandon_unreferenced(settings, storage, pending)
            raise
        request.session["flash"] = message
        return go(f"/reports/{fault_id}")

    @app.get("/reports/{fault_id}/photos/{photo_id}")
    def photo(request: Request, fault_id: Identifier, photo_id: Identifier):
        actor = require(request)
        with connection(settings) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            report = workflow.get_report(conn, fault_id, actor)
            result = conn.execute("""
                SELECT object_key FROM photos WHERE id = %s AND (
                    id = %s OR EXISTS (
                        SELECT 1 FROM repair_records r JOIN assignments a ON a.id = r.assignment_id
                        WHERE r.after_photo_id = photos.id AND a.fault_id = %s
                    )
                )
            """, (photo_id, report["before_photo_id"], report["id"])).fetchone()
        if not result or not KEY_PATTERN.fullmatch(result["object_key"]):
            raise workflow.Problem("That photo could not be found.", 404)
        try:
            response = storage.response(result["object_key"])
        except Exception as exc:
            raise StorageUnavailable("The photo could not be opened. Try again.") from exc
        if response is None:
            return HTMLResponse("Photo unavailable", status_code=404, headers=PHOTO_HEADERS)
        return response

    @app.get("/insights")
    def insights(request: Request):
        require(request, "admin")
        with connection(settings) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            result = queries.insights(conn)
        return render(request, "insights", nav="insights", **result)

    @app.get("/settings")
    def settings_home(request: Request):
        require(request, "admin")
        return go("/settings/accounts")

    def management_page(request, section, error=None, values=None, status=200):
        with connection(settings) as conn:
            if section == "accounts":
                q = request.query_params.get("q", "").replace("\x00", "").strip()[:100]
                rows = conn.execute("""
                    SELECT id, full_name, email, role_code, affiliation, active FROM users
                    WHERE strpos(lower(concat_ws(' ', full_name, email, role_code)), lower(%s)) > 0
                    ORDER BY active DESC, full_name, id
                """, (q,)).fetchall()
            else:
                q = ""
                query = ("SELECT * FROM categories ORDER BY active DESC, name" if section == "categories"
                         else "SELECT * FROM buildings ORDER BY active DESC, name")
                rows = conn.execute(query).fetchall()
        return render(request, "management", status, nav="settings", section=section, rows=rows, q=q,
                      error=error, values=values or {})

    @app.get("/settings/{section}")
    def management(request: Request, section: str):
        require(request, "admin")
        if section not in {"accounts", "categories", "buildings"}:
            raise workflow.Problem("This settings page could not be found.", 404)
        return management_page(request, section)

    @app.post("/settings/{section}/{item}")
    def save_setting(request: Request, section: str, item: str, form=Depends(submitted)):
        actor = require(request, "admin")
        if section not in {"accounts", "categories", "buildings"}:
            raise workflow.Problem("This settings page could not be found.", 404)
        item_id = None if item == "new" else workflow.number({"entry": item}, "entry")
        try:
            with connection(settings) as conn:
                if section == "accounts" and item_id is None:
                    accounts.create_user(conn, form, staff_actor=actor)
                elif section == "accounts":
                    accounts.update_account(conn, item_id, actor, form)
                elif section == "categories":
                    catalog.save_category(conn, actor, item_id, form)
                else:
                    catalog.save_building(conn, actor, item_id, form)
        except workflow.Problem as exc:
            if exc.code in {403, 404}:
                raise
            return management_page(request, section, exc.message, form, exc.code)
        request.session["flash"] = "Changes saved."
        return go(f"/settings/{section}")

    return app
