# E1.60 · Demo trên Mac

Cần môi trường Python `.venv` ở thư mục gốc và model riêng tại `artifacts/docker-build-e1-rc5/bundle` để chạy AI. Git không chứa model, ảnh mẫu, lịch sử SQLite hoặc kết quả AWS. Nếu thiếu ảnh mẫu, hãy chọn ảnh trên máy.

Mở Demo-E1.command từ Finder, giữ cửa sổ Terminal mở và vào http://localhost:5173/. Nếu máy chủ đang chạy, chỉ cần mở trang. Dừng bằng Control+C trong Terminal đã khởi động ứng dụng.

1. Chọn Local. Kéo thả một JPEG hoặc PNG tối đa 10 MiB và 4096 px mỗi chiều. Xem vùng cắt giữa trước khi bấm Phân tích AI.
2. Chọn Phân đoạn, đổi độ phủ hoặc xem độ tin cậy. Tải mask và JSON. Chọn Ảnh mới / Lịch sử để tiếp tục.
3. Mở Xem kết quả AWS đã lưu để trình bày ảnh mẫu E1.59 đã xử lý tại Sydney. Tệp HTML và ZIP cần có trong artifacts/e1_59 và khớp SHA-256.
4. AWS Cloud · Mô phỏng chạy CPU và dùng phiên thử trên máy. Khi HOLD, ứng dụng không cung cấp đường dẫn gửi ảnh tới AWS thật.

## Tích hợp sau phê duyệt

Trang /aws và /auth/callback chỉ được phục vụ khi bộ điều khiển cấp trang Cognito cho một job. Launcher mặc định không cấp quyền này. Cần mã job mới đã được duyệt và đối chiếu cấu hình với backend, không dùng lại job E1.59. Bộ điều khiển tách biệt dùng đầu gửi của Pipe(duplex=False) cho serve_approved_demo và đầu nhận cho browser_handoff. Dữ liệu nhận là ảnh sau cắt, đối chiếu với bản S3 trước khi chuyển cho dispatcher. Giữ các bước kiểm tra quyền, thời hạn, giám sát và khóa lại của lần chạy có kiểm soát. Chưa nghiệm thu đường truyền thật E1.60.
