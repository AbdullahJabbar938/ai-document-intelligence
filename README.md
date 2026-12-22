# DocMind — AI Document Intelligence

A multi-user Retrieval-Augmented Generation (RAG) application. Users create an account, upload PDF/DOCX/TXT documents, and ask questions answered from retrieved document passages with source references.

## Features

- Email/password registration and login (JWT sessions; Argon2 password hashing).
- Per-user document isolation: users can only retrieve, list, and delete their own files and chunks.
- PDF, DOCX and TXT text extraction.
- Overlapping text chunking with configurable limits.
- Gemini embeddings (`gemini-embedding-001`) and cosine-similarity retrieval.
- Gemini answer generation (`gemini-2.5-flash`) constrained to retrieved source excerpts.
- Source filename, page number, excerpt, and similarity score returned with answers.
- Responsive SaaS-style UI served by FastAPI; no separate frontend hosting is required.
- SQLite for local development; PostgreSQL supported for hosted deployments.
- Dockerfile, health endpoint, and starter tests.

## Architecture

```text
Browser
  │
  ▼
FastAPI + static web UI
  ├── Authentication (JWT + Argon2)
  ├── Document ingestion
  │     ├── PDF / DOCX / TXT extraction
  │     ├── Text chunking
  │     └── Gemini embedding API
  ├── Retrieval
  │     ├── Per-user chunk filtering
  │     └── Cosine similarity ranking
  └── Grounded response generation (Gemini)
        │
        ▼
SQLite locally / PostgreSQL when deployed
  ├── Users
  ├── Documents
  └── Embedded text chunks
```

## Run locally (Windows PowerShell)

1. Install Python 3.11 or newer and Git.
2. Open this project folder in PowerShell.
3. Create and activate a virtual environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

4. Create your environment file:

```powershell
Copy-Item .env.example .env
```

5. Get a Gemini API key from Google AI Studio and put it in `.env`:

```env
GEMINI_API_KEY=your_real_key_here
SECRET_KEY=replace_with_a_long_random_secret
DATABASE_URL=sqlite:///./data/app.db
```

Generate a strong secret with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

6. Start the application:

```powershell
uvicorn app.main:app --reload --port 8000
```

7. Open <http://127.0.0.1:8000>. Create an account, upload a text-based PDF/DOCX/TXT, and ask a question. API documentation is at <http://127.0.0.1:8000/docs>.

**Important:** the application shell and account flow can be explored without a Gemini key, but document indexing and AI chat require a valid Gemini API key and available API quota.

## Run with Docker

```bash
docker build -t docmind .
docker run --env-file .env -p 8000:8000 -v docmind-data:/app/data docmind
```

Open <http://localhost:8000>.

## Deploy using free/low-cost services

The simplest first deployment keeps the frontend and backend together in one FastAPI service. You do not need Vercel for this version.

### 1. Push the project to GitHub

Create a new public or private GitHub repository, then from this folder run:

```bash
git init
git add .
git commit -m "Build DocMind RAG application"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/ai-document-intelligence.git
git push -u origin main
```

Never commit `.env` or API keys. `.gitignore` excludes `.env`.

### 2. Create a PostgreSQL database

For a free initial setup, choose a managed PostgreSQL provider that currently offers a free tier (for example, Neon). Create a database and copy its PostgreSQL connection string. Free-tier availability, limits, sleep behavior, and retention policies can change; review the provider's current terms and backups before using real customer data.

Set the hosted `DATABASE_URL` to the provider's connection string. If the provider gives a URL beginning with `postgresql://`, this project supports it through `psycopg`.

### 3. Deploy the web service

Create a web service from your GitHub repository on a host that supports Python/ Docker deployments (for example, Render). Choose:

- Runtime: Docker (uses the included `Dockerfile`), or Python.
- Build command for Python runtime: `pip install -r requirements.txt`
- Start command for Python runtime: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

Add these environment variables in the hosting dashboard:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
SECRET_KEY=your_new_long_random_secret
DATABASE_URL=your_managed_postgresql_connection_string
MAX_UPLOAD_MB=15
MAX_CHUNKS_PER_DOCUMENT=500
ALLOW_REGISTRATION=true
```

Use the host's generated HTTPS URL to open the application. Check `https://YOUR-APP-URL/api/health`; it should return `status: ok` and `ai_configured: true`.

**Do not use SQLite on an ephemeral free web-service filesystem for a public deployment.** The file can disappear on restart/redeploy and may not be shared across instances. Use managed PostgreSQL for the database. This MVP stores embeddings as JSON in PostgreSQL and computes cosine similarity in Python; this is suitable for a small demo, not a large-scale vector workload.

### 4. Verify the deployed app

- Register a new test account.
- Upload a small, text-based PDF.
- Ask a question whose answer is explicitly in the PDF.
- Check that a source card names the correct file and page.
- Register a second test account and verify that it cannot see the first account's documents.
- Delete a test document and verify that it disappears from the library and retrieval results.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Service and AI configuration status |
| POST | `/api/auth/register` | Create account |
| POST | `/api/auth/login` | Sign in and receive JWT |
| GET | `/api/auth/me` | Current user |
| GET | `/api/dashboard` | User-specific counts |
| GET | `/api/documents` | List user's documents |
| POST | `/api/documents/upload` | Extract, chunk, embed and index a file |
| DELETE | `/api/documents/{id}` | Delete user's document and chunks |
| POST | `/api/chat` | Retrieve passages and generate grounded answer |
| GET | `/docs` | Interactive OpenAPI documentation |

## Tests

```bash
pytest -q
```

## Current MVP limitations / production hardening

This is a functional portfolio MVP, not yet a compliance-certified commercial SaaS. Before onboarding real customers or sensitive documents, add:

- Email verification, password reset, account deletion, and stronger account recovery.
- Rate limiting, per-user storage quotas, upload throttling, and Gemini spend controls.
- Background ingestion jobs for large files; current uploads are processed in the request and can take time.
- Malware scanning, content-type validation, OCR for scanned PDFs, and stronger file safety controls.
- Managed vector search (Qdrant or pgvector) when the number of chunks grows; current cosine search loads a user's vectors into application memory.
- Database migrations (Alembic), automated backups, monitoring, structured audit logs, and error tracking.
- Privacy policy, terms, retention/deletion policy, and a clear notice about third-party AI processing.
- HTTPS (provided by the hosting platform), secure secret rotation, and review of the hosting provider's data location/terms.

The app does not persist raw uploaded files; it stores extracted text chunks and embeddings. Deleting a document removes its stored chunks as well.

## Portfolio description

**DocMind — Multi-user AI Document Intelligence (RAG)**

Designed and built a full-stack Retrieval-Augmented Generation application using Python, FastAPI, Gemini embeddings and LLMs. Implemented document ingestion for PDF/DOCX/TXT, overlapping chunking, vector similarity retrieval, user-isolated knowledge bases, JWT authentication, and source-grounded answers. Containerized the application with Docker and prepared it for deployment with PostgreSQL.
