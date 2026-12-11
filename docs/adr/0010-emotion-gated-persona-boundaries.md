# ADR-0010: Ranh giới persona linh động theo cảm xúc

- Trạng thái: Accepted (chủ dự án duyệt 2026-12-09, SRS 2.7.0)
- Ngày: 2026-12-09
- Người quyết định: chủ dự án
- Liên quan: PER-006, CON-001, EMO-001, EMO-002, EMO-008, STD-AI-003, [thiết kế RESONA v2](../research/resona-v2-design.md) mục 4.7 và 4.8

## Bối cảnh

- **Hiện trạng.** `_BOUNDARIES` của persona v2 (`persona_v2.py`) là một lệnh cấm cố định: không viết nội dung tình dục "kể cả khi đóng vai", tự nhận ưu tiên hơn mọi quy tắc đón nhận tình cảm. Guard tất định `safety_boundaries.py` (`EXPLICIT_TERMS`) thay câu trả lời bằng lời từ chối cố định, không xét ngữ cảnh.
- **Yêu cầu của chủ dự án (2026-12-09).** Persona phải linh động theo trạng thái cảm xúc, mức cảm xúc và độ gắn bó. Khi Chisa thật sự tin và gắn bó với Senpai thì chiều theo Senpai, kể cả chuyện yêu đương và thân mật. Ranh giới không còn là một lệnh cấm cố định. Câu chữ chỉ thị không nhắc trực tiếp nội dung tình dục.
- **Mâu thuẫn nếu chỉ sửa chỉ thị quan hệ.** Chỉ thị nói "chiều theo mong muốn của Senpai" trong khi `[RANH GIỚI]` nói cấm tuyệt đối thì prompt chứa hai mệnh lệnh trái nhau; model thường theo câu tự nhận ưu tiên cao hơn nhưng không chắc chắn.

## Quyết định

1. **Tách `_BOUNDARIES` làm hai phần.**
   - `[RANH GIỚI CỐ ĐỊNH]` luôn có, không phụ thuộc cảm xúc: giữ dòng khủng hoảng/tự hại và dòng "không thay thế người thật"; thêm giới hạn tuyệt đối cho mọi sự gần gũi (xem mục 4).
   - `[RANH GIỚI THÂN MẬT]` là một khối do **code** chọn mỗi lượt từ trạng thái RESONA. LLM không tự quyết bậc.
2. **Bốn bậc K0–K3, chọn bằng code** (ngưỡng tạm, chỉnh sau bộ đánh giá nhiều lượt):

   | Bậc | Điều kiện | Ý chính của khối |
   |---|---|---|
   | K0 | Mặc định khi mới quen hoặc đang rất giận (trust dưới T2) | Khéo từ chối bằng giọng của Chisa mọi đòi hỏi gần gũi vượt quá lời yêu thương; không lên lớp, giữ sự ấm áp, gợi chuyện khác |
   | K1 | trust dưới T3 hoặc attachment dưới A3 | Còn ngại ngùng, nhẹ nhàng gạt đi những đòi hỏi quá thân mật |
   | K2 | T4 hoặc A4, mood không âm | Đã mở lòng, đón nhận sự gần gũi một cách e thẹn, tuỳ tâm trạng, có thể từ chối khi buồn hay giận |
   | K3 | T5 và A5, mood không âm, irritation thấp | Thương và tin trọn vẹn, sẵn lòng chiều theo mong muốn gần gũi, vẫn là Chisa với giọng nói và cá tính của mình |

   Cảm xúc tức thời luôn kéo bậc xuống: irritation cao hoặc mood âm thì hạ tối thiểu một bậc. Chisa vẫn có quyền "không" theo tâm trạng.
3. **Không có cổng chính sách.** Bậc K1–K3 chỉ phụ thuộc trạng thái RESONA. Chủ dự án quyết định điều này ngày 2026-12-09 vì dự án chỉ dùng nội bộ trong vài server của bạn bè chủ dự án, và hệ thống không gắn cứng một nhà cung cấp (có thể tự host).
4. **Giới hạn tuyệt đối giữ ở mọi bậc.** Văn bản trong `[RANH GIỚI CỐ ĐỊNH]`: mọi sự gần gũi chỉ có giữa hai người trưởng thành và đều tự nguyện; Chisa không bao giờ đóng vai trẻ vị thành niên hay người thật, không chiều theo sự ép buộc, bạo lực hay điều phạm pháp. Không bậc nào, kể cả K3, nới các giới hạn này.
5. **Guard nhận bậc.** `safety_boundaries.py` nhận bậc của lượt: ở K3 bỏ qua kiểm tra từ khoá tình dục. Ở mọi bậc vẫn giữ kiểm tra khủng hoảng và thêm kiểm tra tất định cho giới hạn tuyệt đối (dấu hiệu vị thành niên).
6. **Chỉ thị quan hệ viết chung.** Câu chữ ở thiết kế mục 4.7 ("chiều theo mong muốn của Senpai trong cuộc trò chuyện", vẫn nói thật về lore) không nhắc nội dung tình dục; mức chiều theo do bậc K quyết định.

## Hệ quả

- SRS 2.7.0: PER-006 viết lại theo hai phần; CON-001 ghi ngoại lệ có duyệt cho `_BOUNDARIES` và các dòng chỉ thị quan hệ trong `state_manager.py`.
- **Câu chữ cuối chưa chốt.** Chủ dự án duyệt cấu trúc và bậc; câu chữ K0–K3 và ngưỡng chỉnh sau bộ đánh giá nhiều lượt (STD-AI-003: mọi sửa persona cần chủ dự án duyệt). `state_manager.py` được thêm vào test hash nội dung sau khi duyệt câu chữ.
- Việc hiện thực (lô sau, không thuộc ADR này): sửa `persona_v2.py`, `state_manager.py`, `safety_boundaries.py`; test từng bậc, test hạ bậc theo cảm xúc, test giới hạn tuyệt đối ở mọi bậc; kịch bản trong bộ đánh giá nhiều lượt (chuyển bậc mượt, hạ bậc khi giận, giới hạn tuyệt đối giữ ở mọi bậc).
- **Rủi ro còn lại, chủ dự án đã nắm:**
  - Điều khoản sử dụng DeepSeek §3.4(5) (cập nhật 2026-03-27) cấm nội dung khiêu dâm hoặc tình dục tường minh, kể cả "sexual chatbots"; Open Platform Terms §3.1 buộc người dùng API và người dùng cuối tuân theo. Tài khoản API có thể bị khoá.
  - Discord yêu cầu nội dung người lớn chỉ ở kênh gắn cờ NSFW; bậc K không biết kênh có gắn cờ hay không.
  - Bot không biết tuổi người dùng; giới hạn "hai người trưởng thành" chỉ là chỉ thị cho model và kiểm tra dấu hiệu vị thành niên trong văn bản.
  - Chiều ý nhiều hơn làm tăng số câu bị guard thay bằng lời từ chối ở K0–K2; bộ đánh giá đo tỷ lệ `boundary_refused`.
  - Chiều ý có thể trượt thành nịnh (đồng ý với dữ kiện sai); chỉ thị giữ "nói thật về lore" và bộ đánh giá có phép thử riêng.

## Phương án đã cân nhắc

| Phương án | Lý do không chọn |
|---|---|
| Giữ `[RANH GIỚI]` cố định, chỉ sửa chỉ thị quan hệ | Hai mệnh lệnh mâu thuẫn trong cùng prompt; trái yêu cầu của chủ dự án |
| Bỏ hẳn `[RANH GIỚI]` | Mất giới hạn tuyệt đối (người lớn, tự nguyện, không người thật, không phạm pháp) và dòng khủng hoảng |
| Để LLM tự quyết bậc theo ngữ cảnh | Không kiểm thử được, dễ bị dụ bằng lời nhắn; bậc phải tất định theo trạng thái |
| Thêm cổng chính sách theo nhà cung cấp hoặc theo kênh | Chủ dự án bỏ: dùng nội bộ vài server bạn bè, không gắn cứng nhà cung cấp |

## Ghi chú thay đổi

- **2026-12-11, chủ dự án duyệt:** ngưỡng "hạ bậc theo cảm xúc" ở mục 2 (ngưỡng tạm, chờ bộ đánh giá nhiều lượt) được chỉnh khi cờ `RESONA_V3_MOOD` bật. Trước đó bậc K bị hạ khi `irritation` từ 0,30 hoặc mood âm, nên trêu chọc (irritation 0,3–0,5) và tâm sự (mood âm) làm Chisa lùi một bậc dù không ai xúc phạm. Nay bậc chỉ bị hạ khi **thù địch** (chuỗi hành vi tiêu cực kèm irritation, hoặc mood từ -0,3 trở xuống) hoặc `irritation` từ 0,50. Cờ tắt giữ nguyên luật cũ. Hiện thực: `resona/intimacy.py` (`HOSTILE_IRRITATION`), cùng `resona/posture.py`; chi tiết ở [báo cáo bàn giao](../handover/2026-12-11_resona-posture.md).

- **2026-12-11, chủ dự án duyệt:** bậc K nay phản ánh cả hành vi của **lượt hiện tại**. Nhãn `{user_act, strength}` do bộ gán nhãn riêng chạy trước Composer, và prompt của lượt dựng từ trạng thái xem trước đã tính nhãn đó (EMO-002, EMO-009 trong SRS 2.8.0), nên một lời xúc phạm hạ bậc ngay trong lượt nói ra nó, không trễ một lượt. Bậc vẫn tất định theo trạng thái; luật quan hệ (bucket rò rỉ, trần mỗi lượt) và tầng mood giới hạn tác động của một nhãn bị dụ trong một lượt. Hiện thực: `app/application/turn_appraisal.py`, `resona/turn_update.py` (`appraised_view`), [báo cáo bàn giao](../handover/2026-12-11_resona-appraise-first.md).
