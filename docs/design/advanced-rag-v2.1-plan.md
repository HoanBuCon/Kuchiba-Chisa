# Kế hoạch Advanced RAG v2.1

Theo [ADR-0008](../adr/0008-advanced-rag-v2-1.md) và SRS v2.4.0 (ADV-001, ADV-003, ADV-007, ADV-009, ADV-011…013, KNW-008). Bắt đầu sau khi PR tracing (ADR-0007) đã merge, để mọi lát cắt có span `ai.step` riêng.

## Luồng đích

```
prepare (PII, InjectionGuard, ảnh → +1 vision, reference, hội thoại, trí nhớ)
  → LLM#1 Plan: làn, câu hỏi độc lập, 1–3 truy vấn con, bộ lọc, loại câu hỏi, nhu cầu web
  → truy hồi song song: corpus theo từng truy vấn con | web đầu cơ (nếu cho phép)
  → rerank, gộp
  → sửa sai tầng 1 (tất định) → thiếu nặng? LLM#3 Tinh chỉnh → truy hồi lại 1 vòng
  → Context Packer (ngân sách theo phần)
  → LLM#2 Composer → GroundedAssembler, LeakageGuard, ghi nguồn web
```

## Lát cắt

Mỗi lát là một PR nhỏ, có cờ riêng (mặc định tắt), test và handover. Thứ tự theo phụ thuộc:

| # | Lát | Cờ | Yêu cầu | Nội dung chính | Tiêu chí xong |
|---|---|---|---|---|---|
| S0 | Baseline | — | R2 | Đo golden R2 hiện tại (faithfulness, recall@k, abstain đúng, TTFT p95) | Có số baseline ghi vào handover; cần chủ dự án duyệt chi phí |
| S1 | Plan mở rộng | `ADV_SUBQUERIES` | ADV-003 | Schema đầu ra Understander thêm truy vấn con, bộ lọc, loại câu hỏi, nhu cầu web; parse từng trường, trường hỏng thì bỏ | Test parse; câu so sánh ra ≥ 2 truy vấn con; vẫn 1 lời gọi |
| S2 | Truy hồi song song | `ADV_SUBQUERIES` | ADV-001, ADV-005 | `AdvancedRetrieval` chạy từng truy vấn con bằng `asyncio.gather`, gộp và khử trùng trước rerank | Test gộp; độ phủ thực thể của câu so sánh tăng trên golden |
| S3 | Context Packer | `ADV_CONTEXT_PACKER`, `ADV_PARENT_EXPANSION` | ADV-006, ADV-011 | Ngân sách theo phần, mở rộng parent, gộp cùng parent, nén câu bằng embedding, MMR, xếp chống lost-in-the-middle, nhãn tầng tin cậy | Test không phần nào vượt trần; span có số token từng phần |
| S4 | Sửa sai hai tầng | `ADV_CORRECTIVE` | ADV-007, ADV-012 | Tầng 1 tất định (nới filter, trang thực thể, thoại có filter, parent); tầng 2 Tinh chỉnh với model nhanh, đầu vào chỉ tiêu đề + trích ngắn | Test bốn nhánh; tầng 1 không gọi LLM; đầu vào Tinh chỉnh không có toàn văn |
| S5 | Web trong Advanced | `ADV_WEB` | ADV-013, KNW-008 | Dùng lại `web_search`, allowlist riêng, timeout 2,5 giây, tối đa 3 kết quả, cache; chặn với lore canon; ghi nguồn web | Test chặn lore; test câu meta có nguồn; timeout không hỏng lượt |
| S6 | Ngân sách và SLO | — | ADV-009, SLO-ADV, SLO-ADV-EXT | Bộ đếm lời gọi theo lượt (2 / 3 / +1 ảnh); metric TTFT tách thường và mở rộng | Test vượt ngân sách bị chặn; dashboard có hai SLO |

S1 và S3 làm song song được; S2 cần S1; S4 cần S2 và S3; S5 cần S1. S6 chạy cùng S4.

## Đo và ablation

1. S0 trước mọi thay đổi.
2. Bật từng cờ theo thứ tự S1+S2 → S3 → S4 → S5, mỗi bước đo lại trên cùng golden và cùng phiên bản corpus.
3. Giữ một cờ khi: faithfulness không giảm, chỉ số mục tiêu của lát tăng, TTFT p95 trong SLO tương ứng.
4. Riêng S4: tỷ lệ lượt dùng Tinh chỉnh < 20%. Riêng S5: 0 lượt lore canon dùng web.
5. Mọi lượt đo LLM hoặc rerank trả phí cần chủ dự án duyệt trước.

## Rủi ro

- **Độ trễ:** truy hồi song song và web đầu cơ có thể vượt SLO; web có timeout cứng và hủy khi corpus đã đủ mạnh.
- **Prompt injection qua web:** kết quả web qua InjectionGuard và chỉ vào khối không tin cậy.
- **Đổi prompt Understander/Composer:** không chạm phần persona được bảo vệ; phần nào gần persona phải hỏi chủ dự án.
