"""User-uploaded images are served only through short-lived signed links (SEC-05, KNW-010)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from app.application.entity_images import InvalidImageLinkError, ServedImage
from app.application.security.signed_image_url import ImageUrlSigner

UPLOAD_ROUTE_PREFIX = "/api/v2/uploads"
UPLOAD_MIME = "image/webp"
UPLOAD_SUFFIX = ".webp"


class UploadedImageService:
    def __init__(
        self,
        storage_dir: Path,
        signer: ImageUrlSigner,
        stored_url_prefix: str,
        route_prefix: str,
    ) -> None:
        self._root = storage_dir.resolve()
        self._signer = signer
        self._stored_prefix = urlsplit(stored_url_prefix).path.rstrip("/") + "/"
        self._route_prefix = route_prefix.rstrip("/")

    def signed_url(self, stored_url: str) -> str | None:
        """A fresh signed link for a stored local upload URL, or None when it is not one."""
        path = urlsplit(stored_url).path
        if not path.startswith(self._stored_prefix):
            return None
        relative = path.removeprefix(self._stored_prefix)
        expires, signature = self._signer.sign(relative, original=False)
        return f"{self._route_prefix}/{relative}?expires={expires}&sig={signature}"

    def serve(self, relative_path: str, *, expires: int, signature: str) -> ServedImage:
        if not self._signer.verify(
            relative_path, original=False, expires=expires, signature=signature
        ):
            raise InvalidImageLinkError(relative_path)
        target = (self._root / relative_path).resolve()
        if not target.is_relative_to(self._root) or target.suffix != UPLOAD_SUFFIX:
            raise FileNotFoundError(relative_path)
        return ServedImage(target.read_bytes(), UPLOAD_MIME)
