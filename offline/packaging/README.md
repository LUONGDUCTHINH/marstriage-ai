# MARSTRIAGE-AI E1.14.4 • Bản riêng cho Mac Apple Silicon

Phân vùng địa hình Sao Hỏa trên CPU, xem độ bất định, sửa mask, lưu đánh giá và phục hồi lịch sử. Dùng cho nghiên cứu. Không dùng để quyết định an toàn di chuyển. AWS vẫn HOLD. Gói chứa trọng số riêng và thư viện bên thứ ba, chỉ sử dụng nội bộ trên máy đã chuẩn bị. Chưa ký Developer ID hay công chứng ứng dụng.

## Cài và chạy

1. Giải nén trọn gói ZIP vào thư mục riêng có quyền ghi. Nên có ít nhất 2 GiB trống trước khi giải nén và dành thêm dung lượng cho lịch sử. Không trộn tệp với phiên bản cũ.
2. Mở Verify.command để kiểm tra tệp. Nếu kiểm tra thất bại, dừng và giải nén lại từ bản đáng tin cậy. Không tắt Gatekeeper hay bỏ qua cảnh báo bảo mật.
3. Mở Start-E1.command và giữ cửa sổ Terminal. Nếu trình duyệt không tự mở, dùng địa chỉ 127.0.0.1 được in ra. Chọn **Thử ảnh tổng hợp** hoặc một ảnh JPEG/PNG vuông tối đa 10 MiB và 4096 pixel mỗi cạnh. Lần đầu cần chờ nạp mô hình.
4. Xem các lớp dự đoán, chọn **Đánh giá**, xác nhận quyết định và xuất mask hoặc lịch sử nếu cần. Quyết định đã xác nhận là cuối cùng. Bản nháp mất khi tải lại.
5. Nhấn Control+C tại Terminal để dừng. Thư mục ứng dụng có thể di chuyển sau khi dừng. Không tách rời thư mục runtime.

Không cần cài Anaconda, pip, Node, Docker, tài khoản AWS hoặc tải trọng số khi chạy. Cần trình duyệt trên máy. Dữ liệu mặc định dùng chung với bản local trước tại `~/Library/Application Support/MARSTRIAGE-AI/reviews.sqlite3`. Chỉ chạy một bản tại một thời điểm. Gói ZIP không chứa dữ liệu đánh giá cá nhân.

## Sao lưu và phục hồi

Sau khi dừng, mở Backup.command để tạo ZIP mới cho hồ sơ mặc định trong `~/MARSTRIAGE-Backups`. ZIP chứa dữ liệu riêng, chưa mã hóa. Chỉ dùng bản sao đáng tin cậy. Lưu thêm một bản trên thiết bị khác có mã hóa. Nếu chưa tạo dữ liệu lần nào, hãy chạy ứng dụng trước.

Để phục hồi, mở Terminal trong thư mục đã giải nén. Thay tên ZIP bên dưới bằng tên thật và chọn thư mục đích chưa tồn tại. Chạy lần lượt và dừng khi có lỗi.

```sh
archive="$HOME/MARSTRIAGE-Backups/reviews-YYYYMMDD-HHMMSS.zip"
profile="$HOME/MARSTRIAGE-Backups/restored-01"
./Backup.command verify "$archive"
./Backup.command restore "$archive" "$profile"
./Start-E1.command --profile "$profile"
```

Hồ sơ phục hồi lưu độc lập. Khi mở lại, tiếp tục dùng tùy chọn --profile. Muốn sao lưu riêng hồ sơ này, dùng tên ZIP mới.

```sh
./Backup.command backup "$HOME/MARSTRIAGE-Backups/restored-copy.zip" --database "$profile/reviews.sqlite3"
```

Verify.command kiểm tra nội dung ứng dụng, không xác thực nguồn phát hành. Backup.command verify kiểm tra dữ liệu. Bản cài đã được thử trên macOS 26.2 arm64. Chưa kiểm tra trên máy khác. Thông tin thư viện nằm trong versions.json, thông tin mô hình ở artifacts/docker-build-e1-rc5/bundle/MODEL_CARD.md.
