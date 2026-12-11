"""Public contract for server-approved attachment delivery manifests."""

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from app.application.uploaded_images import UploadedImageService
from app.domain.services.attachment_manifest import AttachmentManifest


class AttachmentManifestOut(BaseModel):
    """An opaque evidence identifier plus a server-issued delivery URL."""

    model_config = ConfigDict(extra="forbid")

    attachment_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    delivery_url: str = Field(min_length=1, max_length=2_048)


def signed_attachment_manifests(
    manifests: Iterable[AttachmentManifest], service: UploadedImageService
) -> list[AttachmentManifestOut]:
    """Local uploads leave the server only as expiring signed links; remote ones pass through."""
    return [
        AttachmentManifestOut(
            attachment_id=manifest.attachment_id,
            delivery_url=service.signed_url(manifest.delivery_url) or manifest.delivery_url,
        )
        for manifest in manifests
    ]
