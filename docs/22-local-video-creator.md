# 22 — Local Video Creator Pro: kiểm toán và thiết kế (100% local, không tốn phí)

Ngày: 2026-12-20. **Đã triển khai (ADR-0042).** Thay cho đề xuất cloud ở `docs/21`. Chưa làm: kéo-thả
trên timeline, chỉnh keyframe bằng tay, chạy tiếp giữa workflow.

## 0. Ràng buộc

Không AI API, không cloud, không gửi dữ liệu ra ngoài, không phí theo lượt, không tự tải model AI,
không dùng LLM trong Creative Engine, chạy được khi ngắt mạng.

Hai mô hình nơ-ron đã cài trước đó theo yêu cầu cũ: giọng Piper (đề xuất **giữ**, vì mục 8 của chỉ
thị cho phép TTS local) và Ollama `qwen2.5:3b` (luồng video mới **không dùng**; các tính năng khác
của PAOS vẫn dùng).

## 1. Chức năng hiện có

Nhận chủ đề + ảnh/clip → dàn ý và lời thoại (LLM) → giọng Piper → phụ đề ước lượng → ffmpeg phóng
thu ảnh, cắt thẳng → mp4 1280×720 25 fps. Nền dùng lại được: workflow DAG, router/provider, cache,
thử lại, sổ sự kiện, thư mục theo tên việc, giao diện web, kho ảnh.

Lỗi đã thấy: đọc cả chữ "Voice-over", "Đoạn 1".

## 2. Chức năng còn thiếu

Phân tích chủ đề theo luật; mẫu kịch bản; storyboard; lớp và ghép lớp; keyframe/easing; chữ động;
phụ đề từng từ; chuyển cảnh; nhạc, tiếng động, hạ nhạc khi đọc, chuẩn hóa âm lượng; 9:16/1:1;
timeline; xem trước; sửa từng cảnh; QC.

## 3. Công nghệ

| Việc | Chọn | Giấy phép |
| --- | --- | --- |
| Vẽ lớp, chữ, hiệu ứng | **skia-python** trên GPU | BSD |
| Ngữ cảnh OpenGL, shader | **ModernGL** | MIT |
| Mảng ảnh, âm thanh tổng hợp | NumPy | BSD |
| Đọc ảnh, xử lý trước | Pillow | MIT-CMU |
| Giải mã clip, trộn tiếng, mã hóa | FFmpeg (đã cài) | GPL (bản đang cài) |
| Tách nền có người chỉ khung (tùy chọn, giai đoạn 4) | OpenCV GrabCut, thuật toán cổ điển | Apache 2.0 |
| Giọng đọc | Piper (đã cài) hoặc file bạn thu | Phần mềm GPL-3.0; dữ liệu giọng CC BY 4.0, nên ghi công |
| Font | Be Vietnam Pro | OFL-1.1 |

Loại **Remotion**: giấy phép riêng (miễn phí đến 3 người, trên đó phải trả), không phải mã nguồn mở.
Nếu sau này phân phối ứng dụng cho người khác, điều khoản GPL của Piper và FFmpeg sẽ áp dụng.

### 3.1 Số đo trên máy này (i5-8300H, Intel UHD 630, khung 1080×1920)

| Cách dựng khung | Tốc độ |
| --- | --- |
| Skia vẽ bằng CPU | 0,7 khung/giây — **không dùng được** |
| OpenCV + NumPy (CPU, 1 luồng) | 48 khung/giây |
| ModernGL trên GPU | 45 khung/giây |
| **Skia trên GPU** (ảnh, làm mờ mỗi khung, chữ) | **62 khung/giây** |
| Cả chuỗi Skia GPU → mp4, 10 giây video 30 fps | 5,9 giây (libx264) · 6,8 giây (Intel QSV) |

NVENC của GTX 1050 **không dùng được**: FFmpeg 9.1 đòi driver NVIDIA 610, máy đang 552.12. Cảnh thật
nhiều lớp sẽ chậm hơn các số trên.

## 4. Kiến trúc Procedural Video Engine

```mermaid
flowchart TD
  IN[Form: chủ đề, thông điệp, khách hàng, sản phẩm, phong cách, mục tiêu + ảnh/clip] --> DIR
  subgraph Plan [Việc 1: lên kế hoạch]
    DIR[director: phân tích theo luật] --> SC[mẫu cấu trúc + điền chỗ trống] --> SB[storyboard.json]
  end
  SB --> UI{Bạn xem và sửa}
  UI --> TTS
  subgraph Render [Việc 2: dựng]
    TTS[Giọng từng câu] --> TL[timeline.json: độ dài cảnh theo giọng]
    TL --> SCN[Dựng từng cảnh, có cache]
    TL --> AUD[Trộn âm thanh]
    SCN --> MUX[FFmpeg ghép + chuyển cảnh]
    AUD --> MUX
    MUX --> QC{QC}
  end
  QC --> OUT[video.mp4 + srt + project.json]
```

- **Không sửa kernel.** Tách hai workflow (`video.plan`, `video.render`) nên bước duyệt không cần
  trạng thái chờ; lặp theo cảnh nằm trong provider nên không cần bước `foreach`.
- **Vị trí mã:** `agents/director/` (luật + mẫu), `providers/local_studio/` (engine). Capability mới
  `video.compose@1`, `media.qc@1`. Provider local nên bộ lọc riêng tư và ngân sách không chặn.
- **Topic Analyzer:** đọc thẳng các dòng "Thông điệp / Khách hàng / Sản phẩm / Phong cách / Mục
  tiêu" (đúng cách bạn đã nhập ở việc 1006); thiếu trường nào dùng mặc định của mẫu.
- **Script Template Engine:** nhiều cấu trúc (móc câu–vấn đề–giải pháp–kêu gọi; giới thiệu sản
  phẩm; trước–sau; kể chuyện; khuyến mãi), mỗi cấu trúc nhiều biến thể câu, chọn theo hạt giống để
  "làm lại" ra bản khác.

## 5. Motion Graphics Engine

Mỗi cảnh là danh sách **lớp** (ảnh, clip, chữ, hình, hạt, gradient). Mỗi thuộc tính (vị trí, cỡ,
xoay, độ mờ, mờ nhòe, màu) là chuỗi **keyframe + easing**. Trên đó là các khối dùng lại: chữ bay
vào từng từ/ký tự, phụ đề tô từ đang đọc, nhãn sản phẩm, thẻ giá, nút kêu gọi, lower third, logo,
tuyết/lấp lánh, máy quay ảo (dolly, pan, rung nhẹ), chuyển cảnh (vuốt, phóng qua, mặt nạ tròn,
lóa sáng), chỉnh màu. Vùng an toàn: chữ không đè lên khung mặt bạn đánh dấu và luôn đủ tương phản.

## 6. Audio Engine

Giọng tổng hợp **theo từng câu** nên biết chính xác độ dài mỗi câu; không câu nào bị cắt. Mốc từng
từ ước lượng theo âm tiết (tiếng Việt tách âm tiết bằng dấu cách), chỉnh tại chỗ ngắt nghỉ dò bằng
`silencedetect` — độ chính xác **chưa đo**. Nhạc nền và tiếng động (whoosh, pop, riser) **sinh bằng
thuật toán** nên không vướng bản quyền, chất lượng đơn giản; bạn có thể đưa file nhạc riêng. Trộn:
`sidechaincompress` hạ nhạc khi đọc, `afade`, `loudnorm` về -14 LUFS.

## 7. Timeline và Rendering

Dựng mỗi cảnh thành một file tạm, khóa cache là băm của mô tả cảnh: sửa một cảnh chỉ dựng lại cảnh
đó, tắt giữa chừng thì lần sau dùng lại cảnh đã xong. Hồ sơ xuất: xem trước 540×960 15 fps; bản
cuối 1080×1920, 1920×1080, 1080×1080 ở 30 fps, H.264 + AAC. QC: thiếu file, khung đen, im lặng, vỡ
tiếng, âm lượng, chữ tràn khung, tương phản, sai tỷ lệ/độ dài, thiếu luồng tiếng. Chưa qua QC thì
không đánh dấu hoàn thành.

## 8. Cấu trúc dữ liệu

```json
{
  "brief": {"topic": "", "message": "", "audience": "", "product": "", "style": "", "goal": ""},
  "settings": {"aspect": "9:16", "fps": 30, "template": "fashion", "seed": 1},
  "scenes": [{
    "id": "s01", "role": "hook", "duration": 3.2,
    "voice": {"text": "", "file": "", "words": [{"w": "", "start": 0.0, "end": 0.0}]},
    "camera": {"move": "dolly_in", "ease": "out_cubic"},
    "layers": [{"type": "image", "source": "", "keyframes": [{"t": 0, "prop": "scale", "value": 1.0}]}],
    "sfx": ["whoosh"], "transition": "wipe_up"
  }],
  "audio": {"music": {"source": "generated", "bpm": 100}, "duck_db": -12}
}
```

Thư mục việc giữ nguyên `hinh-anh/ am-thanh/ kich-ban/`, **xin thêm** `storyboard/`, `previews/`.

## 9. Tối ưu hiệu suất

Vẽ trên GPU; làm mờ/thu nhỏ ảnh một lần rồi dùng lại; chữ vẽ sẵn thành ảnh khi không đổi; đẩy
khung thẳng vào FFmpeg; xem trước độ phân giải thấp; cache theo cảnh; dự phòng libx264 khi không có
QSV. Chạy song song nhiều tiến trình dựng: **chưa đo**.

## 10. Lộ trình và nghiệm thu

| Giai đoạn | Nội dung | Nghiệm thu |
| --- | --- | --- |
| **0. Lõi** | Engine lớp/keyframe, storyboard, mẫu Fashion Commercial, phụ đề từng từ, bỏ đọc nhãn | Video 25–35 giây 1080×1920 từ đúng 3 ảnh của bạn; dựng không quá 3 lần thời lượng; bạn duyệt hình |
| **1. Chuyển động + âm thanh + QC** | Chữ động, chuyển cảnh, nhạc, tiếng động, trộn, QC | Không lỗi QC; không câu nào bị cắt; không nhãn kỹ thuật |
| **2. Studio** | Màn storyboard, xem trước, sửa chữ/ảnh/độ dài/chuyển cảnh, dựng lại một cảnh | Sửa một cảnh chỉ dựng lại cảnh đó |
| **3. Thư viện mẫu** | 8 mẫu, 16:9 và 1:1, hồ sơ xuất | Mỗi mẫu ra bố cục khác nhau rõ rệt |
| **4. Nâng cao** | Timeline/lớp, tách nền GrabCut, parallax, shader | Kéo thả trên timeline; ghép người lên nền khác |

## 11. Giới hạn phải biết trước

- **Người trong ảnh tĩnh không thể đi hay xoay người.** Chỉ máy quay, lớp và đồ họa chuyển động.
  Người hoạt động thật chỉ có từ clip bạn quay.
- "Character animation" là nhân vật vẽ 2D, không phải người thật.
- Parallax cần ảnh đã tách nền (PNG) hoặc GrabCut có bạn khoanh; viền sẽ không hoàn hảo.
- Lời thoại theo mẫu kém linh hoạt hơn LLM và có thể lặp; bạn sửa được trước khi dựng.
- Giọng Piper ở mức khá; tự thu giọng sẽ hay hơn.
- QC tự động không đánh giá được video có đẹp hay không.
