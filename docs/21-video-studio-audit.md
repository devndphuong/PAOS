# 21 — Kiểm toán UC1 và đề xuất nâng cấp thành Professional AI Video Creator Agent

> **Đã thay thế (2026-12-20):** người dùng yêu cầu 100% local, không tốn phí. Xem `docs/22`.

Ngày kiểm: 2026-12-20. Đây là **đề xuất**, chưa viết code tính năng nào theo tài liệu này.
Cách đọc nguồn: **[máy]** đo trên máy này; **[mã]** đọc từ mã nguồn; **[chính thức]** trang của
nhà cung cấp; **[bên thứ ba]** blog/trang tổng hợp, cần kiểm lại trước khi tính tiền.

## 1. Kết luận ngắn

- UC1 hiện nay là **trình ghép slideshow có giọng đọc**, không tạo được chuyển động của con người.
- Máy này **không chạy được** mô hình sinh video có người chuyển động. Phần đó phải dùng cloud.
- Kiến trúc hiện có (capability, provider, router, workflow, chi phí) dùng lại được, nhưng có
  **năm chỗ đang chặn** việc cắm dịch vụ cloud (mục 7.3).
- Rủi ro lớn nhất chưa biết: dịch vụ sinh video có chấp nhận **ảnh người thật** của bạn không.
  Phải thử trước khi xây (giai đoạn 0).
- Đề xuất trước đây của tôi (dựng khung hình bằng Playwright/Edge) **được rút lại**: nó chỉ làm
  đồ họa chuyển động, không làm người chuyển động.

## 2. UC1 hiện tại (câu 1–3)

| Khâu | Đang dùng [mã] | Giới hạn thật |
| --- | --- | --- |
| Lập dàn ý, kịch bản | Ollama `qwen2.5:3b` chạy CPU | Yếu về ý tưởng, không nhìn thấy ảnh; đọc cả nhãn "Voice-over", "Đoạn 1" |
| Ảnh | Ảnh bạn tải lên, hoặc thẻ chữ vẽ bằng ffmpeg | Không sinh ảnh |
| Video | ffmpeg: phóng/thu ảnh tĩnh, lặp clip, cắt thẳng | **Không sinh chuyển động** |
| Giọng đọc | Piper `vi_VN-vais1000-medium` (dự phòng SAPI) | Một giọng, không biểu cảm |
| Phụ đề | Ước lượng theo tốc độ đọc, co giãn theo độ dài tiếng | Không khớp từng từ |
| Âm thanh khác | Không có | Không nhạc, không tiếng động, không trộn |
| Đầu ra | 1280×720, 25 fps | Yêu cầu là 1080×1920, 30 fps |
| Điều phối | Workflow DAG, chạy song song ảnh/giọng/phụ đề, thử lại, cache, sổ chi phí | Không tạo lại từng cảnh, không duyệt giữa chừng |
| Kiểm chất lượng | Không có cho video | — |

Agent đang có: planning, script, image, voice, subtitle, render, summarize, review.
**Chưa có:** director, storyboard, video generation, sound design, editing, QC.

**Câu 3 — có tạo được video người chuyển động không? Không.** Chỉ phát lại clip bạn đưa vào.

## 3. Môi trường đã kiểm [máy]

| Hạng mục | Kết quả |
| --- | --- |
| GPU | GTX 1050, 4 GB VRAM, driver **552.12** |
| CPU / RAM | i5-8300H / 15,8 GB |
| Ổ C / Ổ D còn trống | 14,7 GB / 341 GB (sau khi chuyển mô hình Ollama sang D) |
| Đã cài | Python 3.12, Node, uv, ffmpeg 9.1, Ollama, piper-tts, onnxruntime |
| Chưa có | torch, công cụ sinh video, Docker, khóa API của bất kỳ dịch vụ video nào |

- Ollama yêu cầu driver **570 trở lên** cho card đời GTX 1050
  ([chính thức](https://docs.ollama.com/gpu)). Driver hiện là 552.12, khớp với lỗi CUDA đã gặp.
  Cập nhật driver NVIDIA (miễn phí) có khả năng cho Ollama dùng lại GPU; chưa kiểm chứng.
- Mô hình Ollama nằm ở `D:\Dl\PAOS\models\ollama` (biến người dùng `OLLAMA_MODELS`).
  Mô hình và gói mới sẽ đặt ở ổ D.

## 4. Sinh video (câu 4)

### 4.1 Chạy local: không khả thi trên máy này

FramePack, lựa chọn nhẹ nhất tìm được, yêu cầu RTX 30/40/50 và tối thiểu 6 GB; dòng GTX 10
không được thử ([chính thức](https://github.com/lllyasviel/FramePack)). Các mô hình khác (Wan, LTX)
đòi nhiều VRAM hơn ([bên thứ ba](https://ltx.io/blog/open-video-model-vram-requirements)).

### 4.2 Dịch vụ cloud

| Mô hình | Giá mỗi giây (USD) | Ghi chú |
| --- | --- | --- |
| Gemini Omni 1.2 Flash | 0,02 (360p) · 0,07 (720p) · 0,10 (1080p) | [chính thức, Runway](https://docs.dev.runwayml.com/guides/pricing/); clip 3–15 giây, khung 9:16, tối đa 6 ảnh tham chiếu, có tiếng; 1080p là phóng từ 720p ([Google](https://ai.google.dev/gemini-api/docs/video)) |
| Kling 3.0 Standard | 0,084 (không tiếng) · 0,126 (có tiếng) | [chính thức, fal](https://fal.ai/models/fal-ai/kling-video/v3/standard/image-to-video) |
| Kling 4.0 | 0,157 (720p) · 0,235 (1080p) | [chính thức, Runway](https://docs.dev.runwayml.com/guides/pricing/) |
| Veo 3.1 Fast | 0,10 (không tiếng) · 0,15 | qua Runway |
| Veo 3.1 | 0,20 (không tiếng) · 0,40 | qua Runway |
| Runway Gen-4.5 | 0,12 | Runway |
| Wan 3 | 0,10 (720p) · 0,20 (1080p) | qua Runway |
| OpenAI Sora | — | API đã ngừng ngày 24/9/2026 ([chính thức](https://help.openai.com/en/articles/20001152-what-to-know-about-the-sora-discontinuation)) |
| Luma | chưa kiểm giá | — |

**Lưu ý:** Veo 3.1 bản preview trên Gemini API đã tắt ngày 22/10/2026
([chính thức](https://ai.google.dev/gemini-api/docs/video)); đừng xây theo tài liệu cũ.

**Đề xuất:** dùng **Gemini Omni Flash làm chính** (một khóa dùng được cả video, ảnh, giọng đọc
tiếng Việt, nhạc), **Kling qua fal làm dự phòng**.

### 4.3 Ảnh người thật

Google ghi rằng không hỗ trợ tải lên/chỉnh sửa ảnh của một số người nhận diện được; trên diễn
đàn nhà phát triển có người bị chặn với chính ảnh của mình
([bên thứ ba](https://discuss.ai.google.dev/t/real-peoples-names-or-likenesses-block-on-own-footage-gemini-omni-flash-preview-skyhill-hq/179433)).
Chính sách của Kling về việc này tôi **chưa kiểm**. Phương án khi bị chặn: dùng người mẫu do AI
tạo (không giống người thật nào) mặc sản phẩm của bạn. Chỉ dùng ảnh người đã đồng ý.

## 5. Local hay cloud (câu 5–6)

| Thành phần | Nơi chạy | Công nghệ |
| --- | --- | --- |
| Sinh video có chuyển động | **Cloud** | Gemini Omni / Kling |
| Ảnh tham chiếu (nhân vật, bối cảnh) | **Cloud** | Gemini image (khoảng 0,04 USD/ảnh) |
| Đạo diễn, biên kịch, storyboard | **Cloud nên dùng** | LLM nhìn được ảnh; model 3B local quá yếu |
| Giọng quảng cáo tiếng Việt | **Cloud nên dùng** | Gemini TTS có tiếng Việt ([chính thức](https://ai.google.dev/gemini-api/docs/speech-generation)); Piper làm bản nháp miễn phí |
| Nhạc nền | Cloud hoặc file của bạn | Lyria khoảng 0,08 USD/bài |
| Tiếng động | Local | Thư viện file bạn được phép dùng |
| Căn phụ đề từng từ | Local | faster-whisper trên CPU (chưa cài) |
| Tách nền | Local | rembg/onnxruntime (chưa cài mô hình) |
| Dựng phim, chữ động, chuyển cảnh | Local | **Remotion** (miễn phí cho cá nhân/công ty đến 3 người, [chính thức](https://www.remotion.dev/docs/license)) + ffmpeg trộn tiếng, mã hóa |
| Thử đồ ảo (tùy chọn) | Cloud | FASHN khoảng 0,075 USD/ảnh [bên thứ ba] |
| Phóng to video | Không làm | GPU quá yếu; lấy 1080p từ nhà cung cấp |

## 6. Chi phí một video (câu 7)

**Giả định chưa được đo:** mỗi cảnh trung bình phải sinh **2 lần** mới đạt. Giai đoạn 0 sẽ đo.

| Mức | 60 giây | 90 giây |
| --- | --- | --- |
| Nháp: Omni 360p | 2,4 | 3,6 |
| **Chuẩn: Omni 720p** | **8,4** | **12,6** |
| Omni 1080p | 12 | 18 |
| Kling 3.0 Standard, không tiếng | 10 | 15 |
| Cao cấp: Veo 3.1 có tiếng | 48 | 72 |

Đơn vị USD, chỉ tính clip video. Cộng thêm khoảng 2–3 USD cho ảnh tham chiếu, giọng, nhạc.
**Mức chuẩn: khoảng 11 USD cho 60 giây, 15–16 USD cho 90 giây.** Chưa gồm tiền LLM viết kịch bản.
Gói video không có bậc miễn phí ([Google](https://ai.google.dev/gemini-api/docs/pricing)). Bản cuối
là lần sinh mới, không giống hệt bản nháp 360p.

## 7. Kiến trúc (câu 9)

### 7.1 Luồng xử lý

```mermaid
flowchart TD
  B[Yêu cầu + ảnh sản phẩm] --> D[Director: concept, phong cách]
  D --> S[Script + Storyboard: storyboard.json]
  S --> R1{Bạn duyệt / sửa}
  R1 --> IMG[Image: ảnh tham chiếu từng cảnh]
  R1 --> VO[Voice: giọng từng cảnh]
  R1 --> MU[Sound: nhạc, tiếng động]
  VO --> AL[Subtitle: căn từng từ]
  IMG --> VG[Video Gen: clip từng cảnh, độ dài theo giọng]
  VO --> VG
  VG --> ED[Editor: Remotion + ffmpeg]
  AL --> ED
  MU --> ED
  ED --> QC{QC}
  QC -- cảnh lỗi --> VG
  QC -- đạt --> R2{Bạn duyệt bản cuối}
  R2 -- sửa một cảnh --> VG
  R2 --> F[final/final_video.mp4]
```

Giọng đọc làm **trước** clip để biết mỗi cảnh cần dài bao nhiêu; ảnh, giọng, nhạc chạy song song.

### 7.2 Capability và agent mới

| Capability | Provider đầu tiên | Agent dùng |
| --- | --- | --- |
| `video.generate@1` (chữ/ảnh/tham chiếu → clip) | gemini_omni, fal_kling | Video Generation |
| `image.generate@1` (mở rộng ảnh tham chiếu) | gemini_image | Image |
| `text.generate@1` (đầu vào có ảnh) | gemini | Director, Script, Storyboard |
| `audio.tts@1` | gemini_tts, Piper | Voice |
| `audio.music@1`, `audio.sfx@1` | lyria, thư viện local | Sound Design |
| `speech.align@1` | whisper_local | Subtitle |
| `video.compose@1` (timeline → mp4) | remotion | Editing |
| `media.qc@1` | ffmpeg + LLM nhìn khung hình | Quality Control |

Giữ kernel mù AI (P1): mọi model cụ thể nằm ở `providers/`.

### 7.3 Năm chỗ đang chặn [mã]

1. **Bộ lọc riêng tư** loại mọi provider không khai `private` (`apps/paosd/router.py`,
   `PRIVACY_MISMATCH`): hiện không dịch vụ cloud nào được gọi. Cần "đồng ý gửi ra ngoài" theo việc.
2. **Ngân sách** `policies/budget.yaml`: 20 JPY mỗi việc, vượt là chặn. Cần đơn giá theo giây,
   trần mỗi video, hỏi trước khi vượt.
3. **Khóa API** chỉ đọc từ biến môi trường `PAOS_SECRET_<PROVIDER>_<KEY>` (`kernel/secret.py`).
   Đủ để bắt đầu; không ghi khóa vào mã hay repo.
4. **Workflow tĩnh**: chỉ có `capability | agent | parallel | self_correction`, không lặp theo số
   cảnh. Cần bước `foreach` và trạng thái chờ duyệt (`WAITING` đã có trong máy trạng thái).
5. **Chưa chạy tiếp được sau khi tắt** giữa workflow. Sinh video tốn tiền: phải lưu mã tác vụ của
   nhà cung cấp để khởi động lại không trả tiền lần hai.

### 7.4 Thư mục dự án và thông số

Workflow mới ghi vào `artifacts/<pid>-<tên>/` với `brief/ scripts/ storyboard/ references/ images/
generated-videos/ voice/ music/ sound-effects/ subtitles/ previews/ renders/ logs/ final/`; xuất
`final_video.mp4`, `final_video.srt`, `voiceover.mp3`, `script.json`, `storyboard.json`,
`project_metadata.json`. Mặc định 9:16, 1080×1920, H.264, 30 fps, AAC. Việc cũ giữ cấu trúc cũ.

## 8. Mức chất lượng đạt được (câu 8)

**Làm được:** cảnh ngắn người đi, xoay, đưa tay; máy quay tracking/dolly; dựng nhịp quảng cáo,
chữ động, phụ đề từng từ, nhạc; tạo lại riêng một cảnh.
**Không hứa được:** khuôn mặt và trang phục giống 100% giữa các cảnh; logo, chữ trên sản phẩm giữ
nguyên; tay và chuyển động vải luôn đúng; đạt chuẩn thương mại mà không ai xem lại. Sản phẩm thật
cần chính xác tuyệt đối thì ghép (composite) ảnh thật thay vì để model vẽ lại.
Quyền dùng thương mại và việc nhà cung cấp dùng dữ liệu của bạn: **phải đọc điều khoản**, tôi chưa
kiểm. Video của Google có dấu chìm SynthID.

## 9. Lộ trình và nghiệm thu (câu 10)

| Giai đoạn | Việc | Nghiệm thu |
| --- | --- | --- |
| **0. Thử nghiệm** (khoảng 10–20 USD) | Cập nhật driver; bỏ đọc nhãn kỹ thuật; thử 4–6 clip với ảnh người và sản phẩm thật trên Omni và Kling | Báo cáo kèm clip; tiền đã tốn; ảnh người thật có bị chặn không; bạn chấm độ đúng sản phẩm |
| **1. Nền cloud** | `video.generate`, một provider, đồng ý gửi dữ liệu, trần chi phí, tác vụ bất đồng bộ | Một clip 9:16 tạo từ web; chi phí vào sổ; tắt giữa chừng rồi bật lại không trả tiền lần hai |
| **2. Đạo diễn + Review Studio** | Director, storyboard.json đủ 16 trường, màn duyệt | Sửa lời/prompt/ảnh, đổi thứ tự, tạo lại đúng một cảnh |
| **3. Sản xuất nhiều cảnh** | `foreach`, giọng từng cảnh, căn từng từ, Remotion, nhạc, tiếng động, trộn | Video 60 giây 1080×1920 30 fps; không câu nào bị cắt; không đọc hay hiện nhãn kỹ thuật |
| **4. QC tự động** | Khung đen, im lặng, âm lượng, chữ tràn khung, kiểm sản phẩm | Lỗi chỉ ra đúng cảnh; chỉ tạo lại cảnh đó |
| **5. Hoàn thiện** | Nhất quán nhân vật, thử đồ ảo, nhiều phong cách, provider dự phòng | Ba video liên tiếp bạn chấp nhận đăng |

Mỗi giai đoạn: CI xanh, ADR cho dependency mới, thử trên đúng PAOS đang chạy.

## 10. Quyết định cần bạn

1. Đồng ý dùng cloud và **gửi ảnh của bạn ra ngoài** cho các việc bạn chọn.
2. Tạo khóa API Gemini có bật thanh toán (và fal nếu muốn thử Kling). Bạn tự đặt vào biến môi
   trường `PAOS_SECRET_GEMINI_API_KEY`, **không dán vào khung chat**.
3. Trần chi phí cho giai đoạn 0 (đề xuất 20 USD).
