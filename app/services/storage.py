from __future__ import annotations
import os
import uuid
from pathlib import Path
import boto3
from botocore.config import Config
from app.config import settings


def r2_configured() -> bool:
    return all((settings.r2_account_id, settings.r2_access_key_id,
                settings.r2_secret_access_key, settings.r2_bucket_name))


def _client():
    endpoint = settings.r2_endpoint_url or f"https://{settings.r2_account_id}.r2.cloudflarestorage.com"
    return boto3.client(
        "s3", endpoint_url=endpoint,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto", config=Config(signature_version="s3v4"),
    )


def store_document(user_id: int, filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    key = f"users/{user_id}/documents/{uuid.uuid4().hex}{suffix}"
    if r2_configured():
        _client().put_object(
            Bucket=settings.r2_bucket_name, Key=key, Body=content,
            ContentType={".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain"}.get(suffix, "application/octet-stream"),
        )
        return f"r2:{key}"

    # Local fallback is useful during development. Render's local filesystem is
    # ephemeral; refuse it in production so uploads are not silently lost.
    if settings.is_production:
        raise RuntimeError("Cloudflare R2 is required for persistent file storage in production. Configure the R2 environment variables.")
    root = Path(settings.local_storage_dir).resolve()
    target = root / key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return f"local:{key}"


def read_document(storage_key: str) -> bytes:
    backend, _, key = storage_key.partition(":")
    if backend == "r2":
        result = _client().get_object(Bucket=settings.r2_bucket_name, Key=key)
        return result["Body"].read()
    if backend == "local":
        path = (Path(settings.local_storage_dir).resolve() / key).resolve()
        root = Path(settings.local_storage_dir).resolve()
        if root not in path.parents:
            raise ValueError("Invalid storage key")
        return path.read_bytes()
    raise ValueError("Unsupported or missing storage key")


def delete_document(storage_key: str | None) -> None:
    if not storage_key:
        return
    backend, _, key = storage_key.partition(":")
    if backend == "r2" and r2_configured():
        _client().delete_object(Bucket=settings.r2_bucket_name, Key=key)
    elif backend == "local":
        path = (Path(settings.local_storage_dir).resolve() / key).resolve()
        root = Path(settings.local_storage_dir).resolve()
        if root in path.parents and path.exists():
            path.unlink()


def storage_backend() -> str:
    return "cloudflare_r2" if r2_configured() else "local_filesystem"
