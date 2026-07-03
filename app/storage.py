import uuid
from pathlib import PurePosixPath

import httpx
from fastapi import HTTPException, UploadFile, status

from app.config import settings

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


async def upload_product_image(file: UploadFile) -> str:
    """
    Upload an image to the Supabase Storage bucket and return its public URL.
    The bucket must be set to public in the Supabase dashboard.
    """
    if not settings.storage_enabled:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Image storage is not configured (set SUPABASE_URL and SUPABASE_SERVICE_KEY/SUPABASE_API_KEY).",
        )

    ext = ALLOWED_CONTENT_TYPES.get(file.content_type or "")
    if ext is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unsupported image type: {file.content_type}. Allowed: JPEG, PNG, WEBP, GIF.",
        )

    contents = await file.read()
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image exceeds 5 MB.")

    object_name = f"{uuid.uuid4().hex}{ext}"
    bucket = settings.supabase_bucket
    upload_url = (
        f"{settings.supabase_url}/storage/v1/object/{bucket}/{object_name}"
    )

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            upload_url,
            content=contents,
            headers={
                # Both headers so legacy service_role JWTs and new sb_secret_ keys work.
                "Authorization": f"Bearer {settings.supabase_key}",
                "apikey": settings.supabase_key,
                "Content-Type": file.content_type,
                "x-upsert": "true",
            },
        )
    if resp.status_code not in (200, 201):
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Storage upload failed ({resp.status_code}): {resp.text}",
        )

    return public_url(object_name)


def public_url(object_name: str) -> str:
    object_name = PurePosixPath(object_name).name
    return (
        f"{settings.supabase_url}/storage/v1/object/public/"
        f"{settings.supabase_bucket}/{object_name}"
    )
