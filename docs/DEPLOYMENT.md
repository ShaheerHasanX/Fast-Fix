# Deploy FASTFix

This setup uses Vercel for FastAPI, PostgreSQL 15+ for records, and a private S3-compatible bucket for photos. Use separate PostgreSQL databases and buckets for production and preview deployments.

## 1. Prepare PostgreSQL

1. Create an empty managed PostgreSQL database.
2. On your computer, set `DATABASE_URL` to the database owner's TLS connection string. Use the provider's direct endpoint for setup. Set a random `SESSION_SECRET`, `DEMO_MODE=false`, and `PHOTO_STORAGE=local` for the setup commands.
3. Run `python -m scripts.setup_db install`.
4. Run `python -m scripts.setup_db admin --email YOUR_EMAIL --name "Campus Administrator"`. Store the password separately from the repository.
5. Create a database login for the deployed app, for example `fastfix_web`. If your database provider gives you a role-management UI, create that login there. Run the grants with the database owner connection.

```bash
psql "$DATABASE_URL" -v app_role=fastfix_web -f sql/runtime-role.sql
```

The grant script targets the default `public` schema. Use the runtime login's TLS connection string on Vercel. A provider's transaction-pooler endpoint works with the application's PostgreSQL session settings. Keep the owner string for later schema work.

To upgrade an existing FASTFix database, run `python -m scripts.setup_db install` with the owner connection and reapply `sql/runtime-role.sql` for your runtime login before deploying the new code.

## 2. Prepare private photo storage

Create a bucket with public access disabled. Give the app credential permission to put, read, and delete objects in the chosen bucket. For AWS S3 the object permissions are `s3:PutObject`, `s3:GetObject`, and `s3:DeleteObject` on the bucket's object resource. The browser receives a 60-second signed URL only after the application checks report access. A provider with a custom S3 endpoint needs that endpoint and its required region or addressing mode.

## 3. Push to GitHub

Create an empty GitHub repository under your account or organization. From the `FASTFix` folder, run the following commands and replace the remote URL.

```bash
git init -b main
git add .
git commit -m "Build FASTFix campus fault reporting system"
git remote add origin https://github.com/YOUR-ACCOUNT/FASTFix.git
git push -u origin main
```

The repository includes GitHub Actions with an isolated PostgreSQL service. Keep the local `.env` and photo directory outside version control.

## 4. Import the repository into Vercel

Import the GitHub repository as a Vercel project. Set the project root to the folder that contains `app.py` and `requirements.txt`, and use FastAPI as the framework. The app is exported as `app` from `app.py`.

| Environment variable | Value |
|---|---|
| `DATABASE_URL` | Runtime login's PostgreSQL TLS connection URL |
| `SESSION_SECRET` | Random string of at least 32 characters |
| `COOKIE_SECURE` | `true` |
| `DEMO_MODE` | `false` |
| `PHOTO_STORAGE` | `s3` |
| `S3_BUCKET` | Private bucket name |
| `S3_REGION` | Bucket region, such as `us-east-1` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | The bucket credential |
| `S3_ENDPOINT_URL` | Custom endpoint for an S3-compatible provider, when applicable |
| `S3_ADDRESSING_STYLE` | Optional `auto`, `path`, or `virtual` per provider |
| `AWS_SESSION_TOKEN` | Include if the configured AWS credentials are temporary |

After deployment, sign in as the admin, create a responder, and register a test reporter. Run the README walkthrough using a JPEG photo smaller than 3 MB. Verify that both photos load after a new deployment and that an unrelated reporter can't open an existing report's evidence URLs.

The app limits photo files to 3 MB and complete requests to 4 MiB to fit Vercel's default function payload limit. Leaflet, fonts, HTML templates, and CSS are bundled with the app. The filesystem on Vercel is used only for request processing. PostgreSQL records and bucket objects survive deployments.

- [Vercel FastAPI deployment](https://vercel.com/docs/frameworks/backend/fastapi)
- [Vercel function payload limit](https://vercel.com/docs/errors/function_payload_too_large)
