# Sổ thành phần mã nguồn mở

Loại: **D** thư viện · **S** dịch vụ chạy riêng · **M** mô hình · **R** chỉ tham khảo.
Số liệu ngày 2026-12-30 lấy từ PyPI và GitHub. "Có từ trước" nghĩa là đã được chọn ở ADR nêu bên cạnh, nay chỉ ghi sổ lại phiên bản và giấy phép.

## ⚠ Cần chú ý khi làm cho khách hàng

| Thành phần | Vấn đề | Việc cần làm |
|---|---|---|
| `fashn-human-parser` (thử đồ, ADR-0047) | Giấy phép **phi thương mại** | Không dùng thử đồ và người mẫu AI cho sản phẩm của khách. Thay trước Phase 5 |
| `piper-tts` 1.9.2 | **GPL-3.0** | Dùng trên máy bạn thì được. Nếu phân phối PAOS thì phải theo GPL hoặc thay giọng khác |
| Mô hình vẽ tranh nền DreamShaper (ADR-0050) | Giấy phép mô hình có điều kiện dùng, không phải OSI | Đọc lại điều khoản trước khi dùng cho khách |
| Supertonic 3 (giọng Anh, Nhật, Hàn, ADR-0053) | OpenRAIL-M, có hạn chế cách dùng | Như trên |

## Thêm ở Phase 2

| | cronsim | tzdata |
|---|---|---|
| Kho | github.com/cuu508/cronsim | github.com/python/tzdata |
| Phiên bản, giấy phép | 2.9, BSD-3-Clause | 2026.6, Apache-2.0 |
| Loại | D | D |
| Dùng để | Tính mốc kế tiếp của lịch lặp | Dữ liệu múi giờ, vì Windows không có sẵn |
| Nơi dùng | `apps/paosd/scheduler.py` | `apps/paosd/config.py` qua `zoneinfo` |
| Lý do | Không phụ thuộc gì thêm, xử lý giờ mùa hè, bản mới 2026-11 | Do nhóm Python duy trì |
| Hạn chế | Ít người biết (85 sao), một người duy trì. Chỉ gọi ở một hàm nên thay được dễ | Cập nhật khi đổi luật múi giờ |
| Dịch vụ ngoài, lỗ hổng đã biết, sửa mã gốc | Không, 0, không | Không, 0, không |

| | keyring | wakepy |
|---|---|---|
| Kho | github.com/jaraco/keyring | github.com/wakepy/wakepy |
| Phiên bản, giấy phép | 25.7.0, MIT | 1.0.0, MIT |
| Loại | D | D |
| Dùng để | Lưu token vào kho mật khẩu của hệ điều hành | Không để máy tự ngủ giữa lúc làm việc |
| Nơi dùng | `apps/paosd/vault.py` | `apps/paosd/awake.py` |
| Lý do | Lựa chọn phổ biến của Python (1.526 sao), không phải tự viết mã hóa | Lo sẵn phần luồng riêng mà Windows đòi hỏi, không kéo theo gì trên Windows |
| Hạn chế | Mỗi mục tối đa 2.560 byte nên PAOS tự cắt token dài | Không đánh thức được máy đang ngủ |
| Dịch vụ ngoài, sửa mã gốc | Không, không | Không, không |

## Đã xem và không dùng ở Phase 2

| Ứng viên | Giấy phép, sao | Lý do |
|---|---|---|
| APScheduler 3.11.4 | MIT, 7.809 | Kho lịch bền cần thêm SQLAlchemy và bộ thực thi riêng, trùng với `Runner` |
| huey 3.6.0 | MIT, 6.088 | Tốt, nhưng thêm hàng đợi thứ hai nằm ngoài event và nhật ký hiện có |
| Procrastinate 3.12.0 | MIT, 1.495 | Bắt buộc PostgreSQL |
| croniter 8.0.1 | MIT, 572 | Dùng được; `cronsim` ít phụ thuộc hơn |
| tenacity 9.2.1 | Apache-2.0, 8.855 | Chỉ cần một dòng tính thời gian chờ |
| Send2Trash 2.2.0 | BSD-3-Clause, 324 | Thùng rác Windows không khôi phục được dòng dữ liệu đi kèm |

**Phase 3 và 4**, đã xem và không dùng: SQLAlchemy 2.1.10 (MIT, 12.388 sao) và Casbin 1.43.0 (Apache-2.0, 1.788) vì lý do ở ADR-0067; LangGraph 1.3.6 (MIT, 46.990),
CrewAI 1.15.56 (MIT, 62.396), PydanticAI 2.85.0 (MIT, 22.006) vì mang theo bộ chạy riêng, trùng với workflow, hàng đợi và router của PAOS; dateparser 1.5.1
(BSD-3-Clause, 2.869) vì chỉ hiểu 3 trên 8 cách nói ngày tiếng Việt đã thử.

**Phân loại Phase 2:** lịch lặp REUSE; hàng đợi giữ nguyên; sao lưu REUSE (`sqlite3` backup API); lập lịch, thùng rác, chặn trang lạ, chạy tiếp theo bước BUILD vì phải ghi cùng transaction với dữ liệu PAOS.

## Có từ trước

| Thành phần | Phiên bản | Giấy phép | Loại, ADR |
|---|---|---|---|
| FastAPI, Starlette, Uvicorn | 0.141.1, 1.4.1, 0.52.1 | MIT, BSD-3, BSD-3 | D, 0021 |
| Pydantic, jsonschema | 2.13.4, 4.26.0 | MIT | D, 0022 |
| python-ulid, aiosqlite | 4.0.1, 0.22.1 | MIT | D, 0023, 0024 |
| sqlite-vec | 0.1.9 | MIT hoặc Apache-2.0 | D, 0015 |
| httpx, click, psutil, PyYAML | 0.28.1, 8.4.2, 7.2.2, 6.0.3 | BSD-3, BSD-3, BSD-3, MIT | D |
| skia-python, ModernGL, Pillow, OpenCV, NumPy | 144.1, 5.13.0, 13.0.0, 5.1.0, 2.5.2 | BSD, MIT, MIT-CMU, Apache-2.0, BSD-3 | D, 0042 |
| ONNX Runtime, tokenizers, pypdf | 1.32.0, 0.22.2, 7.4.2 | MIT, Apache-2.0, BSD-3 | D, 0043, 0047, 0049 |
| Ollama, FFmpeg, SearXNG (tùy chọn) | theo máy | MIT, GPL/LGPL tùy bản dựng, AGPL-3.0 | S, 0039 |
| Hy-MT3, Kokoro, VieNeu, U²-Net, FASHN VTON | — | Apache-2.0 | M, 0043, 0047, 0050, 0053, 0055 |

Giấy phép của mô hình và dịch vụ lấy từ ADR đã ghi, **chưa kiểm lại** ở nguồn trong đợt này.
