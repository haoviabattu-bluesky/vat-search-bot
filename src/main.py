"""VAT-Search batch bot — CLI mode.

Google Sheet (mặc định — đọc G/I, ghi J):
    python src/main.py --domain example.com --tabs Tab1,Tab2
    python src/main.py --domain example.com --tabs Tab1 --max-rows 10
    python src/main.py --domain example.com --tabs Tab1 --row 77

File Excel (chế độ cũ):
    python src/main.py --domain example.com --excel vatsearch.xlsx
"""
import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from bot.chrome_driver import build_driver, ProfileBusyError  # noqa: E402
from bot import settings  # noqa: E402
from bot.domain_mail import DomainMail  # noqa: E402
from bot.excel_store import ExcelStore  # noqa: E402
from bot.sheets_store import SheetsStore  # noqa: E402
from bot.vat_search import VatSearch  # noqa: E402
from bot.worker import BotWorker  # noqa: E402
from bot.zones import ZoneRunner  # noqa: E402
from utils.address_parser import extract_zipcode  # noqa: E402
from utils.logger import get_logger  # noqa: E402


XLSX = Path(__file__).resolve().parents[1] / "vatsearch.xlsx"


def _load_credentials() -> tuple[str, str]:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    me = os.getenv("MASTER_EMAIL", "").strip()
    mp = os.getenv("MASTER_APP_PASSWORD", "").strip()
    if not (me and mp):
        raise RuntimeError("Thiếu MASTER_EMAIL / MASTER_APP_PASSWORD trong .env")
    return me, mp


def parse_row_range(spec):
    """"58-87" -> (58, 87);  "58" -> (58, 58);  "58-" -> (58, None);  None -> None."""
    if not spec:
        return None
    txt = str(spec).strip().replace(" ", "")
    if "-" not in txt:
        n = int(txt)
        return (n, n)
    a, _, b = txt.partition("-")
    start = int(a) if a else 2
    end = int(b) if b else None
    if end is not None and end < start:
        raise SystemExit(f"--rows {spec}: dòng cuối nhỏ hơn dòng đầu")
    return (start, end)


def build_stores(args) -> list:
    """--excel → ExcelStore; mặc định → SheetsStore cho từng tab."""
    if args.excel:
        return [ExcelStore(Path(args.excel))]
    tabs = [t.strip() for t in (args.tabs or "").split(",") if t.strip()]
    if not tabs:
        raise RuntimeError("Thiếu --tabs (vd: --tabs Tab1,Tab2)")
    return [SheetsStore(args.sheet_id, t) for t in tabs]


def run_one(store, row_idx: int, domain: str, country: str = "gb") -> None:
    """PROBE 1 dòng — không ghi gì nếu tra hụt."""
    log = get_logger(log_file="vatbot.log")
    me, mp = _load_credentials()
    row = store.get_row(row_idx)
    if not row.ltd:
        log.error(f"[{store.label}] Row {row_idx}: trống cột LTD NAME, bỏ qua")
        return
    country = (country or "gb").lower()
    zipcode = extract_zipcode(row.address)
    log.info(f"=== [{store.label}] Row {row_idx}: '{row.ltd}' | zip='{zipcode}' | "
             f"domain={domain} | country={country.upper()} ===")

    try:
        driver = build_driver()
    except ProfileBusyError as e:
        log.error(str(e))
        sys.exit(1)

    t0 = time.time()
    try:
        mail = DomainMail(domain, me, mp)
        email_addr = mail.get_fresh_email()
        log.info(f"Generated email: {email_addr}")

        vs = VatSearch(driver)
        vs.signup(email_addr)
        log.info("Signup form submitted")

        otl = mail.wait_for_link(timeout=240)
        log.info(f"OTL link: {otl}")

        vs.open_login_link(otl)
        log.info("Logged in")

        vs.select_country(country)
        vs.search(row.ltd, zipcode)
        vat = vs.extract_vat_for(row.ltd, country)

        if vat:
            store.write_vat(row_idx, vat, ltd=row.ltd)
            store.save()
            log.info(f"Row {row_idx} → VAT={vat}  ({time.time()-t0:.1f}s)")
        else:
            # Không ghi gì — để ô trống cho lần chạy sau tra lại
            log.warning(f"Row {row_idx} → không tìm thấy VAT (giữ ô trống)")

    except Exception as e:
        log.exception(f"Row {row_idx} fail: {e}")
    finally:
        time.sleep(2)
        try:
            driver.quit()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default=settings.MAIL_DOMAIN,
                    help="Mail domain forward về Gmail master (mặc định MAIL_DOMAIN trong .env)")
    ap.add_argument("--sheet-id", default=settings.SHEET_ID,
                    help="Google Spreadsheet ID hoặc URL (mặc định SHEET_ID trong .env)")
    ap.add_argument("--tabs", default=settings.SHEET_TABS,
                    help="Tên tab, nhiều tab cách nhau dấu phẩy (vd: Tab1,Tab2)")
    ap.add_argument("--excel", default=None,
                    help="Dùng file .xlsx thay cho Google Sheet (chế độ cũ)")
    ap.add_argument("--country", choices=["gb", "de"], default="gb",
                    help="Quốc gia tra cứu VAT: gb (UK) hoặc de (Germany). Mặc định gb.")
    ap.add_argument("--row", type=int, help="Chạy 1 dòng cụ thể (PROBE mode)")
    ap.add_argument("--max-rows", type=int, default=None, help="Giới hạn số dòng batch")
    ap.add_argument("--rows", default=None,
                    help="Khoảng dòng trên sheet, vd 58-87 (áp cho mọi tab được chọn)")
    ap.add_argument("--proxy-key", default=None,
                    help="Key proxy xoay proxyip.vn (mặc định PROXYXOAY_KEY trong .env)")
    ap.add_argument("--no-proxy", action="store_true", help="Đi thẳng, không dùng proxy")
    ap.add_argument("--rotate-every", type=int, default=None,
                    help="Đổi IP sau mỗi N lượt signup (mặc định 3)")
    ap.add_argument("--split", type=int, default=0,
                    help="Chạy đa luồng: mỗi vùng N dòng = 1 Chrome riêng (vd 100). 0 = 1 luồng")
    ap.add_argument("--list-pending", action="store_true",
                    help="Chỉ liệt kê dòng chờ tra, không mở Chrome")
    args = ap.parse_args()

    if not args.excel and not args.sheet_id:
        raise SystemExit("Thiếu SHEET_ID trong .env (hoặc truyền --sheet-id)")
    if not args.domain and not args.list_pending:
        raise SystemExit("Thiếu MAIL_DOMAIN trong .env (hoặc truyền --domain)")

    row_range = parse_row_range(args.rows)
    stores = build_stores(args)

    if args.list_pending:
        start, end = row_range if row_range else (2, None)
        for st in stores:
            rows = list(st.iter_pending(start, end))
            print(f"[{st.label}] {len(rows)} dòng chờ: "
                  f"{[r.idx for r in rows][:20]}{' ...' if len(rows) > 20 else ''}")
        return

    if args.row:
        if len(stores) != 1:
            raise SystemExit("--row chỉ dùng với ĐÚNG 1 tab/file")
        run_one(stores[0], args.row, args.domain, args.country)
    elif args.split:
        if args.excel or args.max_rows:
            raise SystemExit("--split chỉ dùng với Google Sheet và không kèm --max-rows")
        ZoneRunner(lambda: build_stores(args), args.split, domain=args.domain,
                   country=args.country, row_range=row_range,
                   proxy_key="" if args.no_proxy else args.proxy_key,
                   rotate_every=args.rotate_every).run()
    else:
        worker = BotWorker(stores, domain=args.domain, country=args.country,
                           row_range=row_range,
                           proxy_key="" if args.no_proxy else args.proxy_key,
                           rotate_every=args.rotate_every)
        try:
            worker.run(max_rows=args.max_rows)
        except KeyboardInterrupt:
            worker.stop()


if __name__ == "__main__":
    main()
