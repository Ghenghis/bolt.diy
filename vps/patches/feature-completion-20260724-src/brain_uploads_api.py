"""brain_uploads_api.py — Wave B Chat Attachments: FastAPI router.

Owned by: claude-daveai-vps-lead (Wave B BUILDER)
Spec: docs/audit-2026-05-24/claude-next-handoffs/03-CHAT-ATTACHMENTS-REPAIR.md
Task: DAVEAI-WAVE-B-CHAT-ATTACHMENTS-BUILDER-2026-05-25

NOTE: nginx strips /api/ — keep prefix=/uploads NOT /api/uploads.
External POST https://daveai.tech/api/uploads/image
→ nginx forwards /uploads/image → router matches. If we used /api/uploads
the internal request would be /api/uploads/image at brain and miss.

Routes:
    POST /uploads/image    — auth-guarded multipart image upload (JWT)
    GET  /uploads/health   — diagnostic (no auth): write probe + count

Auth: All non-health routes require a signed-in DaveAI user. The authenticated
identity is resolved server-side and written to the upload audit log. Raw JWTs
and claims are never logged.

Phase A: same wire-up pattern as brain_browser_api / brain_cli_tools_api.
"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import (
    APIRouter, HTTPException, Depends, UploadFile, File,
)

from brain_db_api import require_authenticated_user
from brain_uploads import (
    UploadConfig, store_image, validate_upload,
    upload_dir_writable, recent_uploads_count,
)

# Default config; override via env vars if present.
def _config_from_env() -> UploadConfig:
    """Build UploadConfig honoring env overrides:
      DAVEAI_UPLOAD_MAX_MB  (default 10)
      DAVEAI_UPLOAD_DIR     (default /var/www/agentic-website/uploads/)
    """
    max_mb_raw = os.environ.get("DAVEAI_UPLOAD_MAX_MB") or "10"
    try:
        max_mb = int(max_mb_raw)
        if max_mb < 1 or max_mb > 50:
            max_mb = 10
    except (TypeError, ValueError):
        max_mb = 10
    upload_dir = (os.environ.get("DAVEAI_UPLOAD_DIR")
                  or "/var/www/agentic-website/uploads/")
    return UploadConfig(max_size_mb=max_mb, upload_dir=upload_dir)


_CONFIG = _config_from_env()


router = APIRouter(prefix="/uploads", tags=["uploads"])


# ── Helpers ──────────────────────────────────────────────────────────────────


def _actor_from_user(user: dict) -> str:
    """Return a non-secret audit identity from the authenticated user."""
    email = str(user.get("email") or "").strip().lower()
    if email in {"dave", "dave@daveai.tech"}:
        return "user:dave"
    if email:
        return f"user:{email}"
    return f"user-id:{int(user.get('user_id') or 0)}"


def _ext_from_filename(name: Optional[str]) -> str:
    """Lowercased extension including dot (e.g. '.png'). Empty string if
    none. NOTE: we do NOT trust the resulting string for the stored filename
    — brain_uploads.store_image re-derives the ext from the validated MIME."""
    if not name:
        return ""
    n = name.strip().lower()
    if "/" in n or "\\" in n or ".." in n:
        # Defense-in-depth; the validator will also reject, but bail early.
        return ""
    if "." not in n:
        return ""
    return "." + n.rsplit(".", 1)[-1]


# ── POST /uploads/image ──────────────────────────────────────────────────────


@router.post("/image")
async def api_uploads_image(
    file: UploadFile = File(...),
    user: dict = Depends(require_authenticated_user),
) -> dict:
    """Upload a chat attachment image. Multipart/form-data with field `file=`.

    Auth: signed-in DaveAI user required (Authorization: Bearer <token>).
    MIME allowlist: image/png, image/jpeg, image/webp, image/gif (STOP-7).
    Size limit: 10 MB enforced via chunked read (STOP-6).
    Filename: randomized uuid4.<ext> based on validated MIME (STOP-5).
    Magic-byte check on first 12 bytes (STOP-7 defense vs MIME spoofing).

    Returns:
        200 — {"ok": true, "url": "/uploads/<uuid>.png", "filename": ...,
               "size_bytes": int, "content_type": "image/png", ...}
        415 — MIME or magic mismatch
        413 — over size limit
        422 — invalid multipart / no file part
        401 — no/invalid JWT
        500 — disk write failure
    """
    if file is None or file.filename is None:
        raise HTTPException(422, "no file part")

    content_type = (file.content_type or "").strip().lower()
    declared_ext = _ext_from_filename(file.filename)

    # Cheap pre-flight: MIME allowlist + ext sanity. The deeper magic check
    # happens inside store_image during the actual stream read.
    pre_ok, pre_reason = validate_upload(
        content_type=content_type,
        size=None,  # multipart Content-Length is the WHOLE body, not file size
        ext=declared_ext,
        config=_CONFIG,
    )
    if not pre_ok:
        # Map machine-readable reason to correct HTTP code.
        if pre_reason.startswith("mime_not_allowed") or \
           pre_reason.startswith("ext_not_allowed"):
            raise HTTPException(415, pre_reason)
        if pre_reason.startswith("size_"):
            raise HTTPException(413, pre_reason)
        raise HTTPException(422, pre_reason)

    actor = _actor_from_user(user)

    # store_image takes a sync file-like. UploadFile.file is a SpooledTemporaryFile.
    try:
        # Rewind in case any prior peek moved the cursor.
        try:
            file.file.seek(0)
        except Exception:
            pass

        result = store_image(
            file_stream=file.file,
            content_type=content_type,
            declared_ext=declared_ext,
            actor=actor,
            config=_CONFIG,
        )
    finally:
        # Best-effort close (UploadFile is async, but .file is sync).
        try:
            file.file.close()
        except Exception:
            pass

    if not result.get("ok"):
        reason = result.get("reason", "")
        if reason.startswith("size_") or reason == "size_zero":
            raise HTTPException(413, reason)
        if reason.startswith("mime_") or reason.startswith("magic_") or \
           reason.startswith("ext_"):
            raise HTTPException(415, reason)
        if reason.startswith("write_") or reason.startswith("mkdir_") or \
           reason == "upload_dir_not_a_directory":
            raise HTTPException(500, reason)
        raise HTTPException(422, reason or "upload_failed")

    return {
        "ok": True,
        "url": result["url"],
        "filename": result["filename"],
        "size_bytes": result["size"],
        "content_type": content_type,
        "sha256": result["sha256"],
        "stored_at": result["stored_at"],
    }


# ── GET /uploads/health ──────────────────────────────────────────────────────


@router.get("/health")
async def api_uploads_health() -> dict:
    """No-auth diagnostic: is the upload dir writable, how many recent files."""
    writable = upload_dir_writable(_CONFIG)
    count = recent_uploads_count(_CONFIG) if writable else 0
    return {
        "ok": writable,
        "upload_dir": _CONFIG.upload_dir,
        "upload_dir_writable": writable,
        "max_size_mb": _CONFIG.max_size_mb,
        "allowed_mimes": sorted(list(_CONFIG.allowed_mimes)),
        "recent_uploads_count": count,
    }
