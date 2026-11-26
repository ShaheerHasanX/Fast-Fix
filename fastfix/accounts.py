from .security import hash_password, valid_email
from .workflow import Problem, account_guard, field


ROLES = {"reporter": "Reporter", "responder": "Responder", "admin": "Admin"}


def credentials(form):
    name = field(form, "full_name", 2, 100)
    email = field(form, "email", 4, 254).lower()
    password = form.get("password", "")
    if not valid_email(email):
        raise Problem("Enter a valid email address.")
    if not isinstance(password, str) or not 10 <= len(password) <= 128:
        raise Problem("Use a password between 10 and 128 characters.")
    return name, email, password


def create_user(conn, form, staff_actor=None):
    name, email, password = credentials(form)
    role = field(form, "role", 1, 10) if staff_actor else "reporter"
    if staff_actor and role not in ROLES:
        raise Problem("Choose a role.")
    affiliation = field(form, "affiliation", 1, 10) if role == "reporter" else "Staff"
    if affiliation not in ({"Student", "Teacher", "Staff"} if staff_actor else {"Student", "Teacher"}):
        raise Problem("Choose a campus affiliation.")
    hashed = hash_password(password)
    if staff_actor:
        account_guard(conn, staff_actor, exclusive=True)
    user = conn.execute("""
        INSERT INTO users (role_code, full_name, email, password_hash, affiliation)
        VALUES (%s, %s, %s, %s, %s) ON CONFLICT (email) DO NOTHING RETURNING id
    """, (role, name, email, hashed, affiliation)).fetchone()
    if not user:
        raise Problem("An account already uses that email.", 409)
    return user["id"]


def update_account(conn, user_id, actor, form):
    role = field(form, "role", 1, 10)
    state = field(form, "state", 1, 10)
    if role not in ROLES or state not in {"active", "inactive"}:
        raise Problem("Choose a role and account state.")
    active = state == "active"
    account_guard(conn, actor, exclusive=True)
    if user_id == actor["id"]:
        raise Problem("Another admin must change your account's access.")
    current = conn.execute("SELECT id, role_code FROM users WHERE id = %s", (user_id,)).fetchone()
    if not current:
        raise Problem("That account could not be found.", 404)
    if current["role_code"] == "responder" and (not active or role != "responder"):
        if conn.execute("""
            SELECT 1 FROM assignments WHERE responder_id = %s AND ended_at IS NULL LIMIT 1
        """, (user_id,)).fetchone():
            raise Problem("Reassign this responder's open work before changing their access.", 409)
    conn.execute("UPDATE users SET role_code = %s, active = %s WHERE id = %s",
                 (role, active, user_id))
