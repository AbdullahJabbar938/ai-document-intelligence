import json
import logging
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from app.config import settings
from app.database import Base, engine, get_db
from app.models import User, Document, Chunk
from app.schemas import RegisterRequest, LoginRequest, TokenResponse, UserResponse, ChatRequest, ChatResponse, SourceResponse
from app.security import hash_password, verify_password, create_access_token, get_current_user
from app.documents import extract_document
from app.rag import split_into_chunks, embed_text, embed_query, cosine_similarity, generate_answer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("doc-intelligence")
Base.metadata.create_all(bind=engine)
app = FastAPI(title="AI Document Intelligence API", version="1.0.0", description="Multi-user document RAG application")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "AI Document Intelligence", "ai_configured": bool(settings.gemini_api_key)}


@app.post("/api/auth/register", response_model=TokenResponse)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(status_code=403, detail="New account registration is currently disabled.")
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id), user=UserResponse(id=user.id, email=user.email, full_name=user.full_name))


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    return TokenResponse(access_token=create_access_token(user.id), user=UserResponse(id=user.id, email=user.email, full_name=user.full_name))


@app.get("/api/auth/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return UserResponse(id=user.id, email=user.email, full_name=user.full_name)


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    docs = db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id)) or 0
    chunks = db.scalar(select(func.count(Chunk.id)).where(Chunk.user_id == user.id)) or 0
    return {"documents": docs, "chunks": chunks, "ready_documents": db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id, Document.status == "ready")) or 0}


@app.get("/api/documents")
def list_documents(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    docs = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())).all()
    return [{"id": d.id, "filename": d.filename, "file_type": d.file_type, "size_bytes": d.size_bytes, "chunk_count": d.chunk_count, "status": d.status, "error_message": d.error_message, "created_at": d.created_at.isoformat()} for d in docs]


@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        filename, pages, size_bytes = await extract_document(file, settings.max_upload_mb * 1024 * 1024)
        all_chunks: list[tuple[int | None, str]] = []
        for page_number, page_text in pages:
            for chunk in split_into_chunks(page_text):
                all_chunks.append((page_number, chunk))
        if not all_chunks:
            raise HTTPException(status_code=400, detail="No usable text chunks were extracted.")
        if len(all_chunks) > settings.max_chunks_per_document:
            raise HTTPException(status_code=413, detail=f"Document creates {len(all_chunks)} chunks; the current limit is {settings.max_chunks_per_document}.")
        doc = Document(user_id=user.id, filename=filename, file_type=Path(filename).suffix.lower().lstrip("."), size_bytes=size_bytes, status="processing")
        db.add(doc)
        db.commit()
        db.refresh(doc)
        for index, (page_number, content) in enumerate(all_chunks):
            vector = embed_text(content)
            db.add(Chunk(document_id=doc.id, user_id=user.id, chunk_index=index, page_number=page_number, content=content, embedding_json=json.dumps(vector)))
        doc.chunk_count = len(all_chunks)
        doc.status = "ready"
        db.commit()
        return {"message": "Document indexed successfully.", "document_id": doc.id, "filename": filename, "chunk_count": len(all_chunks), "status": "ready"}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Document ingestion failed")
        if 'doc' in locals() and doc.id:
            failed = db.get(Document, doc.id)
            if failed:
                failed.status = "failed"
                failed.error_message = str(exc)[:1000]
                db.commit()
        raise HTTPException(status_code=503, detail=f"Document processing failed. Check your Gemini API key, quota and model configuration. Details: {str(exc)[:250]}")


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    db.query(Chunk).filter(Chunk.document_id == doc.id, Chunk.user_id == user.id).delete(synchronize_session=False)
    db.delete(doc)
    db.commit()
    return {"message": "Document deleted."}


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    chunks = db.scalars(select(Chunk).where(Chunk.user_id == user.id)).all()
    if not chunks:
        raise HTTPException(status_code=400, detail="Upload and index at least one document before asking questions.")
    try:
        query_vector = embed_query(payload.question)
        scored = []
        for chunk in chunks:
            score = cosine_similarity(query_vector, json.loads(chunk.embedding_json))
            scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        top = scored[:5]
        contexts = []
        sources = []
        for score, chunk in top:
            if score < 0.20:
                continue
            doc = db.get(Document, chunk.document_id)
            if not doc or doc.user_id != user.id:
                continue
            contexts.append({"filename": doc.filename, "page_number": chunk.page_number, "content": chunk.content})
            sources.append(SourceResponse(document_id=doc.id, filename=doc.filename, page_number=chunk.page_number, excerpt=chunk.content[:420], score=round(float(score), 4)))
        if not contexts:
            raise HTTPException(status_code=404, detail="I couldn't find a sufficiently relevant passage in your documents. Try rephrasing your question.")
        answer = generate_answer(payload.question, contexts)
        grounded = "couldn't find that information" not in answer.lower() and "not contain" not in answer.lower()
        return ChatResponse(answer=answer, sources=sources, grounded=grounded)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Chat request failed")
        raise HTTPException(status_code=503, detail=f"AI request failed. Check your Gemini configuration and quota. Details: {str(exc)[:250]}")


STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")
