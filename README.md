# Kuchiba Chisa

<div align="center">
  <img src="assets/chisa_beauty.gif" alt="Kuchiba Chisa" width="360"/>
</div>

Chisa là bạn trò chuyện nhập vai nhân vật **Kuchiba Chisa** (Wuthering Waves): có cảm xúc, có trí nhớ về từng người, và trả lời lore của game có trích dẫn từ Fandom wiki. Chisa chạy trên web và Discord.

Repo gồm backend Python (FastAPI), worker nền, web SPA (React) và bot Discord (Node.js). Đặc tả gốc là **[SRS v2](docs/SRS_Chisa_v2_Advanced_Agentic_RAG.md)**.

<div align="center">
  <img src="assets/dance_chisa.gif" alt="Chisa Dance" height="200"/>
  <img src="assets/Chisa_eat.jpg" alt="Chisa Eat" height="200"/>
  <img src="assets/play_chisa.gif" alt="Play Chisa" height="200"/>
</div>

## Hệ thống làm được gì

- **Hai chế độ trả lời.**
  - **Advanced RAG** (mặc định): một chuỗi bước cố định gồm hiểu câu hỏi, truy hồi lai (dense + BM25), rerank, sửa sai bằng luật, Composer và kiểm chứng claim. Tối đa 2 lời gọi LLM mỗi lượt.
  - **Agentic RAG** (vai trò Chía-con và Admin): vòng lặp lập kế hoạch, gọi công cụ chỉ đọc, ghi bằng chứng vào sổ, rồi Composer viết câu trả lời. Có ngân sách cứng, bulkhead toàn cục, và có thể dừng để hỏi lại người dùng (interrupt/resume).
  - Câu tâm sự hay chào hỏi đi làn `companion` ở cả hai chế độ, không tra cứu.
- **Trả lời có căn cứ.** Composer là thành phần duy nhất viết lời Chisa. Mỗi claim phải trỏ tới một bằng chứng đã truy hồi, claim không có chứng cứ bị loại.
- **Trí nhớ 4 lớp.** Hội thoại ngắn hạn, trí nhớ cốt lõi (luôn có trong prompt), trí nhớ dài hạn có truy hồi, và dữ kiện có thời hạn hiệu lực. Trí nhớ dài hạn bật mặc định cho thành viên, luôn tắt với khách vãng lai. Người dùng xem, sửa, xoá được, và tắt là xoá hết. Có job Reflection hằng tuần, tắt mặc định.
- **Cảm xúc 8 chiều (RESONA).**
- **Kho tri thức từ Fandom wiki.**
  - Pipeline ingestion có version: bronze, silver, gold, vector, rồi qua cổng kiểm tra dữ liệu.
  - Phạm vi gồm Tier A (nhân vật, cốt truyện, khu vực…) và Tier B (NPC, quest, event story, echo, vũ khí…), cộng kho có cấu trúc từ infobox và ảnh thực thể.
- **Phân quyền 4 vai trò.** Khách vãng lai, thành viên, Chía-con (Admin cấp theo ID tài khoản), Admin (bắt buộc MFA). Danh tính Discord chỉ được nhận qua liên kết OAuth của chính người dùng.

## Kiến trúc

![Chisa Drink](assets/chisa_drink.gif)

```
        Web SPA (React 19 + Vite)          Discord bot (discord.js 14)
                  │ web JWT                        │ workload JWT
                  └───────────────┬────────────────┘
                                  ▼
                       FastAPI  /api/v1 (v1, sắp gỡ)  ·  /api/v2
                                  │
        guard → triage ─┬─ companion ──────────────┐
                        ├─ Advanced (luồng cố định) ├─► Composer → kiểm chứng → guard
                        └─ Agentic (LangGraph)  ────┘
                                  │
   PostgreSQL 16 · Qdrant 1.20 · Redis 7 · inference service (embedding e5-small, reranker)
   LLM gateway (mọi lời gọi LLM đi qua đây) · worker nền PostgreSQL (outbox, job bền)
```

- Mã Python theo Clean Architecture: `domain`, `application`, `infrastructure`, `interface`. Quy tắc phụ thuộc giữa các lớp được kiểm bằng import-linter trong CI.
- Quyết định kiến trúc nằm ở [`docs/adr/`](docs/adr/). Kiến trúc mục tiêu nằm ở [`docs/design/target-architecture.md`](docs/design/target-architecture.md).

## Tiến độ (cập nhật 07/12/2026)

| Pha | Nội dung | Trạng thái |
|---|---|---|
| R0, R1 | Nền tảng, ingestion v2, corpus Tier A | Xong |
| R2 | Advanced RAG | Code xong; chưa qua cổng chất lượng |
| R3 | IAM v2, danh tính Discord | Xong |
| R4 | Agentic RAG | Code xong; chưa đo cổng thoát |
| R5 | Trí nhớ đầy đủ, corpus Tier B, ảnh Tier B | Code xong (KNW-009 đang tắt); chưa đo cổng thoát |
| R6 | Gỡ v1, diễn tập rollback | Đang làm: xong tiên quyết P1–P5 và R6-01…R6-04 |

Mặc định v2 đã bật (R6-05a): `CHAT_V2_ENABLED` (API), `VITE_CHAT_V2` (web), `CORE_RAG_CHAT_V2` (bot). Lùi về v1 bằng cách đặt đúng biến của dịch vụ đó là `false`; v2 cần `KNOWLEDGE_CORPUS_VERSION`. Corpus đang dùng trên dev là `2026.12.04-1`.

## Chạy thử

Cần Python 3.11, Node.js và Docker. Mọi thao tác đi qua `make` (GNU make; trên Windows chạy trong Git Bash). `make help` liệt kê đủ các lệnh.

```bash
make install          # cài dependency vào venv và node_modules
make env              # tạo/đồng bộ .env từ .env.example (hiện kế hoạch, hỏi trước khi ghi; ARGS="--generate-secrets" sinh bí mật cục bộ)
make dev-start        # Postgres, Redis, Qdrant + migrate + backend, worker, frontend
make dev-status       # xem trạng thái hạ tầng, migration và ứng dụng
make test             # unit test, không cần Docker
make test-isolated    # toàn bộ cổng kiểm tra trên dịch vụ Docker dùng một lần (giống CI)
make lint             # ruff trên dòng thay đổi, ratchet nợ lint, import-linter
```

Thêm bot Discord khi chạy dev: `make dev-start ARGS="--discord"`. Chi tiết cấu hình xem [`docs/STARTUP_GUIDE.md`](docs/STARTUP_GUIDE.md).

## Tài liệu

Đọc theo thứ tự này:

1. [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md): quy tắc bắt buộc cho người và AI agent (lớp, nội dung được bảo vệ, quy trình Git, clean code).
2. [`docs/knowledge-map.md`](docs/knowledge-map.md): bản đồ toàn hệ thống và những cái bẫy đã gặp.
3. [`docs/SRS_Chisa_v2_Advanced_Agentic_RAG.md`](docs/SRS_Chisa_v2_Advanced_Agentic_RAG.md): nguồn sự thật cho mọi yêu cầu.
4. [`docs/handover/`](docs/handover/README.md): báo cáo bàn giao từng tính năng.

Theo chủ đề:

- Ingestion: [`docs/ingestion/`](docs/ingestion/)
- Đánh giá chất lượng: [`docs/evaluation/`](docs/evaluation/)
- Vận hành:
  - [`docs/DEPLOYMENT_RUNBOOK.md`](docs/DEPLOYMENT_RUNBOOK.md)
  - [`docs/runbooks/`](docs/runbooks/)
  - [`docs/monitoring/`](docs/monitoring/)
- Bảo mật và dữ liệu:
  - [`docs/SECURITY_DEPLOYMENT.md`](docs/SECURITY_DEPLOYMENT.md)
  - [`docs/DATA_GOVERNANCE.md`](docs/DATA_GOVERNANCE.md)
  - [`docs/DATABASE_MIGRATIONS.md`](docs/DATABASE_MIGRATIONS.md)
- API: [`docs/api/openapi.json`](docs/api/openapi.json)

Tài liệu của v1 (pipeline 12 stage, giữ lại để tra cứu cho tới khi gỡ ở R6):

- [`docs/PIPELINE_ARCHITECTURE.md`](docs/PIPELINE_ARCHITECTURE.md)
- [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md)
- [`docs/PHAN_TICH_WORKSPACE_CHI_TIET.md`](docs/PHAN_TICH_WORKSPACE_CHI_TIET.md)
- [`docs/MULTIMODAL_VISION_AND_MEMORY.md`](docs/MULTIMODAL_VISION_AND_MEMORY.md)
- [`docs/HE_THONG_CAM_XUC_8_CHIEU.md`](docs/HE_THONG_CAM_XUC_8_CHIEU.md)
- [`docs/legacy/`](docs/legacy/)

## Đóng góp

- Làm trên nhánh tách từ `HBC`. `freeze/chisa-v1` đã đóng băng.
- Commit theo Conventional Commits bằng tiếng Anh, ghi mã yêu cầu (`Refs: MEM-010`).
- Mỗi thay đổi phải có test. Mỗi tính năng xong phải có báo cáo bàn giao.

Chi tiết xem [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md).

<div align="center">
  <img src="assets/chisa_cat_spin.gif" alt="Spin" width="200"/>
</div>

<br>

<div align="center">
  <img src="assets/chisa_kiss.gif" alt="Chisa Kiss" width="400"/>
  <p><i>Made with ❤️ for Kuchiba Chisa</i></p>
</div>
