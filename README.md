# KHANHNQ TECH TOOL

Bộ công cụ hỗ trợ kỹ thuật viên Windows: sao lưu/khôi phục dữ liệu, tối ưu, sửa lỗi hệ thống, cài phần mềm hàng loạt và bàn giao máy — tất cả trong một ứng dụng desktop Tkinter, giao diện tối kiểu GitHub Dark.

- **Phiên bản:** `v5.20.0-stable`
- **Nền tảng:** Windows 10 / 11 (64-bit), chạy với quyền Administrator
- **Ngôn ngữ:** Python 3.9+ — chỉ dùng thư viện chuẩn, không cần `pip install` để chạy
- **Giấy phép:** [MIT](LICENSE) — dùng lại, sửa đổi, phân phối tự do

---

## Tính năng

### DỮ LIỆU
| Tab | Nội dung |
|---|---|
| **Sao lưu** | Chọn dữ liệu cần backup (Desktop, Documents, Downloads, Pictures, `VGCA_Signer`, profile Chrome/Edge/Cốc Cốc, Fonts), chọn nơi lưu; backup & khôi phục **Driver**; sao lưu **WiFi profile** kèm mật khẩu |
| **Khôi phục** | Chọn thư mục backup → khôi phục về đích, có tùy chọn ghi đè/bỏ qua, xem trước nội dung |

### CÔNG CỤ
| Tab | Nội dung |
|---|---|
| **Cấu hình** | Bảo mật & tường lửa, quyền riêng tư (Privacy), Windows Update, danh tính máy; khóa mật khẩu mở tool, đổi mật khẩu Local User; thiết lập nhanh sau cài Windows, hiệu năng, thời gian ngủ/tắt màn hình, giao diện |
| **Tối ưu** | 33 hành động chia nhóm: Dọn dẹp, Hiệu năng, Privacy, Dịch vụ, Debloat, Mạng — mục đổi cài đặt có **hoàn tác về đúng giá trị cũ của máy** (mục dọn dẹp, gỡ app rác thì không) |
| **Sửa Windows** | Quy trình **"Tam Giác Vàng"**: `DISM /RestoreHealth` → `SFC /scannow` → `DISM /StartComponentCleanup`; sửa chữa **offline** bằng `install.wim/esd` (dùng cho WinPE); fix Windows Update (SoftwareDistribution/catroot2); dọn rác nhanh & sâu; reset Winsock/IP; công cụ mạng (ping, tracert, đổi DNS, chọn adapter) |
| **BSOD** | Phân tích dump & Event Log, **lịch sử lỗi 7/30/90 ngày** (màn hình xanh, tắt đột ngột, WHEA, ổ đĩa, ứng dụng), kiểm tra phần cứng, driver integrity, bảo vệ & khôi phục, Safe Mode & Boot, phân tích bằng AI (Google Gemini) |
| **Máy in** | Tiện ích Print Spooler, quản lý driver máy in, cài nhanh driver phổ biến, mở công cụ Windows |

### THÔNG TIN
| Tab | Nội dung |
|---|---|
| **Hệ thống** | Thông tin phần cứng/HĐH, lưu key Windows/Office, trạng thái **bảo mật** (TPM, Secure Boot, BitLocker, diệt virus, tường lửa — chỉ xem), xuất report, kiểm tra cập nhật từ GitHub Releases |

### CÀI ĐẶT
| Tab | Nội dung |
|---|---|
| **Phần mềm** | Danh mục phần mềm (winget/Ninite/tải trực tiếp), cài hàng loạt, cài thông minh, cập nhật tất cả, xem phần mềm đã cài |
| **Office** | Thiết lập Word chuẩn Việt Nam, bảo mật & hiệu năng, sửa lỗi & bảo trì, quản lý Add-ins, tiện ích Outlook/Excel; **dọn macro Office** (`.docm → .docx`, `.xlsm → .xlsx`) an toàn, không mở file bằng Word/Excel, kèm cách ly/hoàn tác và kiểm tra Defender khi AV báo virus |

### KHÁC
| Tab | Nội dung |
|---|---|
| **Checklist** | Checklist quy trình cài máy: trước / trong / sau khi cài Windows |
| **Bàn giao** | Tạo phiếu bàn giao máy: thông tin khách hàng, kỹ thuật viên, tóm tắt phiên làm việc, nơi lưu báo cáo; **điểm sức khoẻ /100** kèm lý do trừ, so sánh **trước/sau** khi sửa (bấm *📸 Chụp trước khi sửa* lúc nhận máy) |

---

### Dọn macro Office (tab Office)

Mục **🧼 Dọn macro Office (.docm → .docx)** trong tab Office, dùng engine của tool *Conver docx*:

| Việc | Chi tiết |
|---|---|
| Chuyển đổi | `.docm → .docx`, `.xlsm → .xlsx`; file `.docx/.xlsx` nghi nhiễm cũng được dọn lại (ghi ra `*_sach`) |
| Mặc định | Bỏ VBA (`vbaProject.bin`), `vbaData.xml`, callback Ribbon (`customUI`), macro Excel 4.0/XLM |
| **Dọn sâu** (checkbox) | Bỏ thêm OLE/ActiveX, DDE, external link, hyperlink, metadata, chữ ký số, comments, `customXml`… |
| Đầu ra | Để trống **Đích** → ghi cạnh file gốc; chọn Đích → giữ nguyên cấu trúc thư mục |
| An toàn | Chỉ đọc file như ZIP/OOXML, **không mở bằng Word/Excel/COM** nên macro không thể tự chạy; giới hạn giải nén 512 MB (chống ZIP bomb); từ chối ghi đè file gốc |

Chọn **File** (nhiều file) hoặc **Thư mục** (quét hàng loạt), bật/tắt *Dọn sâu* và *Ghi đè*, rồi **▶ Dọn ngay**. Nút **⏹ Hủy** dừng sau file đang xử lý; file đã xong vẫn giữ nguyên.

### Cách ly & dọn tại chỗ (có hoàn tác)

Mục **🗄 Cách ly & dọn tại chỗ** xử lý ngay trên thư mục gốc, có backup và nhật ký:

| Việc | Chi tiết |
|---|---|
| Quy trình | Dọn bản gốc ra file tạm → COPY bản gốc vào **Backup** → `os.replace` → chỉ xóa bản gốc sau khi file sạch đã nằm đúng chỗ |
| Kết quả | `.docm → .docx` (`.xlsm → .xlsx`) ngay tại vị trí cũ; file gốc giữ nguyên trong Backup theo cấu trúc ổ/đường dẫn |
| **Chạy thử** (mặc định bật) | Chỉ lập kế hoạch và báo số file, **không đụng** file nào |
| **Ghi đè đích đã có** | Chỉ cần khi đích tồn tại nhưng không nằm trong lần quét; bản cũ luôn được giữ trong Backup (`*.replaced`) trước khi thay |
| **Sao lưu cả file đã sạch** | Mặc định **tắt**: file `.docx/.xlsx` không có gì để dọn thì bỏ qua luôn (quét cả ổ nhanh hơn nhiều). Bật nếu muốn backup cả những file này |
| File không phải OOXML | `.doc/.xls` đổi đuôi, ZIP hỏng → báo **Bỏ qua** (không tính là lỗi), giữ nguyên file |
| Nhật ký | `<Backup>\.journal\quarantine-<pid>-<thời gian>.jsonl`, ghi từng bước copy/replace/done; nút **📂 Mở nhật ký** mở thẳng thư mục này |
| Khôi phục | Chọn file `.jsonl` → trả bản gốc về chỗ cũ. File đang có tại chỗ **không bị đè** (không bao giờ mất dữ liệu) |
| Hoàn tác toàn bộ | Bật **Gồm cả file đã dọn xong** để lấy lại cả những file đã chuyển thành công |

Mất điện/đóng app giữa chừng: bản gốc vẫn nằm trong Backup, chạy lại **↩ Khôi phục từ nhật ký** là xong. File `.docx` sạch vẫn được giữ lại sau khi hoàn tác — xóa tay nếu không cần.

### Khi phần mềm diệt virus báo virus (.docm)

File `.docm` nhiễm macro thật gần như chắc chắn bị Defender/AV phát hiện — đây là dấu hiệu **tool đang làm đúng việc**, không phải tool hỏng:

- Bản `.docx` đầu ra **không còn VBA**, nên AV không báo nữa. File bị báo là bản `.docm` **gốc**.
- AV có thể xóa ngay bản sao `.docm` vừa copy vào Backup (copy báo `OSError … Invalid argument`). Tool vẫn dọn xong file gốc, chỉ **không giữ được bản sao lưu** — số file này được cảnh báo riêng, **không** tính vào ô *Lỗi*.
- Nút **🛡 Kiểm tra Defender** xem trạng thái bảo vệ và danh sách mối đe dọa gần đây (tên + file bị bắt). **➕ Loại trừ Backup** / **➖ Bỏ loại trừ** thêm/bỏ thư mục Backup khỏi danh sách quét của Defender — chỉ dùng khi bạn tin thư mục đó và cần giữ bản gốc để hoàn tác.

## Chạy từ mã nguồn

Từ **thư mục gốc** của repo:

```bat
python run.py
```

hoặc nhấp đúp `START.bat`.

Cách khác (dùng entry point của package):

```bat
python -m khanh_tool.run
```

> Không chạy `run.py` khi đang đứng trong thư mục `khanh_tool/`.

Ứng dụng sẽ yêu cầu quyền Administrator vì nhiều thao tác dùng đến DISM, SFC, registry và service.

## Build file EXE

Chạy `khanh_tool\BUILD.bat` (script tự `cd` vào đúng thư mục), hoặc thủ công:

```bat
cd khanh_tool
python -m pip install pyinstaller
python -m PyInstaller --workpath build_temp --distpath dist --noconfirm --clean build.spec
```

- Kết quả: `khanh_tool\dist\KHANHNQ_TECH_TOOL\KHANHNQ_TECH_TOOL.exe` (onedir, ẩn console, manifest UAC admin).
- **Phân phối cả thư mục** `dist\KHANHNQ_TECH_TOOL\`, không chỉ file `.exe`.
- Khi thêm module Python mới, cập nhật `hiddenimports` trong `khanh_tool/build.spec`.

## Tự cập nhật

Ở góc trên bên trái cửa sổ có nút trạng thái phiên bản (ví dụ `Đang mới nhất (v5.17.3-stable)` hoặc `⬆ Có bản mới: v5.18.0`). Tool tự kiểm tra GitHub Releases lúc khởi động (8 giây timeout, chạy nền, không chặn UI).

Bấm vào nút đó:

1. **Có bản mới + chạy từ EXE** → hỏi xác nhận → tải zip bản mới (có thanh tiến trình %) → giải nén → tool tự đóng → PowerShell tách rời chờ file `.exe` hết bị khóa, sao lưu bản cũ, ghi đè file trong thư mục cài đặt → tự mở lại. Lỗi giữa chừng thì tự trả lại bản cũ.
   Cấu hình (`%APPDATA%\KhanhTool\config.json`) và dữ liệu người dùng **không bị ảnh hưởng**.
2. **Có bản mới + chạy từ mã nguồn** → thông báo dùng `git pull`.
3. **Đang mới nhất** → hỏi có mở trang releases không.
4. **Release không kèm `.zip`** → mở trang tải trên GitHub.

Chi tiết kỹ thuật (dùng khi debug): log của bộ cài tại `%TEMP%\KhanhToolUpdate\update.log`; gói tải về nằm trong `%TEMP%\KhanhToolUpdate\`.

Chỉ tải từ host thuộc GitHub (`github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`), giải nén có kiểm tra chống ghi đè ngoài thư mục đích, bắt buộc gói phải chứa `KHANHNQ_TECH_TOOL.exe`, và so khớp mã SHA-256 do GitHub công bố (nếu lấy được).

## Release tự động

Workflow `.github/workflows/release.yml` sẽ kiểm tra tag khớp `APP_VERSION`, chạy test, build trên `windows-latest` và tạo GitHub Release kèm file zip khi push tag:

```bat
git tag v5.17.3
git push origin v5.17.3
```

Cũng có thể chạy tay từ tab **Actions** (`workflow_dispatch`) để lấy artifact.

---

## Cấu trúc dự án

```
run.py                      # entrypoint gốc → khanh_tool.run.main()
START.bat                   # chạy nhanh trên Windows
khanh_tool/
├── run.py                  # khởi tạo Tk + TechTool
├── build.spec              # cấu hình PyInstaller (onedir, UAC admin)
├── BUILD.bat               # script build EXE
├── core/                   # hạ tầng dùng chung
│   ├── command_runner.py   # biên subprocess (runner.cmd/ps/net, CREATE_NO_WINDOW)
│   ├── config.py           # lưu cấu hình JSON nguyên tử
│   ├── constants.py        # hằng số, màu, checklist, DNS preset
│   ├── logger.py           # ghi log hệ thống
│   ├── models.py           # OptAction/CmdAction/PsAction, session log
│   ├── optimize_catalog.py # 36 hành động tối ưu + undo
│   ├── system.py           # kiểm tra admin, WinPE, ổ hệ thống
│   ├── task_queue.py       # hàng đợi tác vụ nền (chống spam click)
│   └── updater.py          # kiểm tra bản mới qua GitHub Releases API
├── services/               # wrapper nghiệp vụ: network / system / user
├── features/               # các mixin ghép vào TechTool (mỗi tab một file)
│   ├── backup.py, restore.py, optimize.py, repair.py, bsod.py
│   ├── install.py, software_catalog.py, office.py, printer.py
│   ├── sysinfo.py, checklist.py, handover.py, config.py
│   ├── docx_convert.py     # UI cách ly/dọn macro Office trong tab Office
│   ├── docx/               # engine "Conver docx" (engine.py + deep_clean.py)
│   └── network/ (dns, ping, scan, traceroute), windows/ (registry, service, startup)
├── ui/
│   ├── app.py              # lớp TechTool + sidebar + điều hướng
│   ├── tabs/
│   └── widgets_lib/        # factory widget, LogWidget thread-safe
└── plugins/                # plugin tự phát hiện khi khởi động
```

### Viết plugin

Tạo file `.py` trong `khanh_tool/plugins/` kế thừa `BaseFeature` — loader tự quét thư mục (bỏ qua file bắt đầu bằng `_` và `__init__.py`). Xem mẫu `example_ping_sweep.py`.

---

## Dữ liệu & log

| Mục | Đường dẫn |
|---|---|
| Cấu hình | `%APPDATA%\KhanhTool\config.json` |
| Log ứng dụng | `system_repair.log` (thư mục gốc dự án) |

Cả hai đều nằm trong `.gitignore`.

---

## Lưu ý an toàn

Công cụ này chạy lệnh hệ thống với quyền Administrator (DISM, SFC, registry, service, xóa file). Hãy:

- Tạo **System Restore Point** trước khi dùng các tab Tối ưu / Sửa Windows / Cấu hình.
- Sao lưu dữ liệu người dùng trước khi format hoặc cài lại Windows.
- Đọc kỹ hộp thoại xác nhận trước khi chạy hành động không thể hoàn tác.

## Giấy phép

Phát hành theo giấy phép **MIT** — xem [LICENSE](LICENSE).

Bạn được tự do sử dụng, sao chép, sửa đổi, gộp, xuất bản, phân phối, cấp phép lại và/hoặc bán phần mềm này, kể cả trong sản phẩm thương mại. Điều kiện duy nhất: giữ nguyên dòng bản quyền và giấy phép trong mọi bản sao hoặc phần quan trọng của phần mềm.

Phần mềm được cung cấp **"nguyên trạng"**, không kèm bảo hành dưới bất kỳ hình thức nào. Tác giả không chịu trách nhiệm cho bất kỳ thiệt hại nào phát sinh từ việc sử dụng — hãy cân nhắc vì công cụ này chạy lệnh hệ thống với quyền Administrator trên máy người dùng.
