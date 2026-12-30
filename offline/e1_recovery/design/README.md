# E1.13.2 | Thiết kế cấp quyền một lần và phục hồi độc lập

**HOLD. A01 chưa đủ điều kiện chạy.** Mô hình dưới đây chỉ dùng bộ nhớ, hai máy logic và đồng hồ ảo. Không có cấu hình triển khai, SDK, ARN thật, lệnh vận hành hoặc phê duyệt mới. Không thay thế controller hay ràng buộc môi trường thật. E1.9.4 vẫn đã tiêu thụ.

## Quyết định chi phí

Giữ HOLD cho lần thử đơn lẻ khi chưa có người hoặc dịch vụ độc lập chịu trách nhiệm nếu phục hồi tự động thất bại. Không thêm tài nguyên, chi phí AWS tăng thêm của đợt thiết kế này bằng 0. Không suy ra chi phí của tài nguyên sẵn có bằng 0.

Nếu cần vận hành về sau, phương án ưu tiên để thẩm định là một nơi cấp quyền duy nhất, giám sát theo cửa sổ và một đường phục hồi chỉ về 0. Tận dụng lịch dự phòng hiện có nếu vượt kiểm tra độc lập. Không tạo thêm lịch trùng chức năng, máy chủ thường trực hoặc cơ sở dữ liệu sao chép nhiều vùng để giải quyết một lần thử. Không thay đổi AWS Budgets.

| Thành phần đề xuất | Trách nhiệm và điều kiện chặn |
| --- | --- |
| Kho cấp quyền có điều kiện, ví dụ một bảng DynamoDB theo nhu cầu ở Sydney | Khóa logic cố định theo môi trường, đích và ca. Một nguồn ghi duy nhất. Không dùng TTL, đổi tên lượt, bản sao dự phòng hay tự cấp lại khi timeout để mở lại quyền. Không dùng chung bảng dữ liệu ứng dụng nếu chưa chứng minh được cách ly. |
| Controller | Chỉ tiến khi nhận được xác nhận mới, đúng người giữ quyền, đúng phiên bản bản ghi và đúng định danh đã phê duyệt. Không có quyền tạo lại, xóa hoặc đặt lùi trạng thái. |
| Giám sát được quản lý, ví dụ Step Functions Standard | Đọc cặp giới hạn và lịch, đối chiếu mốc thời gian, phát hiện mất tín hiệu và chuyển sự cố. Không trao quyền sửa mã, mở khóa, gọi ứng dụng hay tự phê duyệt. |
| Bên nhận độc lập | Đăng ký cửa sổ trước khi bắt đầu, dùng đồng hồ và đường cảnh báo riêng. Phát hiện cả trường hợp workflow chưa từng khởi động. SNS/email chỉ là kênh truyền. Điện thoại cùng người vận hành không giải quyết mất người. |
| Đường phục hồi độc lập | Chỉ được yêu cầu đặt đúng đích về 0 qua giao diện có tham số cố định và được bảo vệ khỏi sửa đổi. Không giả định quyền ghi concurrency tự giới hạn giá trị số. Nếu bị từ chối hoặc mất phản hồi, báo động và giữ sự cố mở. Cần người hoặc cơ chế phản ứng thứ hai đã được xác minh. |

## Hợp đồng cấp quyền

Không dùng tên tiến trình hoặc ID do máy gửi chọn làm khóa cấp quyền. Bản ghi gắn với phiên bản bất biến của phê duyệt, mã gói, vùng, đích, phiên bản, dữ liệu thử, phiên người giữ, mốc thời gian, lịch gốc và lịch dự phòng. Mô hình rút gọn phiên thành chỉ số máy và lịch thành nhãn. Xác thực danh tính, tính toàn vẹn và bằng chứng độc lập là giả định đầu vào.

| Bước nguyên tử | Chỉ khi | Nếu mất xác nhận |
| --- | --- | --- |
| AVAILABLE → CLAIMED | Khớp bản ghi đã cấp trước, chưa dừng, chưa có người giữ | Ngừng, không chiếm lại |
| CLAIMED → ZERO_OWED | Cùng người giữ, giám sát đã sẵn sàng, còn đủ thời gian | Ưu tiên phục hồi, không suy diễn lệnh đã hoặc chưa tới |
| ZERO_OWED → CONSUMED | Vẫn đúng phiên, quan sát mới cho thấy cửa sổ hợp lệ | Đã tiêu thụ nếu ghi thành công. Không tái tạo quyền gửi từ bản ghi |
| Dừng | Tín hiệu bất thường hoặc kết thúc | Giữ lịch sử, không quay về AVAILABLE |

Trạng thái CONSUMED phải được ghi trước khi gửi. Chỉ tiếp tục trong cùng lượt xử lý đã nhận xác nhận và vừa qua kiểm tra lần cuối. Không chuyển quyền tiếp tục cho tiến trình thay thế. Mất phản hồi sau gửi cho kết quả ứng dụng chưa xác định. Cơ chế này có thể cho **0 hoặc 1** yêu cầu trong mô hình. Nó không ngăn bên gọi khác, sao chép bộ nhớ của người giữ hoặc tác động đã đi khỏi máy. Ba lần ghi có điều kiện chỉ tính phần cấp quyền bình thường, chưa tính cấp phát, nhật ký, dừng và đối soát.

## Giám sát và sự cố

Các mốc sau là giây mô phỏng tính từ cùng thời điểm. Chế độ thụ động chỉ quan sát trạng thái khóa và lịch tắt. Không báo sẵn sàng mở, không ghi phục hồi. Chế độ chủ động trong mô hình đòi hỏi lịch đúng đích 0, tín hiệu đầu tiên trước hoặc tại 15, hai lần đọc cách nhau tối đa 6 giây. Chỉ xem xét khoảng [30,120), dữ liệu tối đa 10 giây, còn tối thiểu 90 giây trước mốc dự phòng và 60 giây dự trữ phiên. Nếu kiểm tra định kỳ cách nhau 15 giây, phải có lần đọc mới tại biên quyết định hoặc dừng.

Bên nhận dự kiến nhận tín hiệu mỗi 60 giây, tối đa 100 giây gián đoạn, tuổi tín hiệu tối đa 10 giây. Bản tổng kết phát tại 600, nhận muộn nhất 610. Xác nhận khôi phục lịch cần chứng cứ độc lập sau khi quan sát đóng và chậm nhất tại 210. Lịch tắt sớm, bật lại, trạng thái thiếu hoặc ghi chưa rõ kết quả đều phải được xử lý như sự cố. Sự cố được giữ mở kể cả khi đọc lại 0. Không tắt bảo vệ để kịp thời hạn.

| Thử nghiệm phản ví dụ | Kết luận |
| --- | --- |
| Hai kho tự cấp quyền | Có thể xuất hiện hai yêu cầu. Không tự chuyển sang bản sao khi mất kết nối. |
| Ghi cũ đến giây 301 sau mốc dự phòng 300 | Mẫu 315 phát hiện 1, mô hình có đủ quyền đưa về 0. Có khoảng mở 14 giây trong ví dụ. Không xác nhận an toàn liên tục. |
| Mở rồi đóng giữa hai mẫu | Giám sát có thể không thấy. |
| Ghi cũ đến sau khi kết thúc theo dõi hoặc mất quyền phục hồi | Mục tiêu có thể vẫn mở. Không có giới hạn thời gian chờ nào trong mô hình chứng minh lệnh đã kết thúc. |

Khóa cấp quyền chỉ tuần tự hóa yêu cầu tại kho. Dịch vụ đích trong mô hình không kiểm tra thế hệ quyền. Cần bằng chứng loại trừ tác nhân cạnh tranh và xác nhận hoàn tất từng lệnh có thể thay đổi trạng thái, hoặc cơ chế ngăn lệnh cũ có hiệu lực ở chính nơi nhận. Khi còn lệnh chưa rõ, cần chuyển giao trách nhiệm giám sát trước khi kết thúc cửa sổ. Thiếu đường chuyển giao thì không bắt đầu.

## So sánh chi phí giám sát

Dùng đơn giá USD Sydney lưu ở E1.9.8G và số bước E1.9.8H. Chưa cập nhật giá trực tuyến, không trừ hạn mức miễn phí. Với 600 giây, n vòng, 5 + 5n + 9 lượt chuyển trạng thái giá 0,000025 USD mỗi lượt và 11 thông báo nhỏ tới một địa chỉ, mỗi thông báo gồm 0,0000005 USD gửi và 0,000020 USD chuyển email.

| Chu kỳ | Lượt đọc định kỳ kể cả ban đầu | Chuyển trạng thái | USD mỗi cửa sổ |
| --- | ---: | ---: | ---: |
| 15 giây | 82 | 214 | 0,0055755 |
| 10 giây | 122 | 314 | 0,0080755 |
| 5 giây | 242 | 614 | 0,0155755 |

Chọn 15 giây làm mốc so sánh thấp nhất trong ba cấu hình. Chưa chứng minh chu kỳ này đủ an toàn. 5 giây tốn thêm 0,01 USD mỗi cửa sổ mà vẫn bỏ sót khoảng mở ngắn. Các con số chỉ tính phần giám sát cơ sở, không đếm toàn bộ thao tác của mô hình. Chưa gồm bảng cấp quyền, đọc bổ sung, khởi tạo, thực thi dự phòng, lưu log, nhận tín hiệu độc lập, cảnh báo sự cố, hỗ trợ hoặc nhân sự. Chưa có báo giá tổng.

## Kiểm tra lại offline

Từ thư mục dự án với Python của dự án đã có trên máy.

```sh
.venv/bin/python -IB offline/e1_recovery/design/check.py
.venv/bin/python -IB offline/e1_recovery/acceptance.py
```

Bài đầu duyệt đồ thị trạng thái của riêng hợp đồng cấp quyền, hai máy, mỗi máy một tiến trình tiếp tục, ghi tuần tự nguyên tử. Thử lỗi thời gian và phục hồi bằng các kịch bản riêng. Bài sau kiểm tra tiến trình SQLite trên cùng Mac. Chưa có kiểm thử hai máy vật lý, môi trường AWS, SLA, xác thực tín hiệu, can thiệp thật hay bằng chứng KMS runtime. Không có cơ chế tự chuyển sang chạy thật.
