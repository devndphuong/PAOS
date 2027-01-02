# 15 — Architecture Decision Records (ADR)

**Mẫu:** mỗi ADR gồm Bối cảnh → Quyết định → Lý do → Hệ quả → Phương án đã loại.
**Quy tắc:** ADR không bao giờ bị xóa hay sửa nội dung. Muốn đổi ý → viết ADR mới có trạng thái `Supersedes ADR-XXXX`.

---

## ADR-0001 — Python 3.12 + asyncio cho Kernel
**Trạng thái:** Accepted · 2026-08

**Bối cảnh:** Kernel điều phối I/O nhiều (gọi provider, đọc file, chờ tiến trình), tính toán nặng nằm ở provider.
**Quyết định:** Kernel viết bằng Python 3.12, mô hình bất đồng bộ asyncio, một tiến trình `paosd`.
**Lý do:** hệ sinh thái AI/tooling phong phú nhất; tốc độ phát triển cao — yếu tố sống còn với một người làm; công việc là I/O-bound nên GIL không phải nút thắt; dễ đọc lại sau 2 năm.
**Hệ quả:** phải kỷ luật về typing (`mypy --strict` cho `kernel/`); công việc CPU nặng phải đẩy sang subprocess; nếu một module nghẽn thật sự, contract cho phép viết lại bằng Rust mà không ảnh hưởng phần còn lại.
**Đã loại:** Go (hệ sinh thái AI yếu hơn, chậm phát triển hơn) · Rust (an toàn nhất nhưng tốc độ phát triển không phù hợp với 1 người) · TypeScript (tốt cho UI, yếu cho tooling AI local).

---

## ADR-0002 — SQLite (WAL) cho trạng thái, filesystem cho artifact
**Trạng thái:** Accepted

**Quyết định:** một file `state.db` (SQLite, WAL) cho state/event/registry/memory/KG; artifact là file thật trên đĩa, DB chỉ giữ metadata + hash.
**Lý do:** 0 cấu hình, 0 dịch vụ nền, transaction ACID thật, định dạng sống hơn 20 năm và có công cụ đọc ở khắp nơi; artifact là file thật giúp bạn mở bằng tay, backup bằng tay, không lock-in (P7).
**Hệ quả:** một writer duy nhất (Kernel); truy vấn phân tích nặng cần rollup; vector search qua `sqlite-vec`.
**Đã loại:** PostgreSQL (thừa với 1 người, thêm dịch vụ nền) · lưu artifact dạng BLOB trong DB (mất tính mở, DB phình) · DuckDB (mạnh về phân tích, yếu về ghi giao dịch liên tục).

---

## ADR-0003 — Giao tiếp qua Event Bus bền vững, không gọi trực tiếp
**Trạng thái:** Accepted

**Quyết định:** thành phần không gọi trực tiếp nhau; giao tiếp qua Event ghi vào SQLite **trước** khi dispatch; at-least-once; subscriber phải idempotent.
**Lý do:** đây là cơ chế thực thi P4 (Loose Coupling) — thêm Agent mới mà không sửa Agent cũ; đồng thời cho phép replay để dựng lại Memory/KG, và cho phép mọi thứ khác (Trace, Cost, Stats) dựng từ một nguồn sự thật duy nhất.
**Hệ quả:** phức tạp hơn gọi hàm; phải xử lý trùng lặp và thứ tự; cần DLQ.
**Đã loại:** gọi hàm trực tiếp (gắn kết chặt, chết ở năm thứ 2) · message broker ngoài như Redis/NATS (thêm dịch vụ nền, vi phạm nguyên tắc đơn giản vận hành).

---

## ADR-0004 — Mọi truy cập AI phải đi qua Capability
**Trạng thái:** Accepted · **Không thể thương lượng**

**Quyết định:** Agent chỉ khai báo nhu cầu (`text.generate@1`), không bao giờ biết provider nào phục vụ. Kernel cưỡng chế danh sách capability khai báo trong manifest.
**Lý do:** đây là điều kiện cần để đạt mục tiêu 10 năm — thay model chỉ là thay động cơ. Đồng thời cho phép fallback, ranking, caching, cost control tập trung ở một chỗ thay vì rải rác.
**Hệ quả:** thêm một lớp gián tiếp; capability phải thiết kế đủ tổng quát nhưng không được tổng quát tới mức vô nghĩa (bài học: nếu một capability chỉ có đúng 1 provider khả dĩ mãi mãi, có thể nó đang sai mức trừu tượng).
**Đã loại:** gọi thẳng SDK vendor (nhanh hơn hôm nay, chết vào lúc đổi vendor) · lớp adapter mỏng kiểu LangChain (vẫn để lộ khái niệm vendor lên Agent).

---

## ADR-0005 — Plugin chạy ở tiến trình riêng, giao tiếp JSON-RPC qua stdio
**Trạng thái:** Accepted

**Quyết định:** plugin mặc định là subprocess, giao thức JSON-RPC qua stdio, quyền khai báo trong manifest.
**Lý do:** cô lập lỗi (plugin crash không giết Kernel), cưỡng chế được quyền, cho phép plugin viết bằng ngôn ngữ khác, và tương thích khái niệm với các chuẩn tool-server hiện hành.
**Hệ quả:** overhead IPC (chấp nhận được vì task đơn vị tính bằng giây); cần giám sát tiến trình, timeout, restart.
**Đã loại:** in-process import (nhanh nhất nhưng plugin xấu giết cả hệ thống) · container (nặng, vi phạm "cài đặt 1 lệnh") · WASM (hấp dẫn nhưng hệ sinh thái chưa đủ cho tác vụ AI local năm 2026 — xem lại ở v2).

---

## ADR-0006 — Workflow khai báo bằng YAML, không phải code
**Trạng thái:** Accepted

**Quyết định:** workflow là file YAML với DAG, điều kiện, parallel, retry, loop có giới hạn; biểu thức `${...}` chỉ đọc dữ liệu, không eval code tùy ý.
**Lý do:** workflow là **dữ liệu**, nên nó có thể được Decision Engine chọn tự động, được đóng băng vào Project để tái lập, được so sánh giữa các phiên bản, và được người dùng đọc/sửa mà không cần lập trình.
**Hệ quả:** engine phải hỗ trợ đủ cấu trúc điều khiển mà không biến YAML thành ngôn ngữ lập trình tồi; luật cứng: nếu cần logic phức tạp hơn → viết một Agent, đừng làm phức tạp YAML.
**Đã loại:** workflow bằng Python (mạnh nhưng không phải dữ liệu, không tự chọn được, khó đóng băng) · BPMN/DSL riêng (quá nặng cho quy mô này).

---

## ADR-0007 — Local-first, cloud là tùy chọn
**Trạng thái:** Accepted

**Quyết định:** mọi capability lõi phải có ít nhất một provider local. Không tính năng nào bắt buộc tài khoản cloud.
**Lý do:** chi phí gần 0 sau khi hoàn thành nền tảng là một phần của Vision; quyền riêng tư; và độc lập với sự tồn tại của nhà cung cấp.
**Hệ quả:** chấp nhận chất lượng thấp hơn ở một số tác vụ; cần chế độ degraded cho máy yếu; phải quản lý model local trên đĩa.
**Đã loại:** cloud-first có cache local (rẻ hơn để xây, nhưng phá vỡ cả Vision lẫn P2).

---

## ADR-0008 — Kiểm định chất lượng lai: tất định trước, LLM sau
**Trạng thái:** Accepted

**Quyết định:** rubric gồm tiêu chí `deterministic` và `llm`; luôn chạy tất định trước với `fail_fast`; LLM judge phải khác provider đã sinh ra artifact.
**Lý do:** kiểm tất định rẻ, nhanh, ổn định và không gian lận được; LLM chỉ dùng cho phán đoán thật sự cần. Judge khác generator để tránh tự khen.
**Hệ quả:** rubric phải được viết cẩn thận và hiệu chuẩn định kỳ; `edit_rate` là chỉ số thật, điểm số chỉ là chỉ số phụ.
**Đã loại:** chỉ dùng LLM judge (tốn kém, không ổn định) · chỉ dùng kiểm tất định (không bắt được lỗi ngữ nghĩa).

---

## ADR-0009 — Kernel cấm mọi phụ thuộc AI, cưỡng chế bằng CI
**Trạng thái:** Accepted · **Không thể thương lượng**

**Quyết định:** `kernel/` không được import bất kỳ SDK AI nào; CI grep chặn PR vi phạm; thêm một job CI xóa `providers/` và `agents/` rồi build + test Kernel.
**Lý do:** ranh giới không được cưỡng chế bằng máy sẽ bị xói mòn bằng con người (RSK-03). Đây là biện pháp kỹ thuật duy nhất bảo vệ được mục tiêu 10 năm.
**Hệ quả:** đôi khi phải viết thêm lớp trung gian cho những thứ "hiển nhiên"; chấp nhận.
**Đã loại:** dựa vào kỷ luật cá nhân (đã thất bại trong mọi dự án dài).

---

## ADR-0010 — Chính sách là dữ liệu, không phải code
**Trạng thái:** Accepted

**Quyết định:** routing weight, budget, time window, permission, energy threshold đều nằm trong YAML dưới `.paos/policies/`, có version, hot-reload.
**Lý do:** hành vi hệ thống cần điều chỉnh được mà không deploy; policy có version giúp Decision Record tái lập được; và bạn có thể thử nghiệm profile khác nhau mà không đụng code.
**Hệ quả:** cần validate schema policy khi load; cần ghi `policy_version` vào mọi Decision Record.

---

## ADR-0011 — v1 là một người dùng, một máy
**Trạng thái:** Superseded bởi ADR-0063

**Quyết định:** không thiết kế cho multi-user, multi-tenant, đồng bộ nhiều máy ở v1.
**Lý do:** mọi khái niệm multi-user (auth, phân quyền theo user, khóa phân tán, đồng bộ xung đột) sẽ nhân đôi độ phức tạp cho một nhu cầu chưa tồn tại. Đây là ứng dụng trực tiếp của Anti-goals.
**Hệ quả:** nếu sau này cần, phải bổ sung `owner_id` và tầng đồng bộ — chấp nhận chi phí đó **khi nào nhu cầu là thật**.

---

## ADR-0012 — Xóa mềm: Trash thay vì xóa cứng
**Trạng thái:** Accepted

**Quyết định:** không có thao tác xóa cứng nào trong hệ thống. Xóa = chuyển vào `trash/YYYY-MM-DD/`, dọn tự động sau 30 ngày, có `restore`.
**Lý do:** hệ thống tự động chạy không giám sát + thao tác không hoàn tác = công thức mất dữ liệu. Chi phí đĩa rẻ hơn nhiều so với mất một Project.
**Hệ quả:** cần job dọn rác và báo cáo dung lượng; thao tác dọn Trash vĩnh viễn là tier CONFIRM.

---

## ADR-0013 — Artifact bất biến, sửa = tạo bản mới
**Trạng thái:** Accepted

**Quyết định:** artifact không bao giờ bị ghi đè; phiên bản mới trỏ về bản cũ qua `supersedes`.
**Lý do:** cho phép so sánh phiên bản, truy vết vòng self-correction, tính `edit_rate`, và khôi phục khi bản mới tệ hơn bản cũ — một tình huống rất thường gặp với AI.
**Hệ quả:** tốn đĩa hơn; cần chính sách nén/dọn bản cũ với artifact lớn (video) sau N ngày.

---

## ADR-0014 — Trace và Decision Record là bắt buộc, không phải tùy chọn
**Trạng thái:** Accepted

**Quyết định:** mọi Process sinh trace đầy đủ; 4 loại quyết định (workflow, provider, retry, hoãn) bắt buộc sinh Decision Record. Không có chế độ tắt.
**Lý do:** Explainability là một trong những nguyên tắc gốc (P5), và trace chính là dữ liệu thô để sinh Operational Knowledge — tài sản dài hạn của dự án. Tắt trace = ngừng tích lũy tài sản.
**Hệ quả:** overhead lưu trữ (~5–15% kích thước DB); cần rollup/nén event progress sau 30 ngày.

---

## ADR-0015 — `sqlite-vec` cho vector search (xác nhận ADR-0002); `bge-m3` qua Ollama cho embedding
**Trạng thái:** Accepted · 2026-08 · Quyết định P-M5-0 ([doc 19](19-prompt-library.md)), chốt trước M5

**Bối cảnh:** doc 07 §3 (Truy hồi) đặt "Vector search (top-k=8, ngưỡng cosine ≥ 0.62)" là bước 3 của chiến lược lai. Doc 03 §3 đã "chừa cột" `memory_vectors(memory_id, embedding BLOB, model TEXT, dim INTEGER)` với chú thích `sqlite-vec`, và ADR-0002 đã nhắc "vector search qua sqlite-vec" như một hệ quả phụ — nhưng chưa từng có ADR riêng cân nhắc phương án, và chưa chọn MODEL embedding cụ thể. Quy mô dữ liệu là MỘT người dùng, MỘT máy (ADR-0011): L3 (sở thích cá nhân) cỡ hàng trăm mục; L4 (World Cache — tài liệu đã đọc, đã chunk theo ADR-0016) cỡ vài nghìn tới thấp chục nghìn chunk sau nhiều năm sử dụng thật — không phải quy mô cần ANN (approximate nearest neighbor) thật sự.

**Quyết định:**
1. **Vector search: `sqlite-vec`** (xác nhận lại ADR-0002, không đổi). Dùng virtual table `vec0` của `sqlite-vec` lưu ngay trong `state.db` hiện có; tìm kiếm brute-force (flat, chính xác 100%, không xấp xỉ) trên cosine similarity — đủ nhanh (<50ms ước tính) ở quy mô vài chục nghìn vector 1024 chiều trên CPU thường.
2. **Embedding mặc định: `bge-m3`** (BAAI, 568M tham số, 1024 chiều, hỗ trợ >100 ngôn ngữ bao gồm tiếng Việt tốt), chạy qua provider Ollama đã có sẵn từ M0 (`providers/ollama/`) — capability mới `text.embed@1` (song song `text.generate@1`, cùng lớp Capability). Chạy 100% local (LOC-03), không cần tài khoản cloud.
3. `memory_vectors.model`/`dim` lưu kèm mỗi vector để PHÁT HIỆN lệch model — đổi embedding model bắt buộc re-embed toàn bộ (không âm thầm trộn vector từ 2 model khác nhau vào cùng 1 lần tìm kiếm).

**Lý do:** nội dung PAOS (script video, ghi chú, tài liệu người dùng đọc) chủ yếu **tiếng Việt** — chất lượng đa ngôn ngữ là tiêu chí quyết định, không phải tốc độ thô; `bge-m3` xếp hạng cao trên benchmark đa ngôn ngữ (MTEB) và có hỗ trợ tiếng Việt thật, hơn hẳn các model embedding phổ biến khác vốn tối ưu chủ yếu cho tiếng Anh. Ở quy mô dữ liệu MỘT người dùng, chi phí "chậm hơn ANN" của brute-force sqlite-vec là không đáng kể so với lợi ích "0 dịch vụ nền, 1 file trạng thái duy nhất" (ADR-0002/ADR-0007/P11).

**Hệ quả:** cần định nghĩa capability mới `text.embed@1` (`capabilities/text.embed/1/`, input_schema/output_schema theo ADR-0022) — việc này thuộc P-M5-1, ADR này chỉ CHỐT lựa chọn, chưa triển khai. `bge-m3` (568M) nặng hơn các lựa chọn nhẹ đã cân nhắc — trên máy không GPU/GPU yếu (xem `docs/environment-baseline.md`), embed qua CPU sẽ chậm hơn model nhỏ; chấp nhận được vì phần lớn việc embed xảy ra ở Consolidation Job chạy đêm (doc 07 §5.2), không chặn tương tác trực tiếp của người dùng — chỉ embed CÂU TRUY VẤN (ngắn, tức thời) mới nằm trên đường tương tác, và 1 câu ngắn embed nhanh bất kể model. Đổi model sau này = job backfill re-embed toàn bộ `memory_vectors` (chưa thiết kế job đó ở ADR này).

**Đã loại — vector search:**
1. **FAISS** — thư viện ANN chuẩn công nghiệp, hiệu năng đỉnh cao ở quy mô triệu vector, rất trưởng thành. Loại vì không có persistence built-in (phải tự viết lớp lưu/khôi phục index song song `state.db`, mất tính "1 file = trạng thái" của ADR-0002), biên dịch native phức tạp hơn trên Windows, và lợi ích ANN không bù được overhead vận hành ở quy mô vài chục nghìn vector — vi phạm P11 (Boring technology).
2. **Vector DB ngoài (Qdrant/Weaviate/Milvus)** — mạnh, API rõ ràng, scale ngang tốt cho hệ thống nhiều người dùng. Loại vì đòi thêm một tiến trình dịch vụ chạy song song `paosd` — đúng loại rủi ro ADR-0002/ADR-0007 (0 dịch vụ nền) và ADR-0011 (1 người, 1 máy) đã cố tránh từ đầu; hoàn toàn thừa cho quy mô dữ liệu thật.
3. **usearch** — thư viện ANN nhúng nhẹ hơn FAISS, header-only, có binding Python, không cần dịch vụ riêng. Loại vì vẫn là một index RIÊNG ngoài SQLite (thêm 1 định dạng file cần tự đồng bộ với `state.db` — sai lúc restore/backup dễ làm 2 nguồn lệch nhau), trong khi `sqlite-vec` cho persistence "miễn phí" ngay trong file đã có, đúng tinh thần ADR-0002.

**Đã loại — embedding model:**
1. **`all-MiniLM-L6-v2`** — cực nhẹ (22M tham số), rất nhanh trên CPU, chuẩn phổ biến trong RAG tiếng Anh. Loại vì huấn luyện chủ yếu tiếng Anh — tiếng Việt yếu; 384 chiều thấp giảm khả năng phân biệt ngữ nghĩa cho nội dung đa dạng tích luỹ nhiều năm.
2. **`nomic-embed-text`** (qua Ollama) — context dài (8192 token), model embedding phổ biến nhất trong hệ sinh thái Ollama, nhẹ hơn `bge-m3` đáng kể. Loại vì cũng tối ưu chủ yếu cho tiếng Anh, đa ngôn ngữ yếu hơn rõ rệt so với `bge-m3` trên benchmark MTEB đa ngôn ngữ — không đạt tiêu chí quyết định (chất lượng tiếng Việt).
3. **Cloud embedding API (OpenAI `text-embedding-3-small`, Cohere `embed-multilingual-v3`)** — chất lượng/đa ngôn ngữ tốt nhất hiện có, không tốn tài nguyên máy cá nhân. Loại làm MẶC ĐỊNH vì Memory L3 tuyệt đối không được rời máy khi `privacy: private` (doc 07 §6, ADR-0007/P2) — vi phạm ngay từ nguyên tắc gốc nếu dùng cho L3. Có thể để ngỏ như một provider CLASS=cloud thay thế CHỈ cho L4 World Cache có `privacy: shared` — không phải phạm vi quyết định của ADR này, cân nhắc lại ở M5 nếu có nhu cầu thật.

**Cập nhật khi triển khai (P-M5-1, 2026-08-16):** mục 1 của Quyết định ("dùng virtual table `vec0`") được CHỈNH LẠI thành: dùng **bảng thường** `memory_vectors` (đúng schema doc 03 §3, không đổi) + hàm vô hướng `vec_distance_cosine()` mà `sqlite-vec` cung cấp — KHÔNG dùng virtual table `vec0`. Lý do phát hiện lúc code thật: mọi ví dụ `vec0` trong tài liệu chính thức của `sqlite-vec` (kể cả bản có `distance_metric=cosine`) chỉ dùng `INTEGER PRIMARY KEY` (rowid alias) cho khoá chính — không có ví dụ hay xác nhận nào cho `TEXT PRIMARY KEY`, trong khi mọi ID của dự án là TEXT có tiền tố ULID (ADR-0023). Ép `memory_id` (TEXT) vào `vec0` sẽ phải tạo thêm một tầng ánh xạ integer↔TEXT không cần thiết. Tài liệu `sqlite-vec` chính thức (`site/features/knn.md`) LIỆT KÊ RÕ cách "thủ công" (bảng thường + `vec_distance_L2()`/`vec_distance_cosine()` + `ORDER BY`) là một phương án chính thức, không phải hack — khớp NGUYÊN VĂN tinh thần "brute-force, chính xác 100%" đã chọn ở mục Quyết định #1, không đổi bản chất quyết định (vẫn `sqlite-vec`, vẫn brute-force, vẫn cosine, vẫn 1 file `state.db`) — chỉ đổi CÚ PHÁP SQL cụ thể. Triển khai: `kernel/state/db.py::_load_vec_extension()`, `apps/paosd/memory_retriever.py`.

---

## ADR-0016 — Chunking: cửa sổ token cố định có overlap, hàm thuần tái lập được
**Trạng thái:** Accepted · 2026-08 · Quyết định P-M5-0 ([doc 19](19-prompt-library.md)), chốt trước M5

**Bối cảnh:** doc 01 mô tả luồng xử lý tài liệu dài "OCR → chunk → dịch → tóm tắt" (ingest vào L4 World Cache, doc 07 §1) — văn bản dài phải chia nhỏ trước khi embed (ADR-0015), vừa vì giới hạn ngữ cảnh thực tế của việc tạo ra một vector "có ý nghĩa" (nhồi cả tài liệu vào 1 vector làm loãng ngữ nghĩa), vừa để đơn vị truy hồi (doc 07 §3) đủ nhỏ, đủ liên quan. Ràng buộc bắt buộc từ doc 19 P-M5-0: **chunking phải tái lập được — cùng tài liệu, cùng cấu hình → cùng chunk**, mọi lần, mọi máy.

**Quyết định:** chunking theo **cửa sổ token cố định có overlap** (fixed-size token window), KHÔNG theo ranh giới ngữ nghĩa (câu/đoạn văn) ở v1:
- `chunk_size` mặc định **512 token** (đo bằng tokenizer CỦA CHÍNH embedding model đã chọn ở ADR-0015 — XLM-RoBERTa tokenizer của `bge-m3`, giới hạn thật của model là 8192 token nhưng 512 giữ mỗi chunk tập trung 1 ý, khớp thực hành phổ biến cho RAG).
- `overlap` mặc định **64 token** (~12.5%) — chunk kế tiếp lặp lại 64 token cuối của chunk trước, giảm mất ngữ cảnh khi một câu/ý bị cắt đúng ở ranh giới.
- Cắt theo **ranh giới từ** (tách theo khoảng trắng trước khi gộp token) — không bao giờ cắt giữa một từ, đặc biệt quan trọng với tiếng Việt (tổ hợp dấu thanh dễ vỡ nếu cắt sai vị trí byte/ký tự).
- Chunking là **hàm thuần**: `chunk(text, config) -> list[Chunk]`, không đọc trạng thái ẩn, không phụ thuộc thời điểm chạy hay phiên bản model đang dùng lúc gọi — cùng `text` + cùng `config` → CÙNG kết quả tuyệt đối, mọi lúc, mọi máy.
- Re-chunk khi VÀ CHỈ KHI: nội dung tài liệu đổi (hash nội dung khác) HOẶC `chunk_size`/`overlap` đổi (một `chunk_config_version` lưu kèm để nhận diện lệch cấu hình, cùng tinh thần `memory_vectors.model` ở ADR-0015).

**Lý do:** cửa sổ cố định là baseline đơn giản nhất đạt được yêu cầu tái lập TUYỆT ĐỐI — bất kỳ hình thức "chunking ngữ nghĩa" nào dùng LLM để tự quyết định ranh giới ý đều không tất định (đổi provider/model qua thời gian → chunk khác nhau cho CÙNG tài liệu, phá vỡ khả năng so sánh/rebuild). Overlap 12.5% đánh đổi một lượng nhỏ dung lượng lưu trùng lặp để giảm đáng kể rủi ro mất ngữ cảnh ở biên — hợp lý ở quy mô dữ liệu cá nhân.

**Hệ quả:** chunk có thể cắt giữa câu/đoạn văn tự nhiên — chất lượng truy hồi ở biên chunk kém hơn semantic chunking lý tưởng; chấp nhận cho v1, nâng cấp khi có bằng chứng thật đo được vấn đề (P4 — chưa có 2 ca dùng thật cần semantic chunking). Tokenizer gắn chặt với embedding model đã chọn (ADR-0015) — đổi embedding model kéo theo đổi tokenizer, bắt buộc re-chunk TOÀN BỘ trước khi re-embed (thứ tự: re-chunk → re-embed, không thể chỉ re-embed với chunk cũ nếu tokenizer đổi).

**Đã loại:**
1. **Semantic chunking (tách theo câu/đoạn văn bằng NLP, hoặc để LLM tự quyết định ranh giới ý)** — chất lượng truy hồi tốt hơn ở biên chunk, giữ nguyên vẹn một ý trong một chunk. Loại ở v1 vì: dùng LLM phá vỡ thẳng yêu cầu tái lập được (không tất định qua thời gian/model); ngay cả dùng NLP tất định (vd sentence tokenizer tiếng Việt) thì độ phức tạp thêm (cần thư viện NLP tiếng Việt riêng, xử lý viết tắt/số thứ tự dễ nhầm ranh giới câu) không tương xứng lợi ích đo được ở quy mô dữ liệu cá nhân hiện tại.
2. **Chunk theo số KÝ TỰ thay vì token** — đơn giản hơn (không cần tokenizer lúc chunk, tách rời khỏi lựa chọn model), tính toán rẻ hơn. Loại vì tiếng Việt có mật độ ký tự/token khác biệt đáng kể so với tiếng Anh (dấu thanh, âm ghép, từ Hán-Việt) — cùng số ký tự có thể chênh lệch số token đáng kể giữa các đoạn văn khác nhau, khiến chunk không đồng đều về "lượng ngữ nghĩa" thật sự đưa vào embedding model, triệt tiêu chính lợi ích của việc giới hạn theo token.
3. **Không overlap (cắt liền mạch, non-overlapping)** — đơn giản nhất, không tốn thêm dung lượng lưu trùng lặp giữa các chunk. Loại vì mất ngữ cảnh nghiêm trọng khi một ý quan trọng bị cắt đúng ở ranh giới chunk — ý đó bị chia đôi, không chunk nào giữ đủ ngữ cảnh để truy hồi đúng; đánh đổi ~12.5% dung lượng lấy overlap là hợp lý so với rủi ro mất thông tin.

---

## ADR-0017 — UI v1: Web local tĩnh phục vụ bởi `paosd`, không framework/build step, không Tauri

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M8-0 ([doc 19](19-prompt-library.md)), chốt trước M8

**Bối cảnh:** [doc 02](02-architecture.md) §8 đã phác sẵn từ Ngày 0 "Web UI — tĩnh, gọi paosd" trong sơ đồ triển khai, nhưng chưa ADR nào chốt CÔNG NGHỆ cụ thể — bảng backlog ADR (đặt chỗ từ P-M5-0) đặt đúng câu hỏi "Web local vs Tauri". [doc 10](10-observability-and-explainability.md) §8 giới hạn phạm vi UI v1 CHÍNH XÁC 4 màn hình (Processes/Explain/Projects/Knowledge), "không hơn" — không cần một app native đầy đủ tính năng. [doc 11](11-nfr-and-slo.md) §7 UX-04 ("CLI có đủ 100% chức năng trước khi UI được xây") đã ĐÚNG từ trước — `paosctl` làm được mọi việc UI sẽ làm — nghĩa là UI chỉ là LỚP HIỂN THỊ THÊM, hạ tầng phía sau không phụ thuộc lựa chọn công nghệ UI theo bất kỳ cách nào. doc 11 §3 LOC-04 ("không cần dịch vụ nền ngoài") + §8 POR-04 ("gỡ cài đặt = xóa 1 thư mục") + doc 02 §8 ("Cài đặt = 1 lệnh, gỡ = xóa 1 thư mục") đặt ràng buộc thật lên lựa chọn. Repo hôm nay KHÔNG có bất kỳ công cụ frontend nào (không `package.json`, không toolchain JS/Rust) — lựa chọn hoàn toàn xanh.

**Quyết định:** **Web local tĩnh** — 1 thư mục HTML/CSS/JS thuần (KHÔNG framework, KHÔNG bundler/build step, KHÔNG npm/`node_modules`), được `apps/paosd/app.py` phục vụ tĩnh (`StaticFiles`) NGAY TRÊN CÙNG process/port đã có (`127.0.0.1:8787`, ADR-0021) — mở `http://127.0.0.1:8787/` trên trình duyệt hệ thống là dùng được UI, gọi thẳng `fetch()` tới `/v1/*` CÙNG origin (không cần CORS). **KHÔNG dùng Tauri.**
- `<script type="module">` load thẳng bởi trình duyệt, KHÔNG qua bước biên dịch nào.
- KHÔNG tải bất kỳ thư viện nào từ CDN — mọi CSS/JS nằm sẵn trong repo, để UI chạy được offline (khớp LOC-01 "chạy trọn workflow offline" — 1 CDN chết mạng sẽ làm UI trắng trang, vi phạm chính NFR này).
- 4 màn hình = 4 module tương ứng doc 10 §8, dùng chung 1 lớp gọi API tới `/v1/processes`, `/v1/processes/{pid}/trace`, `/v1/artifacts`, `/v1/memory`, `/v1/knowledge/graph` — toàn bộ ĐÃ CÓ từ M0–M6 (doc 04 §1), P-M8-4 chỉ cần dựng giao diện, không thêm endpoint mới nào cho phần đọc.

**Lý do:**
1. doc 02 §8 đã phác "Web UI — tĩnh" từ Ngày 0 — chọn Tauri MÂU THUẪN trực tiếp với kiến trúc đã sketch, cần viết lại §8 chứ không chỉ thêm 1 ADR.
2. "Cài đặt = 1 lệnh, gỡ = xóa 1 thư mục" đạt TUYỆT ĐỐI với Web local — UI chỉ là vài file tĩnh, phục vụ bởi process `paosd` ĐÃ chạy sẵn; không thêm 1 binary/installer/process nào.
3. Boring technology (P11) — repo hôm nay 100% Python + vài file YAML/JSON tĩnh. Thêm Tauri = thêm TOÀN BỘ toolchain Rust (compiler, cargo, webview platform-specific) cho một phạm vi đúng 4 màn hình đọc/hiển thị dữ liệu — bất tương xứng.
4. Máy dev thật (`environment-baseline.md`) chưa có Rust/cargo cài sẵn — chọn Tauri đặt thêm rào cản cài đặt ngay lát đầu tiên của M8, cho lợi ích (icon desktop, tray, auto-update native) mà doc 10 §8 không đòi hỏi.
5. Cùng process/port với `paosd` tránh CORS hoàn toàn — không cần `Access-Control-Allow-Origin`, không có 1 tầng "API gateway" giả nào chỉ để 2 origin nói chuyện được.

**Hệ quả:** `apps/paosd/app.py` thêm 1 dòng mount static files ở route `/` (dưới `/v1/*` đã có — không đụng tầng Kernel, không vi phạm ADR-0021 "framework web chỉ sống ở `apps/paosd/`"). Build/deploy UI = commit file tĩnh vào repo, không CI riêng cho frontend. Không có UI framework nghĩa là điều hướng giữa 4 màn hình phải tự viết tay (nhẹ — 4 màn hình cố định không cần router phức tạp, P4). Không có desktop notification/tray icon/auto-update native — ngoài phạm vi doc 10 §8, không mất gì đã cam kết.

**Đã loại:**
1. **Tauri** (đề xuất gốc trong bảng backlog) — desktop app thật, bundle nhẹ hơn Electron, webview hệ thống. Loại vì: (a) mâu thuẫn trực tiếp với doc 02 §8 đã sketch "Web UI — tĩnh"; (b) cần toàn bộ toolchain Rust không có sẵn trên máy dev; (c) build cross-platform (Windows/Mac/Linux) cần hạ tầng CI cross-compile dự án chưa có; (d) lợi ích chính của Tauri (desktop-native feel, tray, single binary) không nằm trong bất kỳ yêu cầu nào ở doc 10 §8/doc 11 — trả giá cho tính năng không ai đòi hỏi.
2. **Electron** — không nằm trong backlog gốc nhưng là ứng viên tự nhiên cùng nhóm. Loại vì nặng hơn Tauri (bundle Chromium + Node đầy đủ, ~150MB+), thêm TOÀN BỘ hệ sinh thái npm/Node.js làm dependency, mâu thuẫn nghiêm trọng hơn với POR-04/LOC-04 (footprint lớn, thường chạy kèm 1 tiến trình Node nền).
3. **SPA framework có build step (React/Vue/Svelte + Vite/webpack)** — quen thuộc, dev experience tốt hơn cho UI lớn dần theo thời gian. Loại ở v1 vì: (a) thêm toàn bộ toolchain npm/`node_modules` cho repo hôm nay 100% Python; (b) 4 màn hình cố định (doc 10 §8 "không hơn") không đủ độ phức tạp để cần state management/component framework; (c) build step nghĩa là "sửa UI" không còn là "sửa 1 file, F5" — chậm vòng lặp phát triển cho lợi ích chưa cần. Có thể revisit nếu UI thật sự phình to sau v1 (P4 — chưa 2 ca dùng thật).
4. **Static file server riêng biệt (khác process với `paosd`, vd `python -m http.server` cổng khác)** — tách rời UI khỏi backend hoàn toàn, "sạch" hơn về phân lớp. Loại vì: (a) cần 2 tiến trình thay vì 1 (mâu thuẫn "cài đặt = 1 lệnh"); (b) 2 origin khác nhau (cổng khác) buộc cấu hình CORS ở `paosd` không vì lý do chính đáng nào, thêm bề mặt tấn công (mở CORS cho origin ngoài) không cần thiết khi cả 2 chạy trên `localhost` của CHÍNH máy người dùng.

---

## ADR-0018 — Plugin phân phối dạng thư mục (local path hoặc git URL), cài vào `workspace/plugins/`, Registry quét thêm 1 gốc

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M8-0 ([doc 19](19-prompt-library.md)), chốt trước M8

**Bối cảnh:** [doc 12](12-plugin-sdk-and-marketplace.md) §1/§6 đã phác plugin là 1 thư mục (`plugins/paos-video/{plugin.yaml, agents/, ...}`) và Phase 1 (v1) "cài từ thư mục local hoặc git URL" — nhưng chưa ADR nào chốt CƠ CHẾ cụ thể: plugin cài xong NẰM Ở ĐÂU trên đĩa, `paosctl plugin install` làm gì từng bước, Registry phát hiện plugin đã cài bằng cách nào lúc khởi động lại. ĐÃ CHỐT SẴN, KHÔNG bàn lại ở ADR này: định dạng manifest (`plugin.yaml`, [doc 04](04-core-contracts.md) §5, hợp đồng dài hạn), cơ chế cách ly lúc CHẠY (subprocess + JSON-RPC qua stdio, ADR-0005), mô hình quyền/sandbox (doc 09 §5, deny-all mặc định). `kernel/registry/registry.py` đã có sẵn tiền lệ nạp động: `Registry.load_adapter()` (importlib, cho Provider) và `Registry.load_agent()` (cho Agent) — cả 2 chạy TRONG CÙNG process; plugin theo ADR-0005 chạy NGOÀI process, nên cần 1 đường nạp mới cho phần thực thi (thuộc P-M8-1), nhưng phần KHAI BÁO (agents/providers/... plugin cung cấp) vẫn là dữ liệu tĩnh Registry quét được y hệt hôm nay.

**Quyết định:**
- **Định dạng phân phối = thư mục thuần** (không đóng gói `.zip`/`.tar.gz`/`.whl`) — cài từ (a) đường dẫn local (copy thư mục) hoặc (b) git URL (`git clone` qua subprocess, không thêm thư viện Python git). Không có định dạng archive nén nào ở v1.
- **Vị trí cài đặt = `workspace/plugins/<plugin_id>/`** — trong `workspace/`, KHÔNG ở gốc repo cạnh `providers/`/`agents/` (những thư mục đó là built-in, đi kèm codebase). Plugin người dùng TỰ cài là DỮ LIỆU NGƯỜI DÙNG, phải theo `workspace/` khi di chuyển máy (POR-05 "di chuyển workspace = copy thư mục" — plugin phải đi cùng).
- **`paosctl plugin install <path-or-git-url>`**: validate `plugin.yaml` đúng schema doc 04 §5 → check `paos_api` range (so khớp version PAOS đang chạy, hàm so semver TỰ VIẾT ~20 dòng, không thêm thư viện `packaging`/`semver`) → in TOÀN BỘ `permissions:` yêu cầu, chờ xác nhận tay (tier CONFIRM, doc 09 §2) → copy/clone vào `workspace/plugins/<id>/` → ghi vào Registry (rescan) → phát `plugin.installed` (schema đã có, doc 05 §3.9) → hot-reload (doc 12 §2, KHÔNG cần khởi động lại `paosd`).
- **Registry quét thêm 1 gốc**: `Registry` (đã nhận `capabilities_dir`/`providers_dir`/`workflows_dir`/`agents_dir`/`rubrics_dir` làm tham số tường minh) nhận thêm `plugins_dir: Path | None = None` — với MỖI thư mục con của `plugins_dir`, đọc `plugin.yaml::provides` rồi quét ĐÚNG các thư mục con nó khai (`agents/`, `providers/`, ...) bằng CHÍNH các hàm scan đã có (`_scan_providers()`, `_scan_agents()`...), không viết logic quét song song mới.
- **`paosctl plugin uninstall <id>`**: xóa `workspace/plugins/<id>/` (giữ Project/Artifact plugin đã tạo, đúng doc 12 §2 "disable/uninstall giữ Project data" — Project sống ở `workspace/projects/`, tách biệt hoàn toàn khỏi `workspace/plugins/`).

**Lý do:**
1. Thư mục thuần (không archive) khớp CHÍNH XÁC ví dụ doc 12 §1 đã có, không cần bịa thêm 1 định dạng đóng gói cho v1 một-người-một-máy (ADR-0011) — archive chỉ có lợi khi cần TRUYỀN QUA MẠNG một marketplace index (Phase 2, doc 12 §6), lúc đó chưa tới.
2. `workspace/plugins/` (không phải gốc repo) giữ đúng ranh giới "workspace = TOÀN BỘ dữ liệu người dùng" (doc 02 §8) — plugin TỰ CÀI khác về bản chất với `providers/`/`agents/` đi kèm codebase; lẫn 2 thứ vào 1 thư mục sẽ làm `git status`/`git diff` của repo dơ theo plugin người dùng cài, và reclone/cài lại PAOS sẽ vô tình XÓA plugin đã cài nếu chúng nằm trong cây repo.
3. Tự viết so sánh semver (~20 dòng) thay vì thêm `packaging`: định dạng `paos_api` doc 04 §5 dùng CHỈ major.minor (`">=1.0,<2.0"`), không cần hỗ trợ pre-release/build-metadata/wildcard đầy đủ của spec PEP 440 — `packaging` giải quyết bài toán RỘNG HƠN nhiều so với nhu cầu thật, thêm 1 dependency (đòi 1 ADR riêng theo quy ước `pyproject.toml` dòng 8) cho ít hơn 20 dòng code tự viết đã đủ.
4. Tái dùng `_scan_providers()`/`_scan_agents()` đã có thay vì viết logic quét mới cho plugin — Registry vốn đã nhận thư mục gốc làm tham số (không hardcode đường dẫn), mở rộng nó quét thêm N thư mục con của `plugins/*/` là thay đổi nhỏ, nhất quán, không tạo 2 con đường "nạp Agent" khác nhau tùy nó đến từ đâu.
5. `git clone` qua subprocess (không thư viện `GitPython`/`pygit2`) — máy dev ĐÃ có `git` cài sẵn (E7, `environment-baseline.md`), dùng lại y hệt cách `ffmpeg` được gọi (subprocess, không phải Python binding) — không thêm dependency Python nào cho 1 tính năng OPTIONAL (cài từ URL), đúng doc 12 §6 "marketplace không bao giờ được trở thành thành phần bắt buộc — PAOS chạy đầy đủ khi offline": cài từ ĐƯỜNG DẪN LOCAL không cần mạng/git; cài từ git URL cần cả 2 nhưng KHÔNG BAO GIỜ là đường bắt buộc.

**Hệ quả:** `kernel/registry/registry.py::Registry.__init__()` thêm tham số `plugins_dir: Path | None = None` (`None` = không quét gì thêm, hành vi hôm nay KHÔNG đổi cho 26+ nơi đã gọi `Registry(...)` — cùng tiền lệ `energy_policy_path`/`time_policy_path` thêm ở P-M7-2/P-M7-3, ADR-0031). `apps/paosctl/__main__.py` thêm nhóm lệnh `plugin install|uninstall|list`. CHƯA làm ở ADR này (thuộc P-M8-1/P-M8-2, lát cắt implementation): cơ chế subprocess+JSON-RPC thật (ADR-0005 đã QUYẾT ĐỊNH nhưng chưa VIẾT CODE), enforce sandbox/permission lúc chạy (doc 09 §5), tự disable khi vi phạm quyền, hot-reload thật sự (Registry rescan không đủ — cần dừng/khởi động lại subprocess plugin cũ nếu đang chạy).

**Đã loại:**
1. **Đóng gói archive (`.zip`/`.tar.gz`) làm định dạng phân phối** — chuẩn hơn cho "1 file duy nhất để chia sẻ", dễ checksum/verify. Loại vì thêm bước nén/giải nén không cần thiết khi v1 chỉ có 2 nguồn cài (thư mục local đã LÀ thư mục, git URL đã tự "đóng gói" qua git) — archive chỉ thật sự cần khi có 1 marketplace index tải file qua HTTP (Phase 2, doc 12 §6), lúc đó quyết định lại, không bịa trước khi cần.
2. **Cài plugin ở gốc repo (`<repo>/plugins/`, cạnh `providers/`/`agents/`)** — đối xứng với cấu trúc đã có, Registry tái dùng nguyên xi các thư mục gốc đã quét mà không cần tham số `plugins_dir` mới. Loại vì lẫn dữ liệu người dùng (plugin tự cài) vào cây mã nguồn — vi phạm ranh giới `workspace/` = dữ liệu người dùng đã có từ doc 02 §8, khiến `git clean`/reclone vô tình xóa plugin người dùng.
3. **Symlink thay vì copy khi cài từ đường dẫn local** — tiết kiệm đĩa, sửa plugin gốc phản ánh ngay không cần cài lại (tiện khi TỰ VIẾT plugin — đúng RSK-13 "v1 chỉ cài plugin do chính bạn viết"). Loại vì Windows (máy dev thật) tạo symlink cần quyền Admin/Developer Mode theo mặc định — thêm rào cản cài đặt không đáng, và POR-05 "di chuyển workspace = copy thư mục" sẽ ĐỨT symlink trỏ ra ngoài workspace khi copy sang máy khác; copy thật giữ cho `workspace/` luôn TỰ ĐỦ (self-contained).
4. **Thêm `packaging` (PyPI) để so `paos_api` semver** — đúng chuẩn, không cần tự viết/tự kiểm edge case. Loại vì (cùng lý do #3 ở trên) — bất tương xứng quy mô, và MỌI dependency mới cần 1 ADR riêng theo quy ước `pyproject.toml` — không đáng cho 1 phép so sánh 2 khoảng số nguyên đơn giản.

---

## ADR-0021 — Framework web chỉ sống ở `apps/paosd/`
**Trạng thái:** Accepted · 2026-08 · Quyết định Ngày 0 ([doc 18 §3](18-day0-implementation-playbook.md))

**Bối cảnh:** doc 02 §8 mô tả `paosd` là "Kernel + HTTP API cục bộ". Nếu không tách bạch, dễ trôi thành việc `kernel/` import thẳng FastAPI để "tiện" — vi phạm P1 kiểu gián tiếp: Kernel không biết gì về AI, nhưng nếu nó biết về HTTP request/response của một framework cụ thể thì ranh giới cũng đã bị xói mòn theo cách tương tự.
**Quyết định:**
1. `apps/paosd/` là tiến trình duy nhất được phép khởi động một HTTP server.
2. Toàn bộ mã HTTP (routes, request/response model, middleware) sống trong `apps/paosd/`; `kernel/` chỉ lộ ra API Python thuần (hàm/coroutine + dataclass), không import `fastapi`/`starlette`/`uvicorn`.
3. `apps/paosd/` là lớp mỏng dịch HTTP ⇄ lời gọi Kernel — không chứa logic nghiệp vụ, chỉ validate request/response và gọi hàm Kernel tương ứng.
**Lý do:** giữ Kernel test được mà không cần khởi động server; cho phép thay framework web (hoặc thêm gRPC/CLI trực tiếp) mà không chạm Kernel; cưỡng chế được bằng `import-linter` (contract `kernel-khong-web`) thay vì kỷ luật cá nhân.
**Hệ quả:** mọi endpoint mới cần một hàm Kernel tương ứng lộ ra trước, rồi mới bọc route — không viết logic nghiệp vụ trực tiếp trong route handler.
**Đã loại:** Kernel tự host HTTP server nội bộ (gọn hơn ngắn hạn, nhưng khóa cứng Kernel vào một framework, vi phạm tinh thần P1) · gộp `apps/paosd/` và `kernel/` thành một package (mất khả năng test Kernel độc lập, MNT-06).

---

## ADR-0022 — Hợp đồng liên tầng validate bằng JSON Schema
**Trạng thái:** Accepted · 2026-08 · Quyết định Ngày 0

**Bối cảnh:** doc 04 định nghĩa Capability I/O, Event payload, Policy đều là dữ liệu có cấu trúc đi qua ranh giới tiến trình (Kernel ⇄ Provider ⇄ Plugin, có thể khác ngôn ngữ theo ADR-0005). Chỉ dựa vào type hint Python (Pydantic/dataclass) không đủ vì không tự mô tả được ở ranh giới ngoài ngôn ngữ.
**Quyết định:** mọi hợp đồng dài hạn (Capability Contract, Event Schema) được định nghĩa chính thức bằng JSON Schema (`capabilities/*.yaml` chứa `input_schema`/`output_schema`, `schemas/events/*.schema.json`); validate lúc chạy ở ranh giới (trước `invoke()`, trước `publish()` event). Type hint Python là lớp thứ hai cho riêng nội bộ Kernel/SDK, không thay thế validate JSON Schema.
**Lý do:** JSON Schema đọc được không cần Python, công cụ hỗ trợ rộng, cho phép Provider viết bằng ngôn ngữ khác (ADR-0005) tự validate phía họ; và là cơ sở để Gate 5 (`check-event-schemas.py`) cưỡng chế "mọi event phát ra đều có schema đã đăng ký" một cách máy móc, không cần đọc code Python.
**Hệ quả:** thêm field vào schema phải nghĩ tới "optional = không tăng version, đổi/xóa = tăng version" (doc 04 §6) ngay từ đầu; overhead validate lúc chạy (chấp nhận được, không phải hot path theo PERF-01).
**Đã loại:** chỉ dùng Pydantic model làm hợp đồng (khóa cứng vào Python, Provider ngôn ngữ khác không tự kiểm được) · Protobuf (mạnh về hiệu năng nhị phân nhưng không cần ở quy mô một máy, và kém thân thiện khi đọc/sửa tay so với JSON/YAML — vi phạm P11 Boring technology).

---

## ADR-0023 — ULID có tiền tố cho ID; PID số nguyên riêng cho Process
**Trạng thái:** Accepted · 2026-08 · Quyết định Ngày 0 · Chi tiết kỹ thuật ở doc 18 D-02

**Bối cảnh:** doc 03 §1.1 đã quy ước `job_`, `proc_`, `task_`... + ULID nhưng chưa chốt cách sinh ID và cách cấp PID (số nguyên tăng dần, cho con người) một cách an toàn dưới ghi đồng thời.
**Quyết định:** mọi entity ID = `<tiền_tố>_` + ULID (sắp xếp được theo thời gian, 128-bit, không cần round-trip tới DB để sinh). Riêng `Process.pid` là số nguyên tăng dần, cấp phát bằng `UPDATE counters SET value = value + 1 ... RETURNING value` trong cùng transaction tạo Process (không dùng `AUTOINCREMENT` của SQLite trực tiếp trên bảng `processes`, để tránh lộ chi tiết implementation và để có thể reset counter theo namespace nếu cần sau này).
**Lý do:** ULID cho máy (sắp xếp được, phân tán sinh được, không lộ thông tin nhạy cảm như số thứ tự tuyệt đối); PID số nguyên cho người (dễ gõ, dễ nhớ, giống thói quen `ps`/Task Manager — doc 00 §4 mượn triết lý OS thật).
**Hệ quả:** cần bảng `counters` riêng (namespace `pid`); mọi nơi hiển thị cho người dùng ưu tiên PID, log/API nội bộ dùng ULID.
**Đã loại:** dùng toàn bộ UUID4 (không sắp xếp được theo thời gian, khó đọc trong log) · dùng `AUTOINCREMENT` của SQLite làm cả ID lẫn PID (lộ trực tiếp cấu trúc bảng ra ngoài, khó tách khỏi SQLite sau này nếu cần).

---

## ADR-0024 — SQLite qua single-writer actor, không ghi trực tiếp từ nhiều coroutine
**Trạng thái:** Accepted · 2026-08 · Quyết định Ngày 0

**Bối cảnh:** ADR-0002 chọn SQLite (WAL) làm state store. WAL cho phép nhiều reader + 1 writer đồng thời ở mức tiến trình, nhưng trong một tiến trình `paosd` bất đồng bộ, nhiều coroutine có thể cùng cố ghi, dẫn tới lock contention khó tái lập và khó debug.
**Quyết định:** mọi lệnh ghi vào `state.db` đi qua đúng một **single-writer actor** (một coroutine sở hữu kết nối ghi, nhận lệnh qua queue nội bộ) thay vì mỗi coroutine tự mở transaction ghi. Đọc vẫn có thể song song qua kết nối read-only riêng. Điều khoản 3: không transaction nào được kéo dài qua một `await` gọi ra ngoài tiến trình (gọi Provider, HTTP, subprocess) — mở transaction, làm việc thuần trong-process, commit, rồi mới `await` việc ngoài.
**Lý do:** loại bỏ hẳn một lớp race condition thay vì cố xử lý retry-on-lock; giữ transaction ngắn giúp WAL không phình, giảm nguy cơ một Provider chậm khóa cả Kernel ghi state.
**Hệ quả:** mọi thao tác ghi phải qua actor này (không có đường tắt gọi thẳng `sqlite3`/`aiosqlite` ở nơi khác — cưỡng chế bằng "không truy cập `state.db` ngoài `kernel/state/`", doc 17 §3); cần thiết kế API actor đủ tổng quát để không thành nút thắt hiệu năng (SCL-01).
**Đã loại:** mỗi coroutine tự mở connection + retry khi `SQLITE_BUSY` (đơn giản hơn lúc đầu nhưng dễ có race, khó test tất định) · chuyển sang PostgreSQL để có write concurrency tốt hơn (thừa cho quy mô 1 máy, vi phạm ADR-0002 và P11).

---

## ADR-0025 — `click` cho `paosctl`
**Trạng thái:** Accepted · 2026-08 · Quyết định lát cắt 5c ([doc 18 D-07](18-day0-implementation-playbook.md))

**Bối cảnh:** `paosctl` (doc 04 §1) cần một thư viện CLI cho 6 lệnh con (`run`, `ps`, `status`, `explain`, `events tail`, `doctor`), gọi HTTP tới `paosd` — không tự viết parser tay vì sẽ phình dần khi thêm lệnh (M1+).
**Quyết định:** dùng `click>=8.1`. `apps/paosctl/` chỉ gọi `httpx` tới `paosd` (127.0.0.1:8787) — không bao giờ import `kernel/` trực tiếp (doc 04 §1: "CLI và UI chỉ dùng API này, không truy cập DB trực tiếp").
**Lý do:** ổn định lâu năm, ít phụ thuộc, hỗ trợ group lệnh con (`events tail`) và test được qua `click.testing.CliRunner` mà không cần subprocess — đúng tinh thần P11 (Boring technology) hơn các framework CLI mới hơn (typer thêm phụ thuộc pydantic dù đã có sẵn, nhưng ràng buộc version-lockstep không cần thiết).
**Hệ quả:** lệnh con mới phải thêm cả ở đây lẫn cập nhật doc 04 nếu đổi hình dạng API.
**Đã loại:** `argparse` (đủ dùng nhưng không có ergonomics cho group lệnh con + test runner tiện như click) · `typer` (thêm ràng buộc phiên bản pydantic không cần thiết cho một CLI mỏng).

---

## ADR-0026 — `POST /v1/jobs` trả về khi QUEUED, không đợi Agent chạy xong
**Trạng thái:** Accepted · 2026-08 · Quyết định M1-2 ([doc 19 P-M1-2](19-prompt-library.md)), trả nợ RSK-21 ([doc 14](14-risk-register.md))

**Bối cảnh:** Runner M0 (lát 5c) chạy toàn bộ Agent — kể cả gọi provider và ghi artifact — bên trong `EventBus.dispatch()` mà `ProcessManager.create()` `await` trước khi trả về, khiến `POST /v1/jobs` block tới khi Agent xong. Chấp nhận được với `StubAdapter` (<1s) nhưng khoá cứng kiến trúc sai hướng trước khi M1-3 (3 Process song song) cần một Runner thật sự bất đồng bộ.
**Quyết định:** `POST /v1/jobs` chỉ đảm bảo Process đã qua `CREATED → PLANNING → QUEUED` (2 lần ghi DB nhanh, vẫn đồng bộ) trước khi trả response — KHÔNG còn đảm bảo Agent đã chạy xong. Thực thi Agent chuyển sang `Runner.worker_loop()` chạy nền, tiêu thụ một `asyncio.Queue` nội bộ. Client (CLI, HTTP caller bất kỳ) phải `GET /v1/processes/{pid}` để poll, hoặc theo dõi `events tail`/`explain`.
**Lý do:** đây là bước tối thiểu để có Runner bất đồng bộ thật mà không cần xây DAG Scheduler đầy đủ ngay (đó là M1-3) — tách rõ "job đã được nhận" khỏi "job đã xong" là tiền đề bắt buộc cho chạy song song.
**Hệ quả:** mọi caller (kể cả `paosctl run`) phải tự poll — `paosctl run` đã viết vòng lặp poll từ M0 (phòng thủ trước khi cần tới), không cần sửa. Test nào check trạng thái ngay sau `POST` phải đổi sang poll tới terminal. `asyncio.Queue` không sống sót qua restart daemon — bù bằng quét lại `processes` ở trạng thái QUEUED lúc `build_daemon()` khởi động (không cần bảng hàng đợi bền riêng ở quy mô M1).
**Đã loại:** giữ nguyên đồng bộ, chờ tới M1-3 mới sửa một lần (dồn 2 thay đổi lớn vào 1 lát cắt, khó review, khó tách lỗi nếu có) · dùng framework queue ngoài (Celery/RQ) — thừa cho quy mô 1 máy, vi phạm P11 (Boring technology) và ADR-0024 (SQLite qua single-writer actor đã đủ).

---

## ADR-0027 — Biểu thức `${...}` của Workflow: parser tự viết, không `eval`
**Trạng thái:** Accepted · 2026-08 · Quyết định M3-2 ([doc 19 P-M3-2](19-prompt-library.md)), chi tiết hoá ADR-0006

**Bối cảnh:** ADR-0006 đã chốt Workflow là YAML khai báo, biểu thức `${...}` "chỉ đọc dữ liệu, không eval code tùy ý", nhưng chưa chọn CÚ PHÁP cụ thể. Doc 04 §4 cho 2 ví dụ thật cần hỗ trợ: truy cập trường lồng nhau (`${steps.detect.output.has_text_layer == false}`) và toán tử coalesce cho nhánh có thể bị bỏ qua (`${steps.ocr.output.text ?? steps.detect.output.text}`). Đây là nơi RSK-12 (Data ≠ Instruction, doc 09 §4) chạm trực tiếp: nội dung workflow.yaml có thể tới từ plugin bên thứ ba (M8) — bất kỳ hình thức nào cho phép biểu thức chạy được mã Python tuỳ ý đều biến "dữ liệu cấu hình" thành "chương trình không kiểm soát được", đúng thứ ADR-0006 đã cấm.

**Quyết định:** viết một parser đệ quy xuống dòng (recursive-descent) nhỏ, tự tay, cho đúng 1 văn phạm tối giản:
```
expression := comparison | coalesce
comparison := coalesce COMP_OP coalesce      # COMP_OP: == != < <= > >=
coalesce    := operand ("??" operand)*
operand     := path | literal
path        := IDENT ("." IDENT)+            # steps.<id>.output.<field...> | inputs.<field...>
literal     := NUMBER | STRING | "true" | "false" | "null"
```
Không có `&&`/`||` để gộp nhiều điều kiện — muốn logic phức tạp hơn thì viết một Agent (đúng hệ quả đã ghi ở ADR-0006). `path` chỉ đọc qua `dict.get()` từng chặng, trả `None` nếu thiếu (để `??` có cái mà rơi vào) — không có cách nào truy cập thuộc tính Python, gọi hàm, hay import bất cứ thứ gì. `${...}` chỉ được dùng làm TOÀN BỘ giá trị của một field YAML (không nhúng nhiều `${}` xen trong một chuỗi dài hơn) — mọi ví dụ ở doc 04 §4 đều theo hình dạng này.

**Lý do:** an toàn tuyệt đối là thuộc tính CẤU TRÚC, không phải kỷ luật lọc input — parser không có đường nào chạm tới `eval`/`exec`/`compile`/attribute Python thật, nên không có bề mặt tấn công để rà soát, khác hẳn "eval với sandbox" (rủi ro luôn ẩn ở chỗ chưa nghĩ tới). Cũng khớp P11 (Boring technology) — không thêm phụ thuộc ngoài cho một văn phạm nhỏ hơn 40 dòng BNF.

**Hệ quả:** thêm toán tử mới (vd `&&`, hàm `len()`, phép cộng số học) là thay đổi hợp đồng Workflow (doc 04 §4), phải qua ADR mới, không được âm thầm mở rộng parser. `path` trả `None` khi thiếu field (thay vì raise lỗi) là lựa chọn có chủ đích cho `??` — nghĩa là lỗi gõ sai tên field (`step.detect` thay vì `steps.detect`) không tự lộ ra ngay mà âm thầm thành `None`; giảm thiểu bằng validate DAG lúc load workflow (kernel/workflow/spec.py) kiểm path tồn tại trong tập step đã khai báo trước khi Process chạy, không đợi tới lúc `when:` bị đánh giá.

**Đã loại:**
1. **`eval()`/`ast.literal_eval()` với sandbox globals hạn chế** — trông đơn giản nhất, tái dùng cú pháp Python thật (không cần viết parser). Loại vì sandbox `eval()` không phải ranh giới an toàn đáng tin: kỹ thuật thoát sandbox qua chuỗi thuộc tính (`().__class__.__bases__`, `__subclasses__()`...) là tấn công đã biết rộng rãi, và ADR-0006 đã minh thị cấm "eval code tùy ý" — dùng `eval()` dù có lọc cũng vi phạm đúng câu chữ quyết định đó.
2. **Thư viện biểu thức ngoài (`simpleeval`, JMESPath)** — `simpleeval` có API gọn, nhưng bên trong vẫn dựng `eval()` trên AST đã lọc (cùng lớp rủi ro như phương án 1, chỉ khác ai viết bộ lọc). JMESPath an toàn thật (không eval), nhưng là ngôn ngữ truy vấn JSON đầy đủ (slice, filter, hàm dựng sẵn...) — thừa năng lực so với nhu cầu thật (so sánh + coalesce), thêm một phụ thuộc ngoài + một cú pháp người dùng phải học chỉ để dùng 5% khả năng của nó, vi phạm P11.
3. **Parser tự viết (đã chọn)** — khối lượng code nhỏ (~150 dòng), 100% nằm trong tầm kiểm soát/audit của dự án, không phụ thuộc ngoài, và văn phạm tối giản đúng bằng những gì doc 04 §4 cần — không hơn.

---

## ADR-0028 — Trích entity cho Knowledge Graph: danh sách thuật ngữ đã biết, tất định, không LLM
**Trạng thái:** Accepted · 2026-08 · Quyết định P-M5-3 ([doc 19](19-prompt-library.md))

**Bối cảnh:** doc 07 §4 định nghĩa Knowledge Graph cá nhân (12 loại node, 13 loại quan hệ) và yêu cầu `KnowledgeExtractor` tự động biến văn bản artifact (script, plan, summary) thành node/edge có provenance. Doc 13 M5 exit criterion "Rebuild KG từ replay event cho kết quả tương đương" đặt một ràng buộc cứng: toàn bộ pipeline trích xuất phải là **hàm thuần của event log** — cùng chuỗi event, phát lại theo cùng thứ tự, ở bất kỳ máy nào, bất kỳ lúc nào, phải cho ra một đồ thị TƯƠNG ĐƯƠNG. Đây là ràng buộc chưa milestone nào trước đó phải đối mặt trực tiếp ở mức "nội dung tự do do người dùng viết" (khác `sdk/rubric.py`/`sdk/eval.py` vốn chấm điểm, không sinh dữ liệu mới ghi vào một kho tri thức tích luỹ dài hạn).

**Quyết định:** `sdk/kg_extract.py::extract_entities()` trích entity bằng cách khớp CHÍNH XÁC (không phân biệt hoa/thường) một danh sách thuật ngữ đã biết cố định trong code (`KNOWN_TERMS`, ví dụ MongoDB/PostgreSQL/Docker/Database...), KHÔNG gọi ra ngoài, KHÔNG dùng LLM. Quan hệ suy ra được CHỈ có 1 loại: mỗi entity trích từ 1 artifact được gắn cạnh `learned_from` tới node `Source` đại diện artifact đó (đúng nguyên văn ví dụ doc 07 §4.3) — không suy luận `is_a`/`alternative_to`/`depends_on`... giữa các entity cùng xuất hiện trong 1 văn bản.

**Lý do:**
1. **Tất định là điều kiện CẦN, không phải "nên có"** — LLM sinh văn bản không tất định qua thời gian (đổi model/checkpoint/nhiệt độ decode giữa 2 lần chạy cho kết quả khác nhau), vi phạm thẳng exit criterion "rebuild từ replay" ở trên. Cache tuyệt đối kết quả LLM cho MỌI văn bản artifact từng có là không thực tế (là chính bài toán "lưu lại toàn bộ output LLM mãi mãi", không giải quyết gì so với việc không tất định).
2. **Suy luận quan hệ ngữ nghĩa (`is_a`, `alternative_to`...) đòi NLU thật** — một bảng tra cứu tất định không có cách nào biết "PostgreSQL là một lựa chọn thay thế MongoDB" từ câu văn tự do mà không đoán mò/sai nhiều. Giả vờ suy luận được bằng heuristic (vd "2 entity cùng câu → is_a lẫn nhau") sẽ tạo ra rất nhiều cạnh SAI, phá chất lượng đồ thị (doc 07 §4.4) ngay từ lần dùng thật đầu tiên — vi phạm P8 (THẬT THÀ hơn giả vờ).
3. **Độ phủ thấp hơn NER tổng quát là đánh đổi CHẤP NHẬN ĐƯỢC cho v1** — mở rộng `KNOWN_TERMS` là việc lặp lại đơn giản (thêm dòng), không phải rủi ro kiến trúc, đúng tinh thần ADR-0016 (chọn baseline đơn giản, tái lập được, nâng cấp khi có bằng chứng thật đo được cần).

**Hệ quả:** `KnowledgeExtractor` (P-M5-3) sẽ bỏ sót nhiều entity thật chưa có trong danh sách (đặc biệt thuật ngữ mới/hiếm) — chấp nhận được vì độ CHÍNH XÁC của những gì có trong KG quan trọng hơn độ ĐẦY ĐỦ ở giai đoạn này (doc 07 §4.4 "chất lượng đồ thị" đặt trước số lượng). Cơ chế phát hiện mâu thuẫn (`CONTRADICTORY_RELATIONS`, `KnowledgeStore.create_edge()`) được xây SẴN và kiểm bằng test thật, nhưng KHÔNG có đường trích `prefers`/`avoids` thật từ văn bản tự do ở lát cắt này — sẵn sàng cho caller tương lai (M9 Research Plugin, hoặc mở rộng extractor) khi có tín hiệu đáng tin hơn để dùng (doc 07 §2 preference learning từ HÀNH VI quan sát được, không phải parse câu văn, là mô hình đã chọn cho tín hiệu prefers/avoids — xem `apps/paosd/memory_writer.py`).

**Đã loại:**
1. **Capability LLM mới (`text.extract_entities@1`, theo mẫu ADR-0004/ADR-0022)** — nhất quán kiến trúc nhất (mọi truy cập AI qua Capability), tận dụng được model thật đã có (`ollama`/`gpt`) cho chất lượng trích xuất cao hơn nhiều so với bảng tra cố định. Loại vì không tất định (lý do #1 ở trên) trừ khi cache kết quả tuyệt đối theo `sha256(nội dung)` — khả thi về mặt kỹ thuật (giống content-addressed cache đã có, doc 03 §5) nhưng đổi bài toán "trích entity" thành "cache mọi kết quả LLM mãi mãi, không bao giờ re-run dù model tốt hơn ra đời" — một ràng buộc nặng hơn lợi ích thu được ở quy mô artifact hiện tại (script/plan/summary ngắn), có thể cân nhắc lại khi có nhu cầu thật lớn hơn (M9).
2. **Heuristic tổng quát "mọi từ viết hoa là entity" (naive capitalization-based NER)** — không cần danh sách thủ công, tự mở rộng theo nội dung mới. Loại vì độ chính xác thấp, đặc biệt với tiếng Việt (không có quy ước viết hoa danh từ riêng nghiêm ngặt như tiếng Anh, đầu câu/sau dấu chấm dễ nhầm) — sẽ tạo rất nhiều node rác ngay từ lần chạy thật đầu tiên, đúng loại lỗi doc 07 §4.4 muốn tránh.
3. **Thư viện NER tất định có sẵn (spaCy, underthesea cho tiếng Việt)** — chất lượng cao hơn bảng tra tay, vẫn tất định (không gọi LLM). Loại vì thêm phụ thuộc ngoài nặng (model NER vài trăm MB, cần tải/quản lý version riêng biệt khỏi ADR-0015 đã chọn cho embedding) chỉ để giải quyết vấn đề "nhận diện danh từ riêng" mà một bảng tra ~40 mục đã đủ cho quy mô nội dung thật hiện có (script/plan video, không phải kho văn bản khổng lồ) — vi phạm P11 (Boring technology), cân nhắc lại nếu `KNOWN_TERMS` phình to tới mức khó bảo trì tay.

---

## ADR-0029 — `paosctl memory forget`: xóa cứng thật, ngoại lệ có chủ đích với ADR-0012

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M5-4 ([doc 19](19-prompt-library.md))

**Bối cảnh:** doc 07 §6 nói "`paosctl memory list|show|forget <id>` — quyền xóa tuyệt đối thuộc về người dùng." ADR-0012 (đã Accepted trước đó) chốt chính sách xóa mềm CHUNG cho TOÀN hệ thống: "không có thao tác xóa cứng nào trong hệ thống. Xóa = chuyển vào `trash/YYYY-MM-DD/`, dọn tự động sau 30 ngày, có `restore`." Hai quyết định này va nhau trực tiếp ở đúng 1 điểm: nếu `memory forget` tuân ADR-0012 nguyên vẹn, dữ liệu "đã quên" vẫn tồn tại nguyên vẹn, đọc được, khôi phục được trong 30 ngày — mâu thuẫn với chữ "tuyệt đối" mà doc 07 §6 dùng, và đặc biệt nhạy cảm vì đối tượng bị xóa là Memory L3 (sở thích/thông tin CÁ NHÂN, khác Project/Artifact — những thứ ADR-0012 nhắm tới ban đầu không mang tính riêng tư theo cách này).

**Quyết định:** `apps/paosd/memory_store.py::MemoryStore.forget()` thực hiện `DELETE FROM memory_items` + `DELETE FROM memory_vectors` THẬT SỰ, ngay lập tức, không qua `trash/`. Đây là NGOẠI LỆ DUY NHẤT, CÓ CHỦ Ý, với ADR-0012 — giới hạn phạm vi CHÍNH XÁC ở 2 bảng `memory_items`/`memory_vectors` qua đúng 1 API `forget()`/`DELETE /v1/memory/{id}`/`paosctl memory forget`. Mọi thao tác xóa khác trong toàn hệ thống (Project, file, Artifact) vẫn tuân ADR-0012 nguyên vẹn, không đổi.

**Lý do:**
1. **"Quên" chỉ có nghĩa nếu dữ liệu THẬT SỰ biến mất ngay.** Giữ 30 ngày trong Trash (đọc được, restore được) không thỏa mãn kỳ vọng của người dùng khi họ gõ lệnh `forget` cho một mẩu thông tin cá nhân — khác hẳn "xóa Project" (ADR-0012 nhắm đúng ca này: dữ liệu LỚN, mất công tạo lại, và người dùng có thể XÓA NHẦM cần đường lùi) — ở đây người dùng đã tự tay chọn ĐÚNG 1 `memory_id` (qua `paosctl memory list`/`show` trước đó) và gõ lệnh xóa CÓ CHỦ ĐÍCH, không phải thao tác dễ bấm nhầm hàng loạt.
2. **Rủi ro gốc mà ADR-0012 phòng ("hệ thống tự động chạy không giám sát + thao tác không hoàn tác = mất dữ liệu") không áp dụng ở đây.** Không có Agent/Job tự động nào gọi `forget()` — CHỈ người dùng gõ `paosctl memory forget <id>` trực tiếp (đúng mô hình đe dọa doc 09 §1: Permission Guard/Trash tồn tại để chặn HỆ THỐNG hành động sai, không phải để chặn người dùng tự quyết trên chính dữ liệu của họ).
3. **Memory item chưa bao giờ bất biến.** Khác Artifact (ADR-0013, sửa = tạo bản mới có `supersedes`), `MemoryStore.update()` (P-M5-1) đã UPDATE TẠI CHỖ một hàng `memory_items` từ trước (confidence/content trôi dần theo thời gian, không phải chuỗi phiên bản). Xóa hẳn 1 hàng không phá vỡ bất kỳ bất biến nào đã tồn tại — memory chưa từng cam kết lịch sử đầy đủ như Event Log (ADR-0003) hay Artifact.
4. **Mô phỏng Trash cho 1 hàng DB tốn kém hơn lợi ích thu được.** Không có khái niệm "trash/YYYY-MM-DD/" tự nhiên cho 1 row SQLite — làm đúng sẽ cần thêm cột `deleted_at` + sửa MỌI câu query đọc `memory_items` (list_by_tier, get_by_key, vector search SQL trong `memory_retriever.py`...) để lọc bỏ hàng "đã xóa mềm", cho một API ít dùng (forget là hành động hiếm, có chủ đích). Rủi ro quên lọc ở 1 chỗ (để lộ lại dữ liệu "đã quên") cao hơn hẳn lợi ích giữ được khả năng restore 30 ngày mà bản thân tính năng này không cần.

**Hệ quả:** `forget()` KHÔNG có `restore` (khác Trash). CLI (`paosctl memory forget`) yêu cầu xác nhận tay (`click.confirm`, bỏ qua được bằng `--yes` cho script) làm lớp phòng thủ DUY NHẤT trước khi xóa — KHÔNG đi qua `PermissionGuard`/tier CONFIRM chính thức (doc 09 §2 không liệt "xóa Memory" trong bảng CONFIRM; Permission Guard tồn tại để chặn hành động của AGENT/hệ thống tự động, không phải hành động trực tiếp của người dùng qua CLI — cùng lý do #2 ở trên). Event `memory.item.forgotten` phát ra CỐ Ý không mang `content` (chỉ `memory_id`/`tier`/`key`) — Event Log là bất biến (ADR-0003), ghi lại "đã quên" không được vô tình làm lộ lại chính thứ vừa bị quên vào một nơi KHÔNG THỂ xóa. Quyết định này CHỈ áp dụng cho `memory_items`/`memory_vectors` — Knowledge Graph (`kg_nodes`/`kg_edges`) đi NGƯỢC hướng, cố ý không xóa gì (doc 07 §4.4: "Không xóa: dùng `invalidated_at` để giữ lịch sử nhận thức") — `paosctl knowledge forget` KHÔNG được xây ở lát cắt này, xem docs/backlog.md.

**Đã loại:**
1. **Tuân ADR-0012 nguyên vẹn (Trash 30 ngày cho memory forget)** — nhất quán tuyệt đối với toàn hệ thống, không cần ADR ngoại lệ. Loại vì phá vỡ đúng ý nghĩa từ "tuyệt đối" mà doc 07 §6 dùng cho quyền xóa memory — một người dùng lo lắng về quyền riêng tư (đây CHÍNH LÀ lát cắt Privacy Filter) sẽ không chấp nhận "đã xóa nhưng vẫn nằm đọc được 30 ngày" là "quên".
2. **Soft-delete bằng cột `deleted_at` + job dọn định kỳ (thay vì thư mục Trash vật lý)** — nhẹ hơn Trash file thật, vẫn giữ tinh thần "có thể hối lại trong 1 khoảng thời gian". Loại vì (a) vẫn không giải quyết được mâu thuẫn ngữ nghĩa ở lý do #1 (dữ liệu chưa THẬT SỰ mất), và (b) vẫn cần sửa MỌI câu query đọc `memory_items` để lọc `deleted_at IS NULL` — chi phí triển khai gần bằng phương án Trash đầy đủ mà không có ưu điểm "xóa thật ngay" của phương án đã chọn.
3. **Cho người dùng CHỌN giữa 2 chế độ (`--soft`/`--hard`) mỗi lần gọi `forget`** — linh hoạt nhất, không phải quyết định 1 chiều. Loại vì thêm bề mặt quyết định cho một hành động vốn đã hiếm khi dùng (over-engineering, P4) — và một cờ mặc định sai (`--soft` mặc định) sẽ lặp lại đúng vấn đề đang cố giải quyết, trong khi mặc định `--hard` duy nhất thì cờ `--soft` trở thành thừa (đã có `paosctl memory update`/sửa confidence tay nếu chỉ muốn "hạ thấp" chứ không xóa hẳn).

---

## ADR-0030 — `psutil` cho Energy Engine đo CPU/RAM/pin thật; KHÔNG thêm thư viện GPU vendor-specific

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M7-2 ([doc 19](19-prompt-library.md))

**Bối cảnh:** doc 06 §4 Energy Engine cần đọc trạng thái máy THẬT (CPU util, RAM, pin/AC, nhiệt độ, GPU util/VRAM) để quyết định "máy có đang bận không" trước khi cấp resource token — khác biệt so với chỉ đếm số Task nội bộ paosd đang giữ token (`asyncio.Semaphore`, đã có từ M2-3): máy có thể bận vì ứng dụng KHÁC ngoài paosd. Cần chọn công cụ đọc sensor hệ điều hành. Máy dev thật là Windows (10 Pro N Workstation) — công cụ phải hoạt động ở đó, không chỉ trên Linux/CI.

**Quyết định:** Dùng `psutil>=6.0` cho CPU (`cpu_percent()`), RAM (`virtual_memory()`), pin/AC (`sensors_battery()`) — cả 3 đã kiểm chạy thật trên Windows dev machine. **KHÔNG** thêm `pynvml`/`GPUtil`/`nvidia-ml-py` cho GPU ở lát này — GPU util/VRAM trong `policies/energy.yaml` khai báo nhưng chưa được `EnergyEngine` đọc, đánh dấu rõ "chưa đo được". Nhiệt độ (`psutil.sensors_temperatures()`) gọi được nhưng **raise `AttributeError` trên Windows** (chỉ implement cho Linux) — `EnergyEngine` bắt lỗi này, coi là "không đo được" (`None`), KHÔNG chặn vì thiếu dữ liệu, KHÔNG giả vờ có số.

**Lý do:**
1. **`psutil` đã kiểm thật trên đúng nền tảng dev** (không phải giả định tài liệu) — `cpu_percent()`/`sensors_battery()`/`virtual_memory()` đều trả giá trị hợp lệ trên Windows 10 lúc viết ADR này; `sensors_temperatures()` xác nhận KHÔNG khả dụng, ghi vào quyết định thay vì phát hiện muộn lúc chạy thật.
2. **GPU vendor-specific đụng POR (tính di động, doc 11)** — `pynvml` chỉ chạy được với GPU NVIDIA + driver cài đúng; máy không NVIDIA (AMD/Intel/Apple Silicon) sẽ crash hoặc luôn báo "không có GPU". Thêm phụ thuộc cứng cho 1 hãng phần cứng khi hệ thống còn đang chạy `stub`/`local` provider (chưa GPU nào thật sự cần theo dõi util% ngoài test) là đầu tư sớm không cần thiết (P4).
3. **`psutil` đã là lựa chọn "boring" đúng nghĩa P11** — thư viện thuần Python (kèm C extension biên dịch sẵn), 15+ năm, không phụ thuộc thêm service nền, không phải AI SDK (không đụng Cổng CI nào).
4. **Không giả vờ đo được cái chưa đo được tốt hơn đo sai.** `EnergyEngine.check()` chỉ chặn dựa trên tín hiệu THẬT SỰ đọc được — thiếu 1 sensor (nhiệt độ trên Windows, GPU luôn) không được phép làm hỏng toàn bộ quyết định lịch, chỉ đơn giản là số hạng đó vắng mặt.

**Hệ quả:** `policies/energy.yaml::gpu` và `::thermal` (trên Windows) là cấu hình khai báo nhưng KHÔNG có driver đọc — chờ ADR riêng nếu/khi cần GPU util thật (ví dụ khi có provider local dùng ComfyUI/GPU nặng thường trực, hoặc máy dev đổi sang Linux). `cpu_percent(interval=None)` cần "mồi" 1 lần lúc khởi động (`EnergyEngine.__init__`) — lần gọi đầu tiên có thể trả 0.0, chấp nhận được vì thiên về "cho phép" (an toàn theo hướng không chặn oan), không phải hướng nguy hiểm (chặn oan mới cần lo).

**Đã loại:**
1. **`pynvml` + `psutil` (đo cả GPU NVIDIA thật)** — đúng đủ 5 tín hiệu doc 06 §4 liệt kê. Loại vì lý do #2 (vendor lock-in phần cứng) và vì chưa có bằng chứng cần thật (chưa provider nào chạy GPU nặng thường trực ngoài test giả — RSK-04 "thêm Engine mới khi chưa có nhu cầu thật" áp dụng tương tự cho "thêm số hạng engine khi chưa có nhu cầu thật").
2. **`GPUtil`** (wrapper mỏng quanh `nvidia-smi`) — nhẹ hơn `pynvml` nhưng cùng vấn đề vendor lock-in, và dự án đã bảo trì yếu hơn `psutil` (ít commit gần đây, không phải "boring technology" đã kiểm chứng lâu dài như `psutil`).
3. **Không đo gì cả — chỉ dùng số Task nội bộ (`asyncio.Semaphore`) làm tín hiệu duy nhất**, bỏ hẳn khái niệm "máy bận vì ứng dụng khác". Loại vì đây chính xác là khoảng trống doc 06 §4 nêu tên ("theo dõi GPU util/VRAM, CPU load...") — semaphore nội bộ chỉ biết paosd tự cạnh tranh với chính nó, không biết gì về phần còn lại của máy người dùng đang dùng.

---

## ADR-0031 — Time Engine dùng giờ UTC hệ thống trực tiếp; Savings Report tính từ `estimate()` thật, không suy diễn giá cloud trung bình

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M7-3 ([doc 19](19-prompt-library.md))

**Bối cảnh:** doc 06 §5 cần Time Engine trả lời "giờ này chạy capability nặng được không" theo `policies/time.yaml::windows` (tên, ngày trong tuần, khung giờ, `allow_heavy`/`allow`/`max_parallel`). doc 13 M7 exit criteria + doc 06 §3.4 cần thêm báo cáo tháng "đã tiêu bao nhiêu, tiết kiệm bao nhiêu nhờ local + cache". Cả 2 phần đều có những chỗ doc không quyết định sẵn, phải chốt ở lát này:
1. `kernel/clock.py::now()` trả UTC, không có cấu hình timezone local ở bất kỳ đâu trong hệ thống — trong khi `policies/time.yaml` viết giờ kiểu "08:00-18:00" như giờ địa phương.
2. `allow_heavy: false` cần biết capability nào là "nặng" — không có field nào trên `capability.yaml`/`provider.yaml` khai báo việc này.
3. `deadline` miễn trừ (doc 06 §5) cần `Router.call()` biết deadline của Job — nhưng `JobFeatures.deadline` (đã trích từ P-M6-1) chưa từng được truyền xuống Router.
4. "Tiết kiệm nhờ local/cache" cần một con số THẬT — nhưng repo hôm nay KHÔNG có provider cloud nào đăng ký (chỉ local/stub), nên không có "giá cloud" nào đo được để so sánh; `cache_entries` (migration 004) cũng chưa từng lưu `saved_cost`.

**Quyết định:**
- **Timezone:** `TimeEngine.check()` nhận `now: datetime` từ `clock.now()` (UTC) và so khớp TRỰC TIẾP với `policies/time.yaml`, không quy đổi — cùng cách `CostEngine.check_budget()` đã tính `start_of_day`/`start_of_month`. Vận hành viên tự viết giờ trong `time.yaml` theo đúng giờ hệ thống chạy (UTC), không có tầng dịch timezone.
- **"Nặng":** cùng khuôn `policies/energy.yaml::battery.on_battery.allow` — `policy.allow_heavy: false` chặn MỌI capability trừ những cái liệt kê trong `policy.allow` (allowlist tường minh cho từng cửa sổ), không suy đoán "nặng" từ tên/loại capability.
- **`max_parallel`:** đọc/parse nhưng KHÔNG enforce — `Runner` vẫn giữ đúng 1 `asyncio.Semaphore` toàn cục.
- **`deadline`:** KHÔNG làm ở lát này — `Router.call()` chưa nhận tham số `deadline`.
- **Savings — cơ chế chung cho cả "cache" và "local":** số tiền tránh được LUÔN là kết quả `adapter.estimate()` THẬT gọi trên MỘT provider CỤ THỂ đã đăng ký thật trong Registry (provider đã tạo ra kết quả đang cache, hoặc candidate cloud/hybrid xếp hạng cao nhất còn ĐỦ ĐIỀU KIỆN cho cùng lượt gọi) — tái dùng chính cơ chế `_check_budget()` đã dùng từ P-M7-1. Ghi vào bảng mới `savings_entries` (migration 011, `kind`="cache"|"local") qua `CostEngine.record_savings()`, tổng hợp bằng `CostEngine.monthly_report()`. Phát thêm 2 Event doc 05 đã đặt tên sẵn từ đầu: `time.window.blocked` (§3.8) và `capability.cache.hit` (§3.5, payload thêm `provider_id` so với doc gốc để trace được).
- **Currency:** `MonthlyReport` giả định 1 currency duy nhất cho cả báo cáo (mặc định "JPY", khớp mọi `provider.yaml::cost.currency` khai trong repo hôm nay).

**Lý do:**
1. **Không giả vờ có số** (cùng nguyên tắc ADR-0030) — nếu không có provider cloud/hybrid nào ĐĂNG KÝ THẬT cho 1 capability, "tiết kiệm nhờ local" cho lượt gọi đó đúng là KHÔNG đo được, không phải bằng 0 giả hay một hằng số "giá cloud trung bình" bịa ra. Repo hôm nay chỉ có local/stub provider → `saved_local` sẽ luôn là 0 trong thực tế — đây là phản ánh đúng trạng thái hệ thống, không phải lỗi thiếu sót của Savings Report.
2. **Tái dùng `estimate()` đã được tin cậy** thay vì viết một công thức tính giá song song — `_check_budget()` (P-M7-1) đã coi `adapter.estimate()` là nguồn sự thật duy nhất cho "cuộc gọi này giá bao nhiêu"; Savings Report chỉ gọi lại đúng hàm đó trên provider bị tránh, không phát minh thêm 1 cách tính giá khác có thể trôi khỏi cách CostEngine đã tính.
3. **UTC trực tiếp, không dịch timezone** — thêm tầng cấu hình timezone cho ĐÚNG 1 file `policies/time.yaml` là đầu tư sớm không cần thiết (P4) khi chưa có ca dùng thật nào cần chạy PAOS lệch múi giờ với máy host; cùng tinh thần CostEngine đã chấp nhận UTC cho ranh giới ngày/tháng từ P-M7-1 mà không ai coi là thiếu.
4. **Allowlist thay vì suy đoán "nặng"** — cùng lý do Energy Engine đã chọn allowlist cho `battery.on_battery.allow` thay vì đoán theo tên capability: một danh sách tường minh trong YAML luôn đúng ý người cấu hình, một quy tắc suy đoán (vd theo capability_id chứa "render"/"video") sẽ có ngoại lệ không lường trước được ngay từ ví dụ tiếp theo.

**Hệ quả:** `saved_local` sẽ hiển thị 0₫ cho tới khi có provider cloud/hybrid THẬT đăng ký — không phải bug, xem docs/backlog.md cho điều kiện trả nợ `deadline`/`max_parallel`/timezone. `paosctl report` gọi `GET /v1/reports/monthly` — CostEngine dựng riêng 1 instance trong `apps/paosd/app.py::create_app()` (không dùng chung instance của Router, cùng tiền lệ CacheStore).

**Đã loại:**
1. **Suy diễn "giá cloud trung bình" từ lịch sử `cost_entries` khi không có candidate cloud đủ điều kiện** (vd trung bình `amount` mọi lần capability này từng chạy cloud trong quá khứ) — loại vì đây CHÍNH LÀ "giả vờ có số" mà ADR-0030 đã từ chối cho sensor thiếu: nếu không có candidate cloud ĐANG đủ điều kiện ngay lúc quyết định, một con số lịch sử (có thể đã lỗi thời, giá đã đổi, provider đã gỡ) sẽ đánh lừa người đọc báo cáo rằng hệ thống "biết" một mức giá không còn thật.
2. **Thêm cấu hình timezone local cho `policies/time.yaml`** (vd trường `tz: Asia/Tokyo`) — loại vì chưa 2 ca dùng thật (P4), và thêm 1 field cấu hình mới kéo theo phải sửa `_time_in_range()`/mọi chỗ so khớp giờ, cho một nhu cầu chưa ai gặp phải (máy host của PAOS và giờ người dùng muốn áp dụng chính sách luôn là CÙNG múi giờ trong mọi ca dùng thật tới nay).
3. **Luồng `deadline` đầy đủ** (`JobSpec.constraints.deadline` → `Process` → `Router.call(deadline=...)` → `TimeEngine` miễn trừ + ghi Decision Record giải thích) — loại khỏi phạm vi lát này vì đụng tới nhiều tầng (`ProcessManager.create()` là hợp đồng dài hạn M1, không sửa tùy tiện) cho một nhánh hành vi chưa có ca dùng thật nào chờ sẵn; `JobFeatures.deadline` đã trích từ P-M6-1 nhưng chưa từng có tiêu dùng thật — thêm 1 tiêu dùng nữa (Time Engine) mà không giải quyết luôn cả đường ống sẽ để lại nửa vời.
4. **Enforce `max_parallel` theo cửa sổ đang hoạt động** (đổi `Runner._process_slots` động theo `TimeEngine`) — loại vì `Runner` hôm nay dùng đúng 1 `asyncio.Semaphore` cố định từ lúc khởi tạo; đổi capacity một Semaphore đang chạy giữa chừng an toàn (không làm rò token) cần thiết kế riêng, ngoài phạm vi "cửa sổ thời gian chặn/cho phép 1 lượt gọi" của lát này.

---

## ADR-0032 — Giao thức JSON-RPC 2.0 qua stdio cho Plugin: newline-delimited, 3 method (`health`/`estimate`/`invoke`), 1 lượt gọi tại 1 thời điểm mỗi tiến trình

**Trạng thái:** Accepted · 2026-08 · Quyết định P-M8-1 ([doc 19](19-prompt-library.md))

**Bối cảnh:** ADR-0005 đã quyết định plugin chạy subprocess, giao tiếp JSON-RPC qua stdio — nhưng CHƯA chốt hình dạng message cụ thể (framing, method nào, thứ tự gọi, cách map lỗi). Đây là khoảng trống ADR-0018 (P-M8-0) đã lường trước và giao lại cho lát viết loader thật (P-M8-1) quyết định. `sdk/provider.py::ProviderAdapter` (Protocol `health()`/`estimate()`/`invoke()`) đã là giao diện Provider CHUẨN — plugin cung cấp `providers:` (doc 04 §5 `provides.providers`) phải lộ ra ĐÚNG 3 hành vi này để `Router`/`Registry` dùng được mà không cần biết provider đó chạy trong-process hay ngoài-process.

**Quyết định:**
- **Framing:** mỗi message = **1 dòng JSON UTF-8 kết thúc bằng `\n`** (newline-delimited), KHÔNG dùng khung `Content-Length:` kiểu LSP/MCP — đơn giản hơn, đủ dùng vì mỗi message là 1 lượt gọi Provider (payload thường vài KB, không phải luồng nhị phân lớn).
- **Envelope:** đúng [JSON-RPC 2.0](https://www.jsonrpc.org/specification) — request `{"jsonrpc":"2.0","id":<int>,"method":<str>,"params":<object>}`, response thành công `{"jsonrpc":"2.0","id":<int>,"result":<object>}`, response lỗi `{"jsonrpc":"2.0","id":<int>,"error":{"code":<int>,"message":<str>,"data":{"paos_code":<str>,"retryable":<bool>,"hint":<str>,"context":<object>}}}`. `data.paos_code`/`retryable`/`hint`/`context` ánh xạ THẲNG vào `sdk.provider.ProviderError` phía `paosd` — plugin process không cần biết `ErrorCode` Python, chỉ cần trả đúng 4 field này.
- **3 method, khớp NGUYÊN VĂN `ProviderAdapter`:** `health` (params `{}` → result `{"healthy": bool, "detail": str|null}`), `estimate` (params `{"capability": str, "payload": object}` → result `{"cost": float, "latency_ms": int, "confidence": float}`), `invoke` (params `{"capability": str, "payload": object, "ctx": {"call_id","process_id","task_id","deadline","budget_left","privacy_class"}}` → result = output dict đúng `output.schema.json` của capability đó, y hệt Provider in-process).
- **1 lượt gọi tại 1 thời điểm mỗi `PluginProcess`** — gửi request, khóa (`asyncio.Lock`) chờ ĐÚNG 1 response tương ứng trước khi gửi request kế tiếp trên CÙNG process. KHÔNG pipeline nhiều `id` đang chờ song song.
- **`RemotePluginProviderAdapter`** (`kernel/plugin/process.py`) implement `ProviderAdapter` Protocol y hệt adapter in-process — Registry/Router gọi `health()`/`estimate()`/`invoke()` bình thường, không phân biệt được Provider chạy trong hay ngoài process.
- **stdout của subprocess CHỈ được chứa response JSON-RPC** — plugin muốn log thì ghi **stderr** (`paosd` đọc riêng stream này, gắn vào Trace khi plugin crash để chẩn đoán, KHÔNG lẫn vào luồng giao thức).

**Lý do:**
1. Newline-delimited JSON là dạng "boring" nhất đủ dùng (P11) — không cần viết parser khung độ dài kiểu LSP/MCP cho payload nhỏ (1 lượt Provider call), tránh 1 lớp phức tạp không tương xứng lợi ích ở quy mô v1.
2. Đúng CHUẨN JSON-RPC 2.0 (không tự chế field) — khớp câu "tương thích khái niệm với các chuẩn tool-server hiện hành" ADR-0005 đã ghi, để nếu sau này cần đổi sang MCP thật (v2+) thì envelope cơ bản đã tương thích, chỉ đổi framing.
3. Chỉ 3 method khớp `ProviderAdapter` — TÁI DÙNG giao diện đã có, không phát minh giao thức Agent/Workflow-qua-RPC ở lát này (đó là bề mặt LỚN hơn nhiều: cần proxy `self.call()`/`self.memory`/`self.write_artifact()` của SDK ngược lại cho plugin, chưa có ca dùng thật đòi hỏi ở P-M8-1/P-M8-2 — Document plugin P-M8-3 mới là caller thật đầu tiên, quyết định lúc đó nếu cần).
4. 1 lượt gọi/1 thời điểm mỗi process tránh toàn bộ lớp phức tạp "khớp `id` với request đang chờ song song" — nếu cần gọi đồng thời, `Router` vốn đã điều phối concurrency ở tầng candidate/Task (không phải việc của giao thức RPC), tăng concurrency = tăng SỐ PluginProcess, không phải pipeline 1 process.
5. stderr tách riêng cho log giữ ĐÚNG hợp đồng "stdout chỉ chứa message giao thức" — 1 dòng log lẫn vào stdout sẽ làm parser JSON hỏng ngay dòng đó, một lỗi khó chẩn đoán nếu không tách từ đầu.

**Hệ quả:** Plugin viết bằng ngôn ngữ khác Python CHỈ cần đọc/ghi JSON qua stdin/stdout theo đúng 3 method này — không cần SDK Python `paos.sdk` (khớp đúng "cho phép plugin viết bằng ngôn ngữ khác" trong ADR-0005 §Lý do). Agent/Workflow-qua-RPC CHƯA làm — plugin cung cấp `provides.agents`/`provides.workflows` ở lát này chỉ được Registry NẠP TĨNH (biết tên tồn tại) nhưng CHƯA thực thi được qua subprocess thật (backlog, xem docs/backlog.md) — chỉ `provides.providers` chạy được đầu-cuối qua RPC ở P-M8-1.

**Đã loại:**
1. **Khung `Content-Length: N\r\n\r\n<json>` (kiểu LSP/MCP thật)** — chuẩn hơn cho payload lớn/nhị phân, tương thích trực tiếp nếu sau này đổi sang MCP SDK thật. Loại vì thêm 1 lớp đọc buffer theo độ dài byte cho lợi ích chưa cần ở v1 (payload Provider call luôn nhỏ, JSON text thuần) — có thể đổi framing sau mà không đổi envelope JSON-RPC bên trong (tuong thich nguoc P4).
2. **WebSocket/HTTP local qua `localhost:<port>` thay vì stdio** — dễ debug hơn (curl/Postman gọi được), hỗ trợ nhiều client cùng lúc tự nhiên. Loại vì ADR-0005 ĐÃ CHỐT stdio (không bàn lại ở đây), và stdio tránh hẳn việc cấp phát port động/xung đột port giữa nhiều plugin — process con chỉ cần biết đọc/ghi 2 stream có sẵn, không cần logic "tìm port trống".
3. **Pipeline nhiều request đang chờ song song trên 1 `PluginProcess` (khớp `id`)** — tận dụng I/O đồng thời tốt hơn khi 1 plugin cần trả lời nhiều yêu cầu cùng lúc. Loại vì thêm 1 bảng `id -> Future` đang chờ + xử lý race khi response về không đúng thứ tự, cho lợi ích chưa đo được ở quy mô v1 (1 người dùng, 1 máy, ADR-0011) — tăng số PluginProcess đơn giản hơn nhiều nếu cần thật.
4. **Đưa Agent/Workflow chạy qua RPC luôn ở lát này** (không chỉ Provider) — đầy đủ hơn, khớp trọn `provides:` doc 04 §5 ngay từ đầu. Loại vì bề mặt proxy ngược (`self.call()`/`self.memory`/`self.write_artifact()`/`self.progress()`/`self.checkpoint()` của SDK) lớn hơn nhiều lần 3 method Provider, chưa có ca dùng thật đòi hỏi (P-M8-3 — Document plugin — mới là caller thật đầu tiên, quyết định thiết kế lúc CÓ nhu cầu cụ thể, không phải đoán trước — RSK-04).

---

## ADR-0033 — Plugin cung cấp Agent/Workflow/Capability: Registry tổng quát hóa, "0 dòng sửa Kernel" KHÔNG đạt
**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** P-M8-3 cài Plugin Document (`plugins/paos_document/`) — plugin thứ hai, có Agent + Workflow + 2 Capability + 1 Provider. Sau P-M8-1/P-M8-2 chỉ `provides.providers` chạy được; Registry chưa nạp Agent/Workflow/Capability từ thư mục plugin. Tiêu chí exit M8: "cài Plugin Document, 0 dòng sửa Kernel (bằng chứng: diff git)".

**Quyết định:**
- Registry quét thêm `<plugin>/capabilities/`, `<plugin>/agents/`, `<plugin>/workflows/` (cùng cấu trúc thư mục gốc repo). Trùng khóa với tài sản có sẵn → ghi lỗi vào `plugin_load_errors()` và BỎ QUA tài sản đó (plugin không được chiếm capability/agent hệ thống). Gỡ/tắt plugin xóa đúng phần tài sản của nó (hot reload).
- Agent của plugin nạp qua package ảo `_paos_plugin_<id>` (thư mục plugin làm `__path__`) — không đụng `sys.path`, 2 plugin trùng tên module không đè nhau.
- Agent/Workflow KHÔNG chạy qua RPC (giữ ADR-0032 §Đã loại #4): chỉ Provider chạy ở tiến trình con; agent chạy trong tiến trình daemon, nên **plugin có agent thì không được xem là đã cách ly** — chỉ provider mới cách ly. Hệ quả an ninh cho BL-025.
- `PluginProcess` truyền `PYTHONPATH=<gốc PAOS>` cho tiến trình con để plugin chạy đúng bản `sdk` của daemon (không tin bản cài editable có thể trỏ checkout khác).
- `sdk/plugin_runtime.py::serve_stdio()` — vòng lặp JSON-RPC phía plugin cho tác giả plugin Python.
- Bật contract import-linter `plugin-chi-dung-sdk` (plugin cấm import `kernel`); mọi thư mục `.py` trong `plugins/` phải có `__init__.py` (có test), nếu không import-linter bỏ qua và contract vô hình.

**Kết quả bài kiểm tra "0 dòng sửa Kernel": KHÔNG đạt.** `git diff 69bf2ed -- kernel/`: `registry.py` (+174/−42 gồm refactor tách hàm quét dùng chung), `plugin/process.py` (+15), `events/types.py` (+2). Không giấu: M8 exit criterion này để `[ ]` mở và chỉ đóng khi 1 plugin tiếp theo cài được với diff `kernel/` rỗng — Research Plugin (M9) là phép thử thật, giờ Registry đã tổng quát.

**Lý do:** Kernel phải biết nạp tài sản từ plugin ít nhất 1 lần; đó là phần chung (không có chuỗi tên Document nào trong kernel/), nên các plugin sau không phải sửa nữa.

**Hệ quả:** `doc.ocr@1` hiện là STUB tất định (chưa có engine OCR thật). Quyền `fs.read` của plugin chỉ khai báo (BL-025).

**Đã loại:**
1. **Đặt capability Document ở `capabilities/` gốc repo** — giữ Registry nguyên, nhưng khi đó "cài plugin" không còn tự chứa, gỡ plugin để lại capability mồ côi.
2. **Chạy Agent trong tiến trình con qua RPC** — cách ly thật, nhưng cần proxy ngược cho `ctx.call/memory/write_artifact/...`; chưa có ca dùng thật cần cách ly agent (P4).
3. **Hạ tiêu chí "0 dòng" cho khớp** — loại: sai sự thật, vi phạm P8.

---

## ADR-0034 — UI v1: thêm 2 endpoint đọc cho Web UI, hoãn pause/khôi phục/playbook
**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** P-M8-4 dựng 4 màn hình (ADR-0017). ADR-0017 viết "không thêm endpoint mới nào cho phần đọc", nhưng kiểm lại API thì thiếu 2 thứ UI cần để thỏa UX-03 (mọi con số bấm được để xem vì sao) và để duyệt Projects: không có cách liệt kê artifact, và "Chi phí" của 1 Process chỉ có tổng, không có các dòng tạo nên nó. Cũng không có endpoint `/trace` hay `/knowledge/graph` như ADR-0017 giả định: trace nằm trong `/v1/processes/{pid}/explain`, đồ thị là `/v1/knowledge/nodes` + `/nodes/{id}`.

**Quyết định:**
- Thêm `GET /v1/artifacts?process_id=&limit=` (metadata + `supersedes`, không đọc nội dung) và `GET /v1/processes/{pid}/cost` (từng dòng `cost_entries`, tổng = đúng số hiển thị). UI chỉ gọi `/v1/*`, không đụng DB (đúng ràng buộc P-M8-4).
- UI = `apps/paosd/ui/` (HTML + ES modules thuần), `StaticFiles` mount ở `/` SAU mọi route API. Dữ liệu API chỉ vào DOM qua `textContent` (test cấm `innerHTML`/`eval`/URL ngoài).
- Làm mới bằng polling 2 giây (không WebSocket/SSE): đủ "thời gian thực" cho 1 người dùng 1 máy, đơn giản hơn. Hệ quả: mỗi lượt vẽ lại bảng Processes gọi thêm 1 request chi phí cho mỗi Process (N+1) — chấp nhận ở quy mô v1, trả nợ khi danh sách dài (BL-027).
- Hoãn có chủ đích (BL-027): nút pause (chưa có API pause), khôi phục phiên bản artifact (ghi qua `/edited` sẽ bị tính là sửa tay, làm sai tín hiệu chất lượng doc 08 §5), playbook vận hành (chưa có dữ liệu).

**Đã loại:** (1) đọc DB/file trực tiếp từ JS hay server-side render — phá ràng buộc "UI chỉ qua API"; (2) framework/CDN — ADR-0017; (3) mở rộng ProcessResponse thêm `cost` — kéo CostEngine vào mọi lần liệt kê Process dù UI/CLI khác không cần.

---

## ADR-0035 — Export/Import workspace: thư mục định dạng mở, import chỉ nạp tri thức + sản phẩm
**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** P-M8-5. Tiêu chí M8: "`paosctl export` → mở được toàn bộ bằng tay, không cần PAOS" (POR-01/02/05). Đã có `memory export/import` (JSON) và `knowledge export` (JSON-LD) rời nhau.

**Quyết định:**
- `paosctl export` (`POST /v1/workspace/export`) ghi MỘT THƯ MỤC `workspace/exports/paos-export-<UTC>/`: `manifest.json` (format `paos-export`, version 1), `README.md` (cách đọc bằng tay), `memory.json`, `knowledge.jsonld`, `data/<bảng>.jsonl` (14 bảng, mỗi dòng 1 JSON), `artifacts/` (file nguyên bản, giữ đường dẫn), `plugins/` (mã plugin). Không nén, không mã hóa. Endpoint không nhận đường dẫn từ client.
- `paosctl import <thư-mục>` (`POST /v1/workspace/import`) chỉ NẠP LẠI: memory (upsert như `memory import`), `kg_nodes`/`kg_edges`/`artifacts`/`artifact_edits` (`INSERT OR IGNORE` theo khóa chính — không ghi đè, chạy 2 lần không đổi gì) và file artifact chưa tồn tại. Cột lạ bị bỏ (chỉ cột có trong schema thật), mọi chuỗi qua `redact_deep` (SEC-01 không có đường tắt), đường dẫn artifact chứa `..` hoặc tuyệt đối bị bỏ qua và báo lại.
- KHÔNG nạp lại lịch sử (process, event, task, chi phí, quyết định, audit): chỉ để đọc, vì nạp lại sẽ đụng PID/khóa chính của daemon đang chạy và làm sai Decision Engine học từ outcome. KHÔNG tự cài plugin: đó là mã thực thi, phải qua `paosctl plugin install` (duyệt quyền, ADR-0018) — import chỉ liệt kê tên.
- `source` của import là đường dẫn trên CHÍNH máy (daemon nghe 127.0.0.1, ADR-0021), cùng mức tin cậy với việc chạy `paosctl`.

**Lý do:** thư mục thuần JSON/Markdown đáp ứng POR-02 mà không thêm dependency; chia "nạp lại" và "chỉ đọc" theo rủi ro thay vì cố khôi phục trạng thái daemon nguyên vẹn (việc đó là copy thư mục `workspace/`, POR-05).

**Đã loại:** (1) gói `.zip`/`.tar` — thêm bước giải nén, người dùng tự nén được; (2) khôi phục nguyên trạng DB (processes/events) — xung đột khóa, sai lệch học máy; (3) tự cài plugin khi import — vòng qua duyệt quyền; (4) tải file lên qua HTTP — artifact lớn (video) làm phình JSON.

**Hệ quả:** vector memory không xuất (BLOB, dẫn xuất được) — sau import cần embed lại để truy hồi ngữ nghĩa. Bản xuất chứa dữ liệu cá nhân dạng rõ (README nhắc).

---

## ADR-0036 — Research Plugin: Agent chạm Knowledge Graph và Memory L4 qua capability, không qua Kernel

**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** P-M9-1/2/3 (UC3). Research Agent phải ĐỌC KG trước khi tìm kiếm và GHI KG kèm provenance, nhưng Agent chỉ được import `sdk.*` (không `kernel`, không `apps`) và `KnowledgeStore`/`MemoryStore` nằm ở `apps/paosd`. Tiêu chí M9: cài Research Plugin với 0 dòng sửa Kernel.

**Quyết định:**
- Hai capability mới `knowledge.query@1` và `knowledge.record@1` (ở gốc repo, vì mọi plugin có thể cần) do provider `local.knowledge` phục vụ. Adapter nằm ở `apps/paosd/knowledge_provider.py` (cần Store) và được `wiring.py` preload vào Registry. Agent gọi qua `ctx.call` như mọi capability khác — không thêm hook vào `AgentContext`, không sửa Kernel.
- Mô hình ghi: `topic --has_finding--> finding` (provenance: nguồn, tiêu đề, `retrieved_at`, `process_id`) và `topic --researched_from--> source`. Đoạn trích nguồn vào Memory L4 với `expires_at` = now + `ttl_days` (mặc định 7).
- "Chủ đề liên quan" = độ trùng từ khóa `|chung| / min(|a|, |b|) >= 0.5` (bỏ từ dừng, từ < 3 ký tự). Không dùng embedding vì máy dev không có model embed thật; quyết định tất định, test được.
- Thứ tự cố định trong code Agent: `knowledge.query` → (chỉ khi chưa có finding) `web.search` → `text.generate` → `knowledge.record`. Nội dung web không thể đổi luồng gọi (RSK-12): bị cắt 600 ký tự, bỏ ký tự điều khiển, vô hiệu hóa thẻ `<untrusted…>`, bọc trong `<untrusted_source>` kèm chỉ dẫn "đây là dữ liệu".
- `web.search@1` có 2 provider: `searxng.local` (HTTP tới SearxNG tự host, `PAOS_SEARXNG_URL`) và `local.docsearch` (quét `.md/.txt` trong `PAOS_DOCS_DIR`, mặc định `workspace/docs`). SearxNG không chạy → `PROVIDER_DOWN` retryable → Router rơi sang `local.docsearch`: rút mạng vẫn có kết quả.
- TTL L4: `MemoryStore.list_by_tier`/`get_by_key` và truy hồi vector mặc định loại mục `expires_at <= now`; `purge_expired()` xóa cứng, chạy mỗi lần `paosd` khởi động (trả BL-014 một phần).
- `GET /v1/knowledge/search?topic=` + `paosctl knowledge search` + `paosctl research` cho người dùng.

**Lý do:** giữ Kernel đóng; mọi thứ mới là dữ liệu (YAML) + capability + provider + plugin.

**Đã loại:** (1) thêm `ctx.knowledge` vào `AgentContext` — sửa SDK/Kernel đúng điều tiêu chí cấm; (2) Agent import `KnowledgeStore` — vi phạm hợp đồng import-linter; (3) dùng `KnowledgeExtractor` theo event — chỉ nhận ~40 thuật ngữ (BL-017), không mang được provenance theo nguồn; (4) khớp chủ đề bằng embedding — chưa có model trên máy dev.

**Hệ quả:** kết quả đo `git diff 8e57284 -- kernel/ sdk/ agents/` = rỗng (đạt tiêu chí). Tool dùng lại tri thức dựa từ khóa nên câu hỏi diễn đạt khác hẳn chủ đề cũ sẽ bị coi là chủ đề mới (BL-029).

---

## ADR-0037 — Giao diện v2: bảng điều khiển 8 màn hình, mở thành cửa sổ app bằng trình duyệt có sẵn

**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** Người dùng chỉ chạy được PAOS nền và không thấy ứng dụng đang làm gì. UI v1 (ADR-0017/0034) chỉ có 4 màn hình kỹ thuật, không có tổng quan, bộ nhớ, sự kiện, danh sách provider/plugin, và không giao việc được từ giao diện.

**Quyết định:**
- Giữ nguyên nền tảng của UI v1 (HTML + ES modules phục vụ từ `apps/paosd/ui/`, không CDN, không `innerHTML`/`eval`, chỉ gọi `/v1/*`) và mở rộng thành 8 màn hình: Tổng quan, Công việc (có khung giao việc), Giải thích, Sản phẩm, Tri thức (có hỏi theo chủ đề), Bộ nhớ (5 tầng, TTL), Sự kiện, Hệ thống (provider + sức khỏe, capability, agent, workflow, plugin, chính sách, chi phí).
- Thêm 3 endpoint CHỈ ĐỌC: `GET /v1/overview`, `GET /v1/registry?health=`, `GET /v1/policies`; `GET /v1/events?tail=N`; `expires_at` trong phản hồi memory. Logic gom số liệu nằm ở `apps/paosd/dashboard.py`, không ở `app.py`; Kernel không đổi.
- "Cửa sổ app" = `paosctl app`: khởi động `paosd` nếu chưa chạy, rồi mở Edge/Chrome có sẵn với `--app=<url>` (không thanh địa chỉ); không có thì mở trình duyệt mặc định. `paosctl demo` nạp dữ liệu mẫu có nhãn `[demo]`, chỉ thêm.
- Màn hình tự làm mới nhưng KHÔNG vẽ lại khi người dùng đang gõ vào ô nhập; khung giao việc là một phần tử dùng lại, không dựng lại mỗi lần làm mới.

**Lý do:** không thêm dependency nào (không cần ADR dependency), không thêm tiến trình thứ hai, giữ nguyên cam kết local-first và bảo mật UI v1; cửa sổ app của Edge/Chrome đủ giống ứng dụng desktop.

**Đã loại:** (1) `pywebview`/Electron/Tauri — thêm dependency nặng + bước build, không mang lại gì cần thiết cho 1 người dùng; (2) framework JS (React/Vue) — cần bước build và CDN/npm; (3) WebSocket/SSE — polling 2–3s đủ cho quy mô này, đơn giản hơn nhiều.

**Hệ quả:** cửa sổ app cần Edge hoặc Chrome (Windows 10 có sẵn Edge); chưa có thông báo đẩy khi việc xong; chưa có pause/khôi phục phiên bản/playbook (BL-027); nội dung tri thức do Research Agent tạo chỉ có ý nghĩa khi có model thật (BL-029).

---

## ADR-0038 — Cấu hình nơi lưu dữ liệu, xem sản phẩm hoàn thiện trên web, tự khởi động lại

**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** Dữ liệu (DB, sản phẩm) luôn nằm ở `<repo>/workspace`, không đổi được; người dùng muốn lưu ở `D:\Dl\PAOS\DB`, muốn xem NỘI DUNG sản phẩm trên web (không chỉ con số) và giao diện còn vỡ ở nhiều chỗ (bảng tràn ngang, cột cố định, thanh bên cắt chữ khi cửa sổ hẹp).

**Quyết định:**
- Cấu hình ở `apps/paosd/config.py`. Thứ tự ưu tiên mỗi khóa: biến môi trường `PAOS_*` > file người dùng `~/.paos/config.json` (đổi bằng `PAOS_CONFIG`) > mặc định. Khóa: `data_dir` (gốc mọi dữ liệu: `.paos/state.db`, `artifacts/`, `plugins/`…), `docs_dir`, `port`, `searxng_url`. Chỉ dùng thư viện chuẩn.
- Sửa được bằng `paosctl config show|set|reset` và màn "Cài đặt & lưu trữ" (`GET/PUT /v1/config`). Đường dẫn phải tuyệt đối, cổng 1024-65535.
- `POST /v1/restart` dừng êm paosd rồi tự chạy lại (tiến trình mới tách rời) để áp dụng; `POST /v1/open-folder` chỉ mở được thư mục dữ liệu/artifact (không nhận đường dẫn tùy ý).
- Xem sản phẩm: `GET /v1/artifacts/{id}/raw` (file gốc, có chặn `..`), `/location`; `GET /v1/artifacts/{id}` không còn lỗi 415 với file nhị phân (`binary: true`, kèm `abs_path`). Màn "Sản phẩm" phát video/ảnh/âm thanh, hiển thị văn bản/JSON, có Tải về và Mở thư mục.
- Giao diện: bảng bọc cuộn ngang, lưới `minmax(0,1fr)`, 2 breakpoint (1100px, 820px), nhãn tiếng Việt.

**Đã loại:** (1) cho đổi thư mục ngay không cần khởi động lại — phải đóng/mở DB giữa chừng, dễ hỏng dữ liệu; (2) tự di chuyển dữ liệu cũ sang thư mục mới — rủi ro mất dữ liệu, dùng `paosctl export/import` (ADR-0035); (3) nhận đường dẫn tùy ý ở open-folder — mở rộng bề mặt tấn công vô ích.

**Hệ quả:** đổi `data_dir` bắt đầu với dữ liệu trống ở nơi mới; plugin đã cài nằm trong `data_dir/plugins` nên cũng phải cài lại. Dựng video THẬT vẫn cần ffmpeg + provider (hiện `video.txt` là bản mô tả giả lập, màn Sản phẩm ghi rõ điều này).

---

## ADR-0039 — Dựng video thật offline: ffmpeg + Piper + Ollama nhỏ; artifact nhị phân; nút tắt hệ thống

**Trạng thái:** Accepted · 2026-12-19

**Bối cảnh:** Toàn bộ provider ảnh/giọng/dựng video chỉ là stub nên "tạo video" chỉ ra file `.txt` mô tả — không dùng được. Máy dev: Windows 10, GTX 1050 4GB, 17GB RAM, không có Python TTS tiếng Việt sẵn (Windows chỉ có giọng Anh/Nhật).

**Quyết định:**
- 3 provider mới (class local, privacy private): `local.tts` (Piper + giọng `vi_VN-vais1000-medium`, rơi về Windows SAPI), `local.card_image` (ảnh PNG 1280x720 dạng thẻ chữ từng cảnh, vẽ bằng ffmpeg — máy không đủ GPU cho Stable Diffusion), `local.ffmpeg` (ghép ảnh + giọng + phụ đề đốt vào hình thành `.mp4`; co giãn SRT theo thời lượng giọng đọc đo thật). Thêm `ollama.qwen2.5-3b` (model ~2GB chạy được trên 4GB VRAM) cạnh bản 14B; health của Ollama giờ kiểm tra model đã pull thật.
- Router chọn theo `quality_hint` + sức khỏe: thiếu công cụ → provider không khỏe → tự rơi về stub (LOC-05 giữ nguyên). `PAOS_STUB_ONLY=1` (đặt trong `tests/conftest.py`) tắt provider thật để test luôn tất định.
- `AgentContext.write_artifact_file()` (SDK): sao chép file nhị phân do provider sinh vào `artifacts/<pid>/`, băm sha256 theo khối 1MB, chặn thoát thư mục. Agent voice/image/render ghi `.wav`/`.png`/`.mp4` khi provider trả `path`, còn không thì ghi `.txt` như cũ. Schema capability KHÔNG đổi (đã có trường `path`).
- Dependency mới: `piper-tts` (extra `media`, gọi qua `python -m piper` bằng subprocess, không import vào lõi). ffmpeg và Ollama là chương trình ngoài cài bằng winget; `paosctl media status|setup` kiểm tra/cài. Giọng Việt nằm ở `~/.paos/models/piper/`.
- Tắt hệ thống: `paosctl stop [--restart]` và nút "Tắt PAOS" gọi `POST /v1/restart?stop_only=`; dừng êm (uvicorn đóng xong mới `daemon.stop()`).

- Router kiểm `health()` (cache 20s) và bỏ qua provider không khỏe TRƯỚC khi gọi (không chờ timeout, không phát fallback); không lưu cache kết quả của provider `stub.*`. `providers/ollama/provider.yaml` trước đây thiếu `adapter:` nên Ollama chưa từng được daemon dùng (BL-004 mục 1, đã trả). Ollama gặp lỗi CUDA/llama-server (GTX 1050 Pascal: "PTX compiled with an unsupported toolchain") tự chuyển sang CPU (`num_gpu: 0`) và nhớ lựa chọn; `PAOS_OLLAMA_CPU=1` ép CPU.

**Đã loại:** (1) edge-tts — cần internet/gửi văn bản lên Microsoft, trái cam kết local-first; (2) Stable Diffusion/ComfyUI — GTX 1050 4GB quá yếu, mỗi ảnh nhiều phút; để làm provider sau, có quality_hint cao hơn sẽ tự được chọn; (3) bundle ffmpeg vào repo — giấy phép + dung lượng; (4) gọi `asyncio.create_subprocess_exec` — lỗi `NotImplementedError` trên vòng lặp Selector của Windows, dùng `asyncio.to_thread(subprocess.run)`.

**Hệ quả:** video hiện là thẻ chữ + giọng đọc + phụ đề (chưa có hình minh họa sinh từ AI); chất lượng kịch bản phụ thuộc model 3B; piper-tts kéo theo onnxruntime (~vài chục MB). Cần ADR riêng khi thêm provider ảnh AI thật.

---

## Backlog ADR (chưa quyết định, cần trước milestone tương ứng)

| Dự kiến | Chủ đề | Cần trước |
|---|---|---|
| ADR-0019 | Chiến lược đồng bộ nhiều máy | v2 |
| ADR-0020 | Chữ ký số cho plugin | v2 |

**ADR-0015/0016 đã chốt (P-M5-0, 2026-08-16)** — xem đầy đủ ở trên, đúng lúc cần trước M5.

**ADR-0017/0018 đã chốt (P-M8-0, 2026-08-16)** — xem đầy đủ ở trên, đúng lúc cần trước M8.

**Về thứ tự số:** ADR-0015→0020 được đánh số trước (đặt chỗ khi backlog được nhận diện) nhưng quyết định sau, đúng lúc milestone cần. ADR-0021→0024 lại được **quyết định sớm hơn** — chúng là các quyết định kỹ thuật bắt buộc phải chốt ngay ở Ngày 0 để M0 có nền để đứng ([doc 18 §3](18-day0-implementation-playbook.md)), nên số ADR không đơn điệu theo thời gian chốt. Số ADR chỉ là định danh duy nhất, không phải thứ tự thời gian — đọc **Trạng thái** và ngày để biết cái nào đã Accepted.

## ADR-0040 — Video từ tư liệu của người dùng, nút tắt toàn bộ (2026-12-19)

**Bối cảnh:** video chỉ có thẻ chữ; người dùng muốn thấy người thật và sản phẩm, xem trước trước khi agent xử lý. Trình phát bị quay tròn vì màn Sản phẩm vẽ lại mỗi 5 giây. Nút "Tắt PAOS" chỉ tắt một paosd ở một cổng.

**Quyết định:**
- Kho `<data_dir>/media/` (ảnh JPG/PNG/WEBP, clip MP4/MOV/WEBM). `PUT /v1/media/{tên}` nhận thân thô — không thêm dependency. Job chỉ nhận TÊN file; paosd tự đổi thành đường dẫn, từ chối đường dẫn tùy ý.
- Workflow `video.plan_and_script@4` thêm đầu vào `media`; có tư liệu thì image agent dùng nó thay cho thẻ chữ. ffmpeg: ảnh đặt trọn trên nền mờ và phóng/thu nhẹ; clip lặp nếu ngắn, bỏ tiếng gốc.
- UI chỉ vẽ lại khi dữ liệu đổi, không bao giờ khi đang phát.
- `paosctl killall`, `POST /v1/shutdown-all` (bắt buộc header `X-PAOS-Action`), `TatPAOS.cmd`/`BatPAOS.cmd`: tắt mọi paosd ở mọi cổng, tiến trình con và Ollama; `paosctl app` bật lại Ollama.

**Giới hạn:** PAOS không sinh người thật bằng AI — GTX 1050 4GB không đủ, dịch vụ ngoài trái local-first. Model viết kịch bản không nhìn thấy nội dung ảnh; thứ tự cảnh do người dùng chọn. Chưa nhận HEIC. Ollama bản desktop vẫn tự khởi động cùng Windows.

## ADR-0041 — Thư mục theo tên việc; xem/đổi tên/xóa; CPU bận thì chờ (2026-12-20)

**Bối cảnh:** kết quả nằm trong thư mục mã `proc_…` và lẫn loại file; không sửa/xóa được; việc có ảnh bị FAILED vì Energy Engine từ chối ngay khi CPU > 75% (Ollama chạy CPU); form vẫn giữ ảnh sau khi giao việc.

**Quyết định:**
- `artifacts/<pid>-<tên không dấu>/` với `hinh-anh/`, `am-thanh/`, `kich-ban/`; video ở gốc. SDK nhận `artifact_folder` tùy chọn; thiếu thì giữ cấu trúc cũ.
- `GET /v1/processes/{pid}/detail`, `PATCH` (đổi tên + thư mục), `DELETE` việc/sản phẩm; chỉ khi việc đã kết thúc. Xóa file, thư mục, hàng việc/sản phẩm; GIỮ nhật ký sự kiện, Decision Record, sổ chi phí.
- `policies/energy.yaml`: `max_wait_sec: 45`, `run_after_wait: true` — chờ CPU rảnh rồi vẫn chạy.

**Giới hạn:** thư mục của việc cũ giữ tên `proc_…` (đổi tên việc thì chuyển sang tên mới). Xóa là xóa hẳn, không qua Thùng rác.

**Bổ sung (2026-12-20):** mô hình Ollama có thể đặt ở ổ khác qua biến người dùng `OLLAMA_MODELS`
(ổ C gần đầy); PAOS đọc biến này từ registry khi tự bật Ollama. Liên kết thư mục (junction) không
dùng được: Ollama 0.40 không thấy mô hình qua liên kết. Đề xuất nâng cấp video: `docs/21`.

## ADR-0042 — Video Studio 100% local: dựng bằng thuật toán, thay luồng slideshow (2026-12-20)

**Bối cảnh:** người dùng yêu cầu video quảng cáo chuyên nghiệp, không API, không cloud, không phí,
không LLM trong khâu sáng tạo (docs/22). Luồng cũ chỉ phóng/thu ảnh và cắt thẳng.

**Quyết định:**
- Dependency mới (nhóm tùy chọn `media`): `skia-python` (BSD), `moderngl` (MIT), `pillow`
  (MIT-CMU), `opencv-python-headless` (Apache 2.0, chỉ dùng GrabCut), `numpy` (BSD). Font Be Vietnam
  Pro (OFL) ở `~/.paos/fonts`.
- Intent `video.create` -> `video.studio@1`: `director.agent` (luật, không LLM) -> `studio.agent`
  (`audio.tts@1` từng cảnh, `video.compose@1`). Provider `local.studio`; `stub.compose` cho test.
- Mỗi cảnh dựng trong tiến trình riêng, tối đa 3 song song, cache theo băm mô tả cảnh. Nhạc và
  tiếng động sinh bằng thuật toán. QC file đầu ra trước khi báo xong.
- Sửa phân cảnh = gửi job mới kèm `storyboard`; không cần sửa kernel. Kho media nhận thêm file
  tiếng (giọng tự thu, nhạc).
- Piper nạp một lần trong tiến trình.

**Đã loại:** Remotion (không phải mã nguồn mở); Skia vẽ bằng CPU (0,7 khung/giây trên máy này);
NVENC (đòi driver 610, máy 552.12); Playwright/Edge.

**Giới hạn còn lại:** người trong ảnh tĩnh không đi/xoay được (cần AI sinh video); lời theo mẫu kém
linh hoạt hơn LLM; GrabCut viền không hoàn hảo; mốc từng từ là ước lượng; QC không chấm được đẹp.
Video preset cũ (`video.plan_and_script@1-4`) giữ nguyên để tái lập.

---

## ADR-0043 — Tách người bằng mô hình U²-Net chạy CPU (2026-12-20)

**Bối cảnh.** GrabCut (ADR-0042) thất bại trên 2/3 ảnh thật của người dùng: dính trời, nhà phía sau,
thủng mất áo trắng.

**Quyết định.** Dùng `u2net_human_seg.onnx` (176 MB, Apache-2.0, từ kho phát hành của rembg, đối
chiếu MD5) qua `onnxruntime` trên CPU; người dùng đã đồng ý tải. Chạy 2 lượt (cả ảnh, rồi đúng vùng
người) để viền nét khi người nhỏ. Không có mô hình thì rơi về GrabCut. Mô hình chỉ tách, không sinh
hình: không đổi khuôn mặt hay quần áo.

**Đo.** 0,6–8 giây mỗi ảnh trên máy phát triển (BiRefNet-lite: 44–89 giây, đã loại).

**Phụ thuộc.** `onnxruntime` (đã có sẵn theo `piper-tts`, nay khai rõ).

---

## ADR-0044 — Màn Quy trình kéo-nối và lookbook chạy trên máy (2026-12-20)

**Bối cảnh.** Người dùng muốn làm giống TobyFlow (tiện ích Chrome tự động hóa Google Flow, ChatGPT,
Grok): bảng khối nối dây, chạy, hàng đợi, chạy hàng loạt, mẫu có sẵn. Ràng buộc giữ nguyên: miễn
phí, 100% trên máy, không gửi ảnh ra ngoài.

**Quyết định.**
- Lấy cách tổ chức màn hình, không lấy phần gọi dịch vụ đám mây.
- Đồ thị khối đi vào qua intent `flow.run` → `workflows/flow.run@1` → `flow.agent@1` (kiểm kiểu
  dây, chống vòng lặp, chạy theo thứ tự nối). Không đụng Kernel.
- Capability mới: `image.cutout@1`, `image.lookboard@1` (10 ảnh phong cách), `video.lookbook@1`
  (3 kiểu), đều do `local.studio` phục vụ; `stub.compose` cho test.
- Trang phục và khuôn mặt giữ nguyên như ảnh gốc: không AI sinh hình, không mặc thử.
- Quy trình lưu ở `<data_dir>/flows/*.json`.

**Đo (GTX 1050 máy phát triển).** 10 ảnh: ~1 giây. Video 9 giây 1080×1920: 7–13 giây.

**Đánh đổi.** Không có người mẫu đi lại hay mặc áo như sản phẩm của dịch vụ đám mây.

---

## ADR-0045 — Phim bán hàng 2–3 phút từ tư liệu thật (2026-12-20)

**Bối cảnh.** Người dùng cần 10–15 mẫu video dài 2–3 phút để thu hút khách, có người mẫu mặc và
hoạt động. Máy (GTX 1050) không sinh được chuyển động người bằng AI đủ đẹp.

**Quyết định.**
- 12 mẫu kịch bản theo luật (không LLM) trong `agents/film/scripts.py`; `film.agent` tạo giọng
  từng câu rồi gọi `video.film@1` (`local.studio`).
- Người mẫu chuyển động là **đoạn quay thật** do người dùng đưa vào 12 ô góc quay. Ô trống thì dùng
  ảnh và **đổi lời** để không nói như đang có người mặc.
- Chỉ nói điều người bán đã điền (giá, size, chất liệu); không bịa đánh giá, tồn kho. Đoạn tiểu
  phẩm (tin nhắn, tòa án, hoa văn biết nói, bản tin) ghi nhãn "Tiểu phẩm".
- Mỗi phim tự cắt ba bản 20–35 giây từ các đoạn đã dựng.
- Người xem được kịch bản và sửa từng câu trước khi dựng.

**Đo.** Phim 144 giây 1080×1920 dựng 88 giây (3 tiến trình); bản xem trước ~40 giây gồm giọng đọc.

---

## ADR-0046 — Thả một ảnh ra nhiều video bán hàng (2026-12-20)

**Bối cảnh.** Người dùng: chủ shop không phải người dựng phim; họ chỉ đưa ảnh, chọn phong cách và
nhận video. Nguyên tắc "thao tác tối thiểu". Vẫn 100% trên máy, không phí.

**Quyết định.**
- Màn **Tạo video** là màn mặc định. Thả ảnh -> tự dựng bản xem trước của cả 11 mẫu; bấm mới xuất
  bản nét. Mọi tùy chỉnh đều có mặc định (Nhạc + Chữ, phong cách Trending, 9:16).
- `video.promo@1` (`local.studio`) + `promo.agent`: 11 mẫu x 4 phong cách, cắt theo lưới nhịp.
- Nhạc SINH BẰNG THUẬT TOÁN theo 5 kiểu; hoặc file người dùng có quyền dùng (tự dò nhịp). Không tải
  âm thanh đang viral: bản quyền thuộc người khác.
- Sản phẩm giữ đúng như ảnh (không AI vẽ lại). Không mặc thử lên người, không tạo người mẫu: mẫu
  cần người thì dùng ảnh người đang mặc nếu người dùng đưa vào.

**Đo.** 11 bản xem trước (360x640) 9-16 giây; một bản nét 1080x1920 10 giây, ~10 giây.

**Chưa làm (hướng "AI sinh video").** Sinh cảnh/người mẫu bằng model trên GTX 1050 cho chất lượng
kém (đã thử và hoàn tác); để ngỏ cho máy mạnh hơn.

---

## ADR-0047 — Người mẫu AI mặc thử đồ và nhận diện sản phẩm, chạy trên máy (2026-12-20)

**Bối cảnh.** Người bán muốn thấy người mẫu mặc sản phẩm. Người dùng đồng ý tải khoảng 8,5 GB.

**Quyết định.**
- `image.tryon@1` (`local.tryon`): người mẫu vẽ bằng Realistic Vision 5.1 (SD 1.5, OpenRAIL-M) hoặc
  ảnh người thật; mặc đồ bằng FASHN VTON 1.5 (Apache-2.0) ở fp16 trên GPU 4 GB; dò dáng và tách vùng
  cơ thể chạy CPU. Chạy trong venv riêng (`<ai_dir>/tryon-venv`), paosd không nạp PyTorch.
- Mặc thử là bước RIÊNG, chỉ chạy khi bấm; người bán xem ảnh rồi mới đưa vào video.
- **Rào tuổi:** ảnh người do người dùng đưa vào được CLIP kiểm; có vẻ dưới 18 (hoặc không kiểm
  được) thì từ chối. Người mẫu vẽ sẵn luôn là người lớn, mô tả cố định, không nhận chữ tự do.
- CLIP (MIT, ONNX, CPU) còn dùng để chọn sẵn loại sản phẩm và biết ảnh đồ trải phẳng hay đang mặc.

**Giấy phép cần lưu ý.** Bộ tách vùng cơ thể `fashn-human-parser` kế thừa giấy phép NVIDIA
SegFormer, **không cho dùng thương mại**. Phải thay hoặc xin phép trước khi dùng ảnh mặc thử để bán
hàng.

**Đo trên GTX 1050 4 GB.** Vẽ người mẫu ~2 phút; mặc thử 14 bước ~6,4 phút, ảnh gần như y hệt 20
bước (~12 phút). Bỏ CFG để nhanh gấp đôi làm hỏng họa tiết nên không dùng.

**Phụ thuộc.** `tokenizers` 0.22 ở môi trường chính; PyTorch/diffusers chỉ ở venv riêng.

---

## ADR-0048 — Mọi video dựng quanh người mẫu, người mẫu cử động bằng warp 2D (2026-12-20)

**Bối cảnh.** Người bán muốn video nào cũng có người mẫu mặc sản phẩm và người mẫu phải cử động.
GTX 1050 4 GB không chạy được mô hình sinh video người đạt chất lượng (bản LTX đã thử, bị loại).

**Quyết định.**
- 12 mẫu `video.promo` đều đặt người mẫu (đã tách nền bằng U²-Net) làm nhân vật chính khi có ảnh
  người; ảnh sản phẩm còn là thẻ nhỏ và cận chất liệu.
- Cử động: bóp méo mềm ảnh tĩnh (`puppet.py`: lắc hông, nghiêng đầu, thở, nhún theo phách), thêm
  góc máy. **Không** bước đi, xoay người, vung tay.
- Chỉ người mẫu máy vẽ được làm cử động (ảnh tên `nguoi-mau-ai-*`, payload `animate`). Ảnh người
  thật chỉ lia máy, không đổi dáng.
- Màn Tạo video mặc định chọn người mẫu AI nữ; bấm Tạo sẽ mặc thử trước nếu món đó chưa mặc. Ảnh
  mặc thử được gắn khóa (món + loại + người mẫu) để không dùng nhầm cho món khác.

**Giới hạn.** Giày, túi chưa mặc thử được nên video chỉ có sản phẩm. Thiếu mô hình tách người thì
không dựng người mẫu cử động. Giấy phép bộ tách vùng cơ thể vẫn như ADR-0047 (phi thương mại).

---

## ADR-0049 — Video review truyện và sách, chạy trên máy (2026-12-20)

**Bối cảnh.** Người dùng cần màn hình: đưa tư liệu, máy tự phân tích, viết lời, phân cảnh, vẽ
minh họa, đọc giọng, dựng video. Yêu cầu gốc nhắc Google Veo; người dùng chọn **chạy trên máy,
miễn phí**.

**Quyết định.**
- Intent `review.video`, agent `bookreview` ba chế độ `plan` / `illustrate` / `render`, để duyệt
  giữa chừng và chạy lại đúng phần hỏng.
- Capability mới `document.read@1` (TXT, DOCX, EPUB bằng thư viện chuẩn; PDF bằng `pypdf`) và
  `image.illustrate@1` (Stable Diffusion đã cài cho mặc thử; cache theo lời tả + seed).
- Dùng lại `text.generate@1` (qwen2.5:3b qua Ollama, nay nhận `json_schema`), `audio.tts@1`,
  `video.compose@1` (thêm 7 phong cách, mưa/sương/tàn lửa, logo).
- Kịch bản + phân cảnh lưu ở `<data>/reviews/<id>.json` — nguồn duy nhất, mở lại làm tiếp được.
- Chống bịa: dưới 300 ký tự tư liệu thì từ chối; chế độ không spoiler chỉ cho mô hình đọc 65% đầu;
  tên riêng, con số lạ và đoạn chép nguyên văn được gắn cảnh báo; nhận định của AI ghi nhãn riêng.

**Giới hạn.** Không sinh video AI: cảnh là tranh tĩnh cộng máy quay và hiệu ứng. Một giọng đọc
tiếng Việt. Sách dài chỉ đọc tối đa 5 đoạn trải đều. Chưa làm "danh sách top" nhiều cuốn. Muốn
thêm Veo hay mô hình video khác: viết provider mới cho một capability tạo clip rồi cho đạo diễn
chọn — chưa có capability đó.

**Đo trên máy người dùng** (video 38 giây, 5 cảnh): phân tích + viết ~4 phút (CPU), vẽ 5 tranh
~9,5 phút, dựng 45 giây.

**Phụ thuộc.** `pypdf>=5`.

**Đổi chính sách.** `policies/time.yaml`: `text.generate@1` được chạy trong giờ làm (T2-T6 8-18h), vì
màn review chỉ sinh chữ khi người dùng bấm.

---

## ADR-0050 — Màn Đọc truyện: nguyên văn, giọng VieNeu, tranh huyền huyễn (2026-12-20)

**Bối cảnh.** Màn review (ADR-0049) viết lại và rút gọn lời, không đúng điều người dùng cần: đọc
truyện huyền huyễn thành video, giữ từng chữ, nhiều giọng truyền cảm, máy hiểu truyện rồi mới vẽ.

**Quyết định.**
- Màn riêng "Đọc truyện", intent `story.read`, agent `storyread` (`study` / `illustrate` /
  `render`). Mỗi tập là một dự án `<data>/stories/<id>.json`; hồ sơ nhân vật chép sang tập sau.
- Chữ truyện chỉ được CẮT (`split.py`), không sửa; độ dài video theo chữ.
- "Hiểu truyện" chỉ đọc văn bản người dùng dán (không tra mạng — người dùng chọn). Người dùng
  xem và sửa hồ sơ trước khi vẽ.
- Giọng: capability mới `audio.narrate@1`, provider `local.vieneu` (VieNeu-TTS v3 Turbo bản
  3.7.1, Apache-2.0, 23 giọng, CPU, venv riêng, ghim `tokenizers==0.22`). Phụ đề theo mốc từng
  câu (`cues`).
- Tranh: DreamShaper 8 (CreativeML OpenRAIL-M, 2,1 GB) qua `image.illustrate@1`.

**Giới hạn.** Cảnh là tranh tĩnh có máy quay và hiệu ứng, không phải hoạt hình 3D. Một giọng cho
cả tập (chưa phân vai). Mô hình chữ nhỏ có thể ghi sai hồ sơ: cần người duyệt. Đọc nguyên văn tác
phẩm còn bản quyền rồi đăng công khai có thể vi phạm — trách nhiệm người dùng.

**Cài đặt.** `python -m providers.local_voice.install`, `python -m
providers.local_illustrate.install` (cần `paosctl ai setup` trước).

---

## ADR-0051 — Hội thoại thành hoạt hình 2D và nối ChatGPT miễn phí (2026-12-29)

**Bối cảnh.** Người dùng muốn dán hội thoại tiếng Việt và nhận video hoạt hình có nhân vật cử động,
giọng riêng, khẩu hình; kèm kết nối ChatGPT để dùng trong hệ thống. Điều kiện bắt buộc: hoàn toàn
miễn phí, nếu không thì không làm.

**Quyết định.**
- ChatGPT đi qua Codex CLI chính thức, đăng nhập bằng tài khoản ChatGPT của người dùng (gói Free có
  Codex, có hạn mức). Không dùng API trả tiền: khóa API bị gỡ khỏi môi trường và cách đăng nhập bị
  ép là `chatgpt`. Không tự động hóa trang web ChatGPT vì điều khoản OpenAI cấm.
- Hai provider để chữ chỉ rời máy khi người dùng cho phép: `chatgpt.codex` làm `text.assist@1` (chỉ
  gọi khi người dùng chọn), `chatgpt.codex-all` làm `text.generate@1` và chỉ khỏe khi bật công tắc
  "mọi màn" (mặc định tắt). PAOS không đọc mật khẩu hay phiên đăng nhập.
- Hết lượt hoặc lỗi thì agent chuyển sang mô hình trên máy và ghi rõ trong `notes`.
- Agent `dialogue`: tách thoại (`parse`), hồ sơ + dịch (`writer`), chọn giọng (`casting`), đạo diễn
  (`director`). Mỗi câu giữ riêng `original`, `translated`, `spoken`, `subtitle`, `emotion`/`action`.
- Diễn hoạt là vector điều khiển bằng khớp, vẽ bằng Skia (`video.toon@1`, provider `local.toon`),
  không dùng AI sinh video: máy 4 GB VRAM không giữ được một gương mặt qua nhiều cảnh. Khẩu hình đo từ
  chính tiếng đã thu. Mỗi cảnh quay là một file cache nên chạy lại chỉ dựng phần thiếu.

**Giới hạn.** 6 phong cách 2D (vector, anime, chibi, truyện tranh, màu nước, điện ảnh); chưa có 3D,
Pixar, tả thực. Lời nói tiếng Việt và tiếng Anh. Tối đa 5 nhân vật, 120 câu. Mô hình nhỏ trên máy hay
đoán cảm xúc và tính cách đơn điệu; ChatGPT viết tốt hơn. Hạn mức gói Free không được OpenAI công bố.
Chưa có màn hình riêng: chờ người dùng chấm video mẫu.

**Đo trên máy người dùng** (7 câu, 25 giây): viết ~1 phút, vẽ 1 bối cảnh ~3 phút, thu giọng ~35 giây,
dựng ~25 giây.

**Đổi chính sách.** `policies/time.yaml` cho `text.assist@1`, `video.toon@1` chạy trong giờ làm.

---

## ADR-0052 — Dựng nhanh hơn và nhân vật 3D kiểu anime (2026-12-29)

**Bối cảnh.** Người dùng muốn nâng cấp bộ kể chuyện: nhanh hơn, nhân vật đẹp và có hồn hơn, vẫn miễn
phí và chạy trên máy 4 GB VRAM. Yêu cầu nêu mục tiêu 100 lần nhưng cấm nhận 100 lần khi chưa đo.

**Quyết định.**
- Giữ mô hình chạy sẵn: `providers/keepwarm.py` giữ tiến trình vẽ và giọng đọc giữa hai lần gọi, tự
  đóng sau 3–5 phút rảnh. Màn thử đồ đóng tiến trình vẽ trước để lấy lại VRAM.
- Vẽ nhanh: `image.illustrate@1` nhận thêm `fast` (Hyper-SD, 8 bước thay cho 26). Khóa cache khác nên
  không lẫn với tranh cũ; thiếu file tăng tốc thì tự vẽ kiểu cũ. Chỉ hội thoại dùng `fast`; màn Review
  và Đọc truyện giữ nguyên.
- Vẽ nền và thu giọng chạy cùng lúc. Khóa cache của cảnh quay chỉ gồm lời nói tới hết cảnh đó, nên sửa
  câu cuối không dựng lại các cảnh trước.
- Phong cách mới `anime3d` nằm trong `providers/local_toon` (không tách provider mới) để dùng chung diễn
  xuất, khẩu hình, phụ đề, cache: `avatar` (xương, tay, tóc và váy đung đưa), `gl3d` (vẽ bằng GPU),
  `stage3d` (máy quay, ánh sáng lấy từ tranh nền), `cast3d` (kho nhân vật và chọn người cho vai).
- Nhân vật là file VRM CC0 từ `madjin/vrm-samples`; bộ cài đọc giấy phép ghi trong file và từ chối file
  không phải CC0. Mẫu trông nhỏ tuổi không bao giờ được giao vai người lớn.

**Đo trên máy người dùng** (hội thoại 6–7 câu, video 21–25 giây, chạy riêng từng lượt):

| Lượt chạy | Trước | 2D sau | 3D sau |
|---|---|---|---|
| Lần đầu, kho đệm trống | ~303 giây | 66 giây | 106 giây |
| Hội thoại mới, mô hình đang chạy sẵn | ~303 giây | 80 giây | 70 giây |
| Sửa một câu | chưa đo | 22 giây | 15 giây |

Khoảng 65 giây của số "trước" là viết kịch bản bằng mô hình trên máy, số "sau" viết bằng ChatGPT
(16–45 giây, tùy lúc). Vẽ một nền: 177 giây trước, 17 giây khi mô hình đã nạp, 26–59 giây ở lần đầu.
Số 2D đo trước khi đổi khóa cache cảnh quay. **Chưa đạt 100 lần**: chỉ các phần lấy lại từ kho đệm mới
gần như tức thì.

**Giới hạn.** 7 mẫu nhân vật (5 nữ, 2 nam), chưa có mẫu trẻ em nam và người già riêng (chỉ đổi màu tóc);
trang phục theo mẫu, không theo mô tả vai; cần card đồ họa. Đứng nói chuyện, chưa đi lại hay cầm đồ.

**Cài đặt.** `python -m providers.local_illustrate.install`, `python -m providers.local_toon.cast3d`.

---

## ADR-0053 — Bộ kể chuyện: 10 hình thức, 5 ngôn ngữ, bắt buộc xác nhận (2026-12-29)

**Bối cảnh.** Người dùng chọn nhân vật 3D và duyệt làm hết các giai đoạn còn lại của bộ kể chuyện.

**Quyết định.**
- Nâng cấp agent `dialogue`, không tạo ứng dụng hay agent mới. `forms.py` là bảng 10 hình thức: mạch kịch
  bản, dàn vai, luật viết, giọng, nhịp, loại bảng minh họa. Thêm hình thức hay ngôn ngữ là thêm một mục.
- Máy viết đề xuất, mã kiểm lại (`scriptwriter.problems`): thiếu phần, sai thứ tự, vai im lặng, con số không
  có trong nội dung gốc. Sai thì viết lại tối đa hai lần; vẫn sai thì giữ và ghi rõ cho người dùng. Biểu đồ
  có con số lạ bị bỏ hẳn.
- Kịch bản luôn viết bằng tiếng Việt trước rồi mới dịch. Mỗi câu dịch có thêm `back` (dịch ngược) để người
  không biết thứ tiếng đó vẫn kiểm được.
- **Xác nhận là luật ở máy chủ, không chỉ ở giao diện**: `make` từ chối nếu `confirmed` không đúng từng chữ
  với kịch bản (`fingerprint`). Phụ đề luôn lấy đúng `spoken`.
- Giọng: Anh, Nhật, Hàn dùng Supertonic 3 (OpenRAIL-M); Trung dùng Kokoro v1.1-zh (Apache-2.0); chạy CPU
  trong venv riêng `polyglot-venv`, sau cùng capability `audio.narrate@1` (thêm `language`).
- Hình: lời kể ngoài hình, cảnh chỉ có phong cảnh, bảng minh họa hiện theo lời, phụ đề song ngữ nhiều kiểu,
  tỉ lệ cơ thể theo tuổi, nhuộm tóc và áo theo hồ sơ vai.
- Định tuyến: `text.assist@1` được tới provider khai `privacy: shared`, vì capability này chỉ được gọi khi
  người dùng tự chọn ChatGPT. Lớp chặn ký ức L3 vẫn xét trước và không có ngoại lệ. Trước đó luật
  `PRIVACY_MISMATCH` loại ChatGPT ở mọi lần gọi trong ứng dụng, nên chọn ChatGPT mà vẫn chạy mô hình trên máy.

**Giới hạn.** Công tắc "dùng ChatGPT cho mọi màn" vẫn bị luật riêng tư chặn (chưa mở, chờ người dùng quyết).
Kho 3D không có mẫu người già và chỉ có 2 mẫu nam. Nhân vật đứng nói, chưa đi lại hay cầm đồ. Chất lượng
giọng nước ngoài mới đo cao độ, tốc độ, độ lớn; chưa có người nghe chấm. Phong cách tả thực không làm được
trên 4 GB VRAM.

**Cài đặt.** `python -m providers.local_voice.polyglot` (khoảng 1 GB trên đĩa).

---

## ADR-0054 — Cách đọc trên phụ đề, bảng hiện hết nội dung, hoạt hình truyền thống, hành động (2026-12-29)

**Bối cảnh.** Người dùng muốn phụ đề học tiếng: chữ Nhật có furigana ở trên và romaji ở dưới, chữ Trung và
Hàn có cách đọc ở dưới; có kiểu hiện toàn bộ lời thoại cạnh hình, chỉ gồm ngôn ngữ đã chọn và tiếng Việt;
thêm phong cách hoạt hình vẽ tay. Cùng lúc có đề án nâng cấp thành AI Animation Studio.

**Quyết định.**
- Cách đọc tra trên máy (`providers/local_voice/readings.py`): Janome (Apache-2.0) cho tiếng Nhật, pypinyin
  cho tiếng Trung, luật biến âm tự viết cho tiếng Hàn. Lưu cạnh file tiếng, đi theo `cues[].words`.
- `captions.look = "full"`: hình được dựng ở cỡ nhỏ hơn, bảng lời thoại vẽ thành luồng riêng rồi ghép
  (`transcript.py`), nên sửa bảng không phải dựng lại cảnh quay.
- Phong cách `classic`: nét mực dày, mắt trứng, người mập, 12 hình mỗi giây; tranh nền được làm phẳng màu và
  viền mực (`stage._inked`). Không mô phỏng nhân vật của phim nào.
- Hành động toàn thân nằm trong danh mục cố định (`agents/dialogue/actions.py`): 21 hành động, 16 đồ vật. Tên
  lạ được thay hoặc bỏ, và báo cho người dùng. Vị trí, bước chân, đồ cầm tính ở `blocking.py`.
- Tủ đồ 3D: ghép thân và tóc giữa 7 mẫu, nhuộm màu, vẽ nếp nhăn và râu, nên có người già thật.
- Kiểm định bản dịch bằng mã (`audit.py`): số liệu, tên riêng, độ dài, so qua bản dịch ngược.
- Bản dịch rỗng không còn được coi là hợp lệ (trước đây lọt với tiếng Nhật, Trung, Hàn).

**Hoàn tất đề án (cùng ngày).**
- Storyboard ở bước 5: mỗi lời chọn được hành động, đồ vật, cảm xúc, cử chỉ, góc máy, bối cảnh, và "Xem thử
  lời này" (khoảng 10 giây). Hành động nằm trong phần phải xác nhận.
- Thư viện nhân vật, hành động, bối cảnh: dùng lại giữa các video. Tiến độ dựng đếm từng cảnh quay thật.
- Cảnh quay lỗi được dựng lại riêng; vẫn lỗi thì bỏ hành động ở cảnh đó và báo, không hỏng cả video.
- Bộ kiểm bản dịch loại câu lẫn chữ của thứ tiếng khác (`language.mixed`).

**Đo trước và sau** (cùng kịch bản 6 câu, 3D 1080p, máy người dùng; "trước" là `49372cf`):

| Việc | Trước | Sau |
|---|---|---|
| Riêng khâu dựng, video cùng dài 20,8 giây (3 lượt xen kẽ) | 29,9 giây | 30,4 giây |
| Cả dây chuyền, kho đệm trống (2 lượt) | 53 và 75 giây | 61 và 78 giây |
| Dựng lại y nguyên | 2,6 giây | 2,8 giây |
| VRAM cao nhất | 3977 MB | 3977 MB |

Bản sau có hành động nên video dài hơn khoảng 2 giây. Thời gian vẽ nền dao động 26–56 giây tùy lúc máy bận.

**Đối chiếu công nghệ đề án nêu.** Giữ công nghệ đang chạy vì đã đủ và chưa có bằng chứng thay thế tốt hơn:
Blender, OpenToonz, Krita, Rive, Rhubarb, MoviePy không được thêm. NLLB-200 bị loại vì giấy phép cấm
thương mại.

**Giới hạn.** Mô hình 3B trên máy viết hội thoại được nhưng dịch sai nhiều: chưa dùng được cho video thật. Bản Ollama hiện
cài bị sập khi dùng CUDA trên GTX 1050 nên chạy CPU; thử với Vulkan thì đạt 20,7 từ/giây trên GPU, chưa đổi
cấu hình máy người dùng. Từ điển có thể đọc sai chữ Hán nhiều âm.

**Cài đặt.** Chạy lại `python -m providers.local_voice.polyglot` để có từ điển tiếng Nhật (20 MB).

## ADR-0055 — Dịch trên máy bằng Hy-MT3, thay ChatGPT (2026-12-29)

**Bối cảnh.** ChatGPT miễn phí hết lượt giữa chừng; mô hình 3B trên máy dịch sai nhiều. Người dùng muốn một AI
khác, miễn phí, dịch đúng ngữ cảnh và ngữ pháp.

**Đã chấm trên máy người dùng** (18 lời hội thoại có bẫy: xưng hô, thành ngữ, số tiền, thứ trong tuần):

| Mô hình | Giấy phép | Kết quả |
|---|---|---|
| Qwen3.5 4B | Apache-2.0 | Loại: "thứ Sáu" thành thứ Bảy, sai số tiền, chép nhầm câu kế tiếp |
| Hy-MT3 1.8B | Apache-2.0 | Khá, 40 từ/giây trên card; còn sai đồ vật, thành ngữ |
| Hy-MT3 7B | Apache-2.0 | Tự nhiên, đúng vai vế; khoảng 5 từ/giây bằng CPU |

**Quyết định.**
- Capability mới `text.translate@1`, provider `local.hy-mt3`. Bản 7B dịch, bản 1.8B dịch ngược để kiểm.
- Chạy thẳng `llama-server` đi kèm Ollama vì phải ép ngữ pháp: bản 7B hay bỏ byte cuối của chữ Hán.
- Những thứ có đúng một đáp án thì mã làm, không giao cho AI: số tiền lớn, thứ trong tuần, món và đồ vật Việt
  Nam là thuật ngữ bắt buộc; thành ngữ đổi thành câu nói thẳng trước khi dịch (`terms.py`).
- Câu dịch bị đối chiếu số, ngày, tên, và phần từ mang nghĩa còn lại sau khi dịch ngược. Chưa đạt thì xin cách
  dịch khác, tối đa 4 lần, giữ bản ít lỗi nhất. Câu còn nghi có dấu ⚠ và khóa nút xác nhận tới khi được xem.
- ~~Ollama trên GTX 1050 sập với CUDA: PAOS tự bật một Ollama riêng chạy Vulkan.~~ **Đã gỡ, xem ADR-0058.**

**Phương án bị loại.** AI làm giám khảo so nghĩa (Qwen3.5 4B bỏ lọt 6 trên 7 câu sai). Gemini API gói miễn phí
(dùng nội dung để cải thiện sản phẩm, cần khóa API). Chia bản 7B lên card 4 GB (không nhanh hơn, card bị ngắt).

**Giới hạn.** Không AI nào bảo đảm đúng 100%. Phép so nghĩa bắt được 5 trên 7 câu sai trong bộ thử nhỏ, nên vẫn
cần người đọc lại câu dịch ngược. Lời đầu tiên có thể mất tới hai phút vì phải nạp mô hình. Viết truyện từ ý
tưởng vẫn dùng mô hình 3B.

**Cài đặt.** `python -m providers.local_translate.install` (6,5 GB; `--light` 1,35 GB).

## ADR-0056 — Nhân vật vẽ sẵn từ bảng nhân vật của người dùng (2026-12-29)

**Bối cảnh.** Người dùng đưa một ảnh 10 nhân vật và muốn nhân vật trong video có tạo hình đó.

**Quyết định.** Phong cách mới `drawn`: đầu, tóc, gương mặt lấy từ chính ảnh; mắt, mày, miệng được tách ra để
cử động; thân vẽ bằng nét cùng kiểu, đúng bộ đồ, có khớp nên đi, chạy, ngồi, đưa đồ được. Máy chọn người hợp
tuổi, giới và phụ kiện nhất, không trùng mặt khi còn mẫu; người dùng đổi được ở bước 6.

**Hình không nằm trong kho mã** vì kho công khai và ảnh là của người dùng: `sheet.py` tách ảnh vào
`<ai>/avatars/drawn/`. Chưa có hình thì phong cách này không hiện.

**Giới hạn.** Mỗi người chỉ có góc chính diện và một bộ đồ. `sheet.py` ghi sẵn vị trí nét mặt của đúng bảng này;
bảng khác phải đo lại. Kiểu 2D chưa có động tác ôm, thay bằng vỗ vai.

## ADR-0057 — Viết và dịch trên máy nhanh hơn, chữ video dọc, vẽ lại thân nhân vật (2026-12-29)

**Bối cảnh.** Người dùng thấy dịch rất chậm và muốn nhanh gấp 100 lần. Đo việc thật của họ: viết một truyện mất
1.126 giây, vì mô hình phải viết lại cả bài ba lần. Họ cũng thấy chữ trên video dọc to, đậm và nhân vật thô.

**Quyết định.**
- Khuôn viết gọn cho mô hình trên máy (`quick.py`): mỗi phần của mạch là một ô bắt buộc nên không thể thiếu hay
  sai thứ tự; ô "ai nói" chỉ nhận đúng tên đã chốt; ngoại hình, cử chỉ, ai lên hình do mã lo.
- Viết truyện dùng Qwen3.5 4B nếu máy có; hội thoại có sẵn vẫn dùng bản 3B.
- Dịch "Nhanh" (mặc định): bản 1.8B dịch cả đoạn 8 lời một lượt, dịch ngược một lượt; câu bị nghi mới dịch lại
  riêng. "Kỹ": bản 7B từng lời. Nút "Dịch kỹ câu này" dùng bản 7B cho riêng một câu.
- Video dọc: chữ nhỏ hơn khoảng 20%, nét thường thay nét đậm, cách đọc ngả xám. Video ngang gần như giữ nguyên.
- Thân nhân vật vẽ sẵn vẽ lại (`drawn_body.py`): tay chân thon, bàn tay có ngón, vai liền áo, bóng vải mềm.

**Đo trên máy người dùng, chỉ dùng CPU:**

| Việc | Trước | Sau |
|---|---|---|
| Viết truyện tiếng Việt | 1.126 giây | 125 giây |
| Hội thoại 6 lời, hiểu và dịch sang tiếng Hàn | 330 giây (dịch kỹ, có dùng card) | 103 giây (dịch nhanh) |
| Viết lại khi không đổi gì | chưa đo | 0,9 giây |

**Giới hạn.** Không đạt 100 lần cho nội dung mới: CPU này viết được khoảng 8–17 từ mỗi giây. Dịch nhanh kém dịch
kỹ, nhất là xưng hô và câu nói lửng.

## ADR-0058 — Không đưa mô hình ngôn ngữ lên card bằng Vulkan nữa (2026-12-29)

**Sự cố.** Máy người dùng (Dell G3, GTX 1050 4 GB, driver 552.12) sập màn hình xanh bốn lần trong ngày: 16:12,
16:43, 18:14, 18:18. Cả bốn đều là 0x10E `VIDEO_MEMORY_MANAGEMENT_INTERNAL`, tham số 0x36, trong
`dxgmms2!VIDMM_WORKER_THREAD`. Từ 20/12 tới trước đó không có lần nào.

**Nguyên nhân.** Ngay trước mỗi lần sập, PAOS đang nạp bằng Vulkan một mô hình gần bằng hoặc lớn hơn chỗ trống
của card (Hy-MT3 7B một lần, Qwen3.5 4B ba lần). Các mô hình nhỏ vừa card chưa gây sập, nhưng cũng chưa chứng
minh được là an toàn. Chưa phân tích tệp dump nên chưa biết lỗi nằm ở driver NVIDIA hay ở Windows.

**Quyết định.** Gỡ hẳn: máy dịch chỉ chạy CPU và bị giấu card (`CUDA_VISIBLE_DEVICES=-1`, `--device none`, bỏ
`GGML_BACKEND_PATH`); bộ nối Ollama lại chỉ lùi về CPU như trước ADR-0055. Có test canh. Khâu vẽ nền dùng CUDA
qua PyTorch không đổi: nó chạy lâu nay không gây sập.
Card dưới 6 GB thì PAOS cũng yêu cầu Ollama chạy CPU ngay từ đầu, không thử card rồi mới lùi.

## ADR-0059 — Vật được nhắc tới phải có trong hình; nhiều khung hình một lần; tên riêng đúng chữ (2026-12-29)

**Bối cảnh.** Người dùng làm video dạy tiếng Nhật ("đây là cái gì, kia là cái gì") và thấy ba điều: video chỉ có
người khua tay, không có món đồ nào; tên "Yuki" để nguyên chữ Latin; mỗi lần chỉ tạo được một khung hình.

**Quyết định.**
- **Vật trong hình.** Mã tra từ điển 68 món (`agents/dialogue/things.py`) và chữ chỉ chỗ: đây là trong tay người
  nói, đó là chỗ người nghe, kia là ở xa và người nói chỉ tay. Câu hỏi "đây là cái gì" lấy vật từ câu trả lời ngay
  sau. Vật mới xuất hiện thì có cảnh cận kèm tên gọi. Người dùng đổi vật, chỗ đứng, hoặc đưa ảnh của mình ở bước 5;
  vật nằm trong phần phải xác nhận.
- **Hình đồ vật** lấy từ bộ hình màu có sẵn của Windows (Segoe UI Emoji); vở, từ điển, bàn giáo viên, bảng đen,
  cục tẩy, cốc nước thì vẽ bằng mã. Phong cách 3D hiện vật trong khung tròn phía trên.
- **Chữ có đúng một đáp án thì mã làm**: tên nhân vật (Yuki ユキ, Tanaka 田中, An アン; có tiếng Hàn, Trung), và
  đây, đó, kia thành これ, それ, あれ (Nhật, Hàn). Người dùng sửa tên ở một chỗ, mọi lời đổi theo.
- **Nhiều khung hình** (dọc, ngang, vuông) trong một lần tạo, mỗi khung một kiểu phụ đề. Giọng chỉ thu một lần. Khung
  nào xong được lưu và hiện ngay; một khung hỏng không kéo theo khung khác.
- Đổi hình nhân vật sang giới khác thì giọng đổi theo.

**Lỗi đã sửa.** Màn hình đọc tệp tiến độ đúng lúc máy ghi đè làm hỏng cả video (WinError 5): giờ bỏ qua nhịp đó.

**Phương án bị loại.** Để Stable Diffusion vẽ đồ vật: thử 12 món thì phần lớn sai (sách méo, đồng hồ hỏng, túi kèm
người), không dùng để dạy được.

**Đo.** Ví dụ 18 lời của người dùng: ba khung hình 49 giây xong trong 282 giây, khung đầu có sau 134 giây.

**Giới hạn.** Vật ngoài 68 món thì phải đưa ảnh. Mỗi lời một vật. Chỉ tra được khi lời gốc là tiếng Việt.

## ADR-0060 — Dùng bản dịch của người dùng, và kết quả luôn về đúng dự án

**Bối cảnh.** Người dùng tạo video xong thì không thấy các bước hoàn thành, mở lại thì báo lỗi. Người dùng cũng hay
có sẵn bản dịch mà không biết điền vào đâu, trong khi máy dịch 72 lời mất hơn 10 phút.

**Nguyên nhân lỗi (đã tái hiện).** Phần theo dõi việc ghi kết quả vào dự án *đang mở*, không phải dự án của việc đó.
Về danh sách hay mở video khác lúc máy đang làm thì kết quả bị mất hoặc báo "Cannot read properties of null". Thêm
hai lỗi cùng loại: ô xác nhận còn sót từ dự án mở trước, và việc đã bị xóa thì chờ mãi.

**Quyết định.**
- Mỗi việc giữ tham chiếu tới dự án của nó; nhiều việc theo dõi cùng lúc; rời đi hay tải lại trang vẫn cất đúng chỗ.
  Danh sách hiện trạng thái thật. Video cũ chỉ bị thay khi có bản mới.
- Có video thì phần Kết quả nằm đầu trang, mọi bước xanh, các lời đã xác nhận được gấp lại.
- Việc hoạt hình xem từ màn Công việc thì mở lại đúng dự án, thay cho "Sửa & chạy lại" vốn chỉ hợp với video thường.
- Bước 3 có lựa chọn "Để máy dịch" hoặc "Tôi đã có bản dịch" (`agents/dialogue/bilingual.py`). Nhận bản dịch dán
  riêng, xen kẽ từng dòng, hoặc chung một dòng. Mã ghép lời, không gọi AI, không sửa chữ nào. Thiếu hay thừa thì
  nói rõ; lời thiếu phải điền, hoặc để máy dịch riêng lời đó, rồi mới xác nhận được.
- Phong cách 3D: khung tròn hiện vật nằm ở khoảng trống giữa các gương mặt, không che người đứng giữa.

**Giới hạn.** Bản dịch ghép theo thứ tự dòng, máy không kiểm nghĩa có khớp. Vai, giọng, bối cảnh do mã đoán từ tên và
từ khóa, người dùng đổi ở bước 6. Chỉ dùng với hình thức Hội thoại.

---

## ADR-0061 — Bảo vệ dữ liệu: sao lưu, thùng rác, không giao bản giả lập, chỉ nhận lệnh từ máy này (2026-12-30)

**Bối cảnh.** Kiểm toán ([doc 23](23-phase01-system-audit.md)) thấy: chưa từng có bản sao lưu; xóa là mất hẳn và không ghi nhật ký,
trái ADR-0012; thiếu engine thì bản giả lập được báo thành công; API nhận mọi `Host` và `Origin`; bảng giới hạn GPU/CPU rỗng.

**Quyết định.**
- Sao lưu mỗi ngày bằng SQLite backup API kèm dự án JSON, giữ 14 bản, `backup_dir` đặt được sang ổ khác. Khôi phục chỉ khi paosd đã tắt;
  dữ liệu cũ được cất riêng, lỗi giữa chừng thì trả lại.
- Xóa việc, sản phẩm, tư liệu, dự án, nhân vật, quy trình đều qua `Trash`: chuyển file, giữ dòng dữ liệu, ghi `audit_log` cùng transaction.
  Quá 30 ngày mới dọn. Thay phần "xóa hẳn" của ADR-0041.
- Provider `stub.*` chỉ hợp lệ khi `PAOS_STUB_ONLY=1`. Tìm theo nghĩa trong bộ nhớ bỏ qua bước vector nếu chưa có mô hình.
- `LocalOnly` chặn `Host` lạ và thao tác ghi từ trang khác.
- Dung lượng mặc định `gpu: 1`, `cpu_heavy: 1`.
- Bỏ công tắc "ChatGPT cho mọi màn" khỏi giao diện vì bộ lọc riêng tư luôn chặn nó.

**Hệ quả.** Máy thiếu Ollama hoặc ffmpeg sẽ thấy lỗi rõ ràng, thay vì tệp chữ giả. Xóa không trả dung lượng ngay.

---

## ADR-0062 — Lịch chạy bền và chạy tiếp theo bước (2026-12-30)

**Quyết định.**
- Bảng `schedules`, `schedule_runs`. Bộ lập lịch chỉ tạo việc; `Runner` vẫn là nơi thực thi duy nhất. Khóa chính `(schedule_id, due_at)` làm mỗi mốc
  được giành đúng một lần; mã mốc ghi vào `spec` của việc nên tắt máy giữa chừng vẫn biết việc đã tạo hay chưa.
- Lỡ nhiều mốc thì chạy bù một lần nếu còn trong hạn (mặc định 12 giờ), quá hạn thì ghi `MISSED`.
- Lịch lặp dùng `cronsim`, giờ theo múi giờ của lịch. Cửa sổ trong `policies/time.yaml` nay tính theo giờ địa phương (thay phần UTC của ADR-0031).
- Kết quả từng bước lưu ở `tasks.output_json`. Khởi động lại thì dùng lại đoạn đầu liền nhau đã xong, với điều kiện đầu vào không đổi;
  từ bước đầu tiên phải chạy lại thì mọi bước sau cũng chạy lại. Kết quả có chứa bí mật thì không lưu.
- Thử lại ở mức bước chờ `base_ms * 2^(n-1)`, tối đa 5 phút.

**Đã loại.** APScheduler, huey, Procrastinate, croniter: lý do ở [sổ mã nguồn mở](OPEN_SOURCE_REGISTRY.md).

**Giới hạn.** Bước gọi ra ngoài mà chưa kịp ghi kết quả vẫn có thể bị gọi lại; đăng bài phải có khóa chống trùng riêng ở Phase 6.

---

## ADR-0063 — Nhiều tổ chức, nhiều thương hiệu trên một máy (thay ADR-0011) (2026-12-30)

**Bối cảnh.** Chủ dự án yêu cầu PAOS quản lý nhiều khách hàng và nhiều thương hiệu. ADR-0011 từng hoãn việc này tới khi có nhu cầu thật.

**Quyết định.** Mọi dữ liệu nghiệp vụ thuộc một tổ chức và một thương hiệu. Vẫn một máy, một tiến trình, một cơ sở dữ liệu, không làm dịch vụ cho thuê.
Chủ dự án là người vận hành duy nhất lúc đầu; bảng vai trò có sẵn, đăng nhập cho khách để sau. AI đám mây mặc định tắt, bật theo từng thương hiệu.
Cách cô lập: khóa ghép `(org_id, id)`, bật khóa ngoại, repository bắt buộc nhận `TenantContext`, kiểm thử "tổ chức A đọc B" thành cổng CI.

**Trạng thái.** Đã chốt hướng, chưa có mã.

---

## ADR-0064 — Hủy việc và tắt PAOS thì dừng cả tiến trình con (2026-12-30)

**Bối cảnh.** Việc nặng chạy trong luồng, mà luồng không hủy được từ ngoài. Hủy một việc chỉ đổi trạng thái, còn dựng hình vẫn chiếm máy.

**Quyết định.** `providers/jobs.py` ghi nhận mọi tiến trình con theo từng lần gọi provider. Router nhận lệnh hủy thì giết cả cây tiến trình rồi mới
nhả GPU/CPU. Lần chạy lệnh kế tiếp trong cùng việc ném `JobCancelled`. Tắt PAOS cũng dừng như vậy nhưng giữ trạng thái `RUNNING`, nên lần bật sau chạy tiếp.
Provider mới phải dùng `media_common.run`, `jobs.execute` và `jobs.Pool`, không gọi thẳng `subprocess.run` cho việc dài.

**Giới hạn.** Máy dịch trên máy dừng sau câu đang dịch. Vài lệnh ffmpeg ngắn chạy thẳng trong luồng vẫn chạy nốt.

---

## ADR-0065 — Bước duyệt trong workflow (2026-12-30)

**Quyết định.** Bước `kind: approval` có `with.title`; các khóa khác là nội dung cho người duyệt xem. Việc chuyển sang `WAITING`, không giữ chỗ chạy.
- Quyết định gắn với **đúng nội dung** đã xem (băm tiêu đề và nội dung). Nội dung đổi thì hỏi lại.
- Bước duyệt là rào chắn: mọi bước khai báo sau nó đều chờ nó, dù không dùng kết quả của nó.
- Hết hạn (mặc định 24 giờ) là từ chối. Mọi quyết định ghi `audit_log`.
- Bước duyệt không được nằm trong nhóm song song.

**Giới hạn.** Chưa workflow nào đang dùng; nơi dùng đầu tiên là đăng bài (Phase 6). Vượt ngân sách vẫn bị chặn ngay, chưa hỏi (phần còn lại của BL-021).

---

## ADR-0066 — Tự bật, giữ máy thức, kho bí mật, khám sức khỏe (2026-12-30)

**Quyết định.**
- Tự bật: khóa `Run` của riêng người dùng Windows, chỉ bật khi người dùng bấm. Không dùng dịch vụ Windows vì cần quyền quản trị và không dùng được GPU.
- Giữ máy thức bằng `wakepy` khi đang có việc hoặc còn dưới 30 phút tới giờ hẹn. Không tự đánh thức máy đang ngủ.
- Kho bí mật bằng `keyring` (Windows Credential Manager). Cơ sở dữ liệu chỉ giữ tên; bản sao lưu không chứa token, nên khôi phục sang máy khác phải kết nối lại tài khoản.
- Khám sức khỏe ở `GET /v1/checkup`, màn Tổng quan, Cài đặt và `paosctl doctor`: mỗi vấn đề kèm cách sửa.

---

## ADR-0067 — Tách dữ liệu theo thương hiệu bằng phạm vi bắt buộc (2026-12-30)

**Quyết định.** Ba lớp chặn, lớp sau bắt lỗi của lớp trước:
1. **Phạm vi** (`kernel/scope.py`): API, bộ chạy việc và bộ lập lịch mở phạm vi; kho dữ liệu đọc phạm vi. Quên mở là lỗi, không đoán.
2. **Câu truy vấn**: mọi kho lọc theo thương hiệu; bản ghi của thương hiệu khác coi như không tồn tại.
3. **Cơ sở dữ liệu**: khóa ngoại được bật, khóa ghép `(org_id, brand_id, …)` ở bảng nghiệp vụ, trigger chặn dòng thiếu hoặc đổi `brand_id`.

Tệp của thương hiệu nằm ở `brands/<mã>/`; thương hiệu mặc định giữ chỗ cũ nên không phải di chuyển dữ liệu. Bảng có từ trước chỉ thêm `brand_id`,
vì thương hiệu đã xác định tổ chức. Cache kết quả AI tách theo thương hiệu. Vai trò `owner`, `manager`, `editor`, `viewer` có trong mã và bảng; hiện chỉ
chủ hệ thống dùng nên chưa có đăng nhập.

**Dùng chung, có chủ đích:** thống kê provider, kết quả chọn workflow, giọng, nhân vật vẽ sẵn, cache cảnh quay (khóa theo nội dung), chi phí tháng.

**Kiểm chứng.** `tests/apps/paosd/test_tenancy.py` duyệt mọi đường API: đường mới phải vào kiểm thử rò rỉ hoặc khai báo là của hệ thống.

**Đã loại.** SQLAlchemy (viết lại mọi kho mà không tự tách dữ liệu), Casbin (bốn vai trò chỉ cần một bảng nhỏ), mỗi thương hiệu một cơ sở dữ liệu
(trái quy tắc một cơ sở dữ liệu, khó báo cáo chung).

---

## ADR-0068 — AI Manager trung tâm: mã quyết định, mô hình chỉ viết (2026-12-30)

**Bối cảnh.** Máy này chỉ chạy được mô hình nhỏ bằng CPU. Đo thử: `qwen3.5:4b` viết ý dùng được, khoảng 45 giây mỗi ý, nhưng hay bịa ưu đãi và lặp ý.

**Quyết định.** Một AI Manager cho mọi thương hiệu (`apps/paosd/ai_manager.py`):
1. **Hiểu** yêu cầu tiếng Việt bằng luật (`agents/strategist/understand.py`): số lượng, ngày giờ, nền tảng. Chỗ nào phải đoán thì nói ra cho người dùng.
2. **Viết ý** bằng mô hình, theo nhóm 3, mỗi ý một góc nhìn, kèm hồ sơ thương hiệu và tiêu đề đã dùng. Yêu cầu được đưa vào như dữ liệu, không phải mệnh lệnh.
3. **Lọc** bằng mã: bỏ câu hứa hẹn hay nêu con số không có trong yêu cầu hoặc hồ sơ, từ cấm của thương hiệu, tiêu đề gần giống bài cũ. Ý hỏng được viết lại riêng.
4. **Duyệt**: workflow `manager.plan@1` dùng bước duyệt của ADR-0065. Chưa duyệt thì không tạo gì.
5. **Thực hiện**: tạo chiến dịch, nội dung, chú thích; dựng từng video một, ưu tiên thấp hơn việc bạn tự giao; lỗi thì thử lại một lần rồi báo.
6. **Báo cáo** chỉ từ dữ liệu, không hỏi mô hình.

Trạng thái nằm hết trong cơ sở dữ liệu; event và nhịp nền chỉ nhắc xem lại, nên tắt máy giữa chừng không mất và không làm hai lần. Video chỉ được
coi là xong khi có tệp video thật.

**Giới hạn.** Hai loại yêu cầu: chiến dịch video và báo cáo. Video theo mẫu Studio (chữ động, giọng đọc, ảnh của bạn nếu chọn), chưa dùng hoạt hình
vì màn đó cần bạn xác nhận từng lời. Bộ lọc nội dung bịa dựa trên từ khóa nên vẫn phải đọc lại trước khi đăng. Tối đa 30 nội dung mỗi lần.

**Đã loại.** LangGraph, CrewAI, PydanticAI: mang theo bộ chạy riêng, trùng với workflow, hàng đợi và router sẵn có. dateparser: chỉ hiểu 3 trên 8 cách nói ngày đã thử.

---

## ADR-0069 — Bài học tiếng Nhật bằng nhân vật tranh gốc; AI Manager phải nhận đúng kiểu video (2026-12-30)

**Bối cảnh.** Người dùng yêu cầu 7 video hội thoại tiếng Nhật; AI Manager làm ra 7 video mẹo tiếng Việt, vì nó chỉ có một kiểu video và không nói ra điều đó.
Nhân vật vẽ sẵn (ADR-0056) thì xấu vì chỉ cắt lấy cái đầu, vẽ lại mắt rồi gắn lên thân vẽ bằng mã. Người dùng duyệt mẫu mới ngày 2026-12-30.

**Quyết định.**
1. **Nhân vật** (`providers/local_lesson/puppet.py`): giữ nguyên tranh gốc, tách mắt, miệng, bàn tay thành mảnh, phần còn lại uốn bằng lưới tam giác. Đủ 10 người.
   Tranh là của người dùng, nằm ở `<ai>/avatars/puppet/sheet.png`, không vào kho mã công khai.
2. **Kịch bản cố định** (`timeline.py`): nói sai, đứng hình, "SAI Ở ĐÂU?", vì sao, câu đúng chậm rồi nhanh, đổi một từ, người xem tự nói, hẹn tập sau.
   Mốc thời gian đo từ tiếng thật, tính một lần rồi giao cho các tiến trình dựng.
3. **Nội dung** (`agents/lesson/bank.yaml`): 10 bài soạn sẵn. Mô hình trên máy không được viết hay sửa câu Nhật. Kế hoạch gửi duyệt hiện đủ mọi câu tiếng Nhật.
4. **Tự chấm** (`look.py`): khung gần trống hoặc hình đứng im thì việc thất bại, không báo xong. Ngưỡng đo trên video đã duyệt và video bị chê.
5. **AI Manager** đọc ra kiểu video, ghi kiểu đó trong câu trả lời và trong kế hoạch. Thứ tiếng chưa dạy được thì từ chối rõ ràng, không thay bằng kiểu khác.

**Giới hạn.** Chỉ khung dọc. Nhân vật nửa người, một dáng tay. Ông, bà, bé gái luôn cười híp mắt như tranh gốc. Hết 10 bài thì phải soạn thêm.
Khoảng 3 đến 4 phút mỗi video.

**Đã loại.** Nhân vật 3D VRM (không phải nhân vật của người dùng), vẽ lại bằng Stable Diffusion (mất nét và mặt gốc), Live2D (giấy phép thương mại, phải tách lớp bằng tay).

---

## ADR-0070 — Nhiều kênh của một chủ: kênh, định dạng, khuôn hình, bộ dựng là bốn thứ tách rời (2027-01-01)

**Bối cảnh.** Chủ sở hữu điều hành nhiều kênh khác ngành, khác khán giả. AI Manager chỉ có hai kiểu video ghi cứng trong mã, mọi kênh dùng chung một
mạch kể và một khuôn. Hồ sơ thương hiệu có tám ô chữ, không đủ để biết kênh nói với ai và bằng cách nào.

**Quyết định.**
1. **Kênh** là thương hiệu thuộc tổ chức `own`; khách hàng là tổ chức `client`. Kênh thừa hưởng trọn việc tách dữ liệu của ADR-0067, không thêm bảng.
   Hồ sơ có 23 mục, kiểm kiểu và lựa chọn (`apps/paosd/channels.py`). Hai màn riêng: "Kênh của tôi" và "Khách hàng".
2. **Định dạng** (`formats/*.yaml`) là điều người xem trải qua: mạch kể, khán giả, tiêu chí. Thêm định dạng là thêm một tệp. Mỗi định dạng nói thật mình
   ở mức nào: AI Manager làm được, phải làm ở màn riêng, chưa có cách dựng, hay đang thử nghiệm.
3. **Bộ dựng** (`production/engines.yaml`) là cách làm ra. Một bộ dựng phục vụ nhiều định dạng. **Khuôn hình** là tham số của bộ dựng; kênh đặt khuôn riêng được.
4. **Chọn định dạng** (`agents/strategist/library.py`, hàm thuần): tên gọi trong yêu cầu thắng; không thì lấy trong các định dạng kênh đã bật, hợp mục tiêu
   trước, rồi luân phiên theo lịch sử. Định dạng thử nghiệm không bao giờ tự được chọn.
5. **Chưa đủ ngữ cảnh thì không viết**: thiếu lĩnh vực hoặc khán giả, hay yêu cầu nhắc tên kênh khác, AI Manager dừng lại và nói vì sao.
   Kế hoạch gửi duyệt mở đầu bằng kênh, khán giả, mục tiêu, định dạng, cách dựng, nền tảng.
6. **Chất lượng** là danh sách phải xác nhận, ghép từ loại kênh, định dạng và riêng kênh. Máy chủ từ chối duyệt khi chưa xác nhận đủ. Không có điểm chung.

**Giới hạn.** Chín định dạng tự động cùng dùng bộ dựng chữ động: mạch kể và lời khác nhau, hình vẫn cùng một họ và còn khung trống lúc chuyển cảnh.
Phong cách hình, nhân vật, giọng đọc của kênh mới được lưu, bộ dựng chưa đọc. Chưa phân tích đối thủ, nhu cầu, phản hồi: cần nguồn dữ liệu (Phase 7–8).
Mô hình trên máy viết kiến thức chưa đáng tin, nên bước duyệt là bắt buộc.

**Đã loại.** Bảng `channels` riêng (trùng `brands`, phải viết lại việc tách dữ liệu); để mô hình chọn định dạng (không giải thích được, khó kiểm);
lấy video mẹo mẫu làm khuôn chung (một mẫu tốt chưa chứng minh hợp mọi kênh).

---

## ADR-0071 — Một bộ dựng cho mọi định dạng chung, dựng theo từng cảnh, theo hình thức của kênh (2027-01-01)

**Bối cảnh.** ADR-0070 tách định dạng khỏi bộ dựng nhưng chín định dạng vẫn ra cùng một kiểu hình mà chủ sở hữu đã chê: chữ trên nền trơn, có khung trống,
mở màn yếu. Nhân vật, giọng, màu của kênh chỉ được lưu. Hỏng một cảnh hay sửa một chữ là dựng lại cả video.

**Quyết định.**
1. **Bộ dựng `present`** (`providers/local_present`): chín cách bày cảnh (`hook`, `step`, `versus`, `false`, `true`, `count`, `reveal`, `story`, `cta`).
   Định dạng chọn cách bày và nhãn trong tệp của nó; thêm định dạng không phải sửa bộ vẽ. Nền luôn có tranh hoặc tia sáng chuyển động nên không có khung trống.
   Chữ mở màn, người và tranh có đủ ngay khung đầu, đổi cỡ máy trong 1,5 giây.
2. **Hình thức thuộc về kênh**: người dẫn, giọng, bảng màu, phong cách tranh, nhạc. Kênh chưa chọn người dẫn thì video không có nhân vật;
   không bao giờ mượn nhân vật của kênh khác.
3. **Dựng theo cảnh có nhớ** (`providers/clips.py`): khóa của một đoạn là dữ liệu vẽ ra nó cộng mã nguồn bộ vẽ. Cảnh không đổi thì dùng lại; cảnh bị
   tự chấm hỏng thì dựng lại đúng cảnh đó một lần. Bài học tiếng Nhật dùng chung cơ chế này.
4. **Một nội dung, đúng khung của từng nền tảng**: 9:16 và 16:9 bày lại bố cục, không cắt xén. Kèm ảnh bìa và bộ ảnh từng cảnh để đăng dạng ảnh.
5. **Tư liệu**: ô tư liệu mỗi lần giao việc và tư liệu nền của kênh. Chỉ dặn mô hình là không đủ: chạy thử, tư liệu ghi 1,1 kg mà nó viết "nặng đến nỗi
   không di chuyển được". Nên mã đối chiếu: mỗi câu dẫn một dòng tư liệu; không khớp từ, sai số, nói ngược hay sai vai (điểm được, chưa được, hợp với ai)
   thì thay bằng chính dòng đó. Người duyệt thấy dòng gốc dưới từng câu. Đánh giá và phân tích tin bắt buộc có tư liệu.
6. **Sửa trên màn**: lời, chữ lớn, tranh, chú thích. **Màn Bài học**: sửa bài soạn sẵn cho riêng kênh hoặc soạn mới; bài sai khuôn chỉ là nháp, không bao giờ được chọn.
7. Nội dung làm trước đó, khi dựng lại, dùng bộ dựng mới. Màn Studio video cũ vẫn còn cho ai muốn tự bày cảnh.

**Giới hạn.** Tranh do Stable Diffusion 1.5 vẽ: kiểu như ảnh chụp đúng đồ vật phổ thông, không phải đúng món hàng của bạn; đánh giá thì nên dùng ảnh thật.
Câu thay bằng dòng tư liệu thì đúng nhưng khô. Phép đối chiếu dựa vào từ chung nên vẫn có thể lọt câu hiểu sai ý. Người dẫn nửa người.
Mô hình nhỏ vẫn có thể hiểu sai tư liệu, nên bước duyệt là bắt buộc.

**Đã loại.** Sửa khung trống trong `local_studio` rồi giữ nguyên kiểu hình (vẫn là kiểu bị chê); Remotion (giấy phép thương mại, thêm Node và Chrome);
mỗi định dạng một bộ dựng riêng (chín lần mã trùng nhau).

---

## ADR-0072 — Đăng bài: API chính thức, ghi ý định trước khi gọi, chỉ tin điều đọc lại được (2027-01-01)

**Bối cảnh.** Đọc tài liệu gốc ngày 2027-01-01:
- **YouTube:** từ 2026-11-02, video tải bằng app chưa xét duyệt không còn bị khóa riêng tư; hẹn giờ bằng `publishAt`; 100 lượt tải mỗi ngày.
- **Facebook:** Reels chỉ lên Trang, dọc, 3 đến 90 giây, 30 bài mỗi 24 giờ, hẹn từ 10 phút tới 29 ngày.
- **TikTok:** đăng thẳng bằng app chưa duyệt chỉ ra bài riêng tư, và quy định ghi rõ không duyệt "công cụ giúp tải nội dung lên tài khoản bạn hoặc nhóm bạn quản lý".

**Quyết định.**
1. **Chỉ API chính thức.** TikTok đi đường gửi bản nháp vào Hộp thư; người dùng viết chú thích và bấm đăng trong TikTok. Không điều khiển trình duyệt để lách luật.
2. **Hàng chờ bền** (`publications`, `apps/paosd/publisher.py`): bốn bước xin chỗ, gửi tệp, cho lên, đọc lại; `stage` ghi TRƯỚC mỗi lượt gọi. Đứt giữa
   chừng thì hỏi nền tảng đã nhận tới đâu rồi mới làm tiếp. Cơ sở dữ liệu chặn một biến thể lên cùng tài khoản hai lần.
3. **"Đã lên" chỉ được ghi khi đọc lại được bài** từ nền tảng, kèm bằng chứng. Quá 24 giờ chưa thấy thì báo "cần bạn mở xem", không đoán.
4. **Giao giờ hẹn cho nền tảng** khi được (YouTube, Facebook): gửi trước, máy tắt bài vẫn lên. TikTok thì máy phải bật.
5. **Người dùng bấm đăng mới đăng.** Chỉ nội dung đã duyệt; tệp đổi sau khi duyệt thì hủy bài.
6. **Đăng nhập trên trang của nền tảng** (PKCE, `state` dùng một lần, gắn với kênh). Token và địa chỉ tải lên nằm trong kho mật khẩu của Windows, không vào cơ sở
   dữ liệu, API hay nhật ký. Một tài khoản chỉ thuộc một kênh.

**Kiểm chứng.** `tests/apps/paosd/test_publisher.py` rút điện ở từng lượt gọi, trước và sau khi nền tảng xử lý, cho cả ba nền tảng: luôn đúng một bài.
Nền tảng trong kiểm thử là giả, dựng theo tài liệu. **Chưa đăng bài nào lên tài khoản thật.**

**Giới hạn.** Ứng dụng Facebook còn ở chế độ phát triển thì bài chỉ người trong app thấy, và PAOS không tự phát hiện được. Bài đã giao giờ hẹn cho nền tảng thì hủy ở đó.

**Đã loại.** Đăng qua dịch vụ trung gian (tốn tiền, giao token cho bên thứ ba); tự động hóa trình duyệt (vi phạm điều khoản, dễ khóa tài khoản).

---

## ADR-0073 — Tự động đăng theo lời hứa trong kế hoạch; đánh giá công bằng; làm nhiều hơn thứ được xem (2027-01-01)

**Bối cảnh.** Chủ sở hữu muốn tự động đăng và có phần đánh giá. Tự động mà không rõ phạm vi thì dễ đăng nhầm nội dung cũ hoặc chưa xem; số liệu ít mà kết luận
thì dẫn cả kênh đi sai.

**Quyết định.**
1. **Ba mức cho mỗi kênh**: bấm từng bài (mặc định), duyệt video xong tự lên lịch, duyệt kế hoạch là dựng và đăng luôn. Mức đang bật được **ghi ngay trong bản
   kế hoạch** và chép vào từng nội dung lúc duyệt; bật sau không kéo theo nội dung cũ, tắt sau không đổi kế hoạch đã duyệt.
2. Lỡ giờ thì dời sang cùng giờ của ngày trống gần nhất, mỗi ngày một bài. Bài người dùng đã hủy không tự đăng lại.
3. **Đọc số liệu** qua API chính thức: 36 giờ đầu mỗi 4 giờ, tuần đầu mỗi ngày, rồi mỗi tuần tới 90 ngày. Mỗi lần đọc là một dòng. Nền tảng không cho biết thì
   để trống, không ghi 0.
4. **So sánh** trong cùng kênh, cùng nền tảng, ở mốc 24 giờ. Dưới 3 bài thì nói chưa đủ; 3 đến 5 bài là gợi ý; từ 6 bài mới nói "nên làm nhiều hơn".
5. **Học**: định dạng được xem nhiều hơn tới lượt sớm hơn, trọng số kẹp 0,5 đến 2 nên kiểu khác vẫn được thử. Kế hoạch ghi rõ lý do.

**Giới hạn.** So sánh lượt xem không tách được ảnh hưởng của chủ đề, mùa, quảng cáo. Mốc 24 giờ cần máy bật trong khoảng đó; lỡ thì bài không được dùng để so.
TikTok không cho biết tỷ lệ xem hết qua đường này. Chưa có so sánh với đối thủ. Mới kiểm bằng nền tảng giả.

**Đã loại.** Để mô hình ngôn ngữ nhận xét số liệu (dễ bịa nguyên nhân); thử nghiệm A/B tự động (một nội dung đăng hai lần là trùng).

**Bổ sung 2027-01-01.** Nối YouTube dùng loại app **Personal** của Google: không xác minh, refresh token không hết hạn 7 ngày, chỉ tài khoản tạo app dùng được.
Cách cũ (External rồi Publish app) không dùng được: Google nay đòi trang chủ và chính sách quyền riêng tư trên tên miền của mình. Chưa kiểm với kênh dạng Brand Account.

---

## ADR-0074 — YouTube nhận hai khung: Shorts, video ngang, hoặc cả hai (2027-01-02)

**Bối cảnh.** YouTube có hai loại bài: khung dọc ngắn thành Shorts, khung ngang thành video thường. Trước đây PAOS chọn thay người dùng, và bài học tiếng Nhật chỉ
dựng được khung dọc. Chủ sở hữu muốn tự chọn một hoặc cả hai lúc đăng.

**Quyết định.**
1. Mỗi kênh có mục *Khung hình trên YouTube*; để trống là dựng cả hai, để lúc đăng còn chọn. Câu giao việc ("shorts", "video ngang") thắng hồ sơ kênh.
2. Lựa chọn hiện ở hai chỗ: lúc duyệt video (tự đăng theo đó) và trong hộp đăng. Chỉ chọn được khung đã dựng; thiếu thì có nút dựng đủ hai khung.
3. Bài học có **bố cục ngang riêng** (`wide.py`): người bên trái, chữ bên phải. Không lấy khung dọc đệm hai bên. Giọng đọc, nhạc, mốc thời gian làm một lần.
4. `publications.aspect` (migration 018): chặn trùng theo biến thể, tài khoản **và khung**. Đăng Shorts trước rồi đăng bản ngang sau vẫn được.
5. Đánh giá so Shorts với Shorts, video ngang với video ngang, vì hai loại có cách phân phối khác nhau.

**Giới hạn.** Dựng hai khung lâu gần gấp đôi. Hai bài dùng chung tiêu đề và chú thích. YouTube tự xếp loại theo khung và độ dài, PAOS không ép được.

**Đã loại.** Cắt khung dọc thành ngang (mất mặt hoặc chữ); thêm biến thể thứ hai cho YouTube trong `content_variants` (phải dựng lại bảng có khóa ngoại).

---

## ADR-0075 — Đăng thẳng video có sẵn, không qua AI Manager (2027-01-02)

**Bối cảnh.** Chủ sở hữu có sẵn video và chỉ cần một chỗ điền thông tin rồi chọn nơi đăng. Trước đây mọi bài đều phải đi từ kế hoạch của AI Manager.

**Quyết định.**
1. Màn *Đăng video*: chọn tệp trên máy hoặc video PAOS đã dựng, điền tiêu đề, mô tả, hashtag, chọn YouTube Shorts, YouTube video thường, Facebook, TikTok.
2. PAOS đo khung hình và độ dài thật (kể cả clip điện thoại ghi kèm góc xoay) và chỉ cho chọn nơi nhận được, kèm lý do với nơi không nhận.
3. Dùng chung `Publisher`: hàng chờ bền, đọc lại bài, báo đúng trạng thái. Nội dung loại này mang dấu `own`, không hiện ở AI Manager và không dựng lại được.
4. Chống trùng thêm một lớp: **đúng một tệp** không lên cùng một nơi hai lần, dù điền lại như bài mới.
5. Kho riêng từng kênh (`video-dang/`), tên tệp là mã băm nên tải lại không tốn chỗ. MOV, M4V, MKV được đổi vỏ sang MP4, không nén lại.

**Giới hạn.** Facebook mới đăng được Reels (khung dọc, 3 đến 90 giây); video ngang lên Facebook chưa có. Chưa đặt được ảnh thu nhỏ riêng cho YouTube.

**Đã loại.** Tự cắt hoặc đệm viền để video ngang thành dọc: mất nội dung hoặc xấu, người dùng nên tự chọn bản phù hợp.

## ADR-0076 — Xóa là mất thật, theo dõi việc đã giao, thông báo (2027-01-02)

**Bối cảnh.** Chủ sở hữu muốn xóa được mọi thứ mình tạo và tệp trên máy cũng mất theo, trừ dữ liệu đã gắn với mạng xã hội. Giao việc xong lại không biết việc đã được nhận chưa, tới đâu, có dừng hay sửa được không. Ứng dụng cũng chưa có thông báo.

**Quyết định.**
1. **Xóa hẳn, thay thùng rác 30 ngày** (sửa ADR-0012 và 0061 cho ứng dụng). `Trash(keep=False)` vẫn chuyển tệp qua thư mục trung gian để lỗi giữa chừng thì trả lại được, xong là xóa. Mục trong thùng rác cũ vẫn khôi phục được, hoặc xóa hết.
2. `Eraser` là nơi duy nhất quyết định xóa gì kéo theo gì: lượt giao việc → kế hoạch → chiến dịch → video → mọi lần dựng và tệp. Việc đang chạy thì dừng trước rồi mới xóa.
3. **Giữ lại**: tài khoản đang nối, bài đã lên hoặc đang trên đường lên, cùng nội dung và video của chúng. Lời từ chối nói rõ vướng bài nào. Bài lỗi hoặc đã hủy thì xóa được.
4. Xóa cả kênh hay khách hàng phải gõ đúng tên; kênh mặc định không xóa được.
5. Trạng thái của lượt giao việc là hàm thuần trên dữ liệu thật (`tracking.stage`): sáu bước, kèm việc làm được lúc đó. Dừng khi đang dựng thì video dở quay về chờ dựng, video xong vẫn còn. Sửa và giao lại sẽ thay việc cũ nếu việc đó chưa có video.
6. Thông báo suy ra từ dữ liệu ở mỗi nhịp nền chứ không từ event, nên tắt máy giữa chừng không sót. Mỗi việc ở mỗi trạng thái báo đúng một lần, kể cả sau khi bị xóa (giữ lại dòng rỗng trong 90 ngày). Gom mọi kênh của chủ máy; khách hàng chỉ thấy của mình.

**Lỗi tìm ra khi làm.** Hủy việc trong lúc giữ khóa của AI Manager tự khóa chính nó, vì lời báo "việc đã kết thúc" cũng đợi khóa đó. `AiManager.editing()` ghi lại lời báo và xử lý sau.

**Giới hạn.** Bản sao lưu cơ sở dữ liệu còn chữ của thứ đã xóa cho tới khi hết hạn (14 bản). `audit_log` không xóa được theo thiết kế: từ nay chỉ ghi mã, nhưng các dòng cũ có thể còn tiêu đề.

**Đã loại.** Thông báo của Windows: cần thêm quyền và trùng với chuông trong ứng dụng.

## ADR-0077 — AI Manager đọc đề bài viết sẵn; bài mẫu câu tiếng Nhật (2027-01-02)

**Bối cảnh.** Chủ kênh dán một đề bài đầy đủ (CHỦ ĐỀ, NỘI DUNG, HÌNH ẢNH…) và bị từ chối: bộ đọc dò từ khóa trên toàn văn, thấy "nhân vật hoạt hình" ở mục HÌNH ẢNH nên tưởng là định dạng "Hoạt hình hội thoại". Gõ "3 câu chào hỏi…" cũng bị từ chối vì thiếu chữ "làm video". Bộ dựng bài học thì chỉ có một mạch "nói sai, sửa đúng".

**Quyết định.**
1. `agents/strategist/brief.py` tách đề bài theo mục. Số lượng, ngày giờ, tên định dạng chỉ đọc ở mục nói về việc đó; mục tả hình và kịch bản không đổi được định dạng. Dán nhiều đề bài ("Video 1…", "Video 2…") thì mỗi đề bài một video.
2. Câu chỉ nêu chủ đề được hiểu là làm một video và nói rõ điều đó trong kế hoạch. Vẫn phải qua bước bạn duyệt, nên hiểu rộng không gây hại.
3. Định dạng mới `language-phrases`: hai nhân vật gặp nhau, mỗi câu một bối cảnh vẽ riêng, nghe nhanh, nghe chậm, nhân vật kia đáp lại, rồi câu hỏi cuối. Khung dọc và ngang.
4. Câu Nhật, cách đọc, nghĩa trong đề bài được giữ nguyên từng chữ. Chỉ có chủ đề thì lấy ở kho `agents/lesson/phrases.yaml` (12 chủ đề). Ngoài kho thì ChatGPT viết, và chỉ khi người dùng tích chọn. Thiếu nghĩa hay cách đọc thì nói đúng câu nào thiếu.
5. Đề bài tiếng Việt: mục NỘI DUNG thành tư liệu, mỗi câu viết ra phải dựa vào đó.

**Giới hạn.** Mục KỊCH BẢN và HÌNH ẢNH chưa điều khiển từng cảnh: mạch video cố định và kế hoạch nói rõ mạch đó. Mẫu câu chỉ có tiếng Nhật. Mỗi video tối đa 6 câu.

**Đã loại.** Để mô hình trên máy hiểu đề bài: chậm trên máy này và hay đọc sai số lượng, ngày giờ. Để nó viết câu Nhật: chưa đủ tin để đem dạy (ADR-0069).

## ADR-0078 — Một màn để xem, duyệt, chọn bản và đăng; tự viết thông tin bài đăng (2027-01-02)

**Bối cảnh.** Dựng xong, chủ kênh phải xem video ở Sản phẩm, duyệt ở AI Manager, chọn khung YouTube trong hộp nhỏ, rồi sang Đăng bài. Video có bản dọc và bản ngang nhưng không thấy nơi nào nhận bản nào. Chú thích chỉ là danh sách ý.

**Quyết định.**
1. Màn `#result/<nội dung>`: xem cả hai bản, xác nhận đã xem, chọn nơi đăng kèm bản cho từng nơi, sửa thông tin, chọn giờ, bấm một nút. Mọi lối vào (thông báo, AI Manager, Việc đã giao, Sản phẩm, hàng đăng) đều dẫn về đây; các nút duyệt, đăng rời rạc ở AI Manager bị bỏ.
2. Bốn nơi: Shorts (dọc), YouTube video thường (ngang), Facebook Reels (dọc), TikTok (dọc hoặc ngang). Nơi chưa nhận được thì nói lý do. Thiếu một bản thì có nút dựng thêm.
3. `release` duyệt và xếp hàng trong một lệnh: một nơi không đăng được thì không nơi nào đăng và video trở lại chờ xem. Nơi không chọn thì chế độ tự đăng cũng không đăng thêm.
4. `post_words.py` viết tiêu đề, mô tả, hashtag riêng cho từng nơi bằng cách sắp xếp lại kịch bản đã duyệt và hồ sơ kênh, không hỏi mô hình nên không thể nói sai so với video. Video dựng ở màn khác thì đọc lại đơn đặt hàng của nó. Lời bạn đã sửa luôn được giữ.
5. Tiêu chí duyệt gộp thành một ô xác nhận, danh sách vẫn hiện đủ.

**Giới hạn.** Facebook chưa đăng được bản ngang. Video tải từ ngoài vào thì PAOS không biết nội dung nên không tự viết được. YouTube Shorts và video thường dùng chung tiêu đề, mô tả.

## ADR-0079 — Đọc đề bài viết tự do, làm đủ các phần được dặn; menu đứng yên, giao diện sáng tối (2027-01-02)

**Bối cảnh.** Đề bài "giới thiệu bản thân" viết rõ ràng vẫn bị báo không làm được: bộ đọc cắt câu ở ngoặc chú âm `私（わたし）`, không hiểu nghĩa viết ở dòng dưới, và bắt buộc phải có cách đọc Latinh. Các lời dặn "giải thích từng câu", "cho nhân vật thực hành", "kết thúc bằng bài tập" thì không có chỗ trong video.

**Quyết định.**
1. `agents/lesson/reader.py` đọc từng dòng bằng luật: tách furigana thành cách đọc; nghĩa có thể nằm cùng dòng, dòng dưới, dòng trên hay trong bảng; nhận ra tên bài, từ vựng, mẫu câu, câu hỏi hoặc bài tập cuối, và các phần được dặn. Ô *Tư liệu* bổ sung từ vựng và mẫu câu.
2. Cách đọc Latinh không còn bắt buộc, hình hiện romaji máy sinh. Furigana người dùng ghi thắng cách đọc của máy: khác nhau thì giọng đọc lại theo furigana.
3. Thiếu nghĩa thì bộ dịch trên máy dịch, và kế hoạch nói rõ câu nào do máy dịch.
4. Video có thêm ba phần, chỉ khi được dặn: cách dùng (mẫu câu, lời giảng, từ mới), nói liền cả đoạn, bài tập. Lời giảng lấy của người dùng, rồi kho N5 `grammar.yaml`, rồi mới tới AI viết (có ghi chú).
5. Lời dặn không làm theo được thì liệt kê nguyên văn trong kế hoạch, không im lặng bỏ qua.
6. Menu trái đứng yên, riêng danh sách màn cuộn được. Giao diện sáng, tối hoặc theo Windows, nhớ trên từng trình duyệt.

**Giới hạn.** Mạch video vẫn theo khuôn, lời dặn về góc quay hay hành động riêng của nhân vật chưa làm theo được. Hội thoại hai người được dạy từng câu, chưa đóng thành một đoạn đối đáp.

## ADR-0080 — Hội thoại từng người nói; đổi nhân vật, giọng theo video; Hoạt hình kể chuyện dùng chung bộ dựng (2027-01-02)

**Bối cảnh.** Đề bài "Hội thoại giữa Minh và Lan" bị dựng thành bài đọc lại từng câu: bộ đọc bỏ tên người nói, gộp câu trùng, cắt còn 6 câu. Mọi video cùng một cặp nhân vật, cùng giọng. Màn Hoạt hình kể chuyện thì bắt người dùng tự chọn từng bước và dùng nhân vật vẽ bằng mã, kém hơn hẳn nhân vật tranh gốc bên Giao việc.

**Quyết định.**
1. Bộ đọc nhận ra lời thoại có tên người nói (ít nhất hai người), giữ đủ mọi lượt kể cả câu lặp, tách riêng phần nhắc lại cuối video. Định dạng mới `language-talk`.
2. `providers/local_lesson/talk.py` dựng hội thoại như phim: mỗi lời đọc một lần bằng giọng của người đó; cảnh rộng, cận cảnh, quay sang người nghe trước khi họ đáp; một nơi có ba góc máy; dáng người suy từ lời nói. Thẻ chữ có furigana, cách đọc, nghĩa Việt, nghĩa Anh.
3. `agents/lesson/troupe.py` chọn nhân vật, giọng, giọng dẫn lâu chưa dùng nhất trong kênh, đúng giới và tuổi. Người dùng gọi tên nhân vật trong đề bài thì theo đúng lời. Với bài tiếng Nhật, mục *Người dẫn* của kênh không còn cố định nhân vật.
4. Nghĩa Việt, Anh lấy theo thứ tự: người dùng cho, câu quen trong kho, rồi mới dịch trên máy và ghi rõ câu nào do máy dịch.
5. Hoạt hình kể chuyện: dán đề bài, `agents/dialogue/intake.py` tự chọn hình thức, ngôn ngữ, khung, bối cảnh, nhân vật rồi viết kịch bản. Phong cách mặc định là *Nhân vật truyền thống*, dựng bằng đúng bộ ở mục 2, nên nâng cấp một nơi thì cả hai màn cùng tốt lên. Người dùng vẫn phải xác nhận kịch bản.
6. Bối cảnh theo đúng lời tả của người dùng: nơi có trong kho thì lấy lời tả soạn sẵn, không có thì dịch lời tả sang tiếng Anh cho máy vẽ. Nơi chốn luôn thắng giờ giấc ("quán cà phê buổi sáng" là quán cà phê).
7. Ô tích *Thêm nghĩa tiếng Anh* ở cả hai màn, cho mọi ngôn ngữ trừ tiếng Anh. Sửa được từng dòng trước khi dựng.

**Giới hạn.** Nhân vật truyền thống chỉ có nửa người trên, chưa đi lại hay cầm đồ; chưa có trẻ em vì chưa có giọng trẻ. Phong cách này chưa có khung vuông và bảng minh họa. Mỗi video Giao việc tối đa 24 lượt lời. Nghĩa tiếng Anh máy dịch đúng ý nhưng có thể sai tên riêng (rau, món ăn): người dùng đọc lại trước khi dựng.

**Đã loại.** Để mô hình ngôn ngữ trên máy chia vai: chậm và hay gán nhầm người nói, trong khi đề bài đã ghi rõ tên.

**Bổ sung (2027-01-02).** Bản đầu làm mất lựa chọn *Hiện cả đoạn hội thoại* và *Không phụ đề* khi dùng nhân vật truyền thống. Đã đưa lại: bố cục `Panel`, `SidePanel` vẽ phần hình luôn có cả hai người, máy tiến về phía người đang nói; bảng lời thoại dùng chung `transcript.py` với mọi phong cách, nghĩa Việt và Anh mỗi thứ một dòng.

## ADR-0081 — Cài lên máy Mac trắng bằng một lệnh (2027-01-02)

**Bối cảnh.** Chủ máy muốn chạy PAOS trên một MacBook chưa có gì. Trước đây PAOS chỉ được cài tay trên Windows.

**Quyết định.**
1. `install-mac.sh` chạy bằng `curl … | bash`. Mọi công cụ (Python 3.12, ffmpeg, llama-server, Node.js) lấy từ conda-forge qua micromamba, đặt trong `~/.paos`: không cần mật khẩu quản trị, Xcode hay Homebrew. Mã nguồn tải dạng gói nén nên không cần git.
2. `scripts/mac/setup.py` cài phần nặng thành từng phần độc lập; một phần hỏng không kéo theo phần khác, chạy lại chỉ làm phần thiếu. Thư viện ghim đúng bản đã chạy tốt trên Windows (`scripts/mac/*.txt`).
3. Chỉ nhận chip Apple, macOS 14 trở lên: PyTorch, onnxruntime, moderngl không còn bản dựng sẵn cho Mac Intel. Máy không hợp thì dừng ngay và nói lý do.
4. Tranh nhân vật không nằm trong kho công khai: `paosctl art pack` gói ở máy cũ, bộ cài tự tìm gói trong Tải về, Màn hình nền, USB.
5. Font: `providers/fonts.py` đổi tên font Windows sang font tương đương của macOS. Gọi sai tên thì macOS lặng lẽ thay font và chữ Nhật thành ô vuông.
6. Vẽ tranh tách khỏi bộ mặc thử (bộ này cần card NVIDIA), dùng chip đồ họa Apple; ra mảng đen thì tự vẽ lại ở độ chính xác cao.
7. `.github/workflows/mac.yml` cài thật trên máy Mac của GitHub với môi trường trống mỗi khi bộ cài đổi và mỗi tháng một lần, rồi làm một video thật.

**Không làm.** Không chép cơ sở dữ liệu giữa hai máy: hai máy cùng tự động đăng sẽ đăng trùng.

**Đã loại.** Homebrew (đòi mật khẩu quản trị và tải Xcode Command Line Tools); Docker (không dùng được chip đồ họa của Mac); đóng gói thành `.dmg` (phải có tài khoản nhà phát triển Apple trả phí thì máy mới cho mở).
