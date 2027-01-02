# Hướng dẫn sử dụng & Luồng dự án

> Tài liệu SỐNG — cập nhật mỗi khi có chức năng mới (P-CLOSE của mỗi lát cắt), không phải ảnh chụp một lần. Khác với `docs/00-20` (đặc tả thiết kế, ổn định), file này mô tả **thực trạng chạy được hôm nay**, cùng nhóm với `docs/backlog.md`/`docs/environment-baseline.md`. Cập nhật gần nhất: lát cắt **P-M5-4** (2026-08-16) — Privacy Filter: `Router.call(..., contains_private_l3=True)` chặn vô điều kiện mọi provider `class: cloud` (kiểm bằng test đối kháng), `paosctl memory forget` (xóa cứng thật, ADR-0029) + `export`/`import` JSON. **Đóng phạm vi lát cắt Milestone 5** (P-M5-0 → P-M5-4).

---

## Tài liệu 1 — Hướng dẫn sử dụng hệ thống

PAOS là một "hệ điều hành AI cá nhân" chạy trên máy của chính bạn (local-first) — nhận yêu cầu bằng ngôn ngữ tự nhiên/API, tự lên kế hoạch, tự gọi đúng công cụ (LLM, tạo ảnh, giọng nói...), tự chấm điểm kết quả, và luôn giải thích được vì sao nó quyết định như vậy.

### 1.1 Cài đặt & khởi động

Máy Mac: xem [Cài PAOS lên MacBook](cai-dat-mac.md), một lệnh cài hết.

```bash
pip install -e ".[dev]"   # 1 lần, cài paosd/paosctl vào PATH
```

```bash
# Terminal 1 — chạy daemon nền, cổng 127.0.0.1:8787
paosd

# Terminal 2 — kiểm tra + dùng thử
paosctl doctor
# ✓ paosd OK tại http://127.0.0.1:8787
```

### 1.1b Xem PAOS bằng giao diện (cửa sổ app, không cần terminal)

```powershell
paosctl app      # tự bật paosd nếu chưa chạy, rồi mở cửa sổ PAOS (Edge/Chrome ở chế độ app)
paosctl demo     # (tùy chọn) nạp vài dữ liệu mẫu để các màn hình có gì để xem
```

Giao diện là trang web phục vụ ngay từ `paosd` tại `http://127.0.0.1:8787/` — chạy hoàn toàn trên máy, không CDN, không gửi dữ liệu đi đâu. 8 màn hình ở thanh bên:

| Màn hình | Cho bạn thấy |
|---|---|
| **Tổng quan** | PAOS có đang chạy không, bao nhiêu việc đang chạy/đã xong/lỗi, số sự kiện, sản phẩm, tri thức, bộ nhớ, chi phí tháng; sơ đồ một yêu cầu đi qua các bước; việc và hoạt động mới nhất |
| **Công việc** | Bảng tiến trình tự làm mới; **khung “Giao việc mới”** (tóm tắt văn bản, nghiên cứu chủ đề); nút Hủy; bấm số bất kỳ để xem vì sao |
| **Giải thích** | Toàn bộ sự kiện của một việc theo thứ tự + các quyết định (chọn workflow/provider) và lý do |
| **Sản phẩm** | Mọi thứ PAOS đã tạo; so sánh bản gốc với bản bạn sửa tay |
| **Tri thức** | Hỏi “PAOS đã biết gì về…”, sở thích đã học, đồ thị tri thức kèm nguồn gốc từng liên kết, nút Quên |
| **Bộ nhớ** | 5 tầng L0–L4, mục nào hết hạn lúc nào (L4 tự hết hạn), nút Quên |
| **Sự kiện** | Nhật ký mọi việc PAOS làm, có lọc, bấm để xem chi tiết; sự kiện không giao được |
| **Hệ thống** | Provider (có sẵn sàng không — ví dụ Ollama chưa bật sẽ báo rõ), capability, agent, workflow, plugin (bật/tắt), chính sách YAML, chi phí tháng |

### 1.1c Dữ liệu và video được lưu ở đâu — đổi được

Mọi thứ nằm trong **một thư mục dữ liệu** (mặc định `<repo>\workspace`): `.paos\state.db` (cơ sở dữ liệu), `artifacts\<mã-việc>\` (sản phẩm: kịch bản, phụ đề, video…), `plugins\`. Đổi sang nơi bạn muốn:

```powershell
paosctl config set data_dir D:\Dl\PAOS\DB
paosctl config show      # xem đang dùng gì và lấy từ đâu (env / file / mặc định)
```

hoặc mở giao diện → **Cài đặt & lưu trữ** → sửa → **Lưu & khởi động lại**. Cũng đổi được `docs_dir`, `port`, `searxng_url`. File cấu hình: `%USERPROFILE%\.paos\config.json`; biến môi trường `PAOS_DATA_DIR`… thắng file. Đổi thư mục = bắt đầu dữ liệu trống ở nơi mới (dữ liệu cũ không bị xóa; muốn mang theo dùng `paosctl export`/`import`).

Xem kết quả: màn **Sản phẩm** (hoặc bấm "Xem kết quả" ở màn Công việc) hiện nội dung ngay trên web, cho biết đường dẫn file thật, có nút Tải về / Mở thư mục. Tạo video: màn Công việc → "Tạo video" → ra file `video.mp4` thật (xem mục 1.1d).

### 1.1d Dựng video thật trên máy + tắt hệ thống

Từ ADR-0039, "Tạo video" cho ra **file .mp4 thật** (1280x720, H.264 + AAC) hoàn toàn offline: kịch bản (Ollama) → ảnh từng cảnh (ffmpeg) → giọng đọc tiếng Việt (Piper) → ghép + phụ đề đốt vào hình (ffmpeg). Phụ đề được co giãn khớp thời lượng giọng đọc thật.

```powershell
paosctl media status   # máy đã đủ công cụ chưa?
paosctl media setup    # cài phần còn thiếu: ffmpeg, piper + giọng Việt, Ollama + model qwen2.5:3b
```

Một câu lệnh: `paosctl video "Giới thiệu PAOS là gì" --open` → in đường dẫn file .mp4 và mở thư mục chứa nó.

**Ra `video.txt` thay vì `video.mp4`?** paosd đang chạy là bản cũ (hoặc thiếu công cụ). `paosctl app` tự phát hiện bản cũ và bật lại; bản quá cũ không tự tắt được thì lệnh in ra cách tắt tay.

**Dùng ảnh sản phẩm / clip người thật của bạn:** màn Công việc → Tạo video → khung "Ảnh sản phẩm / clip" → chọn file, xem trước, bấm "Chọn" theo đúng thứ tự cảnh → Giao việc. PAOS không tự tạo người thật.

```mermaid
flowchart LR
  U[Ảnh / clip của bạn] --> K[(Kho media)] --> P[Xem trước, chọn thứ tự]
  P --> R[ffmpeg: ảnh chuyển động + clip + giọng đọc + phụ đề] --> V[video.mp4]
```

### Hẹn giờ, xóa và sao lưu (ADR-0061, 0062, 0076)

**Hẹn giờ**: màn Công việc → điền việc → chọn giờ ở "Hẹn giờ" → Giao việc. Có thể lặp hằng ngày hoặc hằng tuần. Khung
"Lịch chạy" cho tạm dừng, bật lại, xóa. PAOS phải đang bật; máy tắt qua giờ hẹn thì bật lại trong 12 giờ sẽ chạy bù một lần.

**Xóa**: mọi thứ bạn tạo đều có nút Xóa (việc, video, chiến dịch, dự án, ảnh, lịch, bài lỗi, kênh). Xóa là mất ngay cả trên
ổ đĩa, không lấy lại được. Thứ đã gắn với mạng xã hội thì PAOS giữ lại và nói rõ lý do. Xóa cả kênh phải gõ đúng tên kênh.
Thứ bạn xóa trước đây còn nằm ở Cài đặt → Thùng rác cũ: khôi phục, hoặc "Xóa hết thùng rác".

**Sao lưu**: tự chạy mỗi ngày, giữ 14 bản, gồm cơ sở dữ liệu và các dự án (không gồm video, ảnh). Nên đặt "Thư mục sao
lưu" ở Cài đặt sang ổ khác với dữ liệu. Khôi phục: `paosctl stop`, rồi `paosctl backup list` và `paosctl backup restore <tên bản>`.

```mermaid
flowchart LR
  L[Lịch] -->|tới giờ, tạo đúng một lần| Q[Hàng đợi] --> V[Chạy từng bước]
  V -->|tắt máy giữa chừng| R[Bật lại: dùng lại bước đã xong] --> V
  V --> S[Sản phẩm] -->|xóa| T{Đã gắn mạng xã hội?}
  T -->|chưa| X[Mất hẳn, cả trên đĩa]
  T -->|rồi| G[Giữ lại, nói rõ bài nào]
```

### Duyệt việc, tự bật, sức khỏe hệ thống (ADR-0064 đến 0066)

- **Tự bật cùng Windows**: Cài đặt → "Tự bật cùng Windows" → Bật. PAOS chạy ngầm mỗi khi bạn đăng nhập, nên lịch và sao lưu
  vẫn chạy khi bạn không mở cửa sổ. Tắt ở cùng chỗ, hoặc ở Task Manager → Startup.
- **Chờ bạn duyệt**: việc cần hỏi ý bạn hiện ở màn Tổng quan và Công việc với nút Duyệt, Từ chối. Quá hạn mà chưa trả lời là từ chối.
- **Hủy việc** nay dừng hẳn việc dựng hình đang chạy, trả lại CPU và GPU.
- **Sức khỏe hệ thống** ở màn Tổng quan và Cài đặt, hoặc `paosctl doctor`: mục nào có vấn đề đều ghi cách sửa.

### AI Manager (ADR-0068) — màn đầu tiên

Gõ yêu cầu bằng tiếng Việt, ví dụ "Làm 5 video TikTok về cà phê phin, từ ngày mai lúc 9 giờ". Khoảng một phút mỗi ý sau, kế hoạch hiện ở
khung "Chờ bạn duyệt". Bấm Duyệt thì PAOS dựng từng video; bảng bên dưới cho xem video, chép chú thích, duyệt, dựng lại hoặc bỏ. Gõ "tình hình tới
đâu" để nghe báo cáo. Video dựng xong thì bấm *Xem, duyệt và đăng*.

```mermaid
flowchart LR
  Y[Yêu cầu bằng lời] --> H[Mã đọc số lượng, ngày, nền tảng] --> V[AI viết ý] --> L[Mã lọc ý bịa, ý trùng]
  L --> D{Bạn duyệt?} -->|có| S[Dựng từng video] --> X[Bạn xem, chép chú thích]
  D -->|không| K[Không tạo gì]
```

### Video bài học tiếng Nhật (ADR-0069)

Ở màn AI Manager, giao việc bằng lời, ví dụ: *Tạo chiến dịch 7 ngày cho Facebook và TikTok, mỗi ngày 1 video hội thoại tiếng Nhật*.

```mermaid
flowchart LR
  A[Bạn giao việc] --> B[Chọn bài chưa làm trong bộ bài của kênh]
  B --> C[Bạn đọc từng câu Nhật và duyệt]
  C --> D[Giọng Nhật, bối cảnh, nhân vật cử động]
  D --> E{Tự chấm: khung trống, đứng hình, tiếng}
  E -->|đạt| F[Chờ bạn xem]
  E -->|hỏng| G[Dựng lại một lần, rồi báo bạn]
```

- Mỗi video dài khoảng 30 giây, dựng khoảng 3 đến 4 phút, hoàn toàn trên máy.
- Mỗi thương hiệu không bị lặp bài. Hết bài thì AI Manager nói rõ.
- Câu tiếng Nhật do AI soạn: nên nhờ người giỏi tiếng Nhật xem trước khi đăng.
- Cài nhân vật lần đầu: `python -m providers.local_lesson.cast <ảnh bảng 10 nhân vật>`.

### Kênh của tôi (ADR-0070)

Mỗi kênh có hồ sơ, định dạng, tư liệu, lịch và tiêu chí duyệt riêng. Vào **Kênh của tôi** để xem mọi kênh một chỗ, thêm kênh, sửa hồ sơ.

```mermaid
flowchart LR
  A[Chọn kênh] --> B[Giao việc bằng lời] --> C[AI Manager đọc hồ sơ kênh]
  C --> D[Chọn định dạng hợp kênh] --> E[Bạn duyệt kế hoạch] --> F[Dựng] --> G[Bạn kiểm theo tiêu chí của kênh]
```

- **Bắt buộc:** *Lĩnh vực* và *Khán giả mục tiêu*. Thiếu thì AI Manager không nhận việc.
- **Định dạng được dùng:** bật những kiểu hợp kênh. Không bật gì thì AI Manager luân phiên các kiểu dùng chung.
- **Gọi tên định dạng** trong yêu cầu thì được làm đúng kiểu đó: *Làm 2 video so sánh và câu đố*.
- Kiểu chưa làm được thì AI Manager nói rõ, không làm kiểu khác thay.
- **Duyệt video:** bấm *Kiểm và duyệt*, xác nhận từng tiêu chí của kênh rồi mới duyệt được.
- *Thư viện định dạng* ở cuối màn cho biết kiểu nào làm được ngay, kiểu nào chưa.

### Video của kênh, tư liệu và sửa nội dung (ADR-0071)

```mermaid
flowchart LR
  T[Tư liệu bạn dán vào] --> V[AI viết theo định dạng] --> D[Bạn duyệt] --> C[Dựng từng cảnh]
  C --> X[Xem video, ảnh bìa, bộ ảnh] --> S{Cần sửa?} -->|sửa một ý| C
  S -->|ổn| K[Kiểm và duyệt]
```

- **Hình thức của kênh:** ở *Kênh của tôi*, mục *Hình và tiếng*, chọn người dẫn, giọng, bảng màu, phong cách tranh, nhạc. Không chọn người dẫn thì video không có nhân vật.
- **Tư liệu để AI dựa vào:** dán vào ô dưới khung giao việc, AI chỉ dùng dữ kiện ở đó. Tư liệu dùng mãi thì để ở *Tư liệu nền của kênh*. *Đánh giá* và *Phân tích tin* bắt buộc có tư liệu.
  Mỗi dòng một dữ kiện; với video đánh giá ghi nhãn *Được: … / Chưa được: … / Hợp với: …*. Lúc duyệt, dưới mỗi câu có dòng tư liệu gốc để so.
- **Ảnh thật của bạn:** nên chọn ở *Dùng ảnh của tôi* khi đánh giá một món hàng cụ thể, vì tranh vẽ chỉ giống loại đồ đó chứ không đúng món của bạn.
- **Sửa:** bấm *Sửa* ở dòng nội dung để đổi lời, chữ lớn, hoặc vẽ tranh khác. Chỉ cảnh đã đổi phải dựng lại.
- **Khung hình:** TikTok, Facebook ra khung dọc; YouTube ra khung ngang. Chọn cả hai thì có cả hai tệp.
- **Ảnh bìa và bộ ảnh** nằm trong sản phẩm của việc, dùng để đăng dạng ảnh.

### Đăng bài (ADR-0072)

```mermaid
flowchart LR
  N[Nối tài khoản, một lần] --> D[Duyệt video] --> B[Bấm Đăng, chọn nơi và giờ] --> G[PAOS gửi] --> K{Đọc lại thấy bài?}
  K -->|có| L[Đã lên] 
  K -->|chưa| C[Đợi, kiểm tiếp]
```

- Màn **Tài khoản & hàng đăng** có sẵn từng bước nối YouTube, Facebook, TikTok. Bạn đăng nhập trên trang của họ; PAOS không thấy mật khẩu.
- **Mỗi kênh một bộ tài khoản.** Một tài khoản không nối được vào hai kênh.
- **Hẹn giờ:** YouTube và Facebook giữ giờ hộ nên máy tắt vẫn lên. TikTok thì máy phải bật.
- **TikTok:** PAOS gửi bản nháp vào Hộp thư. Bạn mở TikTok, dán chú thích rồi bấm đăng.
- **"Đã lên"** nghĩa là PAOS đã đọc lại được bài. *Cần bạn mở xem* nghĩa là quá 24 giờ chưa thấy.

### Làm video hội thoại (ADR-0080)

Viết mỗi lời một dòng, có tên người nói. Mỗi người đọc đúng lời của mình, một lần:

```text
Tạo video hội thoại giữa Minh và Lan.
Bối cảnh: lớp học tiếng Nhật.
Minh: はじめまして。ミンです。
Lan: はじめまして。ランです。
Cuối video nhắc lại:
はじめまして。
```

- **Nhân vật và giọng** tự đổi theo từng video. Muốn chọn thì ghi thêm, ví dụ *Nhân vật: ông và cô gái tóc vàng*. Có: anh áo vest,
  anh đeo kính, chàng trai tóc vàng, ông, cô gái áo hồng, chị công sở, cô gái tóc vàng, bà.
- **Thêm nghĩa tiếng Anh**: tích ô này để mỗi lời có thêm một dòng tiếng Anh cho người xem nước ngoài.
- **Màn Hoạt hình kể chuyện**: dán đề bài rồi bấm *⚡ Hiểu và viết kịch bản giúp tôi*. PAOS tự chọn hình thức, ngôn ngữ, khung hình;
  bạn đọc lại, xác nhận, rồi bấm *Tạo video*.

```mermaid
flowchart LR
  A[Dán đề bài] --> B[Tự hiểu: ai nói, tiếng gì, ở đâu] --> C[Kịch bản, nghĩa Việt và Anh] --> D[Bạn xác nhận] --> E[Dựng cắt cảnh theo người nói]
```

### Giao diện sáng, tối (ADR-0079)

Nút ở cuối menu trái: *Theo máy*, *Sáng*, *Tối*. Menu luôn đứng yên khi bạn cuộn nội dung bên phải.

### Ba cách giao việc cho AI Manager (ADR-0077)

1. **Gõ một chủ đề**: `3 câu chào hỏi người Nhật dùng hằng ngày`. PAOS hiểu là làm một video.
2. **Một câu giao việc**: `Làm 3 video, mỗi video 3 câu xin lỗi, từ ngày mai lúc 20 giờ`.
3. **Dán nguyên đề bài** có các mục CHỦ ĐỀ, NỘI DUNG, KẾT THÚC… Dán nhiều đề bài một lúc cũng được, mỗi đề bài bắt đầu bằng
   `Video số 1`, `Video số 2`.

Câu tiếng Nhật bạn viết được giữ nguyên từng chữ. Viết kiểu nào cũng được, ví dụ:

```text
1. こんにちは。
   Cách đọc: Konnichiwa
   Nghĩa: Xin chào (ban ngày)
```

```text
1. 私（わたし）はミンです。
Tôi là Minh.
```

Viết gọn `こんにちは (Konnichiwa) – Xin chào` cũng hiểu. Không ghi cách đọc thì máy tự thêm; không ghi nghĩa thì máy dịch và báo
bạn kiểm. Dặn *giải thích cách dùng*, *cho nhân vật thực hành*, *kết thúc bằng bài tập* thì video có thêm đúng các phần đó.
Từ vựng và mẫu câu để ở ô *Tư liệu*. Lời dặn nào chưa làm được, kế hoạch ghi rõ.

 Chỉ đưa chủ đề thì PAOS lấy câu trong kho: chào hỏi, tạm biệt, cảm ơn,
xin lỗi, làm quen, ăn uống, mua sắm, hỏi đường, nhờ giúp đỡ, khen ngợi, nơi làm việc, khám bệnh. Chủ đề khác: tích *Viết ý bằng
ChatGPT* hoặc dán sẵn câu.

### Theo dõi việc đã giao và thông báo (ADR-0076)

Màn **AI Manager**, khung *Việc đã giao*: mỗi việc cho thấy đang ở bước nào và trạng thái hiện tại. *Xem chi tiết* mở kế hoạch,
từng video, các bài đã đăng và nhật ký. Nút làm được tùy lúc: *Dừng*, *Chạy tiếp*, *Sửa và giao lại*, *Xóa*.

```mermaid
flowchart LR
  A[Đã nhận] --> B[Lập kế hoạch] --> C[Bạn duyệt kế hoạch] --> D[Dựng video] --> E[Bạn duyệt video] --> F[Đăng]
```

**Chuông Thông báo** ở góc trái gom mọi kênh của bạn: việc chờ duyệt, video xong, việc lỗi, bài đã lên hoặc hỏng, tài khoản
cần nối lại. Bấm vào là mở đúng chỗ, kể cả ở kênh khác. Chọn *Tự xóa* sau 1, 3, 7, 30 ngày hoặc không tự xóa.

### Xem và đăng video vừa dựng (ADR-0078)

Dựng xong, bấm vào thông báo, hoặc mở **Xem & đăng video** rồi bấm *Xem và đăng*. Một màn có đủ:

1. Xem cả bản dọc và bản ngang, tải về được.
2. Tích *Tôi đã xem video*.
3. Chọn nơi đăng. Shorts và Facebook dùng bản dọc, YouTube video thường dùng bản ngang, TikTok chọn bản nào cũng được.
4. Tiêu đề, mô tả, hashtag đã viết sẵn theo nội dung video, riêng cho từng nơi. Sửa được, hoặc bấm *Viết lại tự động*.
5. Để trống giờ là đăng ngay. Bấm *Duyệt và đăng*, hoặc *Chỉ duyệt, đăng sau*.

```mermaid
flowchart LR
  D[Dựng xong] --> N[Thông báo] --> X[Xem hai bản] --> C[Chọn nơi và bản] --> T[Thông tin viết sẵn] --> P[Duyệt và đăng]
```

### Đăng video có sẵn (ADR-0075)

1. Chọn đúng kênh ở góc trên bên trái, mở màn *Đăng video*.
2. Chọn một video, hoặc hai bản của cùng nội dung: một dọc, một ngang.
3. Điền tiêu đề, mô tả, hashtag. Muốn mỗi nơi một lời khác thì mở *Viết riêng cho từng nơi*.
4. Tích nơi đăng. Nơi nào không nhận video này thì PAOS ghi rõ vì sao.
5. Để trống giờ là đăng ngay. Theo dõi kết quả ở màn *Tài khoản & hàng đăng*.

### Tự động đăng và đánh giá (ADR-0073)

- **Cụm kênh:** mỗi kênh trong PAOS là một cụm gồm một tài khoản YouTube, một Trang Facebook và một tài khoản TikTok. Một nội dung làm ra được đăng lên cả
  cụm. Màn *Tài khoản & hàng đăng* hiện mọi cụm một lúc; mã ứng dụng khai một lần, tài khoản thì nối riêng từng cụm.
- **Tự động đăng:** ở *Kênh của tôi*, mục *Đăng bài*, chọn một mức: bấm từng bài; duyệt video xong tự lên lịch; duyệt kế hoạch là dựng và đăng luôn.
  Mức này chỉ áp dụng cho kế hoạch duyệt từ lúc đó trở đi, và được ghi rõ trong bản kế hoạch.
- **YouTube, Shorts hay video ngang:** lúc bấm *Kiểm và duyệt* và trong hộp *Đăng*, tích Shorts, video thường, hoặc cả hai. Đặt sẵn cho kênh ở *Kênh của
  tôi*, mục *Khung hình trên YouTube*. Video cũ chỉ có một khung thì bấm *Dựng đủ dọc và ngang* trước (ADR-0074).
- **Đánh giá:** PAOS tự đọc số liệu. Màn *Đánh giá* so mỗi bài với bài khác của cùng kênh ở mốc 24 giờ, gợi ý nên đổi gì. Dưới 3 bài thì chưa so được.
- **AI Manager** làm nhiều hơn định dạng được xem tốt, và ghi lý do trong kế hoạch.

### Bài học tiếng Nhật của kênh

Màn **Bài học**: xem 17 bài soạn sẵn, sửa bài cho riêng kênh đang làm, hoặc soạn bài mới. Bài chưa đúng khuôn được lưu làm nháp và AI Manager không dùng.

### Khách hàng và thương hiệu (ADR-0067)

Màn **Khách hàng** dành cho việc bạn làm cho người khác, để thêm khách, thêm thương hiệu và điền hồ sơ (khách mục tiêu, giọng điệu, điều cần tránh). Chọn thương hiệu
đang làm ở đầu thanh bên: mọi màn chỉ còn dữ liệu của thương hiệu đó. Dữ liệu bạn có từ trước nằm ở thương hiệu "Mặc định".
Thương hiệu mới mặc định không gửi nội dung ra ChatGPT; bật ở hồ sơ nếu muốn. Không có nút xóa thương hiệu, chỉ lưu trữ và mở lại.

### Studio video (ADR-0042)

Vào **Studio video**: đặt tên → điền brief (Thông điệp, Khách hàng, Sản phẩm, Phong cách, Ưu đãi, Giá, Kêu gọi) → chọn ảnh/clip → **① Lập phân cảnh** → sửa → **▶ Xem trước** → **⚡ Dựng bản cuối**.

```mermaid
flowchart LR
  B[Brief + ảnh/clip] --> P[Phân cảnh] --> E[Sửa chữ, lời, ảnh, thứ tự, hiệu ứng, giọng] --> X[Xem trước] --> V[video.mp4 + phụ đề + giọng đọc]
```

- **Giọng của bạn:** bấm 🎤 Ghi giọng ở từng cảnh, hoặc chọn file tiếng đã tải lên.
- **Tách người khỏi nền:** tích "Tách người" (mô hình U²-Net chạy trên máy, `paosctl media setup` tải một lần); nếu tách sai thì kéo chuột khoanh quanh người trên ảnh.
- **Timeline:** kéo khối để đổi thứ tự, kéo mép phải để đổi độ dài cảnh.
- **Keyframe:** ở "Máy quay" chọn "Tự chỉnh (keyframe)", đặt mức phóng và vị trí theo từng mốc.
- **🎲 Lời khác:** sinh bộ lời thoại khác. PAOS không dùng AI viết lời, nên hãy sửa cho đúng ý.
- Không tự làm người trong ảnh tĩnh đi lại được; muốn người hoạt động thật hãy đưa clip.

### Tạo video nhanh (ADR-0046) — màn mặc định

**Thả ảnh sản phẩm** → **chọn mẫu** (rê chuột để xem video mẫu) → bấm **✨ Tạo**. Không có gì tự chạy.

```mermaid
flowchart LR
  A[1. Ảnh sản phẩm] --> B[2. Chọn mẫu] --> C[3. Bấm Tạo] --> D[Video nét 1080x1920]
```

#### Người mẫu AI trong mọi video (ADR-0047, ADR-0048)

Cài một lần (~8,5 GB, cần GPU NVIDIA): `paosctl ai setup`.

```mermaid
flowchart LR
  A[Thả ảnh sản phẩm] --> B[Chọn mẫu] --> C[Bấm Tạo]
  C --> D{Món này đã mặc thử?}
  D -- chưa --> E[Người mẫu mặc thử<br/>7-12 phút trên GTX 1050] --> F[Dựng cả loạt video]
  D -- rồi --> F
```

- Người mẫu AI nữ được chọn sẵn; đổi sang nam, ảnh người thật (đã đồng ý) hoặc **Chỉ sản phẩm**.
- **Xem trước mặc thử** nếu muốn ngắm ảnh trước khi dựng; **Người khác** để đổi gương mặt.
- Người mẫu AI lắc hông, nghiêng đầu, thở, nhún theo nhịp — không bước đi hay vung tay. Ảnh người
  thật giữ nguyên dáng, chỉ lia máy.
- Giày, túi: chưa mặc thử được, video chỉ có sản phẩm. Ảnh người có vẻ dưới 18 tuổi bị từ chối.

> Bộ tách vùng cơ thể đang dùng **không cho phép dùng thương mại** (giấy phép NVIDIA) — xem ADR-0047
> trước khi đăng ảnh mặc thử để bán hàng.

### Hoạt hình kể chuyện (ADR-0053)

Màn **Hoạt hình kể chuyện** đi theo 8 bước: nhập tiếng Việt → chọn 1 trong 10 hình thức (hội thoại, kể
chuyện, bài học, giải thích, phân tích, so sánh, tranh luận, tài liệu, bản tin, sản phẩm) → chọn ngôn ngữ
(Việt, Anh, Nhật, Trung, Hàn) → AI viết và dịch → **bạn đọc, sửa, xác nhận** → chọn hình, giọng, phụ đề →
tạo video → xem và tải.

- Video chỉ được tạo từ đúng bản bạn đã xác nhận; sửa một chữ là phải xác nhận lại.
- "Dịch ngược" là nghĩa tiếng Việt của đúng câu sẽ được đọc, để bạn kiểm khi không biết thứ tiếng đó.
- Dòng màu vàng ở bước 5 là chỗ cần bạn soát, ví dụ con số không có trong nội dung bạn nhập.
- Cài giọng Anh, Nhật, Hàn, Trung một lần: `python -m providers.local_voice.polyglot`.

```mermaid
flowchart LR
  A[Chữ tiếng Việt] --> B[Viết theo hình thức]
  B --> C[Dịch và dịch ngược]
  C --> D{Bạn xác nhận?}
  D -- sửa --> C
  D -- đồng ý --> E[Vẽ cảnh, thu giọng]
  E --> F[Nhân vật diễn, phụ đề, bảng minh họa]
  F --> G[Video và file phụ đề]
```

**Đã có bản dịch (ADR-0060)**: ở bước 3, chọn ngôn ngữ rồi bấm **📋 Tôi đã có bản dịch** và dán câu dịch vào ô bên dưới,
mỗi lời một dòng, cùng thứ tự với bước 1. Nếu ở bước 1 đã có cả hai thứ tiếng thì để trống ô đó. **🔍 Kiểm tra bản dịch**
cho biết ghép được bao nhiêu lời, thiếu lời nào. Máy không dịch và không sửa chữ nào của bạn.

**Rời đi lúc máy đang làm**: cứ về danh sách, mở video khác hay tải lại trang. Danh sách hiện phần trăm, xong thì video
nằm đúng dự án của nó, ở đầu trang.

**Vật trong hình (ADR-0059)**: ở bước 5, dưới mỗi lời có ô "Vật trong hình". Máy tự nhận "đây là quyển sách", "kia là
cái túi" và cho vật đó hiện trong tay người nói hoặc ở đằng xa, kèm cảnh cận có tên gọi. Bạn đổi được vật, chỗ đứng,
hoặc bấm "＋ Ảnh của tôi" với món máy chưa có hình.

**Tên nhân vật**: video tiếng Nhật, Hàn, Trung có ô "Tên nhân vật bằng tiếng ..." ở đầu bước 5. Sửa ở đó thì mọi lời
đổi theo. Dự án cũ còn chữ Latin thì bấm "Đổi hết".

**Nhiều khung hình một lần**: ở bước 7 đánh dấu dọc, ngang, vuông tùy ý, mỗi khung chọn phụ đề riêng. Khung nào xong hiện
ngay ở bước 8, không phải đợi các khung còn lại.

**Nhân vật vẽ sẵn (ADR-0056)**: ở bước 6 chọn phong cách "Nhân vật vẽ sẵn". Máy tự chọn người hợp với từng vai;
mở "Đổi ngoại hình" để bấm chọn người khác trong 10 người. Đưa bảng nhân vật vào máy:
`python -m providers.local_toon.sheet anh.png`.

**Dịch trên máy (ADR-0055, 0057)**: chọn "AI trên máy" ở bước 3. Chữ không rời máy và không có hạn mức. "Cách dịch"
có *Nhanh* (hợp làm nháp) và *Kỹ* (đúng hơn, khoảng 20 giây mỗi lời). Lời nào máy không chắc có dấu ⚠: đọc dòng
"Dịch ngược", rồi bấm "Tôi đã xem, câu này đúng", sửa tay, hoặc "Dịch kỹ câu này". Còn câu chưa xem thì chưa xác
nhận được. Cài máy dịch: `python -m providers.local_translate.install`.

**Thư viện** (các thẻ ở đầu màn hình): *Nhân vật* để tạo và lưu người dùng lại nhiều lần; *Hành động* để xem
nhân vật làm được gì; *Bối cảnh* để giữ tranh nền hoặc thêm ảnh của bạn.

**Diễn xuất từng lời**: ở bước 5, mở "🎬 Diễn xuất" dưới mỗi lời để đổi hành động, đồ vật, cảm xúc, góc máy.
Xác nhận xong bấm "Xem thử lời này" để xem riêng lời đó trong khoảng 10 giây.

**Kiểu phụ đề (ADR-0054)**, chọn ở bước 6:

- *Phụ đề trên hình*: từng câu hiện theo tiếng nói.
- *Hiện cả đoạn hội thoại* (có ở mọi phong cách, kể cả nhân vật truyền thống): hình một phần khung, toàn bộ lời thoại một phần; từ đang nói được tô sáng, bảng tự
  cuộn. Khung dọc thì bảng ở dưới, khung ngang thì bảng ở bên phải.
- Tiếng Nhật có furigana trên chữ Hán và romaji ở dưới; tiếng Trung có pinyin, tiếng Hàn có chữ Latin ở dưới.
  Dòng tiếng Việt màu vàng. Có thể ẩn cách đọc.

**Hoạt hình truyền thống** là phong cách vẽ tay kiểu phim hoạt hình ngày xưa: nét mực dày, màu phẳng.

### Nối ChatGPT miễn phí và hội thoại thành hoạt hình (ADR-0051)

**Nối ChatGPT**: Cài đặt → khung ChatGPT → Cài → Đăng nhập (trang chính thức của OpenAI mở ra, bạn tự
đăng nhập) → Thử. Không cần thẻ, không dùng API trả tiền. Khi bạn chọn ChatGPT, nội dung bạn nhập được
gửi tới OpenAI. Hết lượt miễn phí thì hệ thống tự dùng mô
hình trên máy.

**Nhân vật 3D (ADR-0052)**: ngoài 6 phong cách 2D có thêm phong cách `anime3d`, nhân vật 3D có xương, nét
mặt, khẩu hình, tóc và váy đung đưa. Video khoảng 20 giây mất 1–2 phút; sửa một câu mất khoảng 15 giây vì
chỉ dựng lại cảnh có thay đổi. Tải nhân vật một lần (khoảng 120 MB, giấy phép CC0):
`python -m providers.local_toon.cast3d`.

```mermaid
flowchart LR
  A[Hội thoại tiếng Việt] --> B[Phân vai, cảm xúc, dịch]
  B --> C[Vẽ bối cảnh]
  B --> D[Thu giọng từng nhân vật]
  C --> E[Đạo diễn chia cảnh quay]
  D --> E
  E --> F[Diễn, khẩu hình, phụ đề]
  F --> G[Video + phụ đề .srt]
```

### Đọc truyện (ADR-0050)

```mermaid
flowchart LR
  A[Tên truyện, tập số, tên tập, toàn văn] --> B[Chọn giọng và kiểu tranh]
  B --> C[Tìm hiểu truyện] --> D[Xem, sửa hồ sơ nhân vật] --> E[Vẽ tranh] --> F[Đọc và dựng video]
```

- Máy đọc **đúng từng chữ** bạn dán; video dài bao nhiêu là theo chữ.
- 23 giọng Bắc, Trung, Nam; bấm ▶ để nghe thử.
- Hồ sơ nhân vật (ngoại hình bằng tiếng Anh) quyết định tranh; bấm **Làm tập tiếp theo** để giữ
  nguyên hồ sơ cho tập sau.
- Tranh là hình tĩnh có máy quay, mưa, sương, tàn lửa — không phải phim 3D cử động.
- Một chương khoảng 3.000 chữ: video chừng 15 phút, máy làm hơn 1 giờ trên GTX 1050.
- Đọc truyện còn bản quyền rồi đăng công khai có thể bị gỡ hoặc kiện.

### Review truyện & sách (ADR-0049)

```mermaid
flowchart LR
  A[Tư liệu: dán chữ hoặc tải TXT, DOCX, EPUB, PDF] --> B[Chọn kiểu video] --> C[Bấm Tạo]
  C --> D[Phân tích, viết lời, chia cảnh] --> E[Vẽ tranh] --> F[Duyệt, sửa nếu muốn]
  F --> G[Bấm Dựng video] --> H[Tải MP4 và phụ đề]
```

- Chỉ có tên sách thì không tạo được: cần ít nhất vài đoạn mô tả hoặc file, để máy không bịa.
- Mặc định **không tiết lộ đoạn kết**: máy không được đọc phần cuối tư liệu.
- Ở bước duyệt: sửa lời, **Vẽ lại**, **Đổi ảnh**, dùng giọng thu của bạn, đổi thứ tự, bỏ cảnh.
  Dựng lại chỉ làm lại cảnh đã đổi.
- Dòng ⚠ dưới một cảnh: tên hoặc con số không có trong tư liệu — hãy kiểm lại trước khi đăng.
- Thời gian trên GTX 1050 cho video khoảng 40 giây: chừng 15 phút.
- Cần Ollama có `qwen2.5:3b`, giọng Piper tiếng Việt và `paosctl ai setup` (để vẽ tranh).

Các màn khác (Studio, Phim bán hàng, Quy trình, màn kỹ thuật) nằm trong mục **Nâng cao**.

Tùy chọn: phong cách (Trending, Cinematic, Minimal, UGC), tên và giá, giọng đọc, nhạc của bạn,
ảnh người đang mặc. Bấm vào video để bật tiếng.

### Phim bán hàng 2–3 phút (ADR-0045)

Vào **Phim bán hàng** → chọn 1 trong 12 mẫu → điền tên, giá, size → chọn ảnh sản phẩm → thả các
đoạn quay người mẫu vào 12 ô (ô nào chưa có thì dùng ảnh thay) → **📝 Xem kịch bản** để sửa lời →
**⚡ Dựng phim**. Kết quả: một phim dài và ba bản ngắn trong thư mục của việc.

```mermaid
flowchart LR
  M[Mẫu + thông tin] --> K[Kịch bản sửa được]
  K --> D[Dựng]
  A[Ảnh sản phẩm] --> D
  Q[Đoạn quay người mẫu] --> D
  D --> P[Phim 2-3 phút]
  D --> N[3 bản ngắn]
```

Quay dọc, đứng gần cửa sổ, mỗi đoạn 5–10 giây. Mẫu "Trả lời khách": dán mỗi dòng
`câu hỏi thật | câu trả lời`.

### Quy trình kéo-nối (ADR-0044)

Vào **Quy trình** → chọn mẫu có sẵn → chọn ảnh trong khối **Ảnh** → đặt tên → **▶ Chạy**.

```mermaid
flowchart LR
  T[Ảnh trang phục] --> V[Video lookbook]
  M[Ảnh người mẫu] --> V
  C[Chữ] --> V
  T --> A[10 ảnh phong cách]
  M --> A
```

- Kéo từ chấm bên phải (cổng ra) tới chấm bên trái (cổng vào) để nối; bấm ✕ trên dây để bỏ.
- **Chạy hàng loạt:** tích trong khối Ảnh, mỗi ảnh thành một việc riêng.
- **💾 Lưu** giữ quy trình để mở lại. Kết quả nằm trong thư mục của việc (`anh-phong-cach/`, video).
- Video và ảnh chỉ dùng ảnh thật của bạn: không mặc thử áo, không làm người đi lại.

**Tên việc và thư mục kết quả:** điền "Tên việc" khi giao; mọi thứ nằm trong `<data_dir>/artifacts/0007-ten-viec/`.

```mermaid
flowchart TD
  F[0007-ten-viec] --> V[video.mp4]
  F --> I[hinh-anh/]
  F --> A[am-thanh/]
  F --> K[kich-ban/]
```

**Xem / sửa / xóa:** ở màn Công việc, mỗi dòng có nút Xem (kèm "Sửa & chạy lại"), Sửa tên, Xóa. Màn Sản phẩm có "Sửa nội dung" (file chữ) và "Xóa". Đổi tên và xóa thay đổi luôn thư mục trên máy; xóa không khôi phục được.

**Tắt toàn bộ:** nút "■ Tắt toàn bộ", file `TatPAOS.cmd`, hoặc `paosctl killall` (mọi cổng, cả Ollama; `--keep-ollama` để giữ). Bật lại: `BatPAOS.cmd` hoặc `paosctl app`.

Thiếu công cụ nào thì bước đó tự rơi về bản stub (chạy được nhưng không có file thật) — màn **Hệ thống** cho thấy provider nào đang sẵn sàng. Kịch bản hay hay dở tùy model: không có Ollama thì kịch bản chỉ là chữ lặp lại của stub.

**Tắt hệ thống:** nút **■ Tắt PAOS** ở góc thanh bên, hoặc `paosctl stop` (dừng êm, ghi xong dữ liệu mới thoát). Bật lại: `paosctl app`. `paosctl stop --restart` để khởi động lại.

### 1.2 Những gì dùng được hôm nay

**Tóm tắt văn bản**
```bash
paosctl run "Dán văn bản cần tóm tắt vào đây..."
paosctl explain 1001   # xem lại toàn bộ diễn biến
```

**Sản xuất video ngắn từ 1 câu chủ đề (UC1)** — từ 1 câu chủ đề → tự lên dàn ý → viết lời thoại → tạo ảnh minh hoạ + giọng đọc + phụ đề (chạy song song) → ghép thành video. Đo được tiết kiệm thời gian nhờ chạy song song, tự chuyển "chế độ nhẹ" khi máy không có GPU thay vì crash (LOC-05).
```bash
curl -X POST localhost:8787/v1/jobs -d '{"intent":"video","spec":{"text":"MongoDB là gì"},"workflow_ref":"workflow:video.plan_and_script@3"}'
```

**Tự chấm điểm & tự sửa kịch bản trước khi dùng (mới — M4)** — kịch bản được chấm theo rubric (đúng độ dài, không lặp ý, mở đầu cuốn hút, đúng tone, có kêu gọi hành động...). Điểm thấp → tự viết lại kèm góp ý, tối đa 3 lần, lần cuối bắt buộc đổi văn phong. Vẫn không đạt → báo người dùng kèm bản tốt nhất, không bao giờ trả tay trắng.
```bash
curl -X POST localhost:8787/v1/jobs -d '{"intent":"video","spec":{"plan":"..."},"workflow_ref":"workflow:script_with_review@1"}'
```

**Ghi lại khi bạn tự tay sửa kết quả AI (mới — M4)** — chỉ số đáng tin nhất theo doc 08 §5 không phải điểm rubric, mà là bạn phải sửa tay BAO NHIÊU. Sửa xong, nộp lại để hệ thống đo `edit_rate` khách quan (không tự khai).
```bash
paosctl artifact show <artifact_id>              # xem nội dung, tự sửa trong editor riêng
paosctl artifact edit <artifact_id> ban-da-sua.txt  # nộp lại — in ra edit_rate đo được
```

**So sánh chất lượng prompt/provider theo thời gian (mới — M4)** — chạy bộ mẫu chuẩn qua nhiều phiên bản prompt, xuất bảng so sánh điểm/edit_rate/chi phí/độ trễ, tự chặn nếu chất lượng đi xuống trước khi đổi prompt thật (doc 08 §7.5).
```bash
python scripts/run_eval.py --provider ollama   # cần Ollama đang chạy; --provider stub để chỉ thử hạ tầng offline
```

**Tìm lại ký ức đã lưu (mới — M5)** — truy hồi lai: khớp đúng theo key trước (nhanh, tất định), rồi mới tới tìm theo ngữ nghĩa (vector, ngưỡng cosine ≥ 0.62), ưu tiên ký ức dùng gần đây (doc 07 §3).
```bash
paosctl memory list L3                              # duyệt thô theo tầng (L0-L4)
paosctl memory search "tone chuyên nghiệp" --tier L3  # truy hồi lai, xếp hạng theo điểm
```

**PAOS tự học sở thích từ hành vi quan sát được (mới — M5)** — mỗi job có `spec.duration_sec`/`tone`/`voice` được quan sát tự động (doc 07 §2.1): quan sát lặp lại → `confidence` tăng dần; sửa tay artifact sinh ra từ job đó → `confidence` giảm ngay (tín hiệu khách quan, không tự khai). Xem trạng thái từng sở thích (đang tự áp dụng / chỉ gợi ý / còn quá yếu):
```bash
paosctl memory review           # gộp theo trạng thái áp dụng, tầng L3 mặc định
```

**Knowledge Graph cá nhân tự lớn dần theo mỗi job (mới — M5)** — mỗi kịch bản/dàn ý/tóm tắt sinh ra được quét qua danh sách thuật ngữ đã biết (MongoDB, Docker, Database...), tạo/củng cố node + gắn cạnh `learned_from` về artifact nguồn — mọi cạnh đều truy được "vì sao PAOS biết cái này" (doc 07 §4.4). `paosctl memory search` giờ tự dùng KG này (bước 2, "KG walk 2-hop") khi câu hỏi nhắc tới một entity đã biết, không chỉ vector search.
```bash
paosctl knowledge list --type Technology     # duyệt node theo loại
paosctl knowledge show <node_id>             # 1 node kèm mọi cạnh — provenance đầy đủ
paosctl knowledge export                     # xuất knowledge/graph.jsonld (thủ công, doc 07 §4.4)
```

**Quyền riêng tư: memory L3 không rời máy, và nút quên (mới — M5)** — mọi lượt gọi capability có đánh dấu "mang Memory L3 riêng tư" bị chặn tuyệt đối nếu provider đích là `class: cloud`, bất kể provider tự khai `privacy:` gì (chống provider khai gian/cấu hình sai). "Quên" 1 ký ức là xóa cứng thật, không qua Trash, không khôi phục được (ADR-0029 — ngoại lệ có chủ đích với chính sách xóa mềm chung).
```bash
paosctl memory show <memory_id>       # xem chi tiết 1 ký ức trước khi quyết định
paosctl memory forget <memory_id>     # XÓA VĨNH VIỄN — hỏi xác nhận, --yes để bỏ qua
paosctl memory export                 # xuất toàn bộ memory ra JSON để tự soi
paosctl memory import ban-da-sua.json # nhập lại (đã tự sửa tay) — upsert theo memory_id
```

**Decision Engine tự chọn workflow từ ý định (mới — M6)** — bỏ `workflow_ref` đi, chỉ nêu `intent`: đặc trưng hóa JobSpec (thuần tất định, không LLM) → tra ứng viên theo `policies/intents.yaml` → chấm điểm theo tỉ lệ thành công quá khứ (`decision_outcomes`, cold start → thứ tự khai báo). Ghi Decision Record + phát `workflow.selected`, xem lại qua `paosctl explain`.
```bash
curl -X POST localhost:8787/v1/jobs -d '{"intent":"video.create","name":"demo","spec":{"inputs":[{"type":"text"}]}}'
# response trả lại workflow_ref đã CHỌN, không phải bạn tự khai
```

**Router tự xếp hạng provider theo lịch sử chất lượng thật + hồ sơ ưu tiên (mới — M6)** — mỗi lượt gọi capability đều ghi vào `provider_stats` (thành công/thất bại tức thời + EWMA điểm rubric theo `task_class`, α=0.2). Sau khi 1 provider có ≥5 quan sát chất lượng, Router chấm điểm theo `w_q·Q̂ + w_p·P + w_r·R` — trọng số đọc từ `policies/routing.yaml`, sửa file có hiệu lực ngay lần gọi kế tiếp (hot reload, không cần khởi động lại `paosd`). 3 hồ sơ sẵn có: `economy` (ưu tiên rẻ), `quality` (ưu tiên điểm cao), `private` (ưu tiên chạy local). Sửa tay 1 artifact do AI sinh ra phạt nặng gấp 3 lần provider đã sinh ra nó (`quality.artifact.edited`).
```bash
paosctl explain <pid> --decisions   # xem lại rationale: vì sao provider này được chọn
```

**Ngân sách 3 tầng — không bao giờ âm thầm tiêu tiền (mới — M7)** — mỗi lượt gọi capability được ước lượng chi phí (`estimate()`, đã có sẵn từ M2) TRƯỚC khi chạy, so với ngân sách `per_job/per_day/per_month` (`policies/budget.yaml`). Vượt tầng `per_job` (mặc định `on_exceed: ask`) → **chặn ngay**, đi qua Permission Guard (audit_log + `permission.approval.requested`) — không thử provider khác, không tự ý chi thêm (P12). Vượt tầng `per_day`/`per_month` (`force_local`/`block_cloud`) → chỉ loại provider cloud khỏi ứng viên, tự chuyển sang local. Sau khi gọi thành công, chi phí THẬT (từ `usage` provider trả về) được ghi vào `cost_entries`. Chi tiêu hôm nay vượt `warn_at_pct` → Router tự chuyển sang hồ sơ `economy`.
```bash
# provider.yaml::cost hôm nay đều 0đ (chưa có provider cloud thật) — xem
# cost_entries qua sqlite3 workspace/.paos/state.db "select * from cost_entries"
```

**Không chạy khi máy đang bận thật (mới — M7)** — mỗi lượt gọi capability được kiểm CPU/pin thật (`psutil`, ADR-0030) trước khi chạy, không chỉ đếm số Task nội bộ paosd đang giữ token. CPU >75% (`policies/energy.yaml`) hoặc đang dùng pin mà capability không nằm trong danh sách cho phép → loại, phát `resource.wait.started`, thử lại sau (qua backoff đã có — không chạy đè máy). Nhiệt độ CHƯA đo được trên Windows (giới hạn nền tảng thật, không giả vờ có số); GPU util/VRAM khai báo trong policy nhưng chưa đọc (tránh phụ thuộc thư viện riêng NVIDIA).
```bash
paosctl explain <pid> --decisions   # candidate bị loại vì máy bận hiện với lý do "ENERGY_CPU_OVERLOADED:0.9x"
```

**Không render khi đang giờ làm việc (mới — M7)** — mỗi lượt gọi capability được kiểm cửa sổ thời gian (`policies/time.yaml`) trước khi chạy. Trong cửa sổ `allow_heavy: false` (mặc định `work_hours` mon-fri 08:00-18:00, giờ UTC — không quy đổi timezone local, ADR-0031), capability không nằm trong allowlist của cửa sổ đó bị loại, phát `time.window.blocked`, thử lại sau qua backoff đã có (không chạy đè). Ngoài cửa sổ đó (hoặc `default`) → chạy bình thường. `max_parallel` khai báo trong policy nhưng CHƯA enforce; `deadline` miễn trừ (doc 06 §5) CHƯA làm (BL-024).
```bash
paosctl explain <pid> --decisions   # candidate bị loại vì ngoài giờ hiện với lý do "TIME_WINDOW_BLOCKED:work_hours"
```

**Báo cáo tháng — đã tiêu bao nhiêu, tiết kiệm bao nhiêu (mới — M7)** — mỗi cache hit (tránh gọi lại provider) và mỗi lần chọn candidate local trong khi có candidate cloud/hybrid đủ điều kiện đều ghi số tiền THẬT tránh được (`adapter.estimate()` trên provider bị tránh, không suy diễn giá trung bình, ADR-0031) vào `savings_entries`.
```bash
paosctl report                      # tháng hiện tại: đã tiêu / tiết kiệm cache / tiết kiệm local
paosctl report --month 2026-08      # chọn tháng khác
# saved_local hôm nay luôn 0đ — repo chưa đăng ký provider cloud/hybrid nào thật (ADR-0031)
```

**Cài plugin — thấy quyền trước khi duyệt, tự tắt khi lạm quyền (mới — M8)** — plugin chạy tiến trình riêng, giao tiếp JSON-RPC qua stdio (ADR-0005/ADR-0032). Cài từ đường dẫn local hoặc git URL, luôn hiện TOÀN BỘ quyền yêu cầu (`fs`/`network`/`exec`/`spend`) trước khi hỏi xác nhận (doc 09 §2). Vượt `spend.max_per_job` → tự động tắt (`.disabled` marker, KHÔNG xóa code) — `fs`/`network`/`exec` hiện chỉ hiển thị lúc cài, chưa có sandbox OS thật chặn được (BL-025, docs/backlog.md).
```bash
paosctl plugin install <đường-dẫn-hoặc-git-url>
paosctl plugin list                 # enabled/disabled/error, kèm lý do
paosctl plugin disable <id> <lý-do> # tay — hoặc tự động khi vượt spend.max_per_job
paosctl plugin enable <id>
paosctl plugin uninstall <id>       # xóa CODE — Project/Artifact plugin đã tạo vẫn giữ nguyên
```

**Theo dõi & giải thích mọi việc đang/đã làm** — không có "log" mù mờ, mọi quyết định dựng lại được đầy đủ từ Event Log.
```bash
paosctl ps                 # liệt kê mọi job
paosctl status <pid>       # trạng thái hiện tại
paosctl explain <pid>      # toàn bộ diễn biến, theo thứ tự thời gian
paosctl explain <pid> --decisions  # kèm Decision Record — candidate nào, vì sao chọn (P-M6-3)
paosctl cancel <pid>       # hủy 1 job đang chạy, không ảnh hưởng job khác
```

### 1.3 Giới hạn hiện tại — nói thẳng

- **Giao diện Web còn tối giản** (4 màn hình, không pause/khôi phục/playbook — BL-027). Dùng thêm `paosctl` hoặc HTTP trực tiếp; có Swagger UI tự sinh ở `http://127.0.0.1:8787/docs` để thử API không cần viết code.
- **Model LLM thật (Ollama) chưa bật an toàn** — mặc định dùng provider "giả lập xác định" (`stub.deterministic`) để mọi thứ chạy nhanh, offline, kiểm chứng được (xem `docs/backlog.md` BL-004). Kết quả sinh ra hiện KHÔNG phải văn bản do AI thật viết.
- **Cơ chế tự sửa kịch bản (M4) chưa nối vào luồng sản xuất video thật** — mới chạy ở 1 luồng riêng (`workflows/script_with_review/`) để chứng minh cơ chế đúng, chưa thay bước viết kịch bản trong UC1 (BL-009).
- **Eval harness (M4) mới có bộ mẫu nhỏ (6 mẫu)**, chưa phải quy mô 30-50 mẫu đầy đủ (BL-011); `scripts/run_eval.py` cũng chưa cưỡng chế "judge khác provider generator" như luồng production (BL-010).
- **Học được nhưng chưa AI nào dùng lại** — `MemoryWriter` tự học sở thích thật (P-M5-2), nhưng chưa Agent nào (`PlanningAgent`, `ScriptAgent`...) đọc lại để áp dụng — "học" xong, chưa "dùng" (BL-015). Sửa tay hạ confidence ở MỨC CẢ JOB, chưa phân biệt được trường nào sai (BL-016).
- **Knowledge Graph chỉ nhận diện thuật ngữ có trong danh sách đã biết** (~40 mục, `sdk/kg_extract.py::KNOWN_TERMS`) — không phải NLU/LLM thật (quyết định có chủ đích, ADR-0028, để giữ tính TẤT ĐỊNH cần cho "rebuild từ replay"); bỏ sót thuật ngữ chưa có trong danh sách (BL-017). Quan hệ suy ra được CHỈ có `learned_from` (entity → artifact nguồn) — chưa suy luận `is_a`/`alternative_to` giữa các entity. Cơ chế phát hiện mâu thuẫn đã xây và kiểm thật nhưng chưa có đường trích `prefers`/`avoids` thật để kích hoạt (BL-018). Số node tích luỹ từ sử dụng thật còn ít — cần dùng PAOS qua thời gian, không phải thứ 1 lát cắt code tạo ra được.
- **Privacy Filter chưa có caller thật nào bật cờ** — `contains_private_l3=True` CHẶN THẬT (kiểm bằng test đối kháng), nhưng chưa Agent nào đọc lại Memory L3 để cần dùng cờ này (BL-015/BL-019) — hạ tầng sẵn sàng, chờ caller thật. Cũng chưa có provider `class: cloud` THẬT nào trong `providers/` để thử nghiệm ngoài môi trường test.
- `paosctl knowledge` không có lệnh `forget` (quyết định có chủ đích — doc 07 §4.4 nói KG không bao giờ xóa, dùng `invalidated_at`; xem ADR-0029, BL-020).
- **`policies/intents.yaml` mới có đúng 1 intent thật** (`video.create`) — chưa có 2 workflow cạnh tranh thật để Decision Engine chấm điểm phân biệt ngoài test (P-M6-1).
- **Router xếp hạng được 3/5 số hạng (Q̂/P/R) — chưa dùng Ĉ để CHẤM ĐIỂM** (CostEngine đã CHẶN vượt ngân sách, nhưng `_rank_candidates()` chưa đưa chi phí vào công thức xếp hạng — 2 việc khác nhau: "được phép gọi không" vs "gọi ai tốt hơn"). L̂ (latency) vẫn chưa track. `provider_stats`/`cost_entries` hôm nay chỉ có provider local/stub trong test — chưa provider `class: cloud` thật nào (mọi `cost:` hôm nay đều 0đ) để thấy ngân sách/ranking đổi hành vi thật ngoài môi trường test.
- **Ước lượng ngân sách chỉ per-CALL, chưa per-JOB** (mốc 1 doc 06 §3.2 "ước lượng tổng trước khi chạy" — chưa làm, cần duyệt DAG với input các bước sau CHƯA resolve lúc Job mới tạo, vấn đề riêng).
- **PermissionGuard CONFIRM chưa có luồng chờ người duyệt thật** — `cost.budget_exceeded` (như 2 action CONFIRM khác từ M2-5) trả "pending" ngay, chưa có `paosctl` hỏi xác nhận / hết hạn 24h — đang HOÃN từ M2-5, chưa milestone nào nhận (BL-021, `docs/backlog.md`).
- **Energy Engine chưa chuyển Process sang WAITING/resume thật** — chỉ loại candidate + để cơ chế fallback/backoff đã có xử lý (BL-022). GPU util/VRAM chưa đọc (tránh vendor lock-in NVIDIA, ADR-0030), nhiệt độ không đo được trên Windows (giới hạn nền tảng thật của `psutil`, không phải bỏ sót).
- **Time Engine chưa có `deadline` miễn trừ, `max_parallel` chưa enforce, giờ UTC trực tiếp (không quy đổi timezone local)** — cùng lý do Energy Engine ở trên (chưa chuyển Process sang WAITING thật, chỉ loại candidate + backoff), 3 quyết định phạm vi có chủ đích (ADR-0031, BL-024).
- **Savings Report "tiết kiệm nhờ local" luôn 0đ** — repo hôm nay chưa đăng ký provider `class: cloud`/`hybrid` nào thật, nên không có gì để so sánh (không phải bug, ADR-0031). "Tiết kiệm nhờ cache" đã đo được thật ngay khi có cache hit.
- **Sandbox plugin chỉ enforce `spend.max_per_job` thật** — `fs`/`network`/`exec` khai trong `plugin.yaml` chỉ hiển thị lúc duyệt cài (doc 09 §2), KHÔNG có sandbox OS thật chặn được (ADR-0005 đã từ chối container/WASM) — chấp nhận được vì "v1 chỉ cài plugin do chính bạn viết" (RSK-13, doc 14). `rss_mb` (RAM) cũng chưa enforce trên nền tảng nào. Chỉ Provider chạy được qua RPC — Agent/Workflow của plugin mới NẠP TĨNH (biết tên tồn tại), chưa THỰC THI được (BL-025, ADR-0032).

### 1.3b Ví dụ minh hoạ — Decision Engine chọn workflow

```mermaid
sequenceDiagram
    participant U as Người dùng
    participant API as POST /v1/jobs
    participant DE as DecisionEngine
    participant PM as ProcessManager

    U->>API: {intent: "video.create", spec: {...}} (KHÔNG có workflow_ref)
    API->>DE: choose_workflow(intent, spec)
    DE->>DE: extract_features() -> feature_hash
    DE->>DE: tra policies/intents.yaml -> ứng viên
    DE->>DE: tra decision_outcomes theo feature_hash -> chấm điểm
    DE-->>API: WorkflowSelection(chosen=video.plan_and_script@3)
    API->>PM: create(workflow_ref="video.plan_and_script@3")
    PM-->>API: Process(process_id, pid)
    API->>DE: record_selection(process_id, selection)
    DE->>DE: ghi decisions(scope=workflow_selection) + phát workflow.selected
    API-->>U: {process_id, pid, workflow_ref}
```

### 1.4 Sắp tới

P-M8-1 + P-M8-2 vừa xong. **P-M8-1**: `kernel/plugin/` — `PluginProcess` spawn subprocess thật, giao tiếp JSON-RPC 2.0 newline-delimited qua stdio (ADR-0032: 3 method `health`/`estimate`/`invoke` khớp `sdk.provider.ProviderAdapter`), tự restart tối đa 3 lần khi crash (doc 09 §5), giới hạn `cpu_sec`/`open_files` enforce thật trên POSIX (Windows — máy dev thật — không có, chỉ khai báo). `RemotePluginProviderAdapter` (`sdk/plugin_adapter.py`) cho Registry route provider của plugin y hệt provider thường. **P-M8-2**: `apps/paosd/plugin_manager.py` — `paosctl plugin install <path-or-git-url>` hiện toàn bộ quyền yêu cầu, chờ xác nhận tay, ghi Audit Log qua PermissionGuard, copy vào `workspace/plugins/<id>/`, Registry hot-reload KHÔNG cần khởi động lại `paosd`. `paosctl plugin list|uninstall|enable|disable`. Tự động disable khi vượt `spend.max_per_job` (Router phát hiện sau mỗi lượt gọi thành công) — `fs`/`network`/`exec` CHƯA enforce được thật, chỉ dừng ở khai báo hiển thị lúc cài (BL-025, không có sandbox OS thật, ADR-0005 đã từ chối container). **P-M8-3 xong**: `plugins/paos_document/` — plugin thứ hai (Agent + Workflow `document.process@1` + `doc.parse@1`/`doc.ocr@1` + provider chạy subprocess). Registry giờ nạp Agent/Workflow/Capability từ thư mục plugin; bài kiểm tra "0 dòng sửa Kernel" **không đạt** (phải tổng quát hóa Registry, ADR-0033) — plugin sau không phải sửa nữa. `doc.ocr` còn là stub (BL-026). **P-M8-4 xong**: mở `http://127.0.0.1:8787/` khi `paosd` đang chạy — 4 màn hình Processes / Explain / Projects / Knowledge (HTML thuần, offline, không cài thêm gì). Mọi con số (tiến độ, thời gian, chi phí, confidence, nguồn gốc cạnh KG) bấm vào để xem vì sao; có nút Cancel, Quên. Chưa có pause / khôi phục phiên bản / playbook (BL-027). **P-M8-5 xong**: `paosctl export` ghi thư mục `workspace/exports/paos-export-<giờ>/` (JSON, JSONL, JSON-LD, Markdown, file artifact nguyên bản) — mở bằng tay được, không cần PAOS, có `README.md` hướng dẫn. `paosctl import <thư-mục>` nạp lại ký ức, đồ thị tri thức, artifact (không ghi đè, chạy lại an toàn); lịch sử process/chi phí chỉ để đọc; plugin phải cài lại bằng `paosctl plugin install` (BL-028). Chuyển sang máy khác nguyên trạng: copy cả thư mục `workspace/`. Cũng sửa lỗi Decision Engine chọn workflow nhưng Process luôn FAILED do thiếu tiền tố `workflow:`. **M9 xong (P-M9-1 → P-M9-3)**: `plugins/paos_research/` — plugin thứ ba. `paosctl plugin install plugins/paos_research -y` rồi `paosctl research "chủ đề"`: PAOS hỏi Knowledge Graph TRƯỚC; chưa biết mới gọi `web.search` (SearxNG nếu chạy, không thì tự rơi sang tài liệu `.md/.txt` trong `workspace/docs` — rút mạng vẫn có kết quả), tổng hợp, ghi KG (mỗi ý kèm nguồn + giờ lấy) và cache đoạn trích vào Memory L4 có hạn 7 ngày. Hỏi lại chủ đề liên quan → dùng lại, không tìm kiếm mới. Xem PAOS biết gì: `paosctl knowledge search "chủ đề"`. Nội dung web luôn được coi là DỮ LIỆU, không phải lệnh. Đã đo: 0 dòng sửa Kernel/SDK/Agent cũ (ADR-0036). Còn hạn chế: khớp chủ đề theo từ khóa, chưa thử SearxNG thật, model tổng hợp là stub khi chưa có Ollama (BL-029). **P-HARD-1 xong (đo NFR)**: `python scripts/nfr_bench.py <perf|mem|scale|rel|static> --out kết-quả.json` đo lại bất cứ lúc nào; bảng 49 mục ở [nfr-report.md](nfr-report.md) — 27 đạt, 11 một phần, 4 không đạt (tự khởi động sau khi bật máy, registry 705 dòng, tìm vector 100k mục chậm, sandbox plugin), 7 chưa đo được. Đo xong đã sửa 3 lỗi thật: bus kiểm lại schema mỗi event (chậm ~5×), thiếu lệnh `paosctl artifacts`/`paosctl cost`, và `plugin install <git-url>` bỏ rác ở thư mục tạm. Việc **ngay tiếp theo**: **P-HARD-2 (chaos suite)**, nhưng trước đó nên làm REL-07 (tự khởi động) vì P-HARD-4 cần. Lộ trình đầy đủ ở [§3](#3-lộ-trình-sắp-tới) bên dưới.

---

## Tài liệu 2 — Luồng dự án: kiến trúc & sơ đồ

4 sơ đồ dưới trả lời: hệ thống chia tầng ra sao, 1 yêu cầu đi qua đâu, video được ráp bằng DAG nào, và kịch bản tự sửa lặp thế nào. Vẽ đúng cơ chế thật trong code.

**4 nguyên tắc chi phối mọi sơ đồ dưới đây** (doc 00 §5):
- **P1** — Kernel không biết gì về AI: không 1 từ "prompt"/"model" nào trong `kernel/`.
- **P3** — Capability trước Provider: Agent chỉ biết "cần khả năng gì", không biết ai phục vụ.
- **P4** — Mọi thứ liên lạc qua Event: không tầng nào gọi thẳng tầng khác để "biết kết quả".
- **P5** — Explainable by default: Event Log là nguồn sự thật DUY NHẤT.

### 2.1 Sơ đồ 1 — Kiến trúc 4 tầng

Tầng trên được phép "biết" tầng dưới, không bao giờ ngược lại — cưỡng chế thật bằng CI (`import-linter`, `.importlinter`), không phải quy ước suông.

```mermaid
flowchart TB
    subgraph T1[" "]
        apps["<b>apps/</b><br/>paosd (HTTP) + paosctl (CLI)"]
    end
    subgraph T2[" "]
        agents["<b>agents/</b><br/>8 agent, 6 bước vòng đời"]
        providers["<b>providers/</b><br/>6 provider, model/API thật"]
    end
    subgraph T3[" "]
        sdk["<b>sdk/</b><br/>hợp đồng Agent/Provider/Rubric"]
        capabilities["<b>capabilities/</b><br/>JSON Schema mỗi khả năng"]
    end
    subgraph T4[" "]
        kernel["<b>kernel/</b><br/>Process · Event Bus · State Store · Registry · Workflow engine<br/><i>0 phụ thuộc ra ngoài — MNT-06</i>"]
    end

    apps -->|"nạp động (importlib)"| agents
    apps -->|"nạp động (importlib)"| providers
    apps -.->|"dây dựng hệ thống"| kernel
    agents -->|"dùng sdk.agent"| sdk
    providers -->|"dùng sdk.provider"| sdk

    style kernel fill:#B4790B22,stroke:#B4790B
```

Agent/Provider mới thêm vào chỉ cần 1 file + 1 YAML, `kernel/` nạp động qua `importlib`, không sửa code tầng trên.

### 2.2 Sơ đồ 2 — 1 yêu cầu đi qua hệ thống như thế nào

Mọi bước đều ghi Event TRƯỚC KHI làm bước tiếp theo — kể cả nếu tắt máy giữa chừng, khởi động lại không mất dấu (P9 idempotent & resumable).

```mermaid
sequenceDiagram
    participant C as paosctl / curl
    participant D as paosd · Runner
    participant R as Registry
    participant A as Agent (6 bước)
    participant E as Event Bus + State Store

    C->>D: POST /v1/jobs
    D->>E: ghi event Process CREATED (trước khi làm gì khác)
    D->>R: worker_loop lấy job khỏi hàng đợi
    R->>A: load_agent() — instance MỚI mỗi lần (không dùng chung state)
    A->>A: validate → think → execute (gọi Provider qua Router) → review → publish
    A->>E: ghi event ở mỗi mốc quan trọng (vd script.created)
    C->>D: GET /v1/processes/{pid}/explain
    D->>E: đọc toàn bộ trace
    E-->>C: dựng lại TOÀN BỘ diễn biến chỉ từ Event Log
```

### 2.3 Sơ đồ 3 — DAG sản xuất video (UC1)

3 nhánh giữa chạy THẬT SỰ song song (không phải giả lập) — `explain` đo và ghi lại số mili-giây tiết kiệm được so với chạy tuần tự.

```mermaid
flowchart LR
    plan["plan<br/>Planning Agent"] --> script["script<br/>Script Agent"]
    script --> image["image<br/><i>song song</i>"]
    script --> voice["voice<br/><i>song song</i>"]
    script --> subtitle["subtitle<br/><i>song song</i>"]
    image --> render["render<br/>video.mp4"]
    voice --> render
    subtitle --> render
```

Thêm Subtitle Agent (nhánh thứ 3) vào sau không sửa 1 dòng nào của Planning/Script Agent đã có — bằng chứng P4 (loose coupling), kiểm bằng diff git thật (P-M3-4).

### 2.4 Sơ đồ 4 — Vòng lặp tự sửa kịch bản (M4)

Đúng 5 quy tắc chống lặp vô ích (doc 08 §4): tối đa 3 lần thử, phải cải thiện ≥5 điểm giữa 2 vòng liền nhau (không thì dừng sớm), lần cuối bắt buộc đổi văn phong, luôn escalate kèm bản tốt nhất.

```mermaid
flowchart TD
    script["Script Agent<br/>viết (kèm góp ý vòng trước)"] --> review["Review Agent<br/>chấm theo rubric"]
    review --> decide{"đạt<br/>ngưỡng?"}
    decide -->|có| publish["Xuất bản<br/>publish()"]
    decide -->|không| check{"còn lượt &<br/>cải thiện ≥5đ?"}
    check -->|"có — lượt cuối<br/>bắt buộc đổi văn phong"| script
    check -->|không| escalate["Escalate<br/>kèm bản tốt nhất"]
```

Judge (Review Agent) luôn bị cưỡng chế dùng provider KHÁC provider đã viết kịch bản (`Router.call(..., exclude_provider=...)`) — chống việc model tự khen bài của chính nó (ADR-0008, RSK-10).

### 2.5 Vì sao mọi thứ đều là Event

Event Bus không phải chi tiết kỹ thuật phụ — nó LÀ xương sống. Process, Task, Agent, Provider, Router đều chỉ giao tiếp bằng cách **ghi 1 sự kiện** (vd `script.created`, `quality.review.rejected`) rồi để bên khác tự đọc, không gọi thẳng nhau chờ kết quả. Hệ quả trực tiếp: tắt máy giữa chừng khởi động lại không mất dấu vết (đã kiểm bằng test `kill -9`), và `explain` luôn giải thích được MỌI quyết định mà không cần thêm 1 dòng code logging nào — vì bản thân quyết định ĐÃ LÀ 1 event.

---

## 3. Lộ trình sắp tới

Theo kế hoạch 10 milestone (~31 tuần lập trình thuần, 11–15 tháng làm bán thời gian, [doc 13](13-roadmap-and-milestones.md)). Mỗi milestone đều phải cho ra thứ CHẠY ĐƯỢC thật, không có milestone nào chỉ "xây hạ tầng".

| # | Tên | Kết quả dùng được | Trạng thái |
|---|---|---|---|
| M0 | Walking Skeleton | Chạy 1 job đơn giản end-to-end | ✅ Xong |
| M1 | Kernel thật | Process quản lý được, resume được | ✅ Xong |
| M2 | Capability & Provider | Đổi provider không sửa code | ✅ Xong |
| M3 | Agent & Workflow | Video plugin chạy hoàn chỉnh | ✅ Xong |
| M4 | Quality & Self-Correction | Tự sửa, tự chấm điểm, ghi `edit_rate` | ✅ Xong |
| M5 | Memory & Knowledge | Nhớ sở thích, xây Knowledge Graph | ✅ Phạm vi xong · 2/5 tiêu chí trọn vẹn |
| M6 | Decision Engine | Tự chọn workflow phù hợp | ✅ Phạm vi xong — chọn workflow + xếp hạng provider (Q̂/P/R) + routing.yaml/profile + explain --decisions. Chờ M7 (Ĉ/L̂) mới đủ 5/5 số hạng |
| M7 | Cost / Energy / Time | Chạy đêm, tiết kiệm, đúng ngân sách | ✅ Xong — Cost Engine (ngân sách 3 tầng) + Energy Engine (CPU/pin thật) + Time Engine (cửa sổ thời gian) + Savings Report (`paosctl report`) |
| M8 | Plugin System & UI | Cài plugin, có giao diện Web thật | ✅ Xong phạm vi (P-M8-0 → P-M8-5: plugin loader + sandbox + cài/gỡ + Plugin Document + Web UI + export/import). 4/5 tiêu chí exit đạt; "0 dòng sửa Kernel" KHÔNG đạt ở M8 (ADR-0033), chờ Research Plugin (M9) kiểm lại |
| M9 | Research Plugin | Nghiên cứu chủ đề, tích luỹ tri thức thật | ⚪ Chưa tới |
| — | Hardening | Đạt toàn bộ chỉ tiêu chất lượng phi chức năng | ⚪ Liên tục |

---

*Xem thêm: [`docs/backlog.md`](backlog.md) (nợ kỹ thuật đang theo dõi) · [`docs/13-roadmap-and-milestones.md`](13-roadmap-and-milestones.md) (exit criteria đầy đủ từng milestone) · dashboard tiến độ (Claude Artifact, cập nhật mỗi lát cắt).*
