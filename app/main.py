import hashlib
import json
import logging
import secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, func, desc
from sqlalchemy.exc import IntegrityError


from app.config import settings
from app.database import engine, get_db
from app.models import User, Document, Chunk, VerificationCode, RefreshSession, Conversation, ChatMessage
from app.schemas import (
    RegisterRequest, LoginRequest, VerifyCodeRequest, ResetPasswordRequest,
    LoginResponse, UserResponse, ChatRequest, ChatResponse, SourceResponse,
    ProfileRequest, ChangePasswordRequest, SetPasswordRequest, EmailRequest,
    EasyAccessRequest
)
from app.security import (hash_password, verify_password, create_access_token, get_current_user,
                          user_response, issue_refresh_session, hash_token, is_expired, OAUTH_ONLY_PASSWORD)
from app.documents import extract_document, extract_document_bytes
from app.rag import split_into_chunks, embed_text, embed_query, cosine_similarity, generate_answer
from app.migrations import upgrade_schema
from app.services.auth import create_code, verify_code
from app.services.email import send_code
from app.services.storage import store_document, read_document, delete_document, storage_backend, r2_configured

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("docmind")

# Refuse an unsafe default secret in production deployments.
if settings.is_production and settings.secret_key == "development-only-change-me-before-deploying-please":
    raise RuntimeError("Set SECRET_KEY to a unique random value before running DocMind in production.")

# This migration is additive: existing users, password hashes, documents and chunks are retained.
upgrade_schema()
app = FastAPI(title="DocMind — AI Document Intelligence", version="2.0.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=settings.cookie_secure or settings.is_production,
    max_age=600,
)



REFRESH_COOKIE = "docmind_refresh"


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE, value=token,
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        httponly=True, secure=settings.cookie_secure or settings.is_production,
        samesite="lax", path="/api/auth",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth", httponly=True,
                           secure=settings.cookie_secure or settings.is_production, samesite="lax")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def issue_login(response: Response, request: Request, db: Session, user: User) -> LoginResponse:
    refresh = issue_refresh_session(db, user,
        user_agent=request.headers.get("user-agent", ""), ip_address=client_ip(request))
    set_refresh_cookie(response, refresh)
    return LoginResponse(access_token=create_access_token(user.id), user=user_response(user))


def normalize_email(email: str) -> str:
    return email.lower().strip()


def safe_code_response(code: str, sent: bool) -> dict:
    result = {"message": "Verification code sent to your email." if sent else "Email delivery is not configured. Use the development code below.",
              "verification_required": True}
    if not sent and not settings.is_production and settings.auth_dev_return_otp:
        result["dev_code"] = code
    return result


def current_refresh_session(db: Session, raw_token: str | None) -> RefreshSession | None:
    if not raw_token:
        return None
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == hash_token(raw_token)))
    if not session or session.revoked_at or is_expired(session.expires_at):
        return None
    return session


def document_output(d: Document) -> dict:
    return {
        "id": d.id, "filename": d.filename, "file_type": d.file_type,
        "size_bytes": d.size_bytes, "chunk_count": d.chunk_count, "status": d.status,
        "error_message": d.error_message, "folder_name": d.folder_name or "General",
        "created_at": d.created_at.isoformat(), "download_url": f"/api/documents/{d.id}/download",
    }


def index_document(db: Session, user: User, doc: Document, filename: str, raw: bytes) -> int:
    _, pages, _ = extract_document_bytes(filename, raw, settings.max_upload_mb * 1024 * 1024)
    all_chunks: list[tuple[int | None, str]] = []
    for page_number, page_text in pages:
        for chunk_text in split_into_chunks(page_text):
            all_chunks.append((page_number, chunk_text))
    if not all_chunks:
        raise HTTPException(status_code=400, detail="No usable text chunks were extracted.")
    if len(all_chunks) > settings.max_chunks_per_document:
        raise HTTPException(status_code=413, detail=f"Document creates {len(all_chunks)} chunks; the limit is {settings.max_chunks_per_document}.")
    db.query(Chunk).filter(Chunk.document_id == doc.id, Chunk.user_id == user.id).delete(synchronize_session=False)
    for index, (page_number, content) in enumerate(all_chunks):
        vector = embed_text(content)
        db.add(Chunk(document_id=doc.id, user_id=user.id, chunk_index=index,
                     page_number=page_number, content=content, embedding_json=json.dumps(vector)))
    doc.chunk_count = len(all_chunks)
    doc.status = "ready"
    doc.error_message = None
    db.commit()
    return len(all_chunks)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "DocMind", "ai_configured": bool(settings.gemini_api_key),
            "google_oauth_configured": bool(settings.google_client_id and settings.google_client_secret),
            "email_configured": bool(settings.resend_api_key), "storage_backend": storage_backend()}


@app.get("/api/config")
def public_config():
    return {"google_enabled": bool(settings.google_client_id and settings.google_client_secret),
            "registration_enabled": settings.allow_registration,
            "email_delivery_enabled": bool(settings.resend_api_key),
            "max_upload_mb": settings.max_upload_mb}


# ----------------------------- Authentication -----------------------------
@app.post("/api/auth/register")
async def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(status_code=403, detail="New account registration is currently disabled.")
    email = normalize_email(str(payload.email))
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists. Sign in or reset its password.")
    password_hash_value = hash_password(payload.password)
    code = create_code(db, email, "email_verification", {
        "full_name": payload.full_name.strip(), "password_hash": password_hash_value,
    })
    try:
        sent = await send_code(email, code, "email_verification")
    except Exception:
        logger.exception("Resend verification email failed")
        sent = False
    if not sent and settings.is_production:
        raise HTTPException(status_code=503, detail="Email verification is temporarily unavailable. Please try again later.")
    return safe_code_response(code, sent)


@app.post("/api/auth/resend-verification")
async def resend_verification(payload: EmailRequest, db: Session = Depends(get_db)):
    email = normalize_email(str(payload.email))
    if db.scalar(select(User).where(User.email == email)):
        return {"message": "If this address is awaiting verification, a new code has been sent."}
    pending = db.scalar(select(VerificationCode).where(
        VerificationCode.email == email,
        VerificationCode.purpose == "email_verification",
        VerificationCode.consumed_at.is_(None),
    ).order_by(desc(VerificationCode.created_at)))
    if not pending or not pending.payload_json:
        raise HTTPException(status_code=404, detail="No pending registration was found. Please create your account again.")
    payload_data = json.loads(pending.payload_json)
    code = create_code(db, email, "email_verification", payload_data)
    try:
        sent = await send_code(email, code, "email_verification")
    except Exception:
        logger.exception("Resend verification email failed")
        sent = False
    if not sent and settings.is_production:
        raise HTTPException(status_code=503, detail="Email delivery is temporarily unavailable.")
    return safe_code_response(code, sent)


@app.post("/api/auth/verify-email")
def verify_email(payload: VerifyCodeRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = normalize_email(str(payload.email))
    item = verify_code(db, email, "email_verification", payload.code)
    if not item or not item.payload_json:
        raise HTTPException(status_code=400, detail="The code is invalid, expired, or has reached its attempt limit.")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    data = json.loads(item.payload_json)
    user = User(email=email, full_name=data["full_name"], password_hash=data["password_hash"], email_verified=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return issue_login(response, request, db, user)


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == normalize_email(str(payload.email))))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    if not user.email_verified:
        raise HTTPException(status_code=403, detail="Please verify your email before signing in.")
    return issue_login(response, request, db, user)

@app.post("/api/auth/easy-access", response_model=LoginResponse)
def easy_access(
    payload: EasyAccessRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Create a password-based account without the email OTP step."""
    if not settings.allow_registration:
        raise HTTPException(status_code=403, detail="New account registration is currently disabled.")

    email = normalize_email(str(payload.email))
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(
            status_code=409,
            detail="This email already has an account. Sign in or use password recovery."
        )

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        # Quick signup skips the OTP ownership check. The password is still required
        # for every future email/password login; this does not prove mailbox ownership.
        email_verified=True,
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Please sign in instead."
        )

    return issue_login(response, request, db, user)


@app.post("/api/auth/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    session = current_refresh_session(db, request.cookies.get(REFRESH_COOKIE))
    if not session:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Your session expired. Please sign in again.")
    user = db.get(User, session.user_id)
    if not user:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Account not found.")
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    new_refresh = issue_refresh_session(db, user,
        user_agent=request.headers.get("user-agent", ""), ip_address=client_ip(request))
    set_refresh_cookie(response, new_refresh)
    return {"access_token": create_access_token(user.id), "token_type": "bearer", "user": user_response(user)}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    session = current_refresh_session(db, request.cookies.get(REFRESH_COOKIE))
    if session:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
    clear_refresh_cookie(response)
    return {"message": "Signed out successfully."}


@app.get("/api/auth/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user_response(user)


@app.post("/api/auth/forgot-password")
async def forgot_password(payload: EmailRequest, db: Session = Depends(get_db)):
    email = normalize_email(str(payload.email))
    user = db.scalar(select(User).where(User.email == email))
    # Avoid disclosing whether an address exists.
    if not user:
        return {"message": "If an account exists for this address, a reset code has been sent."}
    code = create_code(db, email, "password_reset")
    try:
        sent = await send_code(email, code, "password_reset")
    except Exception:
        logger.exception("Resend password email failed")
        sent = False
    if not sent and settings.is_production:
        raise HTTPException(status_code=503, detail="Password recovery email is temporarily unavailable.")
    result = {"message": "If an account exists for this address, a reset code has been sent."}
    if not sent and not settings.is_production and settings.auth_dev_return_otp:
        result["dev_code"] = code
    return result


@app.post("/api/auth/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    email = normalize_email(str(payload.email))
    item = verify_code(db, email, "password_reset", payload.code)
    if not item:
        raise HTTPException(status_code=400, detail="The code is invalid, expired, or has reached its attempt limit.")
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        raise HTTPException(status_code=404, detail="Account not found.")
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = datetime.now(timezone.utc)
    for session in db.scalars(select(RefreshSession).where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))).all():
        session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Password updated. Please sign in with your new password."}


@app.patch("/api/auth/profile", response_model=UserResponse)
def update_profile(payload: ProfileRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.full_name = payload.full_name.strip()
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return user_response(user)


@app.post("/api/auth/change-password")
def change_password(payload: ChangePasswordRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is incorrect.")
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Password changed successfully."}


@app.post("/api/auth/set-password")
def set_password(payload: SetPasswordRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.password_hash != OAUTH_ONLY_PASSWORD:
        raise HTTPException(status_code=400, detail="This account already has a password. Use Change password instead.")
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Password created successfully. You can now sign in with email and password."}


@app.get("/api/auth/sessions")
def list_sessions(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    current_hash = hash_token(request.cookies.get(REFRESH_COOKIE, "")) if request.cookies.get(REFRESH_COOKIE) else None
    items = db.scalars(select(RefreshSession).where(
        RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None),
        RefreshSession.expires_at > datetime.now(timezone.utc),
    ).order_by(desc(RefreshSession.created_at))).all()
    return [{"id": item.id, "user_agent": item.user_agent or "Unknown browser", "ip_address": item.ip_address,
             "created_at": item.created_at.isoformat(), "expires_at": item.expires_at.isoformat(),
             "current": bool(current_hash and item.token_hash == current_hash)} for item in items]


@app.delete("/api/auth/sessions/{session_id}")
def revoke_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(RefreshSession).where(RefreshSession.id == session_id, RefreshSession.user_id == user.id))
    if not item:
        raise HTTPException(status_code=404, detail="Session not found.")
    item.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Session revoked."}


# ------------------------------- Google OAuth ------------------------------
def google_authorization_url(request: Request, link_user_id: int | None = None) -> str:
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(status_code=503, detail="Google Sign-In has not been configured by the administrator yet.")
    state = secrets.token_urlsafe(32)
    request.session["google_oauth_state"] = state
    request.session["google_link_user_id"] = link_user_id
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_callback_url,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


@app.get("/api/auth/google/start")
def google_start(request: Request):
    return RedirectResponse(google_authorization_url(request), status_code=302)


@app.post("/api/auth/google/link/start")
def google_link_start(request: Request, user: User = Depends(get_current_user)):
    return {"authorization_url": google_authorization_url(request, user.id)}


@app.get("/api/auth/google/callback")
async def google_callback(request: Request, db: Session = Depends(get_db)):
    error = request.query_params.get("error")
    state = request.query_params.get("state")
    expected_state = request.session.pop("google_oauth_state", None)
    link_user_id = request.session.pop("google_link_user_id", None)
    if error or not expected_state or not state or not secrets.compare_digest(str(expected_state), str(state)):
        return RedirectResponse(f"{settings.app_base_url.rstrip('/')}?auth_error=google_cancelled", status_code=303)
    code = request.query_params.get("code")
    if not code:
        return RedirectResponse(f"{settings.app_base_url.rstrip('/')}?auth_error=google_code_missing", status_code=303)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            token_response = await client.post("https://oauth2.googleapis.com/token", data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_callback_url,
                "grant_type": "authorization_code",
            }, headers={"Accept": "application/json"})
            token_response.raise_for_status()
            token_data = token_response.json()
            user_response_http = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token_data['access_token']}"},
            )
            user_response_http.raise_for_status()
            profile = user_response_http.json()
        email = normalize_email(profile.get("email", ""))
        google_sub = profile.get("sub")
        if not email or not google_sub or not profile.get("email_verified"):
            raise ValueError("Google did not return a verified email address.")
        if link_user_id:
            user = db.get(User, int(link_user_id))
            linked_user = db.scalar(select(User).where(User.google_sub == google_sub))
            if not user:
                raise ValueError("The DocMind session used to link Google has expired.")
            if linked_user and linked_user.id != user.id:
                raise ValueError("This Google account is already connected to another DocMind account.")
            if user.email.lower() != email:
                raise ValueError("For security, the Google email must match your DocMind account email to link it.")
            user.google_sub = google_sub
            user.avatar_url = profile.get("picture") or user.avatar_url
            user.email_verified = True
        else:
            user = db.scalar(select(User).where(User.google_sub == google_sub))
            if not user:
                user = db.scalar(select(User).where(User.email == email))
                if user:
                    if not user.email_verified:
                        raise ValueError("Verify this email using your existing sign-in method before linking Google.")
                    user.google_sub = google_sub
                    user.avatar_url = profile.get("picture") or user.avatar_url
                else:
                    if not settings.allow_registration:
                        raise ValueError("New account registration is currently disabled.")
                    user = User(email=email, full_name=(profile.get("name") or email.split("@")[0])[:120],
                                password_hash=OAUTH_ONLY_PASSWORD, email_verified=True,
                                google_sub=google_sub, avatar_url=profile.get("picture"))
                    db.add(user)
            else:
                user.avatar_url = profile.get("picture") or user.avatar_url
                user.email_verified = True
        db.commit()
        db.refresh(user)
        refresh_token = issue_refresh_session(db, user, user_agent=request.headers.get("user-agent", ""), ip_address=client_ip(request))
        response = RedirectResponse(f"{settings.app_base_url.rstrip('/')}#access_token={create_access_token(user.id)}", status_code=303)
        set_refresh_cookie(response, refresh_token)
        return response
    except Exception:
        logger.exception("Google OAuth callback failed")
        return RedirectResponse(f"{settings.app_base_url.rstrip('/')}?auth_error=google_failed", status_code=303)


# -------------------------------- Dashboard --------------------------------
@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    docs = db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id)) or 0
    chunks = db.scalar(select(func.count(Chunk.id)).where(Chunk.user_id == user.id)) or 0
    ready = db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id, Document.status == "ready")) or 0
    failed = db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id, Document.status == "failed")) or 0
    storage_bytes = db.scalar(select(func.coalesce(func.sum(Document.size_bytes), 0)).where(Document.user_id == user.id)) or 0
    conversations = db.scalar(select(func.count(Conversation.id)).where(Conversation.user_id == user.id)) or 0
    messages = db.scalar(select(func.count(ChatMessage.id)).join(Conversation).where(Conversation.user_id == user.id, ChatMessage.role == "assistant")) or 0
    recent_docs = db.scalars(select(Document).where(Document.user_id == user.id).order_by(desc(Document.created_at)).limit(5)).all()
    return {"documents": docs, "chunks": chunks, "ready_documents": ready, "failed_documents": failed,
            "storage_bytes": storage_bytes, "conversations": conversations, "ai_answers": messages,
            "recent_documents": [document_output(d) for d in recent_docs]}


# ----------------------------- Document library ----------------------------
@app.get("/api/documents")
def list_documents(q: str = "", folder: str = "", status: str = "", db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = select(Document).where(Document.user_id == user.id)
    if q.strip():
        query = query.where(Document.filename.ilike(f"%{q.strip()}%"))
    if folder.strip():
        query = query.where(Document.folder_name == folder.strip())
    if status.strip():
        query = query.where(Document.status == status.strip())
    docs = db.scalars(query.order_by(desc(Document.created_at))).all()
    return [document_output(d) for d in docs]


@app.get("/api/documents/folders")
def list_folders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    values = db.scalars(select(Document.folder_name).where(Document.user_id == user.id).distinct().order_by(Document.folder_name)).all()
    return ["General", *[value for value in values if value and value != "General"]]


@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...), folder_name: str = Form(default="General"),
                         db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = None
    storage_key = None
    try:
        filename, pages, size_bytes, raw = await extract_document(file, settings.max_upload_mb * 1024 * 1024)
        checksum = hashlib.sha256(raw).hexdigest()
        duplicate = db.scalar(select(Document).where(Document.user_id == user.id, Document.checksum == checksum))
        if duplicate:
            raise HTTPException(status_code=409, detail=f"This file is already in your library as '{duplicate.filename}'.")
        # Validate chunk count before creating a row or calling the embedding API.
        if settings.is_production and not r2_configured():
            raise HTTPException(status_code=503, detail="Cloudflare R2 must be configured before production uploads are enabled.")
        chunks_preview = [chunk for _, page_text in pages for chunk in split_into_chunks(page_text)]
        if not chunks_preview:
            raise HTTPException(status_code=400, detail="No usable text chunks were extracted.")
        if len(chunks_preview) > settings.max_chunks_per_document:
            raise HTTPException(status_code=413, detail=f"Document creates {len(chunks_preview)} chunks; the limit is {settings.max_chunks_per_document}.")
        doc = Document(user_id=user.id, filename=filename, file_type=Path(filename).suffix.lower().lstrip("."),
                       size_bytes=size_bytes, status="processing", checksum=checksum,
                       folder_name=(folder_name.strip() or "General")[:120])
        db.add(doc)
        db.commit()
        db.refresh(doc)
        storage_key = store_document(user.id, filename, raw)
        doc.storage_key = storage_key
        db.commit()
        chunk_count = index_document(db, user, doc, filename, raw)
        return {"message": "Document indexed successfully.", "document_id": doc.id,
                "filename": filename, "chunk_count": chunk_count, "status": "ready"}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Document ingestion failed")
        if doc and doc.id:
            failed = db.get(Document, doc.id)
            if failed:
                failed.status = "failed"
                failed.error_message = str(exc)[:1000]
                if storage_key:
                    failed.storage_key = storage_key
                db.commit()
        raise HTTPException(status_code=503, detail=f"Document processing failed. Check Gemini configuration and quota. Details: {str(exc)[:220]}")


@app.post("/api/documents/{document_id}/retry")
def retry_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not doc.storage_key:
        raise HTTPException(status_code=400, detail="The original file is not stored for this document. Upload it again to retry indexing.")
    try:
        raw = read_document(doc.storage_key)
        doc.status = "processing"
        doc.error_message = None
        db.commit()
        count = index_document(db, user, doc, doc.filename, raw)
        return {"message": "Document re-indexed successfully.", "chunk_count": count}
    except Exception as exc:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc:
            doc.status = "failed"
            doc.error_message = str(exc)[:1000]
            db.commit()
        raise HTTPException(status_code=503, detail=f"Retry failed: {str(exc)[:220]}")


@app.patch("/api/documents/{document_id}")
def update_document(document_id: int, payload: dict, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    folder = str(payload.get("folder_name", "")).strip()
    if not folder or len(folder) > 120:
        raise HTTPException(status_code=400, detail="Folder name must contain 1–120 characters.")
    doc.folder_name = folder
    db.commit()
    return document_output(doc)


@app.get("/api/documents/{document_id}/download")
def download_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not doc.storage_key:
        raise HTTPException(status_code=404, detail="Original file is not available. This document may have been uploaded before file storage was enabled.")
    try:
        raw = read_document(doc.storage_key)
    except Exception:
        logger.exception("Document download failed")
        raise HTTPException(status_code=404, detail="Stored document file could not be found.")
    content_type = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain"}.get(doc.file_type, "application/octet-stream")
    from urllib.parse import quote
    safe_name = quote(doc.filename, safe="")
    return StreamingResponse(iter([raw]), media_type=content_type,
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}"})


@app.delete("/api/documents/{document_id}")
def delete_document_route(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    delete_document(doc.storage_key)
    db.delete(doc)  # chunks cascade through the ORM relationship
    db.commit()
    return {"message": "Document deleted."}


# ------------------------------ Conversations -------------------------------
@app.get("/api/conversations")
def list_conversations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(desc(Conversation.updated_at)).limit(100)).all()
    return [{"id": c.id, "title": c.title, "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat(),
             "message_count": len(c.messages)} for c in items]


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if not item:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"id": item.id, "title": item.title, "messages": [
        {"id": m.id, "role": m.role, "content": m.content,
         "sources": json.loads(m.sources_json) if m.sources_json else [],
         "grounded": m.grounded, "created_at": m.created_at.isoformat()} for m in item.messages]}


@app.patch("/api/conversations/{conversation_id}")
def rename_conversation(conversation_id: int, payload: dict, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if not item:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    title = str(payload.get("title", "")).strip()
    if not title or len(title) > 180:
        raise HTTPException(status_code=400, detail="Title must contain 1–180 characters.")
    item.title = title
    db.commit()
    return {"id": item.id, "title": item.title}


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if not item:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(item)
    db.commit()
    return {"message": "Conversation deleted."}


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    chunks = db.scalars(select(Chunk).where(Chunk.user_id == user.id)).all()
    if not chunks:
        raise HTTPException(status_code=400, detail="Upload and index at least one document before asking questions.")
    conversation = None
    if payload.conversation_id:
        conversation = db.scalar(select(Conversation).where(Conversation.id == payload.conversation_id, Conversation.user_id == user.id))
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    try:
        query_vector = embed_query(payload.question)
        scored = []
        for chunk in chunks:
            score = cosine_similarity(query_vector, json.loads(chunk.embedding_json))
            scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        contexts, sources = [], []
        for score, chunk in scored[:8]:
            if score < 0.20:
                continue
            doc = db.get(Document, chunk.document_id)
            if not doc or doc.user_id != user.id or doc.status != "ready":
                continue
            contexts.append({"filename": doc.filename, "page_number": chunk.page_number, "content": chunk.content})
            sources.append(SourceResponse(document_id=doc.id, filename=doc.filename, page_number=chunk.page_number,
                                          excerpt=chunk.content[:420], score=round(float(score), 4)))
        if not contexts:
            raise HTTPException(status_code=404, detail="I couldn't find a sufficiently relevant passage in your documents. Try rephrasing your question.")
        answer = generate_answer(payload.question, contexts)
        grounded = "couldn't find that information" not in answer.lower() and "not contain" not in answer.lower()
        if not conversation:
            conversation = Conversation(user_id=user.id, title=payload.question[:72].strip() or "New conversation")
            db.add(conversation)
            db.flush()
        conversation.updated_at = datetime.now(timezone.utc)
        db.add(ChatMessage(conversation_id=conversation.id, role="user", content=payload.question))
        db.add(ChatMessage(conversation_id=conversation.id, role="assistant", content=answer,
                           sources_json=json.dumps([s.model_dump() for s in sources]), grounded=grounded))
        db.commit()
        return ChatResponse(answer=answer, sources=sources, grounded=grounded, conversation_id=conversation.id)
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Chat request failed")
        raise HTTPException(status_code=503, detail=f"AI request failed. Check Gemini configuration and quota. Details: {str(exc)[:220]}")


# --------------------------------- Frontend ---------------------------------
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
