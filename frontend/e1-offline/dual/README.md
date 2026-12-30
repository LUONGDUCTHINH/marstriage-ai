# E1.62 · Local và AWS Cloud

Mở `Demo-E1.62.command` trong thư mục cha hoặc chạy từ gốc repo trên Mac đã có model và môi trường Python.

```sh
.venv/bin/python -I -B frontend/e1-offline/dual/app.py --open
```

Một máy chủ dùng http://localhost:5173/. Khi máy chủ đã chạy, mở lại URL. Muốn quay về E1.61, dừng máy chủ E1.62 trước rồi mở Demo-E1.command. Hai launcher dùng cùng lịch sử Local.

- Local xử lý ảnh bằng CPU và lưu lịch sử SQLite.
- AWS Cloud trong HOLD cho xem trước ảnh ngay trong trình duyệt, không lưu để chuyển sang phiên khác. Trang hiển thị lần chạy E1.59 nếu tệp lưu khớp mã băm. Trang không có script đăng nhập, upload hoặc mô phỏng. Mở trang không tạo job.
- Luồng đã chuẩn bị cho một phiên được duyệt gồm chọn và xem trước ảnh, đăng nhập Cognito PKCE, bấm Phân tích AI khi phiên vẫn còn hiệu lực, chuyển đúng ảnh cho controller qua pipe, tạo job qua API Gateway, PUT lên S3, xác nhận qua bộ điều khiển trên Mac, xác minh phiên bản và checksum, theo dõi trạng thái, tải và kiểm tra 13 tệp. Chỉ kết quả Local hỗ trợ chỉnh sửa. Không tải lại trang khi đã gửi ảnh.

## Điều kiện trước phiên thật

Launcher mặc định chỉ phục vụ HOLD. Sau khi được phê duyệt riêng, bộ điều khiển phải cung cấp preflight, AWS clients có quyền phù hợp, khóa theo chủ sở hữu, mã job mới và thời hạn cho operator_entry.run_window. Kiểm tra cấu hình đã lưu khớp với triển khai thật, khóa cũ e1-single và e1-watch đã được xử lý theo phê duyệt riêng, Observer, quyền dừng task, giới hạn 12 phút và cơ chế khóa lại độc lập. Chỉ một tiến trình được giữ cổng 5173. Hàm này không thay thế Terraform, giám sát hay khóa lại AWS. Không dùng lại mã job E1.59 hoặc E1.67. Trạng thái HOLD trên web không chứng minh trạng thái tài nguyên AWS.

## Kiểm thử offline

Từ gốc repo với Chrome, Playwright, NODE_PATH, CHROME_BIN và fixture E1.38 trên máy phát triển.

```sh
.venv/bin/python -B frontend/e1-offline/dual/check.py
node frontend/e1-offline/cloud/test.cjs --dual
.venv/bin/python -B frontend/e1-offline/dual/check_receipt.py
.venv/bin/python -B frontend/e1-offline/dual/check_pipe.py
node frontend/e1-offline/dual/hold.cjs
```

Bài cuối cần chạy launcher HOLD. Bài pipe dùng tiến trình tạm, cổng loopback ngẫu nhiên và các dịch vụ giả lập. Chưa xác minh quyền, CORS, hạn mức API hoặc suy luận AWS trực tiếp cho E1.62.

### E1.64

Ảnh chuẩn bị trước đăng nhập được mã hóa trong IndexedDB. Khóa tạm nằm trong sessionStorage của tab cùng phiên PKCE. Callback hợp lệ lấy bản nháp một lần, kiểm tra đúng mã job, phiên và thời hạn 5 phút. Bản mã bỏ dở có thể còn trên đĩa đến lần truy cập kho nháp tiếp theo sau khi hết hạn. Nếu không khôi phục được, chọn lại ảnh. Đăng nhập không tự gửi ảnh. HOLD không sử dụng kho nháp.

Đối chiếu ngoại tuyến bằng `python3 offline/e1_recovery/check_rotation.py` trên máy có bản ghi riêng E1.59 và E1.63. Không đưa các tệp vận hành lên Git.

### E1.68 · Xác nhận trên Mac

Trong phiên một ảnh do operator_entry mở, trình duyệt vẫn đăng nhập Cognito, tạo job qua API Gateway và PUT trực tiếp lên S3. Sau PUT thành công, web gửi một lần tới `/confirm` trên loopback bằng mã riêng của lượt chọn ảnh. Bộ điều khiển đối chiếu owner đã ghim, job, loại, kích thước, SHA-256, mã hóa và phiên bản bằng HeadObject. Nếu CORS ẩn VersionId, lấy phiên bản từ HeadObject. Từ chối phiên bản xung đột hoặc S3 không có phiên bản. Ghi UPLOADED bằng điều kiện trên dòng UPLOAD_PENDING duy nhất. Controller cần quyền đọc phiên bản S3, đọc và cập nhật DynamoDB của đúng job. Không cấp thông tin AWS cho trình duyệt.

Sau Dispatcher STOPPED, bộ điều khiển kiểm tra manifest và đủ 13 phiên bản đầu ra (tối đa 16 MiB tổng cho bản demo). Web chỉ đọc trạng thái qua `/outcome` trên máy và kiểm tra lại từng tệp trước khi hiển thị. Giữ tab và tiến trình localhost đến khi thấy kết quả. Phiên điều khiển yêu cầu access token còn tối thiểu 60 giây khi bắt đầu gửi, vì chỉ dùng token ở bước tạo job. Giới hạn ECS 720 giây không đổi. Không gửi lại thao tác ghi khi mất phản hồi.

Đây là luồng có Mac hỗ trợ. Phiên bản này không triển khai thay đổi Lambda, không xác nhận tuyến complete-upload cũ đã hoạt động. Kiểm thử check_receipt dùng Chrome và HTTP loopback thật với Cognito, Gateway, DynamoDB, S3 và ECS giả lập.

### E1.71 · Xem kết quả trên cùng tab

Trong phiên Cloud có xác nhận qua controller, trang đăng nhập thay thế màn hình chuyển hướng trong lịch sử trình duyệt. Sau callback, địa chỉ trở về `/aws` và không chứa mã Cognito. Giữ nguyên tab đến khi hiện 13/13 tệp. Không tải lại hoặc gửi lại nếu đã bấm phân tích. Phiên HOLD chỉ xem lại dữ liệu đã lưu.

Lệnh sau chạy từ gốc repo. Cần fixture E1.38, ảnh Mars.jpg, completed.json và thư mục results của E1.70 trong artifacts/e1_70 trên máy. Không đưa dữ liệu riêng lên Git.

```sh
E1_REPLAY_70=1 .venv/bin/python -B frontend/e1-offline/dual/check_receipt.py
```

Chrome dùng Cognito và API giả lập, máy chủ loopback tạm cùng dữ liệu đã lưu. Bài thử kiểm tra cả hai trường hợp trình duyệt đọc được và không đọc được header phiên bản S3, đối chiếu 13 tệp tải xuống và lưu ảnh màn hình trong artifacts/e1_71. Kết quả chỉ xác minh luồng offline.
