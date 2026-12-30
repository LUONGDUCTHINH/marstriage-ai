# E1.13.5 • Quyết định kiến trúc cho một người vận hành

**Chốt phạm vi hiện tại ở kiểm thử cục bộ. HOLD runtime. NO-GO cho triển khai và A01–A12 trên AWS.** Giữ nguyên hạ tầng. Không áp dụng [mẫu thụ động](../plan/README.md), không bật lịch, không mở concurrency, không cấp lại lượt E1.9.4. Tạm dừng phát triển thêm observer cho riêng A01. Quyết định này không áp đặt khóa kỹ thuật trên tài khoản và không xác nhận trạng thái AWS hiện tại.

## Bằng chứng đủ cho phần nào

A01 trong batch_a_test_cases.json ngày 17/12/2026 đưa mảng rỗng vào ứng dụng. [Guard hiện tại](../../../services/research_v1/api/entrypoint_guard.py) được [entrypoint](../../../services/research_v1/api/review_lambda.py) sử dụng. Bài thử chỉ nhập guard và thay phần xử lý sau bằng hàm làm thất bại bài thử nếu được gọi. Kết quả HTTP 400, JSON Invalid request event, content-type application/json và cache-control no-store đều khớp. Việc kiểm tra hoàn tất ở mã nguồn. Chưa xác minh gói đã triển khai, quá trình khởi tạo, giải mã KMS hoặc phản hồi trên AWS sau sửa IAM.

## Hai rủi ro và cách xử lý

Trong [mô hình](../managed/README.md), Mac mất tại giây 31. Lịch dự phòng ghi 0 tại 300. Mỗi lần thử sau đó chỉ tiêm một hiệu ứng ghi mở trễ tại một giây nguyên từ 301 đến 600.

| Tình huống | Quan sát | Quyết định |
|---|---|---|
| Mất cả observer và bên nhận từ giây 31 | 300/300 lượt kết thúc ở 1, không còn ai xử lý | Không tạo cửa sổ mở. Không dựa vào lịch một lần hay điện thoại của cùng người vận hành. |
| Hai nhánh còn hoạt động | 300/300 về 0 ở lần đọc kế tiếp, sự cố vẫn mở | Giữ làm bằng chứng mô phỏng. Khoảng hở giữa các lần đọc vẫn tồn tại. |
| Ghi sau khi đã kết luận CLOSED_MOCK | Tiêm riêng tại 601, 901, 3601 và 86401 đều đưa giá trị về 1 | Không kéo dài bộ đếm để thay thế bằng chứng tất cả lệnh đã kết thúc. |

Các mốc trễ là giả thiết thử lỗi, không đo độ trễ AWS hay xác suất xảy ra. Quyết định tránh phát sinh lệnh mở mới. Không loại trừ các lệnh cũ hoặc bên ghi khác. Không chấp nhận ngầm hai rủi ro.

## Chi phí và điều kiện xem xét lại

Không tạo dịch vụ hoặc yêu cầu AWS mới, chi phí AWS tăng thêm của bước này bằng 0 USD. Chi phí tài nguyên sẵn có chưa được kiểm tra. Snapshot chỉ đọc tại một thời điểm. Giám sát lâu hơn vẫn cần đường xử lý độc lập và chi phí vận hành chưa được xác định. Không cần rollback AWS ở bước này.

Chỉ xem lại nếu cần bằng chứng runtime thực tế. Ưu tiên một đích thử tách biệt không cần thay đổi khóa của hàm hiện hữu, với dữ liệu giả, giới hạn quyền và chi phí được duyệt riêng. Kết quả ở đích khác không chứng minh quyền KMS của chính hàm gốc. Nếu bắt buộc thử đúng hàm gốc, cần chứng minh có thể ngăn lệnh cũ tại đích hoặc đối soát dứt điểm mọi ghi, kiểm soát tác nhân cạnh tranh, xác minh quyền KMS và có đường phục hồi độc lập chỉ về 0 kể cả khi mất người vận hành. Khi còn ghi chưa rõ, phải có bên nhận bàn giao đến khi xử lý xong. Thiếu bất kỳ bằng chứng nào thì giữ HOLD. Cần preflight mới và phê duyệt riêng trước mọi thay đổi hoặc chạy thật.

## Tái kiểm tra từ thư mục dự án

```sh
.venv/bin/python -IB offline/e1_recovery/decision/check.py
.venv/bin/python -IB offline/e1_recovery/managed/check.py
```

Các phản ví dụ phải xuất hiện để bài thử đạt. Không có kết quả nào cấp quyền chạy thật.
