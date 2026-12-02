# Hướng dẫn Sử dụng MarsTriage AI Dashboard

## 1. Khởi chạy Dashboard tại Local

### Cách 1: Chạy trực tiếp bằng Python
1. Cài đặt gói dự án kèm dependencies của dashboard:
   pip install -e ".[dashboard]"
Khởi chạy ứng dụng Streamlit:
   streamlit run frontend/dashboard/app.py
Truy cập giao diện tại http://localhost:8501

## 2. Cấu hình Biến môi trường
Dashboard đọc cấu hình qua biến môi trường (không lưu cứng credentials trong mã nguồn):

API_BASE_URL: Địa chỉ endpoint của Backend API (ví dụ: https://api.example.com/v1).

USE_MOCK_FIXTURE: Đặt là true để bật chế độ dữ liệu mẫu kiểm thử giao diện, hoặc false để gọi API thật.

## 3. Các thành phần trên Giao diện
Sidebar Cấu hình: Cho phép chuyển đổi giữa chế độ Mock Fixture (dữ liệu mẫu có gắn nhãn cảnh báo rõ ràng) và chế độ AWS Backend API thực tế.

Raw Terrain Image: Hiển thị ảnh bề mặt sao Hỏa gốc được người dùng tải lên (hỗ trợ JPG, PNG).

Thông số Job: Hiển thị Job ID, trạng thái xử lý (Status), điểm độ không chắc chắn (Uncertainty Score), và trạng thái kiểm duyệt (Review State: AUTO_APPROVED hoặc NEEDS_REVIEW).

Segmentation Overlay: Hiển thị lớp phủ phân vùng địa hình trả về từ hệ thống.