# Trạng thái triển khai

Cập nhật 2027-01-01. Đọc tệp này trước khi bắt đầu một phiên làm việc mới.

| Phase | Trạng thái |
|---|---|
| 1. Kiểm toán, kiến trúc | Xong ([báo cáo](23-phase01-system-audit.md)) |
| 2. Hạ tầng lõi | Xong |
| 3. Nhiều khách hàng, nhiều thương hiệu | Xong |
| 4. AI Manager trung tâm | Xong |
| 5. Nội dung và media | Xong, trừ ba mục chờ chủ sở hữu quyết |
| 6. Đăng bài | **Đang làm**: YouTube đã đăng thật (riêng tư) 2027-01-01; Facebook, TikTok chưa nối |
| 7. Số liệu, đánh giá | Mã xong, chờ bài thật để có số liệu |
| 8. Tối ưu | Một phần: chọn định dạng theo kết quả |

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
- [x] Bộ dựng mới cho chín định dạng, theo người dẫn, giọng, màu, tranh, nhạc của kênh; tự chấm hình (ADR-0071)
- [x] Chỉ dựng lại cảnh hỏng hoặc cảnh vừa sửa, cho cả video bài học
- [x] Viết theo tư liệu; sửa lời, chữ lớn, tranh, chú thích ngay trên màn
- [x] Khung dọc và ngang, ảnh bìa, bộ ảnh
- [x] Màn Bài học; 17 bài soạn sẵn, đã xem hình cả 17
- [ ] Định dạng thử nghiệm `language-memory` (mẫu "ta mà gõ"): chờ chủ sở hữu duyệt. Mã mẫu ở `D:\Dl\PAOS\mau-video\nguon-meo`. Không lấy làm mặc định
- [ ] Thay thành phần phi thương mại trong thử đồ (`fashn-human-parser`): cần tải mô hình khác, chờ chủ sở hữu đồng ý
- [ ] Nghiên cứu chủ đề trên mạng (SearXNG): cần cài thêm dịch vụ, chờ chủ sở hữu đồng ý

Để lại cho Phase 7 và 8 vì cần số liệu thật: nhu cầu, đối thủ, phản hồi, lượt xem. Năm định dạng chưa có cách dựng (phim tài liệu, phỏng vấn, giải trí ngắn,
bài giảng dài, mẹo nhớ từ) và bốn định dạng làm ở màn riêng (hoạt hình, đọc truyện, phim quảng cáo, review sách) cần tư liệu quay hoặc kịch bản của bạn.

## Phase 6

- [x] Hàng chờ đăng bền, không đăng trùng, đọc lại mới báo đã lên (ADR-0072)
- [x] YouTube, Facebook Reels, TikTok (bản nháp); hẹn giờ; nối lại khi token hỏng
- [x] Màn Đăng bài; nút Đăng ở nội dung đã duyệt
- [x] YouTube: nối thật bằng app Personal, đăng thử một bài riêng tư, đọc lại được từ YouTube (2027-01-01)
- [x] Facebook, TikTok: đã nối thật cho JPN Conversation (2027-01-01)
- [ ] Facebook, TikTok: đăng thật bài đầu tiên
- [ ] Ảnh bìa riêng cho YouTube; đăng bộ ảnh

- [x] Tự động đăng ba mức theo kênh (ADR-0073)
- [x] YouTube: chọn Shorts, video ngang hoặc cả hai (ADR-0074)
- [x] Đăng thẳng video có sẵn, không qua AI Manager (ADR-0075)
- [x] Xóa thật mọi dữ liệu tự tạo, theo dõi việc đã giao, thông báo (ADR-0076)
- [x] AI Manager đọc đề bài viết sẵn, chủ đề gõ trống, nhiều đề bài một lần; bài mẫu câu tiếng Nhật (ADR-0077)
- [x] Một màn xem, duyệt, chọn bản dọc hoặc ngang cho từng nơi, đăng; tự viết thông tin bài đăng (ADR-0078)
- [x] Đọc đề bài viết tự do, cảnh cách dùng, nói liền cả đoạn, bài tập; menu đứng yên, giao diện sáng tối (ADR-0079)
- [x] Hội thoại từng người nói, đổi nhân vật và giọng theo video, nghĩa tiếng Anh, Hoạt hình kể chuyện tự hiểu đề bài (ADR-0080)
- [x] Cài lên máy Mac trắng bằng một lệnh, kiểm trên máy Mac của GitHub (ADR-0081)
- [ ] Facebook: đăng video khung ngang

## Phase 7 và 8

- [x] Tự đọc lượt xem, thích, bình luận, chia sẻ, tỷ lệ xem; màn Đánh giá (ADR-0073)
- [x] AI Manager làm nhiều hơn định dạng được xem tốt
- [ ] Kiểm với số liệu thật sau khi nối tài khoản
- [ ] Học theo giờ đăng và chuyên mục (hiện mới nhận xét, chưa tự đổi)

Kiểu hình của bộ dựng `present` đã được chủ sở hữu duyệt ngày 2027-01-01.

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
