# Kiến trúc PAOS

Bản tổng quan ngắn. Chi tiết từng phần ở các tài liệu được trỏ tới; không chép lại ở đây.

**Mục tiêu:** một hệ thống, một AI Manager, nhiều tổ chức, nhiều thương hiệu, nhiều nền tảng, chạy trên một máy Windows.

## Các tầng

```mermaid
flowchart TD
  UI[Web UI, paosctl] --> API[apps/paosd: API, AI Manager, engine nghiệp vụ]
  API --> K[kernel: việc, event, workflow, quyền, dữ liệu]
  API --> A[agents: các bước xử lý]
  A --> C[capabilities: hợp đồng]
  C --> P[providers: engine và dịch vụ ngoài]
  K --> DB[(state.db SQLite)]
```

- **`kernel/`** không biết AI, không gọi mạng ([doc 02](02-architecture.md)). **`agents/`** là bước xử lý, không phải AI tự chủ.
- Ranh giới được cưỡng chế bằng `.importlinter` và sáu cổng CI.
- Dịch vụ ngoài chỉ đi qua `providers/`, nên thay được mà không sửa nơi gọi.

## Các mảng chức năng

| Mảng | Nơi đặt | Trạng thái |
|---|---|---|
| Hàng đợi việc, event, chạy tiếp sau khi tắt | `kernel/process`, `kernel/events`, `apps/paosd/runner.py` | Có |
| Lịch chạy | `apps/paosd/scheduler.py`, `housekeeping.py` | Có (ADR-0062) |
| Sao lưu, thùng rác, nhật ký | `apps/paosd/backup.py`, `trash.py`, bảng `audit_log` | Có (ADR-0061) |
| Duyệt việc, kho bí mật, khám sức khỏe, tự bật | `apps/paosd/approvals.py`, `vault.py`, `checkup.py`, `autostart.py` | Có (ADR-0065, 0066) |
| Chọn provider, ngân sách, riêng tư | `apps/paosd/router.py` | Có |
| Media Engine | `providers/local_*` | Có |
| Content Engine | `agents/*` | Một phần, gắn với video |
| Research, Knowledge | `plugins/paos_research`, `apps/paosd/*memory*`, `*knowledge*` | Một phần |
| Tổ chức, thương hiệu, phân quyền | `kernel/scope.py`, `apps/paosd/tenancy.py`, `records.py` | Có (ADR-0067) |
| AI Manager | `apps/paosd/ai_manager.py`, `production.py`, `agents/strategist` | Có (ADR-0068) |
| Kênh của chủ sở hữu | `apps/paosd/channels.py`, hồ sơ trong bảng `brands` | Có (ADR-0070) |
| Định dạng, bộ dựng, tiêu chí | `formats/`, `production/`, `agents/strategist/library.py` | Có (ADR-0070) |
| Bộ dựng chung theo kênh | `agents/present`, `providers/local_present`, `providers/clips.py` | Có (ADR-0071) |
| Bài học tiếng Nhật | `agents/lesson`, `providers/local_lesson` | Có (ADR-0069) |
| Đăng bài | `apps/paosd/publisher.py`, `social_auth.py`, `providers/social` | Có; YouTube đã đăng thật, Facebook và TikTok chưa nối (ADR-0072) |
| Số liệu, đánh giá | `apps/paosd/insights.py`, `evaluate.py` | Có, chờ bài thật (ADR-0073) |

## Quy tắc cho phần sắp xây

1. **Một cơ sở dữ liệu, một hàng đợi, một bộ lập lịch.** Không thêm Redis, PostgreSQL hay hàng đợi thứ hai khi chưa có số liệu cho thấy cần.
2. **Lập lịch chỉ tạo việc.** Mọi thứ nặng chạy qua `Runner`.
3. **Xóa luôn qua `Trash`, hành động nhạy cảm luôn qua `insert_audit`.**
4. **Lệnh dài trong provider chạy qua `media_common.run` hoặc `jobs.execute`**, để hủy được.
5. **Thiếu engine thì báo lỗi.** Provider `stub.*` chỉ chạy khi `PAOS_STUB_ONLY=1`.
6. **Dữ liệu khách luôn đi qua phạm vi** (`kernel/scope.py`). Đọc thương hiệu TRƯỚC khi gọi `store.write()`: hàm ghi chạy ở luồng khác. API mới phải vào `test_tenancy.py`.
7. **Đăng bài (Phase 6):** ghi khóa duy nhất trước khi gọi ra ngoài; mất kết nối thì hỏi lại nền tảng, không gửi lại; chỉ báo đã đăng khi đọc lại được bài.
