# DocMind – AI Document Intelligence

An AI-powered document intelligence platform built with Python, FastAPI, Gemini, PostgreSQL, and RAG.

### Project Links
- **Live Demo:** https://ai-document-intelligence-y4ql.onrender.com/
- **GitHub Repository:** https://github.com/AbdullahJabbar938/ai-document-intelligence
- **API Documentation:** https://ai-document-intelligence-y4ql.onrender.com/docs
  
### Key Features
- AI-powered document analysis
- Retrieval-Augmented Generation (RAG)
- Document upload and processing
- Context-aware question answering
- User authentication and document isolation

## What's implemented

### Authentication and account security
- Email/password registration with six-digit email verification.
- Google OAuth 2.0 sign-in and account linking for verified matching email addresses.
- Short-lived JWT access tokens (15 minutes by default).
- Rotating opaque refresh tokens stored as hashes in PostgreSQL/SQLite and delivered in an HttpOnly cookie.
- Logout, forgot-password email codes, password reset, profile editing, password changes, and active-session revocation.
- Existing accounts are migrated as email-verified; existing Argon2 hashes are preserved.

### Documents
- PDF, DOCX and TXT extraction; page references for PDFs.
- Per-user document isolation, duplicate detection, folder labels, filename search and status filters.
- Original-file persistence: Cloudflare R2 in production; local disk fallback during development.
- Download, delete, move-to-folder and retry indexing for stored originals.
- Processing status and error messages are returned to the UI.

### AI workspace and dashboard
- Gemini embeddings and grounded answer generation using the existing RAG functions.
- Saved conversations, message history, rename/delete conversation APIs and source cards.
- Dashboard statistics: document count, indexed passages, AI answer count, storage bytes, ready/failed documents and recently added files.
- Account profile, Google connection state, password controls and active sessions.

## Local setup (Windows PowerShell)

1. Use Python 3.11+ and open this project folder.
2. Create/activate your virtual environment if you do not already have one:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

3. Create `.env` from `.env.example` and set at least:
   - `GEMINI_API_KEY`
   - `SECRET_KEY` (use a long random value; do not commit it)
   - `DATABASE_URL` (keep your existing Neon string, including `sslmode=require`, if using Neon)
4. Start the app:

```powershell
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` and `/docs` for the API. On startup, DocMind runs an additive schema compatibility migration: it adds new columns and creates new tables only. It does not drop or rewrite existing users, documents, chunks or password hashes. Existing MVP access tokens are intentionally not accepted by the new 15-minute access-token format, so sign in once after upgrading; your accounts and stored data remain in place. Back up the database before upgrading any production environment.

## Configure Google Sign-In

1. In [Google Cloud Console](https://console.cloud.google.com/), create/select a project.
2. Configure the OAuth consent screen and add the test users while the app is in testing mode.
3. Create an OAuth Client ID of type **Web application**.
4. Add this Authorized redirect URI exactly:

   `http://127.0.0.1:8000/api/auth/google/callback`

5. Put the generated values in `.env`:

```env
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/auth/google/callback
APP_BASE_URL=http://127.0.0.1:8000
```

6. Restart Uvicorn. The **Continue with Google** button is always visible; it becomes functional when both OAuth credentials and the matching redirect URI are configured.

For production, add the deployed callback URL in Google Cloud Console, for example `https://YOUR-DOMAIN/api/auth/google/callback`, then set `APP_BASE_URL` and `GOOGLE_REDIRECT_URI` to the deployed HTTPS values.

## Configure email verification and password recovery (Resend)

1. Create a Resend account and verify a sending domain.
2. Create an API key.
3. Configure:

```env
RESEND_API_KEY=re_xxxxxxxxx
EMAIL_FROM=DocMind <no-reply@your-verified-domain.com>
```

In local development only, if Resend is not configured, `AUTH_DEV_RETURN_OTP=true` returns the one-time code in the API response so you can test the flow. Set it to `false` outside local development. In production, email delivery must be configured; codes are never returned by the API.

## Configure Cloudflare R2 (required for production file persistence)

1. Create a private R2 bucket.
2. Create an R2 API token with object read/write permissions for that bucket.
3. Configure:

```env
R2_ACCOUNT_ID=your-account-id
R2_ACCESS_KEY_ID=your-access-key-id
R2_SECRET_ACCESS_KEY=your-secret-access-key
R2_BUCKET_NAME=docmind-files
R2_ENDPOINT_URL=https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com
```

Uploads are stored under `users/{user_id}/documents/` with generated object keys. The bucket should remain private. Download requests verify document ownership before reading the object. Local development uses `LOCAL_STORAGE_DIR`; this local fallback is intentionally refused when `ENVIRONMENT=production` and R2 is not configured because Render's local filesystem is ephemeral.

## Neon PostgreSQL and Render deployment

For Neon, use its pooled or direct connection string with SSL required. SQLAlchemy is configured for Psycopg 3 (`postgresql+psycopg://`). Keep the entire URL secret.

Render settings:

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

Set these environment variables in Render (never commit `.env`):

```env
ENVIRONMENT=production
APP_BASE_URL=https://YOUR-DOMAIN
DATABASE_URL=YOUR_NEON_CONNECTION_STRING
SECRET_KEY=YOUR_LONG_RANDOM_SECRET
COOKIE_SECURE=true
AUTH_DEV_RETURN_OTP=false
GEMINI_API_KEY=YOUR_GEMINI_KEY
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
RESEND_API_KEY=YOUR_RESEND_KEY
EMAIL_FROM=DocMind <no-reply@your-verified-domain.com>
GOOGLE_CLIENT_ID=YOUR_GOOGLE_CLIENT_ID
GOOGLE_CLIENT_SECRET=YOUR_GOOGLE_CLIENT_SECRET
GOOGLE_REDIRECT_URI=https://YOUR-DOMAIN/api/auth/google/callback
R2_ACCOUNT_ID=YOUR_R2_ACCOUNT_ID
R2_ACCESS_KEY_ID=YOUR_R2_ACCESS_KEY
R2_SECRET_ACCESS_KEY=YOUR_R2_SECRET
R2_BUCKET_NAME=YOUR_BUCKET
R2_ENDPOINT_URL=https://YOUR_R2_ACCOUNT_ID.r2.cloudflarestorage.com
```

The startup migration is additive but production upgrades should still be backed up first. Do not use the ZIP's historical SQLite database to overwrite your Neon data. This package deliberately excludes `data/app.db` and local `.env` files.

## API routes added/updated

- `GET /api/config`
- `POST /api/auth/register`, `POST /api/auth/verify-email`, `POST /api/auth/login`
- `GET /api/auth/google/start`, `GET /api/auth/google/callback`
- `POST /api/auth/refresh`, `POST /api/auth/logout`
- `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`
- `PATCH /api/auth/profile`, `POST /api/auth/change-password`, `POST /api/auth/set-password`
- `GET /api/auth/sessions`, `DELETE /api/auth/sessions/{id}`
- `GET /api/documents`, `GET /api/documents/folders`, `POST /api/documents/upload`
- `PATCH /api/documents/{id}`, `POST /api/documents/{id}/retry`, `GET /api/documents/{id}/download`, `DELETE /api/documents/{id}`
- `GET /api/conversations`, `GET/PATCH/DELETE /api/conversations/{id}`
- `POST /api/chat` (accepts optional `conversation_id` and persists both messages)

## Important limitations / production checklist

- OCR for scanned/image-only PDFs is not included; these return a clear extraction error.
- Email delivery, Google OAuth and R2 require your own provider credentials. The UI and server routes are implemented, but third-party services cannot work until credentials and provider-side redirect/sender settings are configured.
- Chat retrieval is per-user and source-grounded, but the current implementation loads that user's chunk vectors for each query; large libraries will benefit from a vector database/index and background ingestion queue.
- For high-traffic production use, add rate limiting, structured audit logging, a background worker for ingestion, malware scanning, backups and end-to-end integration tests.
- Never commit `.env`, OAuth secrets, Gemini keys, Resend keys, R2 secrets or database URLs.

## Run tests

```powershell
pytest -q
```
