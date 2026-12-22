# DocMind 2.0 — Where to configure and change things

This guide maps each visible feature and integration to the exact file to edit.

## 1. First install the updated project safely

1. Stop the running server with `Ctrl+C`.
2. Back up your existing project folder and keep a separate copy of `.env`.
3. Extract `docmind-2.0-updated.zip` over the existing project folder, allowing project source files to be replaced.
4. Do **not** delete or replace your current `.env` file or your existing `data/app.db` file. They are deliberately not included in this ZIP.
5. Open PowerShell in the project root and run:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

The server performs an additive database upgrade during startup. Back up Neon before the first start. The migration adds columns and new tables; it does not drop existing tables or rewrite users, passwords, documents or chunk embeddings.

After this first authentication upgrade, sign in again once. The older MVP access tokens are intentionally replaced by the new short-lived token format, while account records and password hashes are retained.

## 2. Change the website's appearance and content

| What you want to change | File | Where to look |
|---|---|---|
| Login and sign-up layout, Google button, verification and recovery screens | `app/static/index.html` | `authScreen`, `authFormPanel`, `verifyPanel`, `forgotPanel` |
| Sidebar, dashboard cards, chat area, library, settings screens and upload modal | `app/static/index.html` | `appShell`, `overviewView`, `chatView`, `libraryView`, `settingsView` |
| Colors, typography, spacing, cards and responsive layout | `app/static/styles.css` | CSS variables at the top under `:root` |
| Login/register behavior, button actions, API requests and refresh handling | `app/static/app.js` | `setAuthMode`, `api`, `enterApp`, auth event handlers |
| Dashboard metrics and recent document cards | `app/static/app.js` | `refreshDashboard`, `renderRecentDocuments` |
| Document search, folder filter, download, retry and delete actions | `app/static/app.js` | `refreshDocuments`, `renderDocumentList`, `uploadFiles` |
| Chat bubbles, source cards and conversation history | `app/static/app.js` | `sendQuestion`, `appendAssistantMessage`, `refreshConversations` |
| Profile, password and session settings interactions | `app/static/app.js` | `updateUserUI`, `showSettingsTab`, `loadSessions` |

The CSS color palette is controlled by the custom properties in `:root` at the beginning of `app/static/styles.css`, including `--bg`, `--panel`, `--text`, `--muted`, `--blue` and `--teal`.

## 3. Configure the services

Edit your existing `.env` file in the project root. Do not paste secrets into the frontend files, README or Git repository.

### Gemini AI

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
```

The RAG implementation and prompt are in `app/rag.py`. Change retrieval/chunking behavior there; the existing chunk split function is `split_into_chunks`.

### Google Sign-In (Gmail/Google account login)

The button and OAuth routes are implemented. To activate them:

1. Open Google Cloud Console: https://console.cloud.google.com/.
2. Configure the OAuth consent screen. While in testing mode, add the Google accounts that may test the app.
3. Create an OAuth Client ID with application type **Web application**.
4. Add this exact Authorized redirect URI for local development:

   `http://127.0.0.1:8000/api/auth/google/callback`

5. Add the credentials to `.env`:

```env
APP_BASE_URL=http://127.0.0.1:8000
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/auth/google/callback
```

6. Restart Uvicorn and click **Continue with Google**.

Relevant backend code: `app/main.py`, routes `/api/auth/google/start`, `/api/auth/google/callback` and `/api/auth/google/link/start`. Google login creates an account on first successful sign-in when registration is enabled. It can link to an existing verified DocMind account when the Google email matches. The OAuth flow requests identity scopes (`openid email profile`); it does **not** access Gmail mailbox messages.

For production, add `https://YOUR-DOMAIN/api/auth/google/callback` to the Google OAuth client and update `APP_BASE_URL` and `GOOGLE_REDIRECT_URI` to the exact deployed HTTPS address.

### Resend email verification and password recovery

1. Create a Resend account and verify a sender domain.
2. Create an API key and set:

```env
RESEND_API_KEY=re_your_key
EMAIL_FROM=DocMind <no-reply@your-verified-domain.com>
```

Email template and provider requests live in `app/services/email.py`. OTP creation, expiry, attempt checks and code hashing live in `app/services/auth.py`.

For local development only, `AUTH_DEV_RETURN_OTP=true` returns the code in the API response if Resend is not configured, so you can test registration and password recovery. In production set `AUTH_DEV_RETURN_OTP=false`. Production registration and recovery require working email delivery.

### Cloudflare R2 document storage

1. Create a private R2 bucket.
2. Create an R2 API token with read/write access to the bucket.
3. Set:

```env
R2_ACCOUNT_ID=your_account_id
R2_ACCESS_KEY_ID=your_access_key
R2_SECRET_ACCESS_KEY=your_secret
R2_BUCKET_NAME=docmind-files
R2_ENDPOINT_URL=https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com
```

Storage adapter: `app/services/storage.py`. Production uploads are refused if R2 is not configured, because Render's local filesystem is ephemeral. Local development falls back to `data/uploads`.

## 4. Change backend features

| Feature | File |
|---|---|
| API routes and application behavior | `app/main.py` |
| Database tables and relationships | `app/models.py` |
| Request/response validation | `app/schemas.py` |
| JWT, password hashing and refresh-session helpers | `app/security.py` |
| Database engine and Neon/Psycopg configuration | `app/database.py` |
| Additive compatibility migration | `app/migrations.py` |
| PDF/DOCX/TXT extraction | `app/documents.py` |
| Gemini embeddings, retrieval and answer prompt | `app/rag.py` |
| Resend integration | `app/services/email.py` |
| OTP hashing and lifecycle | `app/services/auth.py` |
| Local/R2 file storage | `app/services/storage.py` |

## 5. Local environment settings

Start from `.env.example` only when you need a reference. Keep your working `.env` and especially the existing Neon `DATABASE_URL` value. Useful settings:

```env
ENVIRONMENT=development
APP_BASE_URL=http://127.0.0.1:8000
SECRET_KEY=your_long_random_secret
DATABASE_URL=your_existing_neon_or_local_database_url
ALLOW_REGISTRATION=true
MAX_UPLOAD_MB=15
MAX_CHUNKS_PER_DOCUMENT=500
ACCESS_TOKEN_MINUTES=15
REFRESH_TOKEN_DAYS=30
COOKIE_SECURE=false
AUTH_DEV_RETURN_OTP=true
LOCAL_STORAGE_DIR=data/uploads
```

Generate a random secret in PowerShell:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 6. Production settings (Render)

Set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `AUTH_DEV_RETURN_OTP=false`, a long unique `SECRET_KEY`, your Neon `DATABASE_URL`, Gemini key, Resend settings, Google OAuth settings and R2 settings in Render's Environment page. Never upload `.env` or commit it.

Build command:

```text
pip install -r requirements.txt
```

Start command:

```text
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

The production app requires a non-default secret. It also requires R2 for production uploads. Provider credentials and redirect/sender configuration must be valid before those integrations can be used.

## 7. Useful verification commands

```powershell
python -m compileall app
node --check app/static/app.js
pytest -q
```

Health check: `http://127.0.0.1:8000/api/health`
API documentation: `http://127.0.0.1:8000/docs`

## 8. Implemented scope and items still needing real provider credentials

Implemented in this project: Google OAuth routes and UI, email verification/recovery flows, refresh-token sessions, profile/password/session settings, document folder/search/download/retry/delete flows, original-file storage adapters, saved conversations and dashboard statistics.

Must be configured and verified with your provider accounts: Google OAuth client, Resend sender/API key, Cloudflare R2 bucket/API token, and the live Gemini API key/model. The build environment used for preparing this ZIP had no package-index network access, so a full `pip install` and real third-party OAuth/email/object-store integration test could not be run here. Python compilation, JavaScript syntax checks, additive SQLite migration testing, and API smoke tests using local test doubles did pass.

Before public production launch, add a production rate limiter, background ingestion worker, malware scanning, backups, structured audit logging and end-to-end tests against the configured provider accounts.
