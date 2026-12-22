import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, desc
from sqlalchemy.orm import Session
from app.config import settings
from app.models import VerificationCode


def make_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def code_digest(email: str, purpose: str, code: str) -> str:
    message = f"{email.lower()}:{purpose}:{code}".encode()
    return hmac.new(settings.secret_key.encode(), message, hashlib.sha256).hexdigest()


def create_code(db: Session, email: str, purpose: str, payload: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    recent = db.scalar(select(VerificationCode).where(
        VerificationCode.email == email.lower(),
        VerificationCode.purpose == purpose,
    ).order_by(desc(VerificationCode.created_at)))
    if recent:
        created = recent.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if (now - created).total_seconds() < 60 and recent.consumed_at is None:
            from fastapi import HTTPException
            raise HTTPException(status_code=429, detail="Please wait one minute before requesting another code.")
    old = db.scalars(select(VerificationCode).where(
        VerificationCode.email == email.lower(),
        VerificationCode.purpose == purpose,
        VerificationCode.consumed_at.is_(None),
    )).all()
    for item in old:
        item.consumed_at = now
    code = make_code()
    db.add(VerificationCode(
        email=email.lower(), purpose=purpose,
        code_hash=code_digest(email, purpose, code),
        payload_json=json.dumps(payload) if payload else None,
        expires_at=now + timedelta(minutes=10), attempts=0,
    ))
    db.commit()
    return code


def verify_code(db: Session, email: str, purpose: str, code: str) -> VerificationCode | None:
    item = db.scalar(select(VerificationCode).where(
        VerificationCode.email == email.lower(),
        VerificationCode.purpose == purpose,
        VerificationCode.consumed_at.is_(None),
    ).order_by(desc(VerificationCode.created_at)))
    if not item or item.attempts >= 5:
        return None
    expiry = item.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc):
        return None
    item.attempts += 1
    expected = code_digest(email, purpose, code)
    if not hmac.compare_digest(item.code_hash, expected):
        db.commit()
        return None
    item.consumed_at = datetime.now(timezone.utc)
    db.commit()
    return item
