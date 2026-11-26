# FASTFix entity-relationship diagram

`PK` means primary key, `FK` means foreign key, and `UK` means unique key. The PostgreSQL schema is the source of truth for nullability, checks, partial indexes, and composite uniqueness. `report_flags.handled_by` is optional until an admin resolves the flag. Each report has a before photo, and each repair submission has an after photo.

```mermaid
erDiagram
    roles ||--o{ users : grants
    users ||--o{ fault_reports : reports
    categories ||--o{ fault_reports : classifies
    buildings ||--o{ locations : contains
    locations ||--o{ fault_reports : locates
    photos ||--o| fault_reports : documents_before
    fault_reports ||--o{ assignments : receives
    users ||--o{ assignments : responds_to
    users ||--o{ assignments : assigns
    assignments ||--o{ repair_records : produces
    photos ||--o| repair_records : documents_after
    repair_records ||--o| repair_reviews : receives
    users ||--o{ repair_reviews : reviews
    fault_reports ||--o{ report_flags : receives
    users |o--o{ report_flags : handles
    fault_reports ||--o{ status_history : tracks
    users ||--o{ status_history : records

    roles {
        text code PK
        text label UK
    }
    users {
        bigint id PK
        text role_code FK
        text full_name
        text email UK
        text password_hash
        text affiliation
        boolean active
        timestamptz created_at
    }
    categories {
        bigint id PK
        text name UK
        boolean active
    }
    buildings {
        bigint id PK
        text name UK
        integer x_min
        integer y_min
        integer x_max
        integer y_max
        boolean active
    }
    locations {
        bigint id PK
        bigint building_id FK
        integer pin_x
        integer pin_y
        text floor
        text room
    }
    photos {
        bigint id PK
        text object_key UK
        integer byte_count
        timestamptz uploaded_at
    }
    fault_reports {
        bigint id PK
        bigint reporter_id FK
        bigint category_id FK
        bigint location_id FK
        bigint before_photo_id FK,UK
        text title
        text description
        text priority
        text status
        timestamptz created_at
    }
    assignments {
        bigint id PK
        bigint fault_id FK
        bigint responder_id FK
        bigint assigned_by FK
        timestamptz assigned_at
        timestamptz ended_at
    }
    repair_records {
        bigint id PK
        bigint assignment_id FK
        bigint after_photo_id FK,UK
        text note
        timestamptz submitted_at
    }
    repair_reviews {
        bigint repair_id PK,FK
        bigint admin_id FK
        text decision
        text note
        timestamptz reviewed_at
    }
    report_flags {
        bigint id PK
        bigint fault_id FK
        text reason
        timestamptz created_at
        bigint handled_by FK
        timestamptz handled_at
        text resolution
        text resolution_note
    }
    status_history {
        bigint id PK
        bigint fault_id FK
        bigint actor_id FK
        text old_status
        text new_status
        text event
        text note
        timestamptz occurred_at
    }
```

A report may accumulate assignment, flag, and repair history. PostgreSQL allows one open assignment and one open flag on a report at any time. One repair attempt can receive a single admin decision. Returned repairs keep their earlier evidence and decision when the responder submits a new attempt.
