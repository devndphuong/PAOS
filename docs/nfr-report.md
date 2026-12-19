# Báo cáo đo NFR — P-HARD-1

**Ngày đo:** 2026-12-19 · **Commit gốc:** `1b35291` · **Máy:** Windows 10, Python 3.12.10, GTX 1050 4GB, không Ollama/Docker.
**Công cụ:** [`scripts/nfr_bench.py`](../scripts/nfr_bench.py) — chạy lại được:

```powershell
python scripts/nfr_bench.py perf   --out perf.json     # PERF-01..04, 07, 08
python scripts/nfr_bench.py mem    --out mem.json      # PERF-06 (100k mục x 1024 chiều)
python scripts/nfr_bench.py scale  --out scale.json    # SCL-01..05 (5 triệu event; ~5 phút)
python scripts/nfr_bench.py rel    --out rel.json      # REL-01/02 (100 lần kill cứng)
python scripts/nfr_bench.py static --out static.json   # MNT-01/08, UX-01, POR-04
```

**Quy ước:** ✅ đạt (có số đo hoặc test) · ⚠️ đạt một phần / đo chưa đúng định nghĩa · ❌ không đạt · ❔ chưa đo được. Không có ô nào được điền bằng số suy đoán; chỗ nào là ước tính thì ghi rõ.

**Tổng:** 49 mục → ✅ 27 · ⚠️ 11 · ❌ 4 · ❔ 7 (xem từng nhóm; 3 lỗi tìm ra khi đo đã sửa ngay trong lát này, ghi ở §9 — các mục đó đã tính theo kết quả SAU sửa).

**4 mục ❌:** PERF-06 (vector 100k), REL-07 (tự khởi động), MNT-08 (registry 705 dòng), SEC-04 (sandbox fs/network/exec).

---

## 1. Hiệu năng (PERF)

| ID | Ngưỡng | Đo được | |
|---|---|---|---|
| PERF-01 | < 50ms/Task p95 (kernel) | Process 1 agent + stub: 253ms toàn bộ (~6 task) — **cận trên**, gồm cả nhịp poll 20ms của bench | ⚠️ |
| PERF-02 | < 20ms p95 | bus thuần trong daemon thật: **trung vị 6.8ms, p95 31ms**; chạy riêng lẻ p95 ~8ms. Đã sửa lỗi 8ms/event (xem §9) | ⚠️ |
| PERF-03 | < 2s | **1.53s** (max 1.56s) cả tiến trình gồm khởi động Python, DB trống + migration, 10 lần | ✅ |
| PERF-04 | < 100ms p95 | health 1.3ms · processes 4.0ms · events 14ms · memory 1.5ms | ✅ |
| PERF-05 | < 5s resume | chưa đo thời gian; có test chức năng `tests/apps/paosd/test_resume.py` | ❔ |
| PERF-06 | < 300ms p95 @100k | **695ms** (chỉ phần quét vector DB, 100k × 1024 chiều) | ❌ |
| PERF-07 | < 1s | explain 200 task (600+ event): **36ms** | ✅ |
| PERF-08 | ≥ 8 Process | 8/8 SUCCEEDED song song trong 1.05s (provider stub) | ✅ |

**Phân tích mục không đạt**
- **PERF-02 (⚠️).** Nguyên nhân gốc đã tìm ra và sửa: `jsonschema.validate()` kiểm lại cả schema mỗi lần publish (~8ms/event, p95 38ms → ~8ms khi chạy riêng). Trong daemon thật p95 vẫn 31ms do đuôi (trung vị 6.8ms đạt) — chưa rõ nguồn đuôi (nghi GC/vòng worker/checkpoint WAL). *Chi phí tìm tiếp:* ~0.5 ngày với trace thật. *Nên sửa?* Chưa gấp: 31ms p95 không ai cảm nhận được ở quy mô 1 người; nhưng PERF-02 nên đo bằng span trong bus (doc 11 đã nói vậy) thay vì từ bên ngoài. Đưa vào BL-030.
- **PERF-06 (❌).** Quét brute-force sqlite-vec tuyến tính theo số mục: 100k mục = 695ms ⇒ ~140ms ở 20k, ~350ms ở 50k. Phép đo chưa gồm embed câu hỏi (bge-m3, chưa chạy được trên máy này) nên retrieval đầy đủ còn chậm hơn. *Chi phí sửa:* lượng tử hóa int8 (sqlite-vec có `vec_quantize_int8`, ~3–4× nhanh hơn) ≈ 1 ngày; hoặc lọc trước theo `tier`/`scope`. *Nên sửa?* **Ngưỡng chưa sai nhưng chưa cần gấp**: 100k mục nhớ cho 1 người là quy mô nhiều năm; làm khi vượt ~30k mục. Ghi BL-030.
- **PERF-01/05 (⚠️/❔).** Doc 11 định nghĩa đo bằng "span `task:*` trừ span con" nhưng **chưa có span trace nào** (observability doc 10 chưa hiện thực). Đây là lỗi thiếu hạ tầng đo, không phải lỗi ngưỡng. *Chi phí:* span tối thiểu quanh task ≈ 1 ngày.

## 2. Độ tin cậy (REL)

| ID | Ngưỡng | Đo được | |
|---|---|---|---|
| REL-01 | 0 mất event khi kill -9 | 100 lần kill cứng giữa lúc publish; 3.538 event đã xác nhận, **0 mất** | ✅ |
| REL-02 | 0 hỏng / 100 lần | 100 lần kill cứng: `integrity_check` hỏng **0**; `synchronous=FULL` + WAL. *Kill tiến trình ≠ mất điện thật* (không kiểm fsync mức OS) | ⚠️ |
| REL-03 | Process > 30 phút resume ≥ 99% | chưa có Process dài thật nào để đo (cần chạy thật, P-HARD-4) | ❔ |
| REL-04 | Plugin crash không làm chết Kernel 100% | `tests/kernel/test_plugin_process.py` (crash → restart tối đa 3 lần, daemon sống) | ✅ |
| REL-05 | Fallback ≥ 95% | cơ chế + test (Router, `web.search` offline → docsearch); tỷ lệ chưa đo vì chưa có phép thử hàng loạt | ⚠️ |
| REL-06 | Không trùng chi phí khi chạy lại | `tests/apps/paosd/test_idempotency.py` | ✅ |
| REL-07 | Tự phục hồi sau restart máy | **Không có** cài đặt tự khởi động (không service/Task Scheduler). Daemon resume Process khi lên, nhưng không tự lên | ❌ |

**REL-07 (❌).** *Chi phí:* script Task Scheduler (Windows) / systemd unit ≈ 0.5 ngày + `paosctl service install`. *Nên sửa?* **Có, và là điều kiện của P-HARD-4** (30 ngày không can thiệp tay không thể thực hiện nếu phải tự gõ `paosd` sau mỗi lần khởi động máy). Ghi BL-030.

## 3. Local-first (LOC)

| ID | Kết quả | |
|---|---|---|
| LOC-01 | Rút mạng chạy ≥ 1 workflow: toàn bộ test + bench chạy với provider stub, không cần mạng; `web.search` rơi về tài liệu cục bộ khi SearxNG tắt | ✅ |
| LOC-02 | ≥ 80% Job chi phí 0₫ sau 6 tháng — cần 6 tháng dữ liệu thật | ❔ |
| LOC-03 | Không có tính năng bắt buộc cloud: chưa có provider cloud nào tồn tại | ✅ |
| LOC-04 | Không cần Docker/dịch vụ nền: đúng (SearxNG là tùy chọn, có đường rơi sang local) | ✅ |
| LOC-05 | Chạy không GPU ở chế độ degraded: đường stub chạy được; **chưa thử với model thật** (máy không Ollama) | ⚠️ |

## 4. Bảo trì & tiến hóa (MNT)

| ID | Ngưỡng | Đo được | |
|---|---|---|---|
| MNT-01 | 0 import AI SDK | quét `kernel/`: **0** (anthropic/openai/ollama/httpx/requests/fastapi/langchain) | ✅ |
| MNT-02 | Provider ≤ 200 dòng, 0 dòng sửa Kernel | adapter lớn nhất 120 dòng (ollama); searxng 107; M9 thêm 2 provider với kernel/ không đổi | ✅ |
| MNT-03 | Capability mới ≤ 1 ngày công | M9 thêm 3 capability + 3 provider + plugin trong 1 phiên; chưa đo theo "ngày công" độc lập | ⚠️ |
| MNT-04 | Đổi provider ≤ 2 giờ, chỉ YAML | chưa làm thực nghiệm Claude→Qwen (chưa có provider Claude); stub→ollama chỉ là YAML | ❔ |
| MNT-05 | Plugin: 0 dòng sửa Kernel | **M9: 0 dòng** (`git diff 8e57284 -- kernel/ sdk/ agents/` rỗng). M8: không đạt (ADR-0033) | ✅ |
| MNT-06 | Xóa providers/agents → Kernel vẫn pass | gate 2 xanh | ✅ |
| MNT-07 | Coverage Kernel ≥ 85% | **93.63%** | ✅ |
| MNT-08 | Module kernel < 500 dòng, cảnh báo khi vượt | `kernel/registry/registry.py` = **705 dòng**; **không có lint** nào cảnh báo | ❌ |
| MNT-09 | PR sửa contract phải sửa `docs/` | gate 6 chỉ **cảnh báo**, chưa chặn (đã hẹn nâng sau M2) | ⚠️ |

**MNT-08 (❌).** Nguyên nhân: ADR-0033 dồn logic nạp plugin vào `registry.py`. *Chi phí sửa:* tách `kernel/registry/plugin_assets.py` ≈ 0.5 ngày, rủi ro thấp (đã có test). Thêm kiểm tra tự động (script này đã có phép đo, cần nối vào CI) ≈ 1 giờ. *Nên sửa?* **Có** — mục này tồn tại để chống đúng loại phình này.
**MNT-09 (⚠️).** Doc 18 §4.4 hẹn nâng gate 6 lên mức chặn sau M2; đã qua M9 mà chưa nâng. Nên nâng khi P-HARD-3 xong.

## 5. Mở rộng (SCL)

| ID | Ngưỡng | Đo được | |
|---|---|---|---|
| SCL-01 | ≥ 5.000.000 event vẫn < 300ms | 5.000.000 event: theo process **4.0ms**, theo type+ts **1.1ms**, theo id **0.4ms** (p95) | ✅ |
| SCL-02 | ≥ 1.000 Project | **Không đo được**: schema không có thực thể Project (Project = nhóm artifact theo process) — xem §8, lỗi doc | ❔ |
| SCL-03 | ≥ 200.000 Artifact | 200.000 artifact: liệt kê theo process **27ms**, liệt kê toàn cục 36ms p95 | ✅ |
| SCL-04 | ≥ 100.000 node KG | 100.000 node + 300.000 cạnh: tra node + cạnh **0.7ms** | ✅ |
| SCL-05 | state.db < 5GB sau 3 năm | **286 B/event** (payload nhỏ); Process tóm tắt phát ~8 event. 200 job/ngày × 3 năm ≈ 1,75 triệu event ≈ 0,5GB — *ước tính, payload thật lớn hơn*; "nén event progress" mà doc 11 viện dẫn **chưa tồn tại** | ✅ (ước tính) |

## 6. Bảo mật (SEC)

| ID | Kết quả | |
|---|---|---|
| SEC-01 | Có test redaction từng loại secret (`tests/security/test_redaction.py`); **chưa có** phép quét tự động toàn bộ log/event/artifact thật như doc 11 nói | ⚠️ |
| SEC-02 | Test PermissionGuard xác nhận CONFIRM ghi `audit_log` (`tests/kernel/test_permission_guard.py`) | ✅ |
| SEC-03 | Test FORBIDDEN có; **chưa có** bộ test đối kháng chạy mỗi release | ⚠️ |
| SEC-04 | **Không đạt**: sandbox plugin chỉ enforce `spend`, `fs`/`network`/`exec` mới khai báo (BL-025, ADR-0005) | ❌ |
| SEC-05 | Chưa có provider cloud nào nên chưa có dữ liệu ra cloud — đúng theo nghĩa rỗng; cơ chế ghi Trace chưa thử | ⚠️ |

**SEC-04 (❌).** *Chi phí sửa:* sandbox OS thật trên Windows (Job Object + AppContainer) ≈ 5–10 ngày; hoặc chuyển hướng: chỉ nhận plugin ký số + đã duyệt (ADR-0020, v2). *Nên sửa?* Ngưỡng **không sai**; nhưng thực tế chỉ cài plugin do chính người dùng viết thì rủi ro thấp. Quyết định cần người dùng: chấp nhận rủi ro tới v2, hay đầu tư sandbox. Ghi rõ ở BL-025 (đã có).

## 7. Khả dụng (UX) và Di động (POR)

| ID | Kết quả | |
|---|---|---|
| UX-01 | Quét tĩnh mọi `raise ProviderError/AgentError/PaosError(...)`: **0** chỗ thiếu `hint`. (Chưa quét `HTTPException(detail=chuỗi)` ở app.py) | ✅ |
| UX-02 | Tiến độ ≥ 1 lần/5s: có cơ chế `progress()`; chưa đo trên Process > 30s thật | ❔ |
| UX-03 | UI mọi con số bấm ra nguồn — đã kiểm thủ công ở P-M8-4 | ✅ |
| UX-04 | CLI đủ 100% chức năng: lúc đo thiếu 2 lệnh (`artifacts`, `cost`) — **đã thêm** (§9) | ✅ |
| UX-05 | Hủy ≤ 5s: test chức năng hủy có (`test_app.py`), chưa đo thời gian trên Process đang chạy provider thật | ⚠️ |
| POR-01 | Export mở bằng stdlib, không cần PAOS (test `test_workspace_export.py`) | ✅ |
| POR-02 | Không định dạng độc quyền/mã hóa: JSON, JSONL, JSON-LD, Markdown | ✅ |
| POR-03 | KG → JSON-LD, Memory → JSON | ✅ |
| POR-04 | Quét tĩnh tìm chỗ ghi ngoài workspace → phát hiện `paosctl plugin install <git-url>` **để lại thư mục tạm không bao giờ xóa** — **đã sửa** (§9) | ✅ (sau sửa) |
| POR-05 | Copy workspace sang máy khác: chưa thử copy sang đường dẫn khác (cần kiểm đường dẫn tuyệt đối trong DB) | ❔ |

## 8. Lỗi của chính doc 11 (nói thẳng theo yêu cầu P-HARD-1)

1. **SCL-02 "≥ 1.000 Project"** — không có thực thể Project trong schema (doc 03 §3). Hoặc đổi chữ thành "≥ 1.000 Process có artifact", hoặc thêm bảng `projects` khi cần (UI Projects hiện gom theo process). Khuyến nghị: sửa doc, chưa thêm bảng (P4).
2. **PERF-01 "span `task:*` trừ span con"** — span chưa tồn tại. Hoặc dựng span tối thiểu, hoặc ghi cách đo thay thế (thời gian giữa `task.started`/`task.completed` trừ thời gian gọi provider từ cost_entries/trace).
3. **SCL-05 "nhờ nén event progress"** — cơ chế nén chưa hiện thực; ngưỡng vẫn đạt nhờ lượng event nhỏ. Nên bỏ vế "nhờ" hoặc ghi "chưa cần".
4. **MNT-08 "cảnh báo khi vượt"** và **MNT-09** — doc nói có lint/CI nhưng chưa có (MNT-08) hoặc mới chỉ cảnh báo (MNT-09).
5. **PERF-06** mơ hồ: "retrieval hoàn chỉnh" gồm embed câu hỏi bằng model; nên tách "tìm vector DB" khỏi "embed".

## 9. Đã sửa ngay trong lát P-HARD-1

| Lỗi tìm ra khi đo | Sửa | Chứng minh |
|---|---|---|
| `EventBus` kiểm lại schema mỗi lần publish (PERF-02) | `kernel/events/bus.py`: cache validator theo (type, version) | p95 độc lập 38ms → ~8ms; test hồi quy `test_payload_validator_is_compiled_once_per_type` |
| UI M8-4 thêm 2 endpoint không có lệnh CLI (UX-04) | `paosctl artifacts`, `paosctl cost <pid>` | `test_cost_and_artifacts_commands_exist_for_ui_endpoints` |
| `plugin install <git-url>` bỏ lại bản clone ở thư mục tạm (POR-04) | `_install_from_path` + xóa clone tạm trong `finally`, gỡ cờ chỉ-đọc `.git` trên Windows | `test_plugin_install_removes_temp_git_clone_but_keeps_local_source` (cũng khẳng định thư mục local của người dùng KHÔNG bị xóa) |

## 10. Thứ tự đề xuất cho các mục còn lại

1. **REL-07** tự khởi động (chặn P-HARD-4) — 0.5 ngày.
2. **MNT-08** tách registry + lint — 0.5 ngày.
3. Dựng span trace tối thiểu → đo đúng PERF-01/02/05 — 1 ngày.
4. Sửa doc 11 theo §8 — 1 giờ.
5. SEC-01: bộ quét secret trên log/event/artifact — 0.5 ngày; SEC-03: bộ test đối kháng — 1 ngày.
6. PERF-06 lượng tử hóa — khi vượt ~30k mục nhớ.
7. SEC-04: **cần quyết định của người dùng** (chấp nhận rủi ro tới v2 hay đầu tư sandbox).
