# Báo cáo bàn giao

Mỗi tính năng hoàn thành có một báo cáo ngắn, nằm trong cùng PR với tính năng đó. Viết cô đọng; mục nào không có nội dung thì bỏ.

## Đặt tên

```text
<YYYY-MM-DD>_<lát-cắt>_<ten-ngan-khong-dau>.md
```

Ví dụ: `2026-11-04_r2-s7_triage-lan-companion.md`.

## Nội dung

Bảng đầu file gồm ngày, người thực hiện, nhánh và PR, rồi đến các mục:

1. **Thay đổi:** phần vừa làm và cách dùng.
2. **Quyết định:** quy ước mới hoặc đánh đổi cần biết.
3. **Sự cố:** lỗi đã gặp và cách xử lý.
4. **Kiểm tra:** kết quả thực tế, tách test với lần chạy thật.
5. **Chưa kiểm tra.**
6. **Việc còn lại.**

Ghi đúng trạng thái PR, kể cả khi chưa merge. Không ghi secret hay dữ liệu người dùng thật.

## Danh sách

| Ngày | Lát cắt | Chủ đề |
|---|---|---|
| 2026-12-26 | Web | [Sự kiện hoàn tất lượt mang `mood_valence` (CH-001, EMO-001)](2026-12-26_turn-event-mood-valence.md) |
| 2026-12-25 | Đánh giá | [Cổng golden, trí nhớ, E9 fail closed và mã thoát (QUAL-008, KNW-009, GRD-006)](2026-12-25_eval_cong-fail-closed.md) |
| 2026-12-25 | Refactor | [Tổng kết refactor: release v2.0.0 và 3 đợt theo khảo sát (STD-PY-011, STD-PY-013)](2026-12-25_refactor_tong-ket-refactor.md) |
| 2026-12-25 | Refactor | [Khảo sát lần 2: evals, ingestion, Alembic, auth, PII; việc còn lại và đề xuất (SEC-DATA-002, ING-008)](2026-12-25_refactor_khao-sat-lan-2.md) |
| 2026-12-11 | Đánh giá | [Harness đo cổng R4 Agentic: QUAL-007, COST-002, AGT-008 (bộ agentic-v1, `python -m evals agentic`)](2026-12-11_eval-agentic-harness.md) |
| 2026-12-11 | Đánh giá | [Bộ đo QUAL-008 (trí nhớ nhiều phiên) và E9 (entity linking có/không Hán-Việt) (QUAL-008, KNW-009)](2026-12-11_eval-memory-e9.md) |
| 2026-12-11 | Đánh giá | [Bộ B: checkpoint "đã hồi phục" thay cho danh sách họ, một định nghĩa với chỉ số hồi phục (EMO-002, ADR-0010)](2026-12-11_emotion-eval-recovered.md) |
| 2026-12-11 | Bàn giao | [Bàn giao phiên 11/12: đã merge, nhánh dở, việc chờ duyệt, nợ mới](2026-12-11_session-handover.md) |
| 2026-12-11 | RESONA | [Gán nhãn trước khi trả lời: prompt thấy tác động của chính tin nhắn (EMO-002, EMO-009, PERF-002)](2026-12-11_resona-appraise-first.md) |
| 2026-12-11 | Đánh giá | [Bộ B: kỳ vọng hai tầng, họ đồng cảm, kỳ vọng trêu ở T1 (EMO-002, ADR-0010)](2026-12-11_emotion-eval-expectations.md) |
| 2026-12-11 | R6 | [Tắt v1, bật mọi cờ v2 mặc định (R6-05a, ADR-0010, ADV-*)](2026-12-11_flags-v2-default.md) |
| 2026-12-11 | Triển khai | [Siết CI (quyền token, ghim SHA, npm audit) và Docker (cap_drop, collector non-root) (STD-SEC-006, MON-006)](2026-12-11_p3-ci-docker-hardening.md) |
| 2026-12-11 | Bảo mật | [P4: ảnh người dùng qua link ký, SSRF ảnh ghim IP (SEC-05, KNW-010)](2026-12-11_p4-image-ssrf.md) |
| 2026-12-11 | SEC | [P0 ranh giới tin cậy: workload không chạm tài khoản web trên v2, SSE hoàn quota, token workload ngắn hạn (IAM-009, REL-007)](2026-12-11_p0-trust-boundary.md) |
| 2026-12-11 | Persona | [Mô tả năng lực phân tích không trích dẫn từ ngữ của nó (CON-001, STD-AI-003)](2026-12-11_persona-ability-words.md) |
| 2026-12-10 | RESONA | [Gọi gán nhãn `user_act` riêng, không persona, sau cờ `RESONA_V3_SEPARATE_LABELLER` (EMO-002, STD-AI-001, MON-013)](2026-12-10_resona-separate-labeller.md) |
| 2026-12-10 | Web | [Định tuyến web của Advanced: hoãn tìm kiếm khi chỉ "có thể" cần, timeout kiên nhẫn (ADV-003, ADV-013)](2026-12-10_web-routing.md) |
| 2026-12-09 | RESONA | [P0: đồng hồ tiêm được, property test, hồi quy quỹ đạo, decay khi đọc (EMO-001, EMO-009)](2026-12-09_resona-p0-core.md) |
| 2026-12-09 | RESONA | [Nền tảng RESONA v2: cột quan hệ, counter nhãn, số hữu hạn, SRS 2.7.0 (EMO-001/002/008/009, PER-006)](2026-12-09_resona-foundations.md) |
| 2026-12-09 | RESONA | [P2.2/P2.3: quan hệ theo hành vi, vắng mặt theo đỉnh, mood và vùng trễ chỉ thị (EMO-001, EMO-008)](2026-12-09_resona-p2-relationship.md) |
| 2026-12-09 | RESONA | [Sửa ambient guild và pha trộn cộng lệch (EMO-006)](2026-12-09_resona-ambient-blend.md) |
| 2026-12-09 | RESONA | [P3.2: thẩm định `user_act`/`strength` thành delta cảm xúc (EMO-001, EMO-002)](2026-12-09_resona-p3-appraisal.md) |
| 2026-12-09 | RESONA | [Chỉ thị quan hệ mới và ranh giới thân mật K0-K3](2026-12-09_resona-p4-boundaries.md) |
| 2026-12-09 | RESONA | [P3.1: lượt chat hỏi `user_act`/`strength` sau cờ `RESONA_V3_APPRAISAL` (EMO-002, PER-006)](2026-12-09_resona-p31-user-act.md) |
| 2026-12-08 | Triển khai | [Cloudflare edge: IP thật, heartbeat SSE, Tunnel tùy chọn](2026-12-08_cloudflare-edge.md) |
| 2026-12-08 | Web | [Cloudflare Turnstile chống bot (IAM-004, IAM-007)](2026-12-08_turnstile.md) |
| 2026-12-08 | Công cụ | [`make env`: đồng bộ và sắp xếp file .env (STD-SEC-002)](2026-12-08_make-env.md) |
| 2026-12-08 | Đánh giá | [Golden v2.7: giả thuyết, đối chứng canon, Tier B, thời sự, chấm trích dẫn v2 (GRD-006, ADV-013)](2026-12-08_golden-v2.7.md) |
| 2026-12-08 | Web | [Chính sách web cho lore: loại giả thuyết, nguồn cộng đồng (ADV-013, KNW-008)](2026-12-08_lore-web-policy.md) |
| 2026-12-08 | Trích dẫn | [Trích dẫn v2: phần backend (GRD-001, GRD-005, ADV-013)](2026-12-08_citations-v2-backend.md) |
| 2026-12-08 | Trích dẫn | [Sự kiện bước tiến trình của lượt Advanced (CH-001, MON-013)](2026-12-08_advanced-step-events.md) |
| 2026-12-08 | Trích dẫn | [Giao diện trích dẫn v2 trên web và Discord (GRD-005, ADV-013)](2026-12-08_citations-v2-ui.md) |
| 2026-12-07 | Trace | [Trace vòng lặp Agentic: invoke_agent, node, công cụ (MON-010)](2026-12-07_tracing_agentic.md) |
| 2026-12-07 | R6 | [Lật mặc định v2 (R6-05a, CH-001, REL-001)](2026-12-07_r6_05a-lat-co-v2.md) |
| 2026-12-07 | Nợ kỹ thuật | [Tóm tắt community không cần đồng ý trí nhớ, checkpoint giữ tham số công cụ](2026-12-07_no-ky-thuat_community-checkpoint.md) |
| 2026-12-07 | R6 | [Gỡ ingestion legacy (R6-09, ING-010)](2026-12-07_r6_09-go-ingestion-legacy.md) |
| 2026-12-07 | R6 | [Tham chiếu reply là ngữ cảnh tạm, không lưu (CH-001, SEC-DATA-002)](2026-12-07_r6_tham-chieu-reply-tam-thoi.md) |
| 2026-12-07 | Tổng hợp | [Trạng thái sau đợt R6 1 và 2, việc còn lại](2026-12-07_handover-tong-hop.md) |
| 2026-12-07 | R6 | [Tách v2 khỏi v1 (R6-03)](2026-12-07_r6_03-tach-v2-khoi-v1.md) |
| 2026-12-07 | SEC | [Xoá dữ liệu vãng lai quá 30 ngày (SEC-DATA-003)](2026-12-07_sec-data-003_xoa-du-lieu-khach.md) |
| 2026-12-07 | R6 | [Ảnh đính kèm và ephemeral reference trên chat v2 (CH-001)](2026-12-07_r6_p1-anh-v2.md) |
| 2026-12-07 | Tracing | [Lan truyền trace giữa bot, Core và job nền (MON-015, MON-016)](2026-12-07_tracing_lan-truyen.md) |
| 2026-12-07 | R6 | [Gỡ visualizer và pipeline_tracker (MON-060)](2026-12-07_r6_04-go-visualizer.md) |
| 2026-12-07 | R6 | [Kênh community qua chat v2 (CONV-005)](2026-12-07_r6_p2-community-v2.md) |
| 2026-12-07 | R6 | [P3-P5 đồng bộ v2 để bỏ v1](2026-12-07_r6_p3-p5-dong-bo-v2.md) |
| 2026-12-07 | R6 | [`/clear` quản trị guild trên v2](2026-12-07_r6_clear-guild-v2.md) |
| 2026-12-07 | R5 | [Alias Hán-Việt cho entity linking (KNW-009)](2026-12-07_r5_knw-009-alias-han-viet.md) |
| 2026-12-04 | R5 | [Reflection hằng tuần của trí nhớ (MEM-010)](2026-12-04_r5_reflection-tri-nho.md) |
| 2026-12-03 | R5 | [Cài đặt trí nhớ dài hạn trên web (MEM-008)](2026-12-03_r5_cai-dat-tri-nho-web.md) |
| 2026-12-03 | R5 | [API xem, sửa, xoá trí nhớ và dữ kiện (MEM-008, MEM-007)](2026-12-03_r5_api-quan-ly-tri-nho.md) |
| 2026-12-03 | R5 | [Nền tảng trí nhớ: văn bản ở Postgres và dữ kiện có thời hạn (MEM-011, MEM-004)](2026-12-03_r5_nen-tang-tri-nho.md) |
| 2026-12-03 | R5 | [Chuẩn bị mã và cấu hình để bật Tier B (CAP-004, ING-019, KNW-010)](2026-12-03_r5_chuan-bi-tier-b.md) |
| 2026-12-03 | R4 | [Reranker dự phòng local (RERANKER_FALLBACK)](2026-12-03_r4_rerank-fallback-local.md) |
| 2026-12-03 | R4 | [Interrupt và resume của làn Agentic (AGT-008)](2026-12-03_r4_interrupt-resume.md) |
| 2026-12-03 | R4 | [Công cụ trí nhớ và mở rộng ngữ cảnh cho làn Agentic](2026-12-03_r4_cong-cu-tri-nho-va-ngu-canh.md) |
| 2026-12-03 | R4 | [Công cụ web_search cho làn Agentic](2026-12-03_r4_web-search.md) |
| 2026-12-01 | R4 | [Registry công cụ và sổ bằng chứng cho làn Agentic](2026-12-01_r4_tool-registry.md) |
| 2026-11-04 | R2 S7 | [Triage, làn companion và đánh giá qua API v2](2026-11-04_r2-s7_triage-lan-companion.md) |
| 2026-11-04 | R2 S7 | [Web chạy trên API v2 và hoàn thiện API v2](2026-11-04_r2-s7_web-chat-v2.md) |
| 2026-11-04 | R2 S7 | [Gộp khung trích dẫn và giám sát route v2](2026-11-04_r2-s7_khung-trich-dan-giam-sat-v2.md) |
| 2026-11-04 | R2 S7 | [Abstain khi hỏi chapter chưa có](2026-11-04_r2-s7_abstain-chapter-chua-co.md) |
| 2026-11-04 | R2 S7 | [Chấm độ có căn cứ, trích dẫn và ghi chú "anh"](2026-11-04_r2-s7_cham-can-cu-va-ghi-chu-anh.md) |
| 2026-11-04 | R2 S7 | [Khôi phục trường infobox bị mất do link interwiki](2026-11-04_r2-s7_sua-truong-interwiki-infobox.md) |
| 2026-11-04 | R2 S7 | [Báo riêng lỗi hết tiền của LLM](2026-11-04_r2-s7_bao-loi-het-tien-llm.md) |
| 2026-11-04 | R2 S7 | [Discord nhắn thường qua API v2](2026-11-04_r2-s7_discord-chat-v2.md) |
| 2026-11-04 | R2 S7 | [Persona v2 (bản nháp)](2026-11-04_r2-s7_persona-v2.md) |
| 2026-11-14 | R2 S7 | [Guard đầu ra cho ranh giới an toàn](2026-11-14_r2-s7_guard-ranh-gioi-an-toan.md) |
| 2026-11-14 | R2 S7 | [Đo persona v2 và golden trên corpus mới](2026-11-14_r2-s7_do-persona-v2-va-corpus-moi.md) |
| 2026-11-14 | R2 S7 | [Tập giữ lại cho bộ đánh giá](2026-11-14_r2-s7_tap-giu-lai-danh-gia.md) |
| 2026-11-15 | R2 S7 | [Đường lưu của lượt chat v2](2026-11-15_r2-s7_duong-luu-luot-chat.md) |
| 2026-11-15 | R2 S7 | [Hoàn quota khi client ngắt kết nối](2026-11-15_r2-s7_hoan-quota-khi-ngat-ket-noi.md) |
| 2026-11-15 | R2 S7 | [Job trích xuất trí nhớ cho v2](2026-11-15_r2-s7_job-tri-nho-v2.md) |
| 2026-11-15 | R2 S7 | [Sửa triage cho câu khen, câu chê và "tiếng Anh"](2026-11-15_r2-s7_sua-triage-cau-noi.md) |
| 2026-11-15 | R2 S7 | [Bước hiểu câu hỏi (ADV-003)](2026-11-15_r2-s7_buoc-hieu-cau-hoi.md) |
| 2026-11-15 | R2 S7 | [Báo lỗi hết tiền cho các adapter LLM còn lại](2026-11-15_r2-s7_bao-loi-het-tien-cac-adapter.md) |
| 2026-11-15 | Tổng hợp | [Handover tổng hợp: lỗi, đánh giá thất bại và trạng thái](2026-11-15_handover-tong-hop.md) |
| 2026-11-15 | R2 S7 | [Nhãn trường infobox trong trích dẫn](2026-11-15_r2-s7_nhan-truong-infobox-trong-trich-dan.md) |
| 2026-11-15 | R2 S7 | [Job hợp nhất core memory (MEM-005)](2026-11-15_r2-s7_hop-nhat-core-memory.md) |
| 2026-11-15 | R2 S7 | [Cửa sổ cắt theo token và summary cuộn](2026-11-15_r2-s7_cua-so-token-va-summary.md) |
| 2026-11-15 | R2 S7 | [Claim hai ngôn ngữ và lời dẫn theo giọng Chisa](2026-11-15_r2-s7_claim-song-ngu.md) |
| 2026-11-15 | R2 S7 | [Tải ngữ cảnh song song và chi phí từng lượt](2026-11-15_r2-s7_tien-to-prompt-va-chi-phi.md) |
| 2026-11-15 | R2 S7 | [Metric của bước hiểu câu hỏi (ADV-003)](2026-11-15_r2-s7_metric-hieu-cau-hoi.md) |
| 2026-11-15 | R2 S7 | [Đo gộp sau các PR ngày 15/11](2026-11-15_r2-s7_do-gop-sau-cac-pr.md) |
| 2026-11-15 | R2 S7 | [Phạm vi QUAL-004 và 20 ca out_of_scope mới](2026-11-15_r2-s7_pham-vi-qual004.md) |
| 2026-11-17 | R3 | [Giao diện danh tính, thông báo hạ chế độ và ảnh thực thể (web)](2026-11-17_r3_giao-dien-danh-tinh.md) |
| 2026-11-17 | R3 | [Mật khẩu Argon2id, rehash dần từ bcrypt (IAM-011)](2026-11-17_r3_argon2id.md) |
| 2026-11-17 | R3 | [Lõi RBAC phía máy chủ](2026-11-17_r3_rbac-core.md) |
| 2026-11-17 | R3 | [Cấp và thu hồi Chía-con](2026-11-17_r3_cap-thu-hoi-chia-con.md) |
| 2026-11-17 | R3 | [MFA TOTP cho Admin, step-up và CLI Admin](2026-11-17_r3_admin-mfa.md) |
| 2026-11-17 | R3 | [Đăng nhập, liên kết Discord và giải danh tính bot](2026-11-17_r3_discord-oauth.md) |
| 2026-11-17 | R3 | [Audit chỉ ghi thêm cho thay đổi vai trò](2026-11-17_r3_audit-chi-ghi-them.md) |
| 2026-12-01 | R3 | [Phiên Admin tách biệt khỏi phiên chat](2026-12-01_r3_phien-admin.md) |
| 2026-12-01 | R3 | [Admin Console tối thiểu (web)](2026-12-01_r3_admin-console.md) |
| 2026-12-01 | R2 S7 | [Reranker hết tiền: phân loại billing và chốt chặn trước lượt đo](2026-12-01_r2-s7_rerank-het-tien.md) |
| 2026-12-01 | R3 | [Đọc, xác minh và xuất audit (SEC-ADM-007)](2026-12-01_r3_doc-xuat-audit.md) |
| 2026-12-01 | R4 | [Vòng lặp Agentic trên LangGraph](2026-12-01_r4_agentic-runtime.md) |
| 2026-12-03 | R5 | [Ghi trí nhớ: dữ kiện có cấu trúc và lệnh nhớ giúp (MEM-004/005/006)](2026-12-03_r5_ghi-tri-nho.md) |
| 2026-12-03 | R4 | [Lệnh /mode và trần chế độ theo kênh (MODE-009)](2026-12-03_r4_lenh-mode-discord.md) |
| 2026-12-03 | R4 | [Trần chi phí, sự kiện tiến trình, bulkhead và metric Agentic](2026-12-03_r4_ngan-sach-tien-trinh-bulkhead.md) |
| 2026-12-03 | R5 | [Trí nhớ bật mặc định cho thành viên (MEM-001, MEM-007, MEM-008)](2026-12-03_r5_tri-nho-mac-dinh-bat.md) |
| 2026-12-03 | R4 | [Bulkhead toàn cục và lấy checkpoint nguyên tử (AGT-012, AGT-008)](2026-12-03_r4_bulkhead-toan-cuc.md) |
| 2026-12-01 | R3 | [Lệnh /link và /whoami của bot Discord (IAM-006, IAM-009)](2026-12-01_r3_discord-link.md) |
| 2026-12-01 | R3 | [Danh tính chat của bot Discord (IAM-009, CONV-001)](2026-12-01_r3_danh-tinh-chat-discord.md) |
| 2026-12-03 | R5 | [Lệnh /memory của bot Discord (MEM-008, MEM-009)](2026-12-03_r5_lenh-memory-discord.md) |
| 2026-11-17 | R2 S7 | [Ảnh thực thể qua URL ký của server (KNW-010)](2026-11-17_r2-s7_anh-thuc-the.md) |
| 2026-11-16 | R2 S7 | [Độ tin cậy của phép đo: 429 reranker và ca out_of_scope](2026-11-16_r2-s7_do-tin-cay-cua-phep-do.md) |
| 2026-12-08 | Tracing 2B | [Span cho lượt Advanced (chat.turn, ai.step)](2026-12-08_tracing_advanced.md) |
| 2026-12-08 | Adv v2.1 S1+S2 | [Truy vấn con và truy hồi song song (ADV-001, ADV-003, ADV-005)](2026-12-08_adv-v2.1_s1-s2-truy-van-con.md) |
| 2026-12-08 | Adv v2.1 S3 | [Context Packer (ADV-006, ADV-011)](2026-12-08_adv-v2.1_s3-context-packer.md) |
| 2026-12-08 | Adv v2.1 S6 | [Ngân sách lời gọi và SLO (ADV-009, SLO-ADV, SLO-ADV-EXT)](2026-12-08_adv-v2.1_s6-ngan-sach-slo.md) |
| 2026-12-08 | Adv v2.1 S4 | [Sửa sai hai tầng và Tinh chỉnh (ADV-007, ADV-012)](2026-12-08_adv-v2.1_s4-sua-sai-hai-tang.md) |
| 2026-12-08 | Adv v2.1 S5 | [Web trong Advanced (ADV-013, KNW-008)](2026-12-08_adv-v2.1_s5-web.md) |
| 2026-12-08 | Adv v2.1 đo | [Đo reranker local và ablation S1–S4](2026-12-08_adv-v2.1_do-ablation.md) |
| 2026-12-08 | R3 | [Giao diện OAuth và chuyển thread vãng lai (IAM-005, IAM-006, IAM-008)](2026-12-08_oauth-ui-iam008.md) |
| 2026-12-08 | Composer | [Composer lore tự nhiên: trả lời từ kho và web, `[n]` do server đánh số lại (GRD-001…003, GRD-006, ADV-013)](2026-12-08_natural-composer.md) |
| 2026-12-08 | Lore routing | [Định tuyến lore, giả thuyết, tin tức và trang item/location (ADV-002, ADV-003, ADV-013, KNW-001)](2026-12-08_lore-routing-tierb.md) |
| 2026-12-09 | Độ tin cậy | [Lượt chat chạy tiếp khi inference đứt kết nối (REL-005)](2026-12-09_inference-degrade.md) |
| 2026-12-09 | Discord | [`/clear` toàn guild chạy thành job nền (IAM-009, REL-004)](2026-12-09_guild-clear-job.md) |
| 2026-12-09 | Tracing | [Span Agentic nằm trọn dưới `chat.turn` (ADR-0007)](2026-12-09_tracing-agent-nesting.md) |
| 2026-12-09 | Deploy | [Email ACME tuỳ chọn ở chế độ Tunnel](2026-12-09_caddy-acme-tunnel.md) |
| 2026-12-09 | Deploy | [Lệnh làm mới dải IP Cloudflare](2026-12-09_cloudflare-ips-refresh.md) |
| 2026-12-09 | Đánh giá | [Bộ đánh giá cảm xúc RESONA v2: nhãn hành vi và 36 kịch bản (E1, E2)](2026-12-09_resona-eval-suites.md) |
| 2026-12-10 | LLM | [Breaker không mở vì lỗi nội dung; trả lời rỗng thành lượt hoàn tất (REL-001)](2026-12-10_llm-empty-reply-breaker.md) |
| 2026-12-11 | LLM | [Lịch sử phát lại theo JSON của builder, hết trả lời rỗng từ lượt hai (EMO-002, ADV-013)](2026-12-11_history-reply-stub.md) |
| 2026-12-11 | Cảm xúc | [Ghi chú không khí phòng phản ánh được tâm trạng phòng (EMO-006, CONV-005)](2026-12-11_resona-ambient-reflection.md) |
| 2026-12-11 | Cảm xúc | [Tư thế theo nguyên nhân và phiên gặp lại (EMO-002, EMO-009, ADR-0010)](2026-12-11_resona-posture.md) |
| 2026-12-11 | Log | [Danh sách cho phép khi che nhật ký, bỏ str(e), tắt pipeline logs OTEL (MON-013, STD-SEC-002)](2026-12-11_p1-log-hygiene.md) |
| 2026-12-11 | Bảo mật | [Bot Discord tối thiểu quyền: role `chisa_bot`, TLS, bỏ nội dung tin nhắn (SEC-DATA-003, ADR-0006, MEM-007)](2026-12-11_p2-discord-least-privilege.md) |
