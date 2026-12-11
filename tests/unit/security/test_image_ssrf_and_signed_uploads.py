"""SEC-05 / KNW-010: pinned image fetches, prod-safe vision flags, signed upload links."""

from __future__ import annotations

import httpx
import pytest

from app.application.entity_images import InvalidImageLinkError
from app.application.security.signed_image_url import UPLOAD_DOMAIN_TAG, ImageUrlSigner
from app.application.uploaded_images import UploadedImageService
from app.config.settings import Settings, settings
from app.domain.services.attachment_manifest import AttachmentManifest
from app.interface.api.schemas.attachments import signed_attachment_manifests
from app.shared.security.network_destinations import NetworkDestinationError, is_forbidden_ip
from app.shared.security.vision_security import SecureImageFetcher, SSRFViolationError

PUBLIC_IP = "93.184.216.34"
CDN_URL = "https://cdn.discordapp.com/attachments/1/2/pic.png"
IMAGE_ID = "a" * 32
SECRET = "s" * 40


class RebindingResolver:
    """Public on the first lookup, private afterwards: what a rebinding DNS server does."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls += 1
        address = PUBLIC_IP if self.calls == 1 else "10.0.0.7"
        if is_forbidden_ip(address):
            raise NetworkDestinationError("network destination is not public")
        return (address,)


@pytest.mark.asyncio
async def test_fetch_connects_to_the_pinned_public_address_once() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"img")

    resolver = RebindingResolver()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        body = await SecureImageFetcher.fetch_image(CDN_URL, http_client=client, resolver=resolver)

    assert body == b"img"
    assert resolver.calls == 1
    assert seen[0].url.host == PUBLIC_IP
    assert seen[0].headers["host"] == "cdn.discordapp.com"
    assert seen[0].extensions["sni_hostname"] == "cdn.discordapp.com"


@pytest.mark.asyncio
async def test_private_resolution_is_refused() -> None:
    async def private(hostname: str, port: int) -> tuple[str, ...]:
        raise NetworkDestinationError("network destination is not public")

    with pytest.raises(SSRFViolationError):
        await SecureImageFetcher.pin_url(CDN_URL, private)


@pytest.mark.asyncio
async def test_domain_outside_the_discord_allowlist_is_refused() -> None:
    with pytest.raises(SSRFViolationError, match="not authorized"):
        await SecureImageFetcher.pin_url("https://evil.example.test/x.png")


@pytest.mark.asyncio
async def test_allow_all_flag_still_blocks_private_literals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "VISION_ALLOW_ALL_DOMAINS", True)
    with pytest.raises(SSRFViolationError):
        await SecureImageFetcher.pin_url("http://169.254.169.254/latest/meta-data")


def test_production_forbids_allow_all_image_domains() -> None:
    values = settings.model_dump() | {"APP_ENV": "production", "VISION_ALLOW_ALL_DOMAINS": True}
    with pytest.raises(ValueError, match="VISION_ALLOW_ALL_DOMAINS"):
        Settings(**values)


def make_service(tmp_path, clock=lambda: 1_000.0) -> UploadedImageService:
    signer = ImageUrlSigner(SECRET, 900, clock, domain_tag=UPLOAD_DOMAIN_TAG)
    return UploadedImageService(tmp_path, signer, "/static/uploads", "/api/v2/uploads")


def _query(url: str) -> tuple[str, int, str]:
    path, query = url.split("?")
    params = dict(part.split("=") for part in query.split("&"))
    return path.removeprefix("/api/v2/uploads/"), int(params["expires"]), params["sig"]


def test_stored_static_url_becomes_an_expiring_signed_link(tmp_path) -> None:
    (tmp_path / "2026" / "09").mkdir(parents=True)
    (tmp_path / "2026" / "09" / f"{IMAGE_ID}.webp").write_bytes(b"webp")
    service = make_service(tmp_path)

    url = service.signed_url(f"/static/uploads/2026/09/{IMAGE_ID}.webp")

    assert url is not None and url.startswith(f"/api/v2/uploads/2026/09/{IMAGE_ID}.webp?expires=")
    relative, expires, signature = _query(url)
    assert service.serve(relative, expires=expires, signature=signature).content == b"webp"


def test_expired_or_forged_links_are_rejected(tmp_path) -> None:
    now = [1_000.0]
    service = make_service(tmp_path, clock=lambda: now[0])
    url = service.signed_url(f"/static/uploads/{IMAGE_ID}.webp")
    assert url is not None
    relative, expires, signature = _query(url)

    with pytest.raises(InvalidImageLinkError):
        service.serve(relative, expires=expires, signature="0" * 64)
    now[0] = expires + 1
    with pytest.raises(InvalidImageLinkError):
        service.serve(relative, expires=expires, signature=signature)


def test_entity_image_signatures_do_not_unlock_uploads(tmp_path) -> None:
    entity_signer = ImageUrlSigner(SECRET, 900, lambda: 1_000.0)
    expires, signature = entity_signer.sign("x.webp", original=False)

    with pytest.raises(InvalidImageLinkError):
        make_service(tmp_path).serve("x.webp", expires=expires, signature=signature)


def test_signed_traversal_cannot_leave_the_upload_directory(tmp_path) -> None:
    secret_file = tmp_path.parent / "secret.webp"
    secret_file.write_bytes(b"secret")
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    service = make_service(uploads)
    signer = ImageUrlSigner(SECRET, 900, lambda: 1_000.0, domain_tag=UPLOAD_DOMAIN_TAG)
    expires, signature = signer.sign("../secret.webp", original=False)

    with pytest.raises(FileNotFoundError):
        service.serve("../secret.webp", expires=expires, signature=signature)


def test_non_upload_urls_are_not_signed(tmp_path) -> None:
    service = make_service(tmp_path)
    remote = "https://res.cloudinary.com/x/image/upload/chisa_vision/a.webp"

    assert service.signed_url(remote) is None
    out = signed_attachment_manifests([AttachmentManifest(IMAGE_ID, remote)], service)
    assert out[0].delivery_url == remote


def test_manifests_leave_the_api_with_signed_links(tmp_path) -> None:
    service = make_service(tmp_path)
    stored = AttachmentManifest(IMAGE_ID, f"/static/uploads/2026/09/{IMAGE_ID}.webp")

    out = signed_attachment_manifests([stored], service)

    assert out[0].delivery_url.startswith(f"/api/v2/uploads/2026/09/{IMAGE_ID}.webp?expires=")
    assert "/static/uploads" not in out[0].delivery_url


def test_public_static_uploads_mount_is_gone() -> None:
    from app.main import create_app

    paths = [getattr(route, "path", "") for route in create_app().routes]
    assert "/static/uploads" not in paths


@pytest.fixture
def upload_client(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.application.dependencies import get_uploaded_image_service
    from app.interface.api.routes import chat_v2

    (tmp_path / "2026").mkdir()
    (tmp_path / "2026" / f"{IMAGE_ID}.webp").write_bytes(b"webp")
    monkeypatch.setattr(chat_v2.settings, "CHAT_V2_ENABLED", True)
    service = UploadedImageService(
        tmp_path,
        ImageUrlSigner(SECRET, 900, domain_tag=UPLOAD_DOMAIN_TAG),
        "/static/uploads",
        "/api/v2/uploads",
    )
    app = FastAPI()
    app.include_router(chat_v2.router, prefix="/api/v2")
    app.dependency_overrides[get_uploaded_image_service] = lambda: service
    return TestClient(app), service


def test_upload_route_serves_signed_links_and_refuses_the_rest(upload_client) -> None:
    client, service = upload_client
    url = service.signed_url(f"/static/uploads/2026/{IMAGE_ID}.webp")
    assert url is not None

    ok = client.get(url)
    assert ok.status_code == 200 and ok.content == b"webp"
    assert ok.headers["content-type"] == "image/webp"
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403
    assert client.get(f"/api/v2/uploads/2026/{IMAGE_ID}.webp").status_code == 422
