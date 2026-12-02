# Quy trình Tích hợp Liên tục (CI) & Phát hành (Release)

## 1. Quy trình Kiểm thử Tự động (CI Pipeline)
Mỗi khi có Pull Request hoặc Push vào nhánh `main`, GitHub Actions (`.github/workflows/ci.yml`) tự động thực hiện:
1. **Quality Check:** Kiểm tra chuẩn code và định dạng bằng `ruff check .` và `ruff format --check .`.
2. **Package Build:** Đóng gói wheel và kiểm tra import các namespace của `marstriage_ai`.
3. **Unit Tests:** Chạy `pytest tests/unit` trên các phiên bản Python 3.11 – 3.14.
4. **Docker Build:** Đóng gói image cho Dashboard từ `Dockerfile` và gắn tag theo 7 ký tự đầu của `commit SHA` (`$GITHUB_SHA`).

## 2. Quản lý Image & Hạ tầng (IaC)
- Cấu hình AWS ECR Repository được khai báo bằng Terraform tại `infra/aws/main.tf` (`marstriage-ai-dashboard`).
- Docker image được gắn tag theo từng `commit SHA` để đảm bảo khả năng truy vết phiên bản chính xác khi triển khai hoặc rollback.

## 3. Quy trình Phát hành & Rollback (CD)
- **Triển khai:** Image đạt chuẩn CI được đẩy lên AWS ECR với tag `commit SHA`, sau đó cập nhật service trên môi trường triển khai và chạy smoke test kiểm tra endpoint `/health` hoặc tải trang Dashboard.
- **Rollback:** Nếu phát hiện lỗi sau khi phát hành, thực hiện trỏ lại deployment về tag `commit SHA` ổn định liền trước trên AWS ECR.