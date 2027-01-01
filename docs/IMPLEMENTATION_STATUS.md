# Trạng thái triển khai

Cập nhật 2027-01-01. Đọc tệp này trước khi bắt đầu một phiên làm việc mới.

| Phase | Trạng thái |
|---|---|
| 1. Kiểm toán, kiến trúc | Xong ([báo cáo](23-phase01-system-audit.md)) |
| 2. Hạ tầng lõi | Xong |
| 3. Nhiều khách hàng, nhiều thương hiệu | Xong |
| 4. AI Manager trung tâm | Xong |
| 5. Nội dung và media | **Đang làm** |
| 6–8. Đăng bài, số liệu, tối ưu | Chưa bắt đầu |

## Phase 2

Xong và có kiểm thử:

- [x] Sao lưu hằng ngày, giữ 14 bản, khôi phục được (F1)
- [x] Xuất và nhập đủ dự án, nhân vật, tư liệu (F1)
- [x] Xóa vào thùng rác, khôi phục được, có nhật ký (F2)
- [x] Bản giả lập không còn được giao như sản phẩm thật (F3)
- [x] Khởi động lại thì dùng lại các bước đã xong (F4, BL-005)
- [x] Chỉ nhận lệnh từ giao diện trên máy này (F6)
- [x] Che token mạng xã hội trong event và nhật ký (F7)
- [x] Việc nặng cùng loại chạy lần lượt (F10)
- [x] Thử lại có khoảng chờ tăng dần (F11)
- [x] Lịch chạy một lần và lặp lại, theo giờ địa phương (F12)

- [x] Hủy việc và tắt PAOS thì dừng cả tiến trình dựng hình (F9, ADR-0064)
- [x] Bước duyệt trong workflow, duyệt ở giao diện hoặc `paosctl` (F13, ADR-0065)
- [x] Tự bật cùng Windows, giữ máy thức khi cần (REL-07, ADR-0066)
- [x] Kho token trong Windows Credential Manager (F8, ADR-0066)
- [x] Khám sức khỏe hệ thống (ADR-0066)

## Phase 3

- [x] Tổ chức, thương hiệu, dự án, chiến dịch, nội dung, biến thể, tài khoản, vai trò; dữ liệu cũ vào thương hiệu mặc định
- [x] Phạm vi bắt buộc, khóa ngoại, trigger; kiểm thử rò rỉ duyệt mọi đường API (ADR-0067)
- [x] Tách việc, sản phẩm, bộ nhớ, tri thức, tư liệu, dự án, lịch, thùng rác, cache AI
- [x] Màn khách hàng và thương hiệu, bộ chọn thương hiệu
- [ ] Đăng nhập cho người dùng khác: để sau (ADR-0063)

## Phase 4

- [x] Hiểu yêu cầu tiếng Việt, nạp hồ sơ thương hiệu, lập kế hoạch có lọc nội dung bịa
- [x] Duyệt rồi mới tạo chiến dịch; dựng lần lượt, thử lại, tạm dừng, dựng lại, bỏ
- [x] Chú thích riêng cho từng nền tảng; báo cáo sản xuất
- [x] Màn AI Manager là màn đầu tiên

## Phase 5: việc kế tiếp, theo thứ tự

- [x] Kiểu video bài học tiếng Nhật với nhân vật tranh gốc, tự chấm hình trước khi báo xong; AI Manager chọn đúng kiểu hoặc nói chưa làm được (ADR-0069)
- [x] Nhiều kênh: hồ sơ kênh, thư viện 20 định dạng, chọn theo kênh, tiêu chí duyệt riêng, màn "Kênh của tôi" (ADR-0070)
- [ ] Bộ dựng chữ động (`local_studio`) còn khung trống lúc chuyển cảnh và mở màn yếu: sửa trước, vì chín định dạng cùng dùng; rồi áp bước tự chấm `look.py`
- [ ] Định dạng thử nghiệm `language-memory` (mẫu "ta mà gõ", 2026-12-30): chờ chủ sở hữu duyệt. Mã mẫu ở `D:\Dl\PAOS\mau-video\nguon-meo`. Không lấy làm mặc định
- [ ] Bộ dựng đọc nhân vật, giọng, phong cách hình của kênh; giao việc tự động cho hoạt hình, đọc truyện, review, quảng cáo
- [ ] Dựng lại từng cảnh hỏng thay vì cả video, cho bộ dựng bài học
- [ ] Màn soạn và sửa bài học (câu, món đồ, nhân vật, bối cảnh); thêm bài ngoài 10 bài đầu
- [ ] Thay thành phần phi thương mại trong thử đồ (`fashn-human-parser`)
- [ ] Sửa ý, chú thích ngay trên màn AI Manager; dạng ảnh và bài viết, không chỉ video
- [ ] Một nội dung ra nhiều khung hình; ảnh đại diện; kiểm chất lượng tệp
- [ ] Nghiên cứu chủ đề (cài plugin, SearXNG) làm đầu vào cho kế hoạch

## Giới hạn đã biết

- Câu tiếng Nhật trong bộ bài do AI soạn, chưa có người bản ngữ xem.
- AI Manager viết bằng mô hình nhỏ trên máy: khoảng một phút mỗi ý, câu chữ cần bạn đọc lại.

- Mười bảy agent là bước lớn (thường một bước mỗi workflow), nên tắt máy giữa lúc dựng vẫn làm lại bước đó; phần cảnh quay đã có cache thì không dựng lại.
- Sao lưu nằm cùng ổ với dữ liệu cho tới khi bạn đặt `backup_dir` sang ổ khác. Video và ảnh không nằm trong bản sao.
- Lịch chỉ chạy khi PAOS đang bật. Máy tắt qua giờ hẹn thì chạy bù một lần trong 12 giờ, quá hạn thì ghi "bỏ lỡ".
- Máy đang ngủ thì PAOS không tự đánh thức; giờ hẹn được chạy bù khi máy thức.
- Bước duyệt và kho token đã có nhưng chưa nơi nào dùng cho tới khi có đăng bài (Phase 6).
- Token không nằm trong bản sao lưu: đổi máy thì phải kết nối lại tài khoản.
- Thùng rác không trả lại dung lượng ổ đĩa cho tới khi hết 30 ngày.

## Chờ chủ dự án

- Trước Phase 6: tạo ứng dụng nhà phát triển trên từng nền tảng và đăng nhập tài khoản thật.
- Thành phần phi thương mại ở [sổ mã nguồn mở](OPEN_SOURCE_REGISTRY.md): thay hoặc tắt trước khi làm cho khách.
