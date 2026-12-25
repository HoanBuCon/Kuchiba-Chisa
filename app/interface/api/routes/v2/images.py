"""Signed image links: entity images and uploaded files."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import Response

from app.application.dependencies import get_entity_image_service, get_uploaded_image_service
from app.application.entity_images import EntityImageService, InvalidImageLinkError
from app.application.uploaded_images import UploadedImageService
from app.interface.api.dependencies.feature_flags import require_chat_v2
from app.interface.api.routes.v2.common import TAG, thread_not_found

router = APIRouter(tags=[TAG])
SHA256_PATTERN = r"^[0-9a-f]{64}$"


@router.get("/images/{sha256}", dependencies=[Depends(require_chat_v2)])
async def get_entity_image(
    sha256: Annotated[str, Path(pattern=SHA256_PATTERN)],
    expires: int,
    sig: str,
    service: Annotated[EntityImageService, Depends(get_entity_image_service)],
    original: bool = False,
) -> Response:
    """Authorised by the signature alone, because an img tag cannot send a bearer token."""
    try:
        served = await asyncio.to_thread(
            service.serve, sha256, original=original, expires=expires, signature=sig
        )
    except InvalidImageLinkError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired image link") from None
    except FileNotFoundError:
        raise thread_not_found() from None
    headers = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}
    return Response(served.content, media_type=served.mime, headers=headers)


@router.get("/uploads/{relative_path:path}", dependencies=[Depends(require_chat_v2)])
async def get_uploaded_image(
    relative_path: str,
    expires: int,
    sig: str,
    service: Annotated[UploadedImageService, Depends(get_uploaded_image_service)],
) -> Response:
    """Authorised by the signature alone; the old public /static/uploads mount is gone."""
    try:
        served = await asyncio.to_thread(
            service.serve, relative_path, expires=expires, signature=sig
        )
    except InvalidImageLinkError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid or expired image link") from None
    except (FileNotFoundError, IsADirectoryError):
        raise thread_not_found() from None
    headers = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}
    return Response(served.content, media_type=served.mime, headers=headers)
