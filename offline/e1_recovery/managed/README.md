# E1.13.4 • Phục hồi A01 trong mô phỏng

**HOLD**. Chạy từ thư mục gốc với Python dự án.

```sh
.venv/bin/python -IB offline/e1_recovery/managed/check.py
```

Bộ kiểm thử khóa socket, tiến trình con và truy cập tệp .aws qua audit hook. Không có SDK, ASL triển khai, IAM mới, lệnh thật hoặc cơ chế chuyển sang live. Dùng lại [mô hình cấp quyền và quan sát](../design/README.md). Bản [snapshot](../plan/README.md) giữ nguyên. Mỗi simulate tạo một thế giới thử nghiệm mới. Không chạy lại cùng Run và không tái sử dụng lượt E1.9.4.

## Diễn tiến bình thường

| Giây ảo | Hành vi |
|---|---|
| 0 | Giả định lịch dự phòng đã đúng đích 0 và có bên nhận. Đọc cặp trạng thái mỗi 15 giây, 41 lần kể cả hai đầu. |
| 30 | Controller mô phỏng CLAIMED và ZERO_OWED, kiểm tra lại trước hiệu ứng mở giả lập. |
| 45 | Đọc lại, ghi CONSUMED trước một yêu cầu giả. Mất phản hồi để kết quả UNKNOWN, không gửi lại. |
| 60, 75 | Đưa về 0 qua hàm không nhận đích hay giá trị, đọc lại ngay và quan sát lần nữa ở bước sau. |
| 90, 105 | Chỉ mô phỏng khôi phục lịch khi không có bất thường và có xác nhận riêng. Kiểm tra lịch tắt ở lần đọc sau. |
| 300 | Lịch dự phòng giả chỉ tác động nếu còn armed-zero và không bị mất. |
| 600 | Chỉ CLOSED_MOCK khi đã phục hồi, đủ tín hiệu, không còn ghi đã biết hoặc sự cố. Chỉ phản ánh cửa sổ đã quan sát. |

Bên nhận được giả lập bằng nhánh đồng hồ riêng trong cùng tiến trình. Giả định thêm xác nhận từng lần quan sát cách 15 giây, khác với 10 heartbeat mỗi phút từ 0 đến 540 và tổng kết ở 600. Nếu không có xác nhận ban đầu, báo động tại giây 15. Nếu ngừng nhận sau đó, báo khi quá 15 giây hoặc thiếu lần cuối. Thiếu xác nhận ở chính observer thì dừng ngay. Phí truyền và xác nhận này chưa nằm trong dự toán E1.13.3.

Sự cố khóa đường tiến, ghi ESCALATE vào trace và giữ INCIDENT_HOLD kể cả khi đọc lại 0. Mất kho cấp quyền có thể ngăn ghi cờ dừng nhưng không chặn yêu cầu về 0. Khi đọc lỗi hoặc thấy khác 0, tiếp tục thử phục hồi tại các lần quan sát còn lại. Không tự tắt lịch sau sự cố. UNOBSERVED_HOLD là kết luận của bộ thử khi cả hai bộ giám sát mất, không có tín hiệu thật được phát ra. Các trạng thái kết thúc đều không cho phép runtime.

## Kết quả và giới hạn

- 11 bài mới. Quét 601 mốc cho từng lỗi mất máy, mất observer, mất kho cấp quyền và mất bên nhận. Thử mất lượt đọc, mất xác nhận, dữ liệu cũ, lỗi đọc và mất heartbeat. Kiểm tra riêng sai lịch, thiếu bằng chứng, từ chối phục hồi, mất phản hồi và ghi trễ.
- Mất Mac tại 31, còn observer, ghi trễ tại 301, 316, 599 được xử lý tại 315, 330, 600. Từ chối ghi đến hết cửa sổ có thể để giới hạn ở 1.
- Mất cả hai bộ giám sát tại 31, lịch về 0 tại 300, ghi trễ tại 301 để lại 1. Sau CLOSED_MOCK, tác động ở 601 cũng có thể mở lại. Hai phản ví dụ phải tái hiện để bài thử đạt.
- Các nhánh chia sẻ bộ nhớ và thời gian ảo. Xác nhận, phát hiện mất máy, tình trạng ghi đang chờ, độ tin cậy của bên nhận và hành động phục hồi là giả định. Không chứng minh xác thực, thời gian phản hồi, chống split brain, loại trừ lệnh trễ, quan sát giữa hai lần đọc hoặc quyền AWS thực tế.
- Trước khi xem xét runtime cần cơ chế chặn ghi cũ tại đích hoặc chứng cứ hoàn tất mọi ghi, đường chuyển giao giám sát khi chưa rõ kết quả, bên nhận độc lập đã kiểm chứng, xác minh IAM/KMS, preflight và phê duyệt mới. Không coi hết 600 giây là hết trách nhiệm xử lý sự cố.
