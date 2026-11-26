# FASTFix

FASTFix is a campus fault reporting and response system for the FAST campus project. Students and teachers report faults with a photo and map pin. Responders record the work and upload repair proof. Administrators assign, verify, or return repairs and review campus workload and recurring faults.

The app uses FastAPI, responsive Jinja templates, Leaflet, and PostgreSQL. The local demo stores photos on disk. A Vercel deployment uses managed PostgreSQL and a private S3-compatible bucket.

## Start locally

You need Python 3.12 or newer and PostgreSQL 15 or newer. Use Docker Desktop for the bundled PostgreSQL 17 service, or use your own PostgreSQL database. Open a terminal in the extracted `FASTFix` directory.

### Windows PowerShell

```powershell
docker compose up -d --wait db
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated value after `SESSION_SECRET=` in `.env` and set `DEMO_MODE=true`. Then run the following commands.

```powershell
.\.venv\Scripts\python.exe -m scripts.setup_db install
.\.venv\Scripts\python.exe -m scripts.setup_db demo
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

### macOS or Linux

```bash
docker compose up -d --wait db
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the generated value after `SESSION_SECRET=` in `.env` and set `DEMO_MODE=true`.

```bash
python -m scripts.setup_db install
python -m scripts.setup_db demo
python -m uvicorn app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). For an existing PostgreSQL server, skip Docker, create an empty database through PostgreSQL or pgAdmin, and use its connection string as `DATABASE_URL` in `.env`. The default Docker connection string is already in `.env.example`.

The setup command installs or updates the schema, reporting views, and campus catalog. The demo command adds four fictional accounts, eight example faults, and clearly marked sample evidence images. Both commands can be rerun. When using local storage, keep the PostgreSQL database and the `.photos/` directory together so reports can continue to display their evidence. For an existing installation, run `install` against your existing database. See [deployment setup](docs/DEPLOYMENT.md) if your app uses a separate database login.

## Demo logins

Choose a role under **Demo access**, or use the accounts below. The shared local demo password is `FastFixDemo2026!`.

| Role | Email |
|---|---|
| Reporter | `student@fastfix.example` |
| Responder | `responder@fastfix.example` |
| Admin | `admin@fastfix.example` |

## Demonstrate one report end to end

1. Sign in as **Reporter**. Choose **Report a fault**, enter a title, category, and description, and upload a JPEG, PNG, or WebP file up to 3 MB. Select **Academic Block**, click inside its outline on the sample map, and add a room and floor. Submit and note the report ID.
2. Sign in as **Admin**. Search by the report ID, open the report, choose **Hamza Ali** and a priority, and assign it. If a pin, floor, or room needs to change, open **Correct location** and enter the reason. The activity history records the original and corrected locations.
3. Sign in as **Responder**. Open the assignment, record progress, and use **Submit repair** to add a repair note and an after photo.
4. Sign in as **Admin**. Compare the original evidence with the repair submission, then select **Verify and close report**. To demonstrate rework, choose **Return to responder** with a note before submitting a new repair.
5. Sign in as **Reporter** and reopen the detail page to see the **Verified** status and activity history. If the fault persists, choose **Flag for review**. An admin can reopen a verified report or dismiss the flag with a note.

You can use separate browser profiles to keep all three roles signed in during the presentation. Sample images are seeded into the local photo directory and can be reused as fictional upload files for the walkthrough.

## Project files

| Path | Contents |
|---|---|
| `app.py`, `fastfix/web.py` | FastAPI entry point, session handling, route guards, pages, and form endpoints |
| `fastfix/workflow.py` | Transactions for reporting, assignment, progress, repair, review, and flags |
| `fastfix/accounts.py`, `catalog.py`, `storage.py` | Account administration, locations and categories, photo validation and storage |
| `fastfix/templates/`, `fastfix/static/` | Responsive interface, bundled Leaflet, and sample campus map |
| `sql/` | PostgreSQL DDL, reference data, views, report queries, transaction walkthrough, and runtime grants |
| `scripts/setup_db.py` | Install schema, create the first admin, or load demonstration data |
| `docs/ERD.md`, `docs/FASTFix_ERD.pdf` | Editable Mermaid and printable entity-relationship diagram |
| `docs/DATABASE.md`, `docs/DEPLOYMENT.md` | Normalization, requirement coverage, and GitHub/Vercel deployment |
| `tests/`, `.github/workflows/test.yml` | Integration tests and a PostgreSQL-backed GitHub Actions workflow |

### Run the database tests

Install `requirements-dev.txt`, then set `TEST_DATABASE_URL` to an accessible PostgreSQL 15+ database. The suite creates its own temporary schema and removes it when finished. The connected role needs permission to create schemas in the chosen test database.

```bash
python -m pip install -r requirements-dev.txt
export TEST_DATABASE_URL='postgresql://fastfix:fastfix_dev_password@127.0.0.1:5432/fastfix'
python -m unittest discover -s tests -v
```

In PowerShell, use `$env:TEST_DATABASE_URL = "postgresql://fastfix:fastfix_dev_password@127.0.0.1:5432/fastfix"` and use your virtual environment's Python executable.

### Set up a real instance

Keep `DEMO_MODE=false`, install the database, and create the first admin with `python -m scripts.setup_db admin --email admin@example.org --name "Campus Administrator"`. The command prompts for a password. The admin can then create responder and additional admin accounts from **Settings → Accounts**. See [deployment setup](docs/DEPLOYMENT.md) for GitHub, Vercel, PostgreSQL, and private photo storage.
