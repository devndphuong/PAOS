# Cài PAOS lên MacBook

Máy trắng, chỉ cần có mạng. Một lệnh cài hết: Python, ffmpeg, thư viện, giọng đọc, máy dịch, bộ vẽ tranh. Không cần mật khẩu quản trị, không cần cài gì trước.

## Cần gì

| | |
|---|---|
| Máy | MacBook chip Apple (M1 trở lên). Máy chip Intel không dùng được |
| Hệ điều hành | macOS 14 trở lên |
| Ổ đĩa | còn trống ít nhất 25 GB (bản nhẹ: 8 GB) |
| Mạng | tải khoảng 12 đến 20 GB |

Xem máy mình: menu  → *Giới thiệu về máy Mac này*. Dòng *Chip* phải ghi *Apple M…*.

## Bước 1. Mang tranh nhân vật sang (làm trên máy Windows)

Tranh 10 nhân vật là của riêng bạn nên **không nằm trong kho mã công khai**. Không có nó, PAOS vẫn chạy nhưng không làm được video nhân vật truyền thống.

Trên máy Windows, mở PowerShell trong thư mục PAOS rồi gõ:

```powershell
python -m apps.paosctl art pack
```

Tệp `PAOS-nhan-vat.zip` (khoảng 11 MB) hiện ở màn hình nền. Chép nó sang thư mục **Tải về** (Downloads) của MacBook bằng USB, Google Drive hay Zalo. Cắm sẵn USB có tệp này ở ngoài cùng cũng được.

## Bước 2. Cài bằng một lệnh (làm trên MacBook)

1. Nhấn `⌘ + phím cách`, gõ **Terminal**, nhấn Enter.
2. Dán dòng này rồi nhấn Enter:

```bash
curl -fsSL https://raw.githubusercontent.com/devndphuong/PAOS/main/install-mac.sh | bash
```

3. Máy hỏi *“Terminal” muốn truy cập thư mục Tải về*: bấm **Cho phép**, để nó tìm thấy gói tranh.
4. Chờ. Cứ để máy cắm sạc và đừng gập nắp. Xong thì PAOS tự mở trong trình duyệt.

Mạng đứt hay lỡ tắt máy thì dán lại đúng lệnh trên: phần đã có được bỏ qua.

**Bản nhẹ** (bỏ vẽ tranh nền và AI viết kịch bản; video dùng nền đơn giản):

```bash
curl -fsSL https://raw.githubusercontent.com/devndphuong/PAOS/main/install-mac.sh | bash -s -- --nhe
```

```mermaid
flowchart LR
  W[Máy Windows: gói tranh] --> D[Chép vào Tải về của Mac]
  D --> C[Dán một lệnh vào Terminal]
  C --> T[Tự cài công cụ, PAOS, giọng đọc, máy dịch, bộ vẽ]
  T --> K[Bảng kết quả từng phần] --> M[PAOS tự mở]
```

## Bước 3. Xem bảng kết quả

Cuối cùng có một bảng, mỗi phần một dấu ✓ hoặc ✗. Phần nào ✗ thì các phần khác vẫn chạy bình thường. Mở **cửa sổ Terminal mới** rồi gõ lệnh sau để làm tiếp phần thiếu:

```bash
paos setup
```

## Bước 4. Nối lại tài khoản

- **Kênh**: bản mới trống, tạo lại ở *Kênh của tôi*.
- **YouTube, Facebook, TikTok**: nối lại ở *Tài khoản & hàng đăng*. Khóa đăng nhập nằm trong kho mật khẩu của máy Windows, không chép sang được.
- **ChatGPT** (nếu dùng): đăng nhập lại.

Đừng chép nguyên cơ sở dữ liệu từ máy Windows sang rồi để cả hai máy cùng bật tự động đăng: hai máy không biết nhau, một bài có thể bị đăng hai lần.

## Dùng hằng ngày

| Muốn | Làm |
|---|---|
| Mở PAOS | Nhấn `⌘ + phím cách`, gõ **PAOS**, Enter. Hoặc gõ `paos` trong Terminal |
| Tắt | `paos stop` |
| Tắt hết, kể cả AI chạy ngầm | `paos killall` |
| Lên bản mới | `paos update` |
| Xem phần nào còn thiếu | `paos setup --xem` |
| Nhận tranh nhân vật sau | `paos art add ~/Downloads/PAOS-nhan-vat.zip` |
| Tự bật khi đăng nhập | `paos autostart on` |

## Mọi thứ nằm ở đâu

| Thư mục | Có gì |
|---|---|
| `~/PAOS/DB` | Kênh, kịch bản, video. **Đây là thứ cần sao lưu** |
| `~/PAOS/ai` | Mô hình, giọng đọc, tranh nhân vật |
| `~/.paos` | Chương trình. Xóa đi cài lại được |

## Trục trặc

| Thấy | Làm |
|---|---|
| `command not found: paos` | Mở cửa sổ Terminal mới |
| “Máy này dùng chip Intel” | Không cài được, vì thư viện dựng hình không còn bản cho Intel |
| “Cần macOS 14 trở lên” | *Cài đặt hệ thống → Cài đặt chung → Cập nhật phần mềm* |
| “Chưa thấy PAOS-nhan-vat.zip” | Chép tệp vào *Tải về*, gõ `paos setup`. Nếu lỡ bấm *Không cho phép*: *Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Tệp và Thư mục → Terminal*, bật *Tải về* |
| Một phần ✗ vì mạng | Gõ `paos setup` |
| PAOS không mở | Gõ `paos killall`, rồi `paos` |

## Gỡ bỏ

Lệnh này xóa chương trình, giữ nguyên `~/PAOS` (video và dữ liệu của bạn):

```bash
paos autostart off; paos killall; rm -rf ~/.paos ~/Applications/PAOS.app
```

## Khác gì so với máy Windows

- **Không có bộ mặc thử quần áo**: nó cần card NVIDIA.
- Máy dịch chạy bằng CPU; vẽ tranh và AI viết dùng chip đồ họa của Apple.
- RAM dưới 16 GB thì bộ cài chọn mô hình dịch và viết cỡ nhỏ, chất lượng kém hơn một bậc.
