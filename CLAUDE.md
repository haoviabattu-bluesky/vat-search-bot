# VAT Search Bot: hướng dẫn cho Claude

Trả lời người dùng bằng tiếng Việt. Cài đặt lần đầu: xem `README.md`.

## Quy tắc bắt buộc

- KHÔNG xoá dòng, cột hay dữ liệu trong Google Sheet. Bot chỉ ghi đúng 1 ô VAT đang trống của 1 dòng.
- KHÔNG đưa key, mật khẩu, email, domain, ID trang tính, tên công ty hay số VAT thật vào code, chú thích, tài liệu hoặc commit. Giá trị riêng chỉ nằm trong `.env`. Ngoại lệ duy nhất: `CAPSOLVER_KEY` và `ACHICAPTCHA_KEY` trong `.env.example` là key dùng chung, chủ repo đã cho phép.
- `.gitignore` là danh sách trắng. Trước mỗi lần push, xem `git ls-files` và `git diff --cached`. Không dùng `git add -f`.
- KHÔNG kill Chrome theo tên chung. Bot chỉ dùng và chỉ được đóng Chrome có profile `.runtime/bot-profile*` của chính repo này.
- Luôn chạy bằng `.venv\Scripts\python.exe`, đặt `PYTHONIOENCODING=utf-8`.

## Người dùng nói gì thì chạy gì

"Vào tab X, chạy dòng A-B": A-B là số dòng thật trên sheet.

1. Xem dòng chờ: `.venv\Scripts\python.exe src\main.py --tabs "X" --rows A-B --list-pending`
2. Chạy: `powershell -NoProfile -ExecutionPolicy Bypass -File .\run_vat.ps1 -Tab "X" -Rows A-B -Country gb -Split N`, với N khoảng số dòng / 3 để có 3 luồng (tối đa 3). `-Country de` cho Đức. Lệnh in ra PID và file log trong `logs\`.
3. Xong thì đọc lại sheet, đối chiếu TÊN công ty với VAT trong log, không chỉ đếm ô đã điền.
4. Báo riêng từng nhóm: có VAT, `NO_VAT` (công ty không có số), `INACTIVE`, `NO_RESULT` / lỗi.

"Tìm VAT DE từ dòng A-B": `.venv\Scripts\python.exe vat_de_search.py A-B --write`. Đọc cột A của tab `DE_TAB`, ghi cột B. Thêm `--check` (bỏ `--write`) để soát lại dòng đã có.

## Điều cần biết

- Tab lạ: xem header trước. Nếu không phải G=tên, I=địa chỉ, J=VAT thì phải khai `TAB_LAYOUTS` trong `.env` trước khi chạy, nếu không sẽ ghi nhầm cột.
- Dòng không ra VAT được cố ý để trống để lần sau tra lại. Đừng ghi "ERROR" vào sheet.
- Số VAT hiện nhạt trên trang là đã inactive, không ghi.
- 1 email tra được 3 dòng. Mỗi lượt đăng ký tốn 1 lần giải captcha.
- "captcha was not solved" hàng loạt thường là IP bị chặn: kiểm tra `PROXYXOAY_KEY` còn hạn. Bot tự đổi IP; không có proxy thì tự chờ 20 phút rồi thử lại.
- 1 key proxy = 1 IP dùng chung cho mọi luồng, nên thêm luồng quá 3 không nhanh hơn.
- Đăng ký quay về `/signup` mà không báo lỗi: `MAIL_DOMAIN` thiếu MX record.
- Không thấy mail: bot đã tìm cả Inbox và Spam. Kiểm tra forward của domain. Sau 6 lượt liên tiếp không có mail, bot tự dừng.
- Sheet có thể bị người khác chèn dòng khi bot chạy: `write_vat` dò lại theo tên trước khi ghi.

## Cấu trúc

- `src/main.py` CLI, `src/main_gui.py` giao diện
- `src/bot/settings.py` đọc `.env`; `worker.py` vòng chạy chính; `zones.py` đa luồng; `vat_search.py` thao tác trang; `sheets_store.py` / `excel_store.py` nguồn dữ liệu; `domain_mail.py` đọc mail; `proxy_xoay.py` đổi IP
- `vat_de.py`, `vat_de_search.py` luồng riêng cho VAT Đức
