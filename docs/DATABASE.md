# FASTFix database design

FASTFix centralizes descriptions, map coordinates, photo evidence, assignments, and repair decisions. PostgreSQL provides the operational history and the data behind the admin reports. The photo files live in file or object storage, and their keys live in PostgreSQL.

## Requirement coverage

| Proposal requirement | Implementation |
|---|---|
| Student and teacher registration and role-based login | Reporter registration accepts student or teacher affiliation. Admins provision staff and manage roles and active state. Credentials use Argon2id hashing. |
| Descriptions, initial photos, and exact campus location | Reporter form requires a title, description, category, initial photo, building, and one pin in the building bounds. Floor and room are optional. |
| Report tracking and unresolved issues | Reporter queue and detail pages show status, public activity, before/after evidence, and flag actions. |
| Responder queue, priorities, progress, and evidence | Responders see their assignments and can submit progress, a repair note, and mandatory after-repair proof. |
| Review, assignment and verification | Admins assign or reassign responders, set priorities, verify current evidence, or return work with a reason. Flag review can reopen a verified report. |
| Account, category, and location administration | Settings pages manage role and account state, categories, and building names and boundaries. Admins can correct an open report's building, map pin, floor, and room with a recorded reason. |
| Search and operational reports | Role-scoped queue with text, status, priority, and building filters. Admin insights include pending work, responder workload, timing, and recurring faults by category and building. |
| Database design and SQL coverage | Twelve normalized tables, PKs and FKs, check and unique constraints, indexes, four reporting views, query examples and a transaction walkthrough. |
| Mobile interface and sample campus layout | Responsive HTML, CSS and JavaScript with a bundled Leaflet map adapted from the proposal. |
| GitHub, Vercel, managed PostgreSQL, persistent photos | GitHub-ready source, database integration workflow, Vercel entry point and setup guide for managed database and S3-compatible evidence storage. |

## Relations and normalization

| Relation | One row represents |
|---|---|
| `roles` | A role code and its label |
| `users` | One account with a role, affiliation, and active state |
| `categories` | A selectable fault category |
| `buildings` | A named rectangle in the sample campus coordinates |
| `locations` | One unique building, pin, floor, and room combination |
| `photos` | An object key and metadata for one uploaded image |
| `fault_reports` | A reporter's description and its current state, linked to the first photo and mapped location |
| `assignments` | One period during which a responder was assigned to a report |
| `repair_records` | One repair submission, with a note and a required after photo |
| `repair_reviews` | One administrator's decision on a repair attempt |
| `report_flags` | A reporter's unresolved issue flag and its disposition |
| `status_history` | One status or workflow event and the user who recorded it |

**First normal form.** Fields hold single values. Multiple assignments, repair attempts, flags, and history entries have their own rows.

**Second normal form.** Each table uses a single-column primary key. Non-key fields describe the full row. A location's additional unique constraint prevents duplicates even when room and floor are empty.

**Third normal form.** Role labels, names of buildings and categories, user details, and object keys stay in their own tables and are joined when needed. Repair records derive the report and responder from the assignment. A flag derives its reporter from the owning fault. Current status is stored for queue reads, and the transactional workflow keeps it synchronized with the audit trail.

## State and consistency

| From | Actor and action | To |
|---|---|---|
| New | Reporter submits with a photo and a valid pin | Submitted |
| Submitted | Admin assigns an active responder and priority | Assigned |
| Assigned or returned | Responder starts work | In progress |
| In progress | Responder adds a progress note | In progress |
| Assigned, in progress, or returned | Responder submits current assignment evidence | Awaiting verification |
| Awaiting verification | Admin returns the evidence with a note | Returned |
| Awaiting verification | Admin accepts the evidence after any open flag has been handled | Verified |
| Verified with an open reporter flag | Admin reopens the report | Submitted |

An admin can also reassign an active report while it is assigned, in progress, or returned. App transactions lock the fault row first so a repair, reassignment, or review sees the latest state. An advisory lock coordinates report actions with staff role and account changes. PostgreSQL partial unique indexes permit at most one open assignment and one unresolved flag per report. Repair review checks the exact repair attempt shown to the admin. Each workflow write commits together with its event, including metadata referencing a newly uploaded photo. A failed database write triggers cleanup of unreferenced photo objects when their absence in the database can be verified.

A location correction reuses or creates the exact location and updates the report's foreign key. Reports that share the original location keep their own reference. The correction records the previous location, the new location, and the admin's reason in the same transaction.

## Reporting SQL

| SQL file or view | Demonstrates |
|---|---|
| `schema.sql` | Keys, references, identity columns, checks, unique and partial indexes |
| `views.sql` | Joined queue, responder workload, elapsed-time measures, and repeated fault groups |
| `queries.sql` | Inner and outer joins, correlated subqueries, aggregation, and grouped timing |
| `transactions.sql` | Lock, assignment, status update, and audit insert in one transaction, then rollback |
| `runtime-role.sql` | Minimum table access for the application login, including append-only history |

The timing view measures time from submission to first assignment and from first assignment to the first responder update or repair submission. For verified reports, repair time runs from the accepted repair's assignment to its photo and note submission. Verification time runs from the initial report to the latest approval. Averages include reports that reached the relevant milestone. A recurring group is at least two records in the same category and building.
