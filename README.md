# VAT Search Bot

Bot tra số VAT của công ty UK và Đức trên vat-search, đọc danh sách từ Google Sheet (hoặc Excel) và ghi kết quả lại vào đúng dòng đó. Chạy trên Windows.

Repo chỉ có code, kèm key giải captcha dùng chung điền sẵn trong `.env.example`. Mật khẩu, ID trang tính và các key khác nằm trong file `.env` mà mỗi máy tự tạo.

## Cài đặt

Cần Windows, Google Chrome, Python 3.13 và Git. Mở PowerShell trong thư mục repo:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Điền `.env` theo chú thích trong file. Đặt file JSON của Google service account vào thư mục gốc với tên `google-sheets-key.json`, rồi chia sẻ Google Sheet (quyền Editor) cho email của service account đó.

Kiểm tra cài đặt, không mở Chrome và không tốn captcha:

```powershell
.\.venv\Scripts\python.exe src\main.py --tabs "Tab1" --rows 2-30 --list-pending
```

## Chạy bằng Claude Code

Mở thư mục repo bằng Claude Code rồi ra lệnh, ví dụ: "vào tab Tab1, chạy dòng 2-30". Claude đọc `CLAUDE.md` để biết cách chạy.

## Chạy tay

| Việc | Lệnh |
|---|---|
| Giao diện | `.\.venv\Scripts\python.exe src\main_gui.py` |
| VAT UK, chạy nền, 3 luồng | `powershell -NoProfile -ExecutionPolicy Bypass -File .\run_vat.ps1 -Tab "Tab1" -Rows 2-31 -Country gb -Split 10` |
| VAT Đức, tab có cột A là khối thông tin GmbH | `.\.venv\Scripts\python.exe vat_de_search.py 2-10 --write` |
| Đóng gói .exe | `build.bat` |

Bố cục cột mặc định: G = tên công ty, I = địa chỉ (mã bưu chính nằm sau dấu phẩy cuối), J = VAT. Tab có bố cục khác PHẢI khai `TAB_LAYOUTS` trong `.env` trước khi chạy, nếu không bot sẽ đọc và ghi nhầm cột.

File Excel (`--excel`): A = tên công ty, C = địa chỉ, D = VAT.
