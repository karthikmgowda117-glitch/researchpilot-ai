"""Private Supabase Storage upload and owner-checked short-lived signed URL service."""
from dataclasses import dataclass
import io
import os
from pathlib import Path
import re
from typing import Optional
from urllib.parse import quote
import uuid

from fastapi import HTTPException, UploadFile, status
import httpx
from sqlalchemy.orm import Session

from app import models
from services.security import sanitize_url

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
DEFAULT_SIGNED_URL_TTL = 60

ALLOWED_UPLOAD_MIME_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "image/png",
    "image/jpeg",
    "image/webp",
}

ALLOWED_UPLOAD_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".json",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
}

_MIME_EXTENSION_MAP = {
    "application/pdf": {".pdf"},
    "text/plain": {".txt", ".md", ".markdown", ".csv"},
    "text/markdown": {".md", ".markdown"},
    "text/csv": {".csv"},
    "application/json": {".json"},
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
}

LOCAL_UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
MAX_EXTRACTED_CHARS = 8000

_UNSAFE_FILENAME_CHARS_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class SupabaseStorageConfig:
    url: str
    service_role_key: str
    bucket: str


def get_storage_config() -> SupabaseStorageConfig:
    """Load backend-only Supabase Storage credentials or raise HTTP 503."""
    raw_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    bucket = os.getenv("SUPABASE_STORAGE_BUCKET", "").strip()

    if not raw_url or not service_role_key or not bucket:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Private Supabase Storage is not configured.",
        )

    safe_url = sanitize_url(raw_url)
    if not safe_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invalid SUPABASE_URL configuration.",
        )

    return SupabaseStorageConfig(
        url=safe_url.rstrip("/"),
        service_role_key=service_role_key,
        bucket=bucket,
    )


def sanitize_filename(raw_filename: Optional[str]) -> str:
    """Extract a safe basename without path traversal or control characters."""
    normalized = (raw_filename or "").replace("\\", "/")
    base = os.path.basename(normalized).strip()
    cleaned = _UNSAFE_FILENAME_CHARS_RE.sub("_", base).lstrip(".")
    if not cleaned or cleaned in (".", ".."):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid upload filename.",
        )
    return cleaned[:200]


def normalize_mime_type(content_type: Optional[str]) -> str:
    """Strip MIME parameters such as '; charset=utf-8' and lowercase."""
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


def validate_upload(
    filename: Optional[str],
    content_type: Optional[str],
    size_bytes: int,
) -> tuple[str, str]:
    """Validate sanitized filename, extension, MIME type, and byte limit."""
    safe_name = sanitize_filename(filename)
    _, ext = os.path.splitext(safe_name)
    ext_lower = ext.lower()

    if ext_lower not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file extension '{ext_lower or 'none'}'.",
        )

    mime = normalize_mime_type(content_type)
    if mime not in ALLOWED_UPLOAD_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported media type '{mime or 'unknown'}'.",
        )

    allowed_exts_for_mime = _MIME_EXTENSION_MAP.get(mime, set())
    if allowed_exts_for_mime and ext_lower not in allowed_exts_for_mime:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File extension '{ext_lower}' does not match MIME type '{mime}'.",
        )

    if size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file cannot be empty.",
        )

    if size_bytes > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Uploaded file exceeds maximum size of {MAX_UPLOAD_BYTES} bytes.",
        )

    return safe_name, mime


async def _read_upload_bytes(file: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum size of {MAX_UPLOAD_BYTES} bytes.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _encode_storage_path(path: str) -> str:
    return "/".join(quote(segment, safe="") for segment in path.split("/") if segment)


async def upload_bytes_to_supabase(
    db: Session,
    *,
    user_id: int,
    filename: Optional[str],
    content_type: Optional[str],
    data: bytes,
    session_id: Optional[int] = None,
) -> models.Upload:
    """Validate and upload bytes to private Supabase Storage, then persist Upload row."""
    safe_name, mime = validate_upload(filename, content_type, len(data))
    config = get_storage_config()

    if session_id is not None:
        owned = (
            db.query(models.ResearchSession)
            .filter(
                models.ResearchSession.id == session_id,
                models.ResearchSession.user_id == user_id,
            )
            .first()
        )
        if owned is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Research session not found",
            )

    storage_path = f"users/{user_id}/{uuid.uuid4().hex}_{safe_name}"
    encoded_bucket = quote(config.bucket, safe="")
    encoded_path = _encode_storage_path(storage_path)
    endpoint = f"{config.url}/storage/v1/object/{encoded_bucket}/{encoded_path}"

    headers = {
        "Authorization": f"Bearer {config.service_role_key}",
        "apikey": config.service_role_key,
        "Content-Type": mime,
        "x-upsert": "false",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(endpoint, content=data, headers=headers)

    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to store file in private object storage.",
        )

    upload_row = models.Upload(
        user_id=user_id,
        session_id=session_id,
        storage_path=storage_path,
        filename=safe_name,
        mime_type=mime,
        size=len(data),
    )
    db.add(upload_row)
    db.commit()
    db.refresh(upload_row)
    return upload_row


async def upload_file_to_supabase(
    db: Session,
    *,
    user_id: int,
    file: UploadFile,
    session_id: Optional[int] = None,
) -> models.Upload:
    """Read an uploaded FastAPI UploadFile with size guard and store in private Supabase Storage."""
    data = await _read_upload_bytes(file)
    return await upload_bytes_to_supabase(
        db,
        user_id=user_id,
        filename=file.filename,
        content_type=file.content_type,
        data=data,
        session_id=session_id,
    )


async def create_signed_download_url(
    db: Session,
    *,
    upload_id: int,
    user_id: int,
    expires_in: int = DEFAULT_SIGNED_URL_TTL,
) -> dict:
    """Generate a short-lived Supabase signed URL only for the Upload owner."""
    upload = (
        db.query(models.Upload)
        .filter(
            models.Upload.id == upload_id,
            models.Upload.user_id == user_id,
        )
        .first()
    )
    if upload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Upload not found",
        )

    config = get_storage_config()
    ttl = max(1, min(int(expires_in), 300))

    encoded_bucket = quote(config.bucket, safe="")
    encoded_path = _encode_storage_path(upload.storage_path)
    endpoint = f"{config.url}/storage/v1/object/sign/{encoded_bucket}/{encoded_path}"

    headers = {
        "Authorization": f"Bearer {config.service_role_key}",
        "apikey": config.service_role_key,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(endpoint, json={"expiresIn": ttl}, headers=headers)

    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate signed download URL.",
        )

    payload = response.json()
    raw_signed = payload.get("signedURL") or payload.get("signedUrl") or ""
    if not raw_signed:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Storage provider returned an invalid signed URL response.",
        )

    if raw_signed.startswith(("http://", "https://")):
        signed_url = raw_signed
    elif raw_signed.startswith("/storage/v1/"):
        signed_url = f"{config.url}{raw_signed}"
    elif raw_signed.startswith("/"):
        signed_url = f"{config.url}/storage/v1{raw_signed}"
    else:
        signed_url = f"{config.url}/storage/v1/{raw_signed}"

    return {
        "upload_id": upload.id,
        "filename": upload.filename,
        "signed_url": signed_url,
        "expires_in": ttl,
    }


def _is_supabase_storage_configured() -> bool:
    return bool(
        os.getenv("SUPABASE_URL", "").strip()
        and os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        and os.getenv("SUPABASE_STORAGE_BUCKET", "").strip()
    )


async def save_research_attachment(
    db: Session,
    *,
    user_id: int,
    file: UploadFile,
    session_id: Optional[int] = None,
) -> models.Upload:
    """Validate and store a research attachment (Supabase Storage if configured, else local disk)."""
    data = await _read_upload_bytes(file)
    if _is_supabase_storage_configured():
        return await upload_bytes_to_supabase(
            db,
            user_id=user_id,
            filename=file.filename,
            content_type=file.content_type,
            data=data,
            session_id=session_id,
        )

    safe_name, mime = validate_upload(file.filename, file.content_type, len(data))
    user_dir = LOCAL_UPLOAD_DIR / f"user_{user_id}"
    user_dir.mkdir(parents=True, exist_ok=True)
    disk_path = user_dir / f"{uuid.uuid4().hex}_{safe_name}"
    disk_path.write_bytes(data)

    upload_row = models.Upload(
        user_id=user_id,
        session_id=session_id,
        storage_path=str(disk_path),
        filename=safe_name,
        mime_type=mime,
        size=len(data),
    )
    db.add(upload_row)
    db.commit()
    db.refresh(upload_row)
    return upload_row


def _extract_bytes_context(filename: str, mime_type: str, data: bytes) -> str:
    """Extract readable research context from PDF, text/data, or image bytes."""
    mime = (mime_type or "").lower()
    ext = os.path.splitext(filename or "")[1].lower()

    if mime == "application/pdf" or ext == ".pdf":
        try:
            import pymupdf  # type: ignore

            doc = pymupdf.open(stream=data, filetype="pdf")
            pages_text: list[str] = []
            for idx, page in enumerate(doc):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    pages_text.append(f"[Page {idx + 1}] {txt}")
                if sum(len(p) for p in pages_text) >= MAX_EXTRACTED_CHARS:
                    break
            page_count = len(doc)
            doc.close()
            combined = "\n".join(pages_text).strip()
            if combined:
                return combined[:MAX_EXTRACTED_CHARS]
            return f"Uploaded PDF '{filename}' ({page_count} page(s), no embedded text layer detected)."
        except Exception as exc:
            return f"Uploaded PDF '{filename}' ({len(data)} bytes). Text extraction unavailable: {exc}"

    if mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            from PIL import Image  # type: ignore

            with Image.open(io.BytesIO(data)) as img:
                width, height = img.size
                fmt = img.format or ext.lstrip(".").upper()
                mode = img.mode
            return (
                f"Uploaded image '{filename}' ({fmt}, {width}x{height}px, mode={mode}, "
                f"{len(data)} bytes). Consider this visual figure/attachment in the research synthesis."
            )
        except Exception:
            return f"Uploaded image '{filename}' ({mime or 'image'}, {len(data)} bytes)."

    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        return f"Uploaded file '{filename}' ({len(data)} bytes, empty text)."
    return text[:MAX_EXTRACTED_CHARS]


async def extract_upload_context(upload: models.Upload) -> str:
    """Load bytes from local disk or Supabase Storage and extract text/image context."""
    storage_path = upload.storage_path or ""
    if storage_path and os.path.isfile(storage_path):
        try:
            data = Path(storage_path).read_bytes()
            return _extract_bytes_context(upload.filename, upload.mime_type or "", data)
        except OSError:
            pass

    if storage_path and _is_supabase_storage_configured():
        try:
            config = get_storage_config()
            encoded_bucket = quote(config.bucket, safe="")
            encoded_path = _encode_storage_path(storage_path)
            endpoint = f"{config.url}/storage/v1/object/{encoded_bucket}/{encoded_path}"
            headers = {
                "Authorization": f"Bearer {config.service_role_key}",
                "apikey": config.service_role_key,
            }
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(endpoint, headers=headers)
            if resp.status_code < 400:
                return _extract_bytes_context(upload.filename, upload.mime_type or "", resp.content)
        except Exception:
            pass

    return f"Uploaded attachment '{upload.filename}' ({upload.mime_type or 'file'}, {upload.size or 0} bytes)."
