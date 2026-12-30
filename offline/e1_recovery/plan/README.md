# E1.13.3 • Sydney • HOLD

**Chỉ sẵn sàng để rà soát cấu hình. Chưa cho phép triển khai, chạy workflow, mở khóa hoặc gọi Lambda.** Giữ A01 và A02–A12 ở NO-GO. Lượt E1.9.4 đã tiêu thụ. Không kiểm tra lại tài khoản ở bước này.

## Phạm vi tối thiểu

Giữ nguyên AWS hiện có là lựa chọn rẻ nhất hôm nay. Nếu sau này cần thử đường đọc độc lập, tách riêng root và state mới. Không chép vào root đang quản lý ứng dụng. Mẫu main.tf.example không được Terraform nạp tự động, chỉ chấp nhận ID giả toàn số 0. Đánh giá dự kiến 5 đối tượng Terraform mới dưới đây, chưa có plan thực tế.

| Đối tượng | Giới hạn |
|---|---|
| Bảng DynamoDB Standard theo nhu cầu | Trống, khóa slot, chống xóa ở AWS và Terraform. Không TTL, seed, stream, replica hay quyền truy cập từ workflow. Có thể hoãn cả bảng nếu chỉ duyệt thử đường đọc. |
| SNS Standard | Chỉ thông báo cố định. Chưa có subscription. Publish thành công chưa xác nhận có người nhận. |
| IAM role và inline policy | Chỉ Step Functions với SourceAccount và SourceArn đúng máy trạng thái. Cho phép GetFunctionConcurrency, GetSchedule, Publish đúng từng ARN. Deny mọi hành động khác. Kiểm tra riêng resource policies và các quyền mở rộng trên ba hành động này. |
| Step Functions Standard | Một lần đọc tuần tự, không retry, 10 giây mỗi task, 45 giây toàn lượt. Không trigger, không cấp StartExecution, không tạo Lambda, không thay đổi lịch hay Budgets. |

Hai lần đọc phải khớp concurrency số 0 và lịch DISABLED cùng target, role, input nguyên văn, retry 0 và tuổi 60 giây. So sánh chuỗi có thể báo động khi chỉ đổi khoảng trắng. Chuỗi putFunctionConcurrency chỉ là dữ liệu kỳ vọng trong Choice. Không có task ghi. Lỗi đọc bắt được hoặc sai lệch dẫn tới SNS rồi Fail. Timeout toàn workflow, lỗi không bắt được, workflow chưa khởi động hoặc bị dừng có thể im lặng. Cấm đưa dữ liệu bệnh nhân hoặc bí mật vào input. Log ngoài tắt nhưng lịch sử Standard vẫn có thể chứa kết quả đọc. Hạn chế quyền đọc lịch sử.

**Hai lần đọc không nguyên tử.** Snapshot không phát hiện mọi ghi trễ, không theo dõi suốt cửa sổ và sẽ báo lỗi nếu mở khóa có chủ đích. Không dùng làm tín hiệu cho phép chạy. Xem [thiết kế cửa sổ và cấp quyền](../design/README.md).

## Điều kiện trước từng quyết định

1. Trước đề xuất apply thụ động, xác nhận lại danh tính, Sydney, tên không trùng, state riêng có khóa và bảo vệ, baseline của bốn Lambda và ba lịch. Rà soát chủ thể có quyền sửa workflow, role, topic, lịch và concurrency kể cả role rộng và service-linked role. Giới hạn PassRole của bên triển khai vào role mới với iam:PassedToService bằng states.amazonaws.com. Không trao cho observer. Kiểm tra trust, policy, ASL bằng bộ kiểm tra dịch vụ sau khi được phép. Xác nhận provenance provider và lockfile. Yêu cầu plan riêng đúng danh sách thêm mới, không sửa, thay thế hay xóa và phê duyệt đúng bản đã kiểm. Dừng nếu khác.
2. Sau phê duyệt triển khai riêng, đối chiếu inventory và drift trước mọi lần thử. Việc thử snapshot, xác nhận kênh nhận độc lập và thử mất tín hiệu cần phạm vi riêng. Không tự đăng ký email. Không coi điện thoại của cùng người vận hành là người dự phòng.
3. Trước A01, cần broker duy nhất có quyền ghi có điều kiện vào đúng slot cố định theo tài khoản, vùng, đích, ca. Ràng buộc bảng và dynamodb:LeadingKeys, không cấp PutItem/DeleteItem cho controller. IAM không bảo đảm biểu thức cập nhật. Broker phải kiểm tra bản ghi có sẵn, phiên bản, chủ giữ, phê duyệt mới gắn gói và thời hạn, cờ dừng và chuyển một chiều AVAILABLE → CLAIMED → ZERO_OWED → CONSUMED. Mất xác nhận thì ngừng, không cấp lại. Mẫu chưa có broker.
4. Còn thiếu giám sát cửa sổ độc lập, xác nhận bên nhận và chuyển giao khi mất tín hiệu, đường phục hồi cố định chỉ về 0, loại trừ người ghi cạnh tranh và xử lý lệnh ghi trễ kể cả sau 600 giây. Không trao trực tiếp quyền PutFunctionConcurrency để giả định chỉ ghi được 0. Cần đánh giá lại quyền KMS hiệu lực, preflight mới và phê duyệt runtime riêng. Không suy diễn KMS đã thành công từ mô phỏng IAM.

## Dự toán USD tăng thêm

Không phát sinh tài nguyên hay chạy thử AWS ở E1.13.3. Không trừ free tier hoặc credits. Giá công khai Sydney từ [States](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonStates/current/ap-southeast-2/index.json), [SNS](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonSNS/current/ap-southeast-2/index.json), [DynamoDB](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/current/ap-southeast-2/index.json). Bản dữ liệu States và DynamoDB ngày 10/12/2026, SNS ngày 15/12/2026 theo publicationDate. Các liên kết current có thể thay đổi.

| Kịch bản riêng biệt | Phép tính | USD |
|---|---|---:|
| Giữ HOLD hôm nay | Không triển khai | 0 |
| Snapshot khớp | 5 × 0.000025 | 0.000125 |
| Nhánh cảnh báo dài nhất | 6 × 0.000025 + 1 publish nhỏ × 0.0000005 | 0.0001505 |
| Nếu thêm một lượt gửi email | Cộng 0.000020 vào dòng trên | 0.0001705 |
| Cửa sổ giả định E1.13.2, 600 giây, 15 giây/lần | 214 bước + 11 publish kèm email + 3 WRU × 0.00000071 + 2 RRU × 0.0000001425 | 0.005577915 |
| 10 hoặc 100 cửa sổ như trên | Không bao gồm snapshot riêng | 0.05577915 hoặc 0.5577915 |
| Ví dụ lưu 1 MiB trong một tháng | 0.285 / 1024 | 0.00027832 |

Cửa sổ là mô hình khác, chưa triển khai trong ASL. Giả sử ba cập nhật thành công không giao dịch mỗi bản ghi tối đa 1 KiB, hai lần đọc nhất quán mạnh tối đa 4 KiB mỗi lần. Chưa gồm khởi tạo, tranh chấp, broker, giám sát bên ngoài, lỗi, chuyển dữ liệu, lưu state, log, KMS, phục hồi, nhân sự, thuế và chi phí hiện hữu. Không phải trần chi phí.

## Rollback

- Hiện tại chỉ cần bỏ qua mẫu. Không có state AWS mới để hoàn tác.
- Nếu sau này apply dở, chặn khởi chạy mới, kiểm kê tài nguyên và state thực tế, giữ bằng chứng, không tự apply lại, import, sửa state hay destroy. Đối chiếu ID trước từng thao tác.
- Nếu có thực thi hoặc ghi chưa rõ kết quả, giữ giám sát và cảnh báo. Không dừng workflow đang bảo vệ cửa sổ. Chuyển sự cố cho người nhận độc lập, dùng quy trình phục hồi được phê duyệt riêng. Không coi một lần thấy 0 là kết thúc. Không tự khôi phục lịch cũ khi còn lệnh treo.
- Khi xác nhận không còn tác vụ, ghi trễ hay trách nhiệm phục hồi, lưu lịch sử và bằng chứng trước khi gỡ. Với plan gỡ được duyệt riêng, gỡ nguồn khởi chạy mới nếu có, máy trạng thái, inline policy rồi role, cuối cùng subscription mới và topic sau bàn giao. Giữ bảng, khóa chống xóa và lịch sử tiêu thụ. Không tạo bảng thay thế hoặc đưa bản ghi về AVAILABLE. Không chạm tài nguyên có sẵn.
- Đọc lại giới hạn của bốn hàm, ba lịch, target và dispatcher theo baseline được duyệt. Đối chiếu drift và phần còn lưu. Giữ HOLD nếu có bất kỳ sai lệch nào.

## Kiểm tra offline

Từ thư mục dự án chạy hai lệnh sau.

```sh
.venv/bin/python -IB offline/e1_recovery/plan/check.py
.venv/bin/python -IB offline/e1_recovery/design/check.py
```

check.py mô phỏng tập con ASL và so khớp policy. Tham số tùy chọn là thư mục chứa 0.json, 1.json, 2.json theo thứ tự DynamoDB, States, SNS để đối chiếu giá. Terraform validate chạy trên bản sao riêng với provider 6.73.0 từ mirror cục bộ và backend tắt. Không kiểm tra sự chấp nhận của dịch vụ, quyền hiệu lực, giao nhận hoặc trạng thái thật.

Tham khảo [trust cho Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/procedure-create-iam-role.html), [SDK integrations](https://docs.aws.amazon.com/step-functions/latest/dg/supported-services-awssdk.html), [IAM Lambda](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awslambda.html) và [IAM Scheduler](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoneventbridgescheduler.html).
