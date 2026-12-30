# 23 — Phase 01: Kiểm toán toàn hệ thống

**Ngày:** 2026-12-30 · **Mã nguồn:** `f6e25dd` · **Trạng thái:** đã duyệt; tiến độ sửa ở [IMPLEMENTATION_STATUS](IMPLEMENTATION_STATUS.md)

Phase này chỉ đọc. Không sửa mã, cơ sở dữ liệu, cấu hình hay thư viện; tệp này là thứ duy nhất được thêm.

**Cách kiểm:** đọc mã và tài liệu; chạy kiểm thử và kiểm tra tĩnh; truy vấn một *bản sao* của
`state.db` đang dùng; thử hành vi trên một daemon tạm, dữ liệu tạm. Nhãn dùng trong báo cáo:
**[đo]** đã chạy hoặc truy vấn thật · **[đọc]** kết luận từ mã, chưa tái hiện · **[giả định]** cần kiểm lại.

---

## 1. Kết luận

PAOS hiện là **xưởng làm video chạy trên máy cho một người**, đặt trên một phần lõi điều phối tốt.
Nó **chưa phải** hệ điều hành nội dung cho nhiều thương hiệu.

- **Nên giữ và xây tiếp, không viết lại.** Lõi, ranh giới các tầng, event bus, registry, router và engine
  dựng video đều dùng được cho kiến trúc đích.
- **Ba mảng chưa có gì:** tổ chức/thương hiệu, đăng mạng xã hội, số liệu sau đăng. Lịch đăng bền vững cũng chưa có.
- **Bốn lỗi nền phải sửa trước khi thêm thương hiệu thứ hai:** không sao lưu, xóa không để lại dấu vết,
  bản giả lập có thể được báo là thành công, khởi động lại thì chạy lại từ đầu.
- **Có một xung đột cần bạn quyết:** hiến pháp dự án ([doc 00 §6](00-vision-and-principles.md)) và ADR-0011 ghi
  "một người, một máy, không SaaS". Chỉ thị mới đảo ngược điều đó, nên cần một ADR thay thế trước khi viết mã.

---

## 2. Hiện trạng

### 2.1 Cấu trúc

| Tầng | Nội dung | Nhận xét |
|---|---|---|
| `kernel/` | ~3.900 dòng: state, events, process, workflow, registry, permission, plugin | Sạch, kiểu chặt, không biết AI |
| `sdk/` | 1.800 dòng: hợp đồng agent/provider, rubric | Tốt |
| `capabilities/`, `schemas/` | Hợp đồng JSON Schema; 55 tệp schema event | Tốt |
| `agents/` | 17 agent, ~8.300 dòng (riêng `dialogue` 4.199) | Phần lớn là bước xử lý, không phải AI tự chủ (§5) |
| `providers/` | 25 provider, ~17.000 dòng (`local_toon` 7.371, `local_studio` 5.415) | Tài sản lớn nhất |
| `apps/paosd` | API, router, runner, các kho dữ liệu, 16 màn hình web | Nơi dồn hầu hết logic nghiệp vụ |
| `workflows/` | 14 tệp cho 11 workflow | Trừ `video.plan_and_script`, mọi workflow chỉ có 1–2 bước |

### 2.2 Sử dụng thật [đo]

Dữ liệu từ 2026-12-19 đến 2026-12-30.

| Chỉ số | Giá trị | Ý nghĩa |
|---|---|---|
| Việc đã tạo | 69 (còn 34 trong bảng) | 35 việc đã bị xóa |
| Theo loại (34 việc còn lại) | `toon.make` 24, `story.read` 5, `review.video` 3, `video.promo` 1, `image.tryon` 1 | Hoạt hình là việc chính |
| Kết quả (34 việc còn lại) | 27 xong, 5 lỗi, 2 hủy | |
| Chi phí | 0 ở mọi lượt gọi | Đúng tinh thần local-first |
| Bộ nhớ, đồ thị tri thức | **0 mục, 0 nút** | Có mã, chưa tạo ra giá trị |
| Chỉnh sửa sản phẩm được ghi nhận | **0** | Vòng học từ chỉnh sửa chưa từng chạy |
| Nhật ký kiểm toán | **0 dòng** | Dù đã xóa 35 việc |
| Lượt chờ vì CPU bận | 97 | CPU là nút thắt |

### 2.3 Chất lượng mã [đo]

| Kiểm tra | Kết quả |
|---|---|
| `ruff check`, `ruff format --check` | Đạt (367 tệp) |
| `mypy --strict` (kernel, sdk) | Đạt (35 tệp) |
| Quy tắc phụ thuộc | 8/8 hợp đồng giữ nguyên |
| Kiểm thử và độ phủ kernel | 1.082 đạt, 0 lỗi; độ phủ kernel 93,68% (20 kiểm thử cần Ollama, GPU hoặc eval không chạy) |

### 2.4 Máy thật khác chỉ thị [đo]

| | Chỉ thị | Máy này |
|---|---|---|
| RAM | 16 GB | 15,8 GB |
| VRAM | 4 GB | 4 GB (GTX 1050) |
| SSD | 256 GB | **128 GB** (ổ C còn trống 17 GB) |
| HDD | 1 TB | **500 GB** (ổ D còn trống 310 GB) |

Kế hoạch dung lượng nên theo máy thật, trừ khi bạn sắp nâng cấp. Mô hình ngôn ngữ phải chạy bằng CPU:
Vulkan trên card này đã làm Windows sập (ADR-0058).

---

## 3. Lỗi và rủi ro

Mức: **P0** sửa trước Phase 04 · **P1** sửa trước khi đăng bài thật · **P2** nợ kỹ thuật.

### P0

**F1. Chưa có bản sao lưu nào.** [đo] Doc 03 §5 hứa sao lưu mỗi ngày và giữ 14 bản. Mã chỉ sao lưu trước khi
migrate (`kernel/state/db.py`), và thư mục `backups/` của dữ liệu thật không tồn tại.
Bản xuất workspace cũng bỏ sót `toons/`, `stories/`, `reviews/`, `toon-cast/`, `media/`, `flows/`,
tức là **toàn bộ dự án bạn đang làm**.

**F2. Xóa cứng, không để lại dấu vết.** [đo] `ProcessAdmin.delete` dùng `shutil.rmtree` và `DELETE`, không qua Trash
(trái ADR-0012), không qua `PermissionGuard`, không ghi `audit_log`. `fs.hard_delete` nằm trong danh sách cấm
tuyệt đối, nhưng không có nơi nào gọi kiểm tra đó. `PermissionGuard` chỉ có 2 nơi gọi: cài plugin và vượt ngân sách.

**F3. Bản giả lập có thể được báo là thành công.** [đo] Các provider `stub.*` được bật trong bản chạy thật, làm phương án
dự phòng cuối. Trên daemon tạm chỉ có stub, việc `video.create` báo `SUCCEEDED` với "video" là tệp chữ 44 byte.
Khi provider thật không sẵn sàng hoặc lỗi thử lại được, router sẽ đi tới stub [đọc]. Trong dữ liệu thật chưa thấy lần nào,
nhưng khi có tự động đăng thì đây là đường dẫn tới đăng nội dung giả.

**F4. Khởi động lại thì chạy lại cả workflow.** [đọc] `WorkflowRunner.run` luôn bắt đầu từ bước đầu, kể cả bước đã xong
(đã ghi ở BL-005). Với dựng video chỉ tốn thời gian; với đăng bài thì **đăng trùng**.

**F5. Không có khái niệm chủ sở hữu.** [đo] Không bảng nào có tổ chức hay thương hiệu, và `PRAGMA foreign_keys` đang là 0
nên ràng buộc khóa ngoại không có hiệu lực. Các chỗ sẽ lẫn dữ liệu ngay khi có thương hiệu thứ hai:

| Nơi | Vì sao lẫn |
|---|---|
| Sở thích L3 | Khóa toàn cục `pref.tone`; giọng điệu của thương hiệu A áp sang B |
| Đồ thị tri thức, `decision_outcomes`, `provider_stats` | Toàn cục |
| `media/`, `flows/`, `toon-cast/`, `toons/`, `stories/`, `reviews/` | Thư mục phẳng, ai cũng đọc được |
| `cache/` | Khóa theo nội dung, không theo chủ |
| Mọi API | Trả về tất cả, không có người gọi |

### P1

**F6. API cục bộ không có lớp bảo vệ.** [đo] Chỉ nghe ở `127.0.0.1`, nhưng chấp nhận mọi `Host` và `Origin`:
yêu cầu mang `Host: evil.example` đọc được danh sách việc, và POST không có thân được thực thi.
Hệ quả [đọc]: trang web lạ mở trong trình duyệt có thể gọi `restart` hoặc xuất dữ liệu; tấn công DNS rebinding có thể đọc dữ liệu.
Riêng `shutdown-all` và nhóm `/v1/chatgpt` đã yêu cầu header riêng. POST tạo việc bằng `text/plain` bị từ chối (422).

**F7. Bộ lọc bí mật không nhận ra token mạng xã hội.** [đo] Token kiểu Facebook, Google, TikTok, tham số `access_token=` và
`client_secret=` đều lọt nguyên văn qua `redact_deep`. Event và log sẽ lưu token.

**F8. Chưa có kho bí mật.** [đọc] `kernel/secret.py` chỉ đọc biến môi trường và không có nơi gọi. Không lưu, làm mới hay
thu hồi được token theo từng thương hiệu.

**F9. Hủy việc không dừng tiến trình nặng.** [đọc] `adapter.cancel()` không được gọi ở đâu và `cancel_token` không bao giờ được bật.
Việc chuyển sang `CANCELLED` nhưng tiến trình dựng hình có thể chạy tiếp, chiếm CPU/GPU.

**F10. Giới hạn GPU/CPU không hoạt động.** [đo] Provider khai `gpu:1`, `cpu_heavy:2`, nhưng daemon chạy thật không cấu hình
dung lượng, nên bảng semaphore rỗng. Tối đa 3 việc nặng chạy cùng lúc trên máy 4 GB VRAM, chỉ có ngưỡng CPU cản lại.

**F11. Thử lại quá nhanh.** [đọc] Thử lại ở mức bước không chờ; router chờ khoảng 0,05 giây. Không phù hợp với giới hạn tần suất của mạng xã hội.
Hàng đợi lỗi (dead-letter) chỉ có cho event, chưa có cho việc.

**F12. Chưa có bộ lập lịch.** [đọc] `kernel/scheduler/` chỉ có một dòng mô tả. Hàng đợi nằm trong bộ nhớ và được nạp lại
khi khởi động; không có "chạy lúc X giờ". Cửa sổ thời gian dùng giờ UTC, nên "08:00–18:00" không phải giờ của bạn.
Daemon cũng không tự bật cùng Windows (REL-07).

**F13. Chưa có luồng phê duyệt.** [đọc] Mức CONFIRM trả về "đang chờ" nhưng không có cách duyệt (BL-021). Đăng bài cần thứ này.

### P2

- **F14.** Công tắc "Cho mọi màn dùng ChatGPT" **không có tác dụng**: router luôn loại provider này vì `PRIVACY_MISMATCH` [đo].
  ADR-0053 đã ghi, nhưng giao diện vẫn hiện như dùng được.
- **F15.** Màn Công việc mời "Nghiên cứu chủ đề", nhưng plugin chưa cài trên bản thật.
- **F16.** Dự án có ba định dạng JSON riêng (`toons`, `stories`, `reviews`), nằm ngoài cơ sở dữ liệu. Thư mục `projects/` còn thư mục của việc đã xóa.
- **F17.** Xóa việc để lại event, quyết định và chi phí không còn việc gốc (32 mã việc trong bảng chi phí) [đo]. Đây là chủ ý của ADR-0041, nhưng chưa ghi ai xóa.
- **F18.** SQL nằm rải ở 16 tệp trong `apps/paosd`. Đổi cơ sở dữ liệu hoặc ép lọc theo thương hiệu đều phải chạm mọi chỗ.
- **F19.** Plugin chưa bị cô lập thật; `fs`, `network`, `exec` mới chỉ khai báo (BL-025).
- **F20.** Tệp quá lớn: `registry.py` 705, `router.py` 1.087, `app.py` 913, `promo.py` 1.430 dòng.
- **F21.** README ghi "M5 sắp bắt đầu" trong khi M9 đã xong.

---

## 4. Đối chiếu kiến trúc đích

✅ dùng được · 🟡 có một phần · ❌ chưa có

| Mục chỉ thị | | Hiện có | Còn thiếu |
|---|---|---|---|
| Modular monolith, phân tầng | ✅ | Một tiến trình, ranh giới cưỡng chế bằng CI | — |
| Plugin | 🟡 | Registry, cài/gỡ, tiến trình riêng | Cô lập thật |
| Chạy nền theo event | 🟡 | Event bền, giao lại, dead-letter, phát lại | Tiếp tục theo bước, lập lịch |
| AI Manager trung tâm | 🟡 | `DecisionEngine` (tra bảng ý định), `Router`, `CostEngine`, `Runner` | Hiểu chỉ dẫn, lập kế hoạch, nạp ngữ cảnh thương hiệu, báo cáo |
| Tổ chức → thương hiệu → … | ❌ | Chữ "brand" chỉ là chữ in lên video | Toàn bộ |
| Người dùng, vai trò, phân quyền | ❌ | — | Toàn bộ |
| Research Engine | 🟡 | Plugin nghiên cứu, tìm tài liệu trên máy | Chưa cài, chưa dùng |
| Content Engine | 🟡 | Viết kịch bản theo từng màn | Nội dung độc lập với video, biến thể theo nền tảng |
| Media Engine | ✅ | Hoạt hình, quảng cáo, đọc truyện, giọng, tranh | Gom phần trùng |
| Publishing Engine | ❌ | — | Toàn bộ |
| Analytics Engine | ❌ | Chỉ có chi phí nội bộ | Toàn bộ |
| Knowledge Engine | 🟡 | Bộ nhớ, đồ thị, tìm vector | Theo thương hiệu; chưa có dữ liệu thật |
| Facebook, YouTube, TikTok | ❌ | — | Toàn bộ |
| Chống trùng | 🟡 | Khóa theo bước, sổ chi phí | Chống trùng với bên ngoài |
| Nhật ký kiểm toán | 🟡 | Bảng chỉ ghi thêm, có trigger | Nơi ghi |
| Kiểm tra sức khỏe | 🟡 | `/v1/health`, `doctor`, health của provider | Dung lượng đĩa, hàng đợi, hạn token |
| Sao lưu, khôi phục | ❌ | Xuất/nhập một phần | Tự động, đầy đủ, có thử khôi phục |

---

## 5. Giữ, gộp, giản lược, bỏ, phát triển

**Giữ**
- `kernel/`, `sdk/`, hợp đồng capability và event, bộ cổng CI, cấu trúc thư mục hiện tại (không tạo `src/`).
- `Router`: chọn provider, ngân sách, chặn dữ liệu riêng tư, giải thích quyết định.
- `local_toon`, `local_studio`, `local_voice`, `local_translate`, `local_illustrate`.
- Mười bảy "agent": chúng là **bước xử lý** của workflow. Chỉ 7 agent được phép gọi mô hình ngôn ngữ; không agent nào tự đặt mục tiêu.
  Chúng không trái quy tắc "một AI Manager". Không cần đổi tên, chỉ cần ghi rõ vai trò.

**Gộp**
- Ba kiểu dự án JSON → một thực thể Nội dung trong cơ sở dữ liệu, phần riêng để trong cột JSON.
- Màn Tạo video, Studio, Phim bán hàng → một màn sản xuất với nhiều mẫu.
- `bookreview` và `storyread`: gộp phần tách chữ, vẽ tranh, đọc giọng.
- Tổng quan, Công việc, Sự kiện, Giải thích → một màn Vận hành.

**Giản lược**
- `DecisionEngine`: bảng ý định hiện chỉ có 1 lựa chọn mỗi ý định, nên phần chấm điểm chưa có việc để làm. Giữ bản ghi quyết định, để AI Manager dùng sau.
- Bộ nhớ và đồ thị tri thức: ngừng mở rộng tới khi có người dùng kết quả; thêm phạm vi thương hiệu.
- Tách `registry.py`, `router.py`, `app.py` khi đụng tới, không tách riêng một đợt.

**Bỏ (chỉ khi bạn duyệt từng mục)**

| Mục | Lý do | Điều kiện |
|---|---|---|
| `video.plan_and_script@1–3`, `demo.pipeline` | Bản cũ, chỉ còn trong kiểm thử và lịch sử | Chuyển kiểm thử trước |
| `video.plan_and_script@4`, 5 agent chỉ phục vụ nó (`planning`, `image`, `voice`, `subtitle`, `render`) và provider `local_ffmpeg`, `local_card_image`, `local_subtitle` | Đã được Studio thay (ADR-0042) | ADR-0042 cố ý giữ để tái lập video cũ; giữ `script.agent` vì `script_with_review` còn dùng |
| Công tắc ChatGPT cho mọi màn | Không có tác dụng | Hoặc sửa cho chạy, có đồng ý theo thương hiệu |
| Provider stub trong bản chạy thật | F3 | Vẫn giữ cho kiểm thử |

Thử đồ (`image.tryon`) và Quy trình kéo-nối hầu như không được dùng. Tôi đề nghị **giữ nhưng ngừng đầu tư**, không xóa.

**Phát triển:** tenant và phân quyền, bộ lập lịch bền, kho bí mật, phê duyệt, Publishing, Analytics, AI Manager.

---

## 6. Hướng thiết kế đề nghị cho Phase 02

1. **Một cơ sở dữ liệu, thêm migration.** `012+` tạo `organizations`, `brands`, `projects`, `campaigns`, `contents`, `content_variants`,
   `social_accounts`, `publications`, `users`, `memberships`. Dữ liệu cũ gán vào tổ chức và thương hiệu mặc định.
2. **Chống lẫn dữ liệu bằng ba lớp.** SQLite không có phân quyền theo dòng, nên cần: bật khóa ngoại cùng khóa ghép `(org_id, id)`;
   mọi truy vấn nghiệp vụ đi qua repository bắt buộc nhận `TenantContext`; kiểm thử đối kháng "tổ chức A đọc B" thành một cổng CI.
3. **Kernel chỉ biết phạm vi**, không biết "thương hiệu" là gì: thêm `org_id`, `brand_id` vào việc và event.
4. **AI Manager là một dịch vụ trong `apps/`**, thay chỗ của `DecisionEngine`: chỉ dẫn → kế hoạch có cấu trúc → duyệt → việc.
   Nó chỉ gọi công cụ đã đăng ký, không chạm cơ sở dữ liệu trực tiếp. Mô hình nhỏ trên CPU chọn trong danh sách đóng; phần quyết định vẫn là mã.
5. **Đăng bài theo máy trạng thái riêng:** `draft → approved → scheduled → uploading → processing → published | failed | unknown`.
   Mỗi lần đăng có khóa duy nhất ghi *trước* khi gọi ra ngoài. Mất kết nối giữa chừng thì vào `unknown` và phải **hỏi lại nền tảng**, không gửi lại.
   Chỉ báo "đã đăng" khi có mã bài và đọc lại được bài đó.
6. **Kho bí mật** mã hóa bằng Windows DPAPI, mỗi tài khoản một mục. Doc 09 cấm đọc kho mật khẩu của hệ điều hành, nên dùng tệp mã hóa riêng của PAOS.
7. **Lưu trữ:** cơ sở dữ liệu trên SSD nếu đủ chỗ; video, mô hình, cache, bản sao lưu trên HDD; có hạn mức và dọn cache.

**Rủi ro bên ngoài [giả định, kiểm bằng tài liệu chính thức ở Phase 07]:** cả ba nền tảng yêu cầu duyệt ứng dụng cho một số quyền đăng.
Ứng dụng chưa duyệt có thể chỉ đăng được ở chế độ riêng tư. Nên nộp hồ sơ sớm vì thời gian chờ không do ta kiểm soát.

---

## 7. Thứ tự đề nghị

| Bước | Nội dung | Xong khi |
|---|---|---|
| **A. Vá nền** (đầu Phase 03) | F1, F2, F3, F6, F7, F10 | Khôi phục được từ bản sao lưu; xóa có Trash và nhật ký; thiếu engine thì báo lỗi, không ra tệp giả |
| **B. Độ bền** (Phase 03) | F4, F8, F9, F11, F12, F13 | Tắt máy giữa workflow rồi bật lại: bước đã xong không chạy lại; việc hẹn giờ vẫn chạy |
| **C. Tenant** (Phase 04) | F5, F16, F18 | Hai tổ chức thử nghiệm không đọc được dữ liệu của nhau qua API, tệp, cache và bộ nhớ |
| **D. AI Manager** (Phase 05) | §6.4 | Một câu lệnh tạo được kế hoạch cho đúng thương hiệu, có duyệt |
| **E. Nội dung, đăng, số liệu** (Phase 06–08) | Một nền tảng trước, rồi hai nền tảng còn lại | Đăng một video thử, có mã bài đọc lại được |

Bước A nên làm ngay cả khi bạn hoãn phần nhiều thương hiệu, vì nó bảo vệ dữ liệu đang có.

---

## 8. Quyết định cần bạn

1. **Đổi hiến pháp dự án?** Thay ADR-0011 và sửa doc 00 §6 để cho phép nhiều tổ chức. *Đề nghị: có, nhưng vẫn chạy trên một máy, không làm SaaS.*
2. **Khách hàng có đăng nhập không?** *Đề nghị: chưa. Bạn là người vận hành duy nhất; dựng sẵn bảng vai trò, mở đăng nhập sau.*
3. **Nền tảng đầu tiên?** *Đề nghị: YouTube, vì hoạt hình là việc chính của bạn; kiểm điều kiện API trước khi chốt.*
4. **AI đám mây cho nội dung của khách?** *Đề nghị: mặc định tắt, bật theo từng thương hiệu.*
5. **Danh sách "Bỏ" ở §5:** duyệt từng mục, hay giữ tất cả?

---

## 9. Giới hạn của kiểm toán này

- Không chạy dựng video, mô hình AI hay ChatGPT thật.
- F4, F9, F11 kết luận từ mã, chưa tái hiện.
- Không đọc từng dòng của ~13.000 dòng engine đồ họa; chỉ xem kích thước, phụ thuộc và nơi dùng.
- Không xem được kết quả CI trên GitHub vì máy chưa đăng nhập `gh`.
- Chưa gọi hay tra API của Facebook, YouTube, TikTok.
