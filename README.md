# FASTFix

FASTFix is a campus maintenance reporting system. Students and staff can report a fault, mark its location on a campus map, attach a photo, and track its progress. Admins assign reports, responders submit evidence of their repairs, and admins review the work before closing a report.

## What each role can do

| Role | What you can do |
| --- | --- |
| Reporter | Submit a fault with a location and photo, track its status, and flag an unresolved issue. |
| Responder | View assigned reports, record progress, and submit repair notes with an after photo. |
| Admin | Assign reports, set priorities, correct locations with an audit trail, verify or return repairs, and view maintenance statistics. |

FASTFix uses **Python, FastAPI, Jinja templates, Leaflet, and PostgreSQL**. Docker Compose runs PostgreSQL for the local demo.

## Run on Ubuntu

You need Python 3.12 or newer, the matching Python `venv` package, and Docker with the Compose plugin. Run the commands from the project folder containing `app.py` and `compose.yaml`.

### 1. Install the Python packages

```bash
python3 -m venv .venv &&
.venv/bin/python -m pip install -r requirements.txt
```

If Ubuntu reports that `ensurepip` is unavailable, install the `venv` package named in the error and rerun this step. For Python 3.14, the package is `python3.14-venv`.

### 2. Set up the local configuration

```bash
if [ ! -f .env ]; then
  cp .env.example .env
  fastfix_secret=$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))')
  sed -i -e "s/^SESSION_SECRET=.*/SESSION_SECRET=$fastfix_secret/" \
         -e 's/^DEMO_MODE=.*/DEMO_MODE=true/' .env
fi
```

### 3. Start the database and launch the app

```bash
sudo docker compose up -d --wait db &&
.venv/bin/python -m scripts.setup_db install &&
.venv/bin/python -m scripts.setup_db demo &&
.venv/bin/python -m uvicorn app:app --reload
```

Keep the terminal open and visit [http://127.0.0.1:8000](http://127.0.0.1:8000).

If Docker reports that port `5432` is already allocated, change the host-side mapping in `compose.yaml` to `127.0.0.1:5434:5432` and change the port in `.env` under `DATABASE_URL` from `5432` to `5434`. Then rerun step 3. The website still opens on port `8000`.

### Start again later

```bash
sudo docker compose up -d --wait db &&
.venv/bin/python -m uvicorn app:app --reload
```

## Try the demo

The sign-in page has a **Demo access** button for each role. You can also sign in with the demo accounts below. Their shared demo password is `FastFixDemo2026!`.

| Role | Demo email |
| --- | --- |
| Reporter | `student@fastfix.example` |
| Responder | `responder@fastfix.example` |
| Admin | `admin@fastfix.example` |

1. As **Reporter**, submit a fault. Select a building, place a map pin, and attach a photo. Note the report ID.
2. As **Admin**, find the report by ID, set its priority, and assign it to **Hamza Ali**.
3. As **Responder**, mark the report **In progress**, then submit a repair note and an after photo.
4. As **Admin**, compare the before and after photos. Choose **Verify and close report** and submit the review.
5. As **Reporter**, open the report again to see its **Verified** status and activity history.

## Database design

PostgreSQL stores reports, users and roles, campus locations, assignments, repair submissions, admin reviews, flags, and status history. The schema has **12 tables and 17 foreign-key relationships**. Four SQL views support the report queue, responder workload, response and repair times, and recurring faults.

Local photo files are stored in `.photos/`. PostgreSQL keeps their references. Keep `.env`, `.venv/`, and `.photos/` in your local copy and commit `.env.example` as the configuration template.

| Path | What it contains |
| --- | --- |
| `app.py` and `fastfix/` | FastAPI entry point, application logic, templates, and static files |
| `scripts/setup_db.py` | Database installation and demo data setup |
| `sql/` | Schema, reporting views, query examples, transactions, and database permissions |
| `tests/` | Integration tests for the report and repair workflow |

See the [ER diagram](docs/FASTFix_ERD.pdf), [database design](docs/DATABASE.md), and [deployment guide](docs/DEPLOYMENT.md) for more detail.
