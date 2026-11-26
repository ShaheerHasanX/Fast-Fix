BEGIN;

CREATE TABLE IF NOT EXISTS roles (
    code text PRIMARY KEY CHECK (code IN ('reporter', 'responder', 'admin')),
    label text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_code text NOT NULL REFERENCES roles(code),
    full_name text NOT NULL CHECK (char_length(btrim(full_name)) BETWEEN 2 AND 100),
    email text NOT NULL UNIQUE CHECK (email = lower(btrim(email)) AND char_length(email) <= 254),
    password_hash text NOT NULL,
    affiliation text NOT NULL CHECK (affiliation IN ('Student', 'Teacher', 'Staff')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS categories (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 2 AND 50),
    active boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX IF NOT EXISTS categories_name_key ON categories (lower(name));

CREATE TABLE IF NOT EXISTS buildings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 2 AND 60),
    x_min integer NOT NULL,
    y_min integer NOT NULL,
    x_max integer NOT NULL,
    y_max integer NOT NULL,
    active boolean NOT NULL DEFAULT true,
    CHECK (0 <= x_min AND x_min + 20 <= x_max AND x_max <= 1000),
    CHECK (0 <= y_min AND y_min + 20 <= y_max AND y_max <= 550)
);
CREATE UNIQUE INDEX IF NOT EXISTS buildings_name_key ON buildings (lower(name));

CREATE TABLE IF NOT EXISTS locations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    building_id bigint NOT NULL REFERENCES buildings(id),
    pin_x integer NOT NULL CHECK (pin_x BETWEEN 0 AND 1000),
    pin_y integer NOT NULL CHECK (pin_y BETWEEN 0 AND 550),
    floor text CHECK (char_length(btrim(floor)) BETWEEN 1 AND 24),
    room text CHECK (char_length(btrim(room)) BETWEEN 1 AND 40),
    UNIQUE NULLS NOT DISTINCT (building_id, pin_x, pin_y, floor, room)
);

CREATE TABLE IF NOT EXISTS photos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    object_key text NOT NULL UNIQUE CHECK (object_key ~ '^[a-f0-9]{32}\.jpg$'),
    byte_count integer NOT NULL CHECK (byte_count BETWEEN 1 AND 3145728),
    uploaded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS fault_reports (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reporter_id bigint NOT NULL REFERENCES users(id),
    category_id bigint NOT NULL REFERENCES categories(id),
    location_id bigint NOT NULL REFERENCES locations(id),
    before_photo_id bigint NOT NULL UNIQUE REFERENCES photos(id),
    title text NOT NULL CHECK (char_length(btrim(title)) BETWEEN 5 AND 100),
    description text NOT NULL CHECK (char_length(btrim(description)) BETWEEN 12 AND 2000),
    priority text CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status text NOT NULL DEFAULT 'submitted' CHECK (status IN
        ('submitted', 'assigned', 'in_progress', 'awaiting_verification', 'returned', 'verified')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (status = 'submitted' OR priority IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS assignments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault_id bigint NOT NULL REFERENCES fault_reports(id),
    responder_id bigint NOT NULL REFERENCES users(id),
    assigned_by bigint NOT NULL REFERENCES users(id),
    assigned_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    ended_at timestamptz CHECK (ended_at >= assigned_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS assignments_one_open ON assignments (fault_id)
    WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS repair_records (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    assignment_id bigint NOT NULL REFERENCES assignments(id),
    after_photo_id bigint NOT NULL UNIQUE REFERENCES photos(id),
    note text NOT NULL CHECK (char_length(btrim(note)) BETWEEN 10 AND 2000),
    submitted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS repair_reviews (
    repair_id bigint PRIMARY KEY REFERENCES repair_records(id),
    admin_id bigint NOT NULL REFERENCES users(id),
    decision text NOT NULL CHECK (decision IN ('verified', 'returned')),
    note text CHECK (char_length(btrim(note)) BETWEEN 1 AND 2000),
    reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (decision <> 'returned' OR note IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS report_flags (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault_id bigint NOT NULL REFERENCES fault_reports(id),
    reason text NOT NULL CHECK (char_length(btrim(reason)) BETWEEN 10 AND 1000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    handled_by bigint REFERENCES users(id),
    handled_at timestamptz,
    resolution text CHECK (resolution IN ('acknowledged', 'dismissed', 'reopened')),
    resolution_note text CHECK (char_length(btrim(resolution_note)) BETWEEN 10 AND 1000),
    CHECK ((handled_by IS NULL AND handled_at IS NULL AND resolution IS NULL AND resolution_note IS NULL)
        OR (handled_by IS NOT NULL AND handled_at >= created_at AND resolution IS NOT NULL
            AND resolution_note IS NOT NULL AND handled_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS report_flags_one_open ON report_flags (fault_id)
    WHERE handled_at IS NULL;

CREATE TABLE IF NOT EXISTS status_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fault_id bigint NOT NULL REFERENCES fault_reports(id),
    actor_id bigint NOT NULL REFERENCES users(id),
    old_status text CHECK (old_status IN
        ('submitted', 'assigned', 'in_progress', 'awaiting_verification', 'returned', 'verified')),
    new_status text NOT NULL CHECK (new_status IN
        ('submitted', 'assigned', 'in_progress', 'awaiting_verification', 'returned', 'verified')),
    event text NOT NULL,
    note text CHECK (char_length(note) <= 4000),
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((old_status IS NULL) = (event = 'reported'))
);

-- Reapply the event constraint so existing FASTFix databases also accept location corrections.
ALTER TABLE status_history DROP CONSTRAINT IF EXISTS status_history_event_check;
ALTER TABLE status_history ADD CONSTRAINT status_history_event_check
    CHECK (event IN ('reported', 'assigned', 'reassigned', 'priority', 'progress', 'repair_submitted',
        'verified', 'returned', 'flagged', 'flag_reviewed', 'reopened', 'location_corrected'));

CREATE INDEX IF NOT EXISTS users_role_active ON users (role_code, active);
CREATE INDEX IF NOT EXISTS locations_building ON locations (building_id);
CREATE INDEX IF NOT EXISTS faults_reporter_recent ON fault_reports (reporter_id, created_at DESC);
CREATE INDEX IF NOT EXISTS faults_category ON fault_reports (category_id);
CREATE INDEX IF NOT EXISTS faults_location ON fault_reports (location_id);
CREATE INDEX IF NOT EXISTS faults_status_recent ON fault_reports (status, created_at DESC);
CREATE INDEX IF NOT EXISTS assignments_fault_latest ON assignments (fault_id, id DESC);
CREATE INDEX IF NOT EXISTS assignments_responder ON assignments (responder_id, fault_id);
CREATE INDEX IF NOT EXISTS repairs_assignment_latest ON repair_records (assignment_id, id DESC);
CREATE INDEX IF NOT EXISTS flags_fault_latest ON report_flags (fault_id, id DESC);
CREATE INDEX IF NOT EXISTS history_fault_latest ON status_history (fault_id, id DESC);

INSERT INTO roles (code, label) VALUES ('reporter', 'Reporter'), ('responder', 'Responder'), ('admin', 'Admin')
ON CONFLICT DO NOTHING;

COMMIT;
