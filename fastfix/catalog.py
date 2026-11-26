from psycopg.errors import UniqueViolation

from .workflow import Problem, account_guard, field, number


def catalog_state(form):
    value = field(form, "state", 1, 10)
    if value not in {"active", "inactive"}:
        raise Problem("Choose a valid status.")
    return value == "active"


def save_category(conn, actor, item_id, form):
    name = field(form, "name", 2, 50)
    active = catalog_state(form)
    account_guard(conn, actor)
    try:
        if item_id is None:
            conn.execute("INSERT INTO categories (name, active) VALUES (%s, %s)", (name, active))
        elif not conn.execute("UPDATE categories SET name = %s, active = %s WHERE id = %s",
                              (name, active, item_id)).rowcount:
            raise Problem("That category could not be found.", 404)
    except UniqueViolation as exc:
        raise Problem("That category name already exists.", 409) from exc


def save_building(conn, actor, item_id, form):
    name, active = field(form, "name", 2, 60), catalog_state(form)
    x_min, x_max = number(form, "x_min", 0, 1000), number(form, "x_max", 0, 1000)
    y_min, y_max = number(form, "y_min", 0, 550), number(form, "y_max", 0, 550)
    if x_max - x_min < 20 or y_max - y_min < 20:
        raise Problem("Set map bounds at least 20 units wide and high.")
    account_guard(conn, actor)
    try:
        if item_id is None:
            conn.execute("""
                INSERT INTO buildings (name, active, x_min, y_min, x_max, y_max) VALUES (%s, %s, %s, %s, %s, %s)
            """, (name, active, x_min, y_min, x_max, y_max))
            return
        if not conn.execute("SELECT id FROM buildings WHERE id = %s FOR UPDATE", (item_id,)).fetchone():
            raise Problem("That building could not be found.", 404)
        if conn.execute("""
            SELECT 1 FROM locations WHERE building_id = %s
              AND (pin_x NOT BETWEEN %s AND %s OR pin_y NOT BETWEEN %s AND %s) LIMIT 1
        """, (item_id, x_min, x_max, y_min, y_max)).fetchone():
            raise Problem("The new boundaries must include every existing pin in this building.", 409)
        conn.execute("""
            UPDATE buildings SET name = %s, active = %s, x_min = %s, y_min = %s, x_max = %s, y_max = %s
            WHERE id = %s
        """, (name, active, x_min, y_min, x_max, y_max, item_id))
    except UniqueViolation as exc:
        raise Problem("That building name already exists.", 409) from exc
