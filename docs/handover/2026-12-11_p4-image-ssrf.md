# P4: ảnh người dùng và SSRF ảnh (SEC-05, KNW-010)

| Mục | Giá trị |
|---|---|
| Ngày | 2026-12-11 |
| Người thực hiện | Claude (agent) |
| Nhánh / PR | `fix/p4-image-ssrf`, chưa mở PR |

## Thay đổi

- `SecureImageFetcher` không còn phân giải DNS hai lần. `resolve_pinned_target`, `PinnedTarget` và `UnsafeDestinationError` chuyển sang `app/shared/security/pinned_target.py`; `SafePageFetcher` và `SecureImageFetcher` dùng chung một bản. Allowlist Discord CDN giữ nguyên. API mới: `SecureImageFetcher.pin_url`, thay `validate_url_and_resolve_ip`.
- `VISION_ALLOW_ALL_DOMAINS` thành trường của `Settings`; validator production cấm bật. Bỏ `os.getenv("ENVIRONMENT")`.
- `/static/uploads` không còn được mount. Ảnh người dùng phục vụ qua `GET /api/v2/uploads/{đường-dẫn}?expires&sig` (HMAC, TTL `IMAGE_URL_TTL_SECONDS`), dùng lại `ImageUrlSigner` với `domain_tag` riêng (`UPLOAD_DOMAIN_TAG`) nên chữ ký ảnh thực thể không mở được ảnh upload. Logic ở `app/application/uploaded_images.py`.
- `delivery_url` trong `attached_images` (chat v1, community, SSE) được ký ở biên interface (`signed_attachment_manifests`). Bot Discord (`attachmentManifest.js`) chỉ nhận `/api/v2/uploads/...` kèm đúng hai tham số `expires`, `sig`.

## Quyết định

- URL đã lưu (`/static/uploads/...` trong payload Qdrant, `image_memory`) không cần di trú: chúng là khoá lưu trữ, được đổi thành link ký lúc giao. Backend S3/Cloudinary giữ URL công khai của chúng.
- SSE `done` trước đây đưa dataclass qua `json.dumps(default=str)` nên ra chuỗi repr; nay là dict.
- Bỏ ngoại lệ loopback ở môi trường dev: nay muốn tải từ localhost phải qua host công khai.

## Kiểm tra

- Test mới `tests/unit/security/test_image_ssrf_and_signed_uploads.py` (resolver trả IP công khai rồi IP riêng, cờ prod, ký/hết hạn/giả mạo/traversal, route). Test Discord cập nhật bằng `node --test`.

## Việc còn lại

- Link Discord hết hạn sau TTL (mặc định 900 s); Discord tải ngay nên không ảnh hưởng.
- Sau triển khai, nginx/Cloudflare không được còn rule công khai cho `/static/uploads`.
