"""Orchestrator: 1 Chrome bot, mỗi mail = 3 search, retry 1x, checkpoint mỗi row.

Nguồn dữ liệu là 1 hoặc NHIỀU store (ExcelStore / SheetsStore) — cùng interface
get_row / iter_pending / write_vat / save. Nhiều tab Google Sheet = nhiều store,
chạy tuần tự trong CÙNG 1 phiên Chrome (không tốn công mở lại browser).

Mail provider = DomainMail (forward Namecheap → Gmail master qua IMAP).

Dòng lỗi (không ra VAT / captcha / mail timeout) KHÔNG ghi gì vào cột VAT —
chỉ báo log. Ô trống nên lần chạy sau tự động tra lại dòng đó.
"""
import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from dotenv import load_dotenv

from .chrome_driver import build_driver, clear_site_data
from .domain_mail import DomainMail
from .proxy_xoay import ProxyXoay
from .excel_store import ExcelStore, Row
from .vat_search import NoVatRegistered, VatInactive, VatSearch
from utils.address_parser import extract_zipcode
from utils.logger import get_logger


SEARCHES_PER_EMAIL = 3
# vat-search chặn IP sau vài lượt signup liên tiếp ("captcha was not solved" dù
# CapSolver OK). Có proxy xoay → đổi IP chủ động mỗi N signup + đổi ngay khi bị chặn.
# Không proxy → chờ BLOCK_WAIT_NO_PROXY giây rồi thử lại (1/11: hết chặn sau ~17').
MAX_BLOCK_ROUNDS = 10
BLOCK_WAIT_NO_PROXY = 20 * 60
# N lượt signup LIÊN TIẾP không nhận được mail = đường mail hỏng → dừng và báo, vì đổi IP không chữa được.
MAX_MAIL_MISS = 6


def _user_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


class BotWorker:
    def __init__(
        self,
        stores,
        domain: str,
        on_progress: Optional[Callable[[str, Row, str], None]] = None,
        country: str = "gb",
        row_range: Optional[tuple] = None,
        proxy_key: Optional[str] = None,
        rotate_every: Optional[int] = None,
        proxy: Optional[ProxyXoay] = None,
        profile_name: str = "bot-profile",
    ):
        """stores: 1 store, list store, hoặc đường dẫn .xlsx (tương thích bản cũ).

        row_range: (đầu, cuối) giới hạn dòng, tính theo SỐ DÒNG TRÊN SHEET và áp
        cho mọi tab được chọn. None = quét toàn bộ.
        proxy: ProxyXoay DÙNG CHUNG khi chạy nhiều luồng (ưu tiên hơn proxy_key).
        profile_name: thư mục profile Chrome trong .runtime, mỗi luồng 1 tên.
        """
        if isinstance(stores, (str, Path)):
            stores = [ExcelStore(Path(stores))]
        elif not isinstance(stores, (list, tuple)):
            stores = [stores]
        self.stores = list(stores)
        if not self.stores:
            raise RuntimeError("Chưa chọn nguồn dữ liệu (sheet/file) nào")
        self.domain = (domain or "").strip()
        self.country = (country or "gb").strip().lower()
        self.row_range = tuple(row_range) if row_range else None
        self.on_progress = on_progress
        self.log = get_logger(log_file="vatbot.log")
        self.driver = None
        self._stop = False
        self.ip_blocked = False

        load_dotenv(_user_root() / ".env")
        self.master_email = os.getenv("MASTER_EMAIL", "").strip()
        self.master_pass = os.getenv("MASTER_APP_PASSWORD", "").strip()

        # proxy_key: None → lấy PROXYXOAY_KEY trong .env; "" → tắt proxy.
        key = os.getenv("PROXYXOAY_KEY", "") if proxy_key is None else proxy_key
        self.proxy = proxy or (ProxyXoay(key) if key.strip() else None)
        self.profile_name = profile_name
        self.rotate_every = rotate_every or int(os.getenv("PROXY_ROTATE_EVERY", "").strip() or 3)
        self._gen = 0             # đời IP mà Chrome hiện tại được mở với
        self._holding = False     # đang giữ proxy.acquire()
        self._mail_miss = 0

    def _hold_ip(self) -> None:
        """Giữ IP cho tới _free_ip(); IP đã bị luồng khác đổi thì mở lại Chrome."""
        if not self.proxy:
            return
        gen = self.proxy.acquire()
        self._holding = True
        if gen != self._gen:
            self._start_driver()

    def _free_ip(self) -> None:
        if self._holding:
            self._holding = False
            self.proxy.release()

    def stop(self) -> None:
        self._stop = True

    def collect_pending(self, max_rows: Optional[int] = None) -> list:
        """Trả list (store, Row) của mọi nguồn, theo đúng thứ tự store."""
        start, end = self.row_range if self.row_range else (2, None)
        scope = f" trong dòng {start}-{end}" if self.row_range else ""
        pending = []
        for st in self.stores:
            rows = list(st.iter_pending(start, end))
            self.log.info(f"[{st.label}] {len(rows)} dòng chờ tra VAT{scope}")
            pending.extend((st, r) for r in rows)
        if max_rows:
            pending = pending[:max_rows]
        return pending

    def run(self, max_rows: Optional[int] = None) -> dict:
        if not self.domain:
            raise RuntimeError("Chưa nhập Mail Domain")
        if not (self.master_email and self.master_pass):
            raise RuntimeError(
                "Thiếu MASTER_EMAIL/MASTER_APP_PASSWORD trong .env. "
                "Tạo file .env cạnh exe theo mẫu .env.example."
            )

        if not (os.getenv("CAPSOLVER_KEY", "").strip() or os.getenv("ACHICAPTCHA_KEY", "").strip()):
            raise RuntimeError("Thiếu CAPSOLVER_KEY trong .env")

        pending = self.collect_pending(max_rows)
        total = len(pending)
        if total == 0:
            self.log.info("Không còn dòng nào pending — tất cả đã có VAT.")
            return {"total": 0, "ok": 0, "err": 0}

        srcs = ", ".join(st.label for st in self.stores)
        self.log.info(
            f"Bắt đầu xử lý {total} dòng (3 row / email, nguồn={srcs}, "
            f"domain={self.domain}, country={self.country.upper()})"
        )
        ok = err = 0
        try:
            if self.proxy:
                try:
                    self.proxy.rotate_from(0)
                except Exception as e:
                    self.log.error(f"[proxy] lấy proxy lỗi ({e}) — CHẠY KHÔNG PROXY")
                    self.proxy = None
            self._start_driver()
            for i in range(0, total, SEARCHES_PER_EMAIL):
                if self._stop:
                    self.log.warning("Stop được yêu cầu — dừng vòng lặp.")
                    break
                batch = pending[i:i + SEARCHES_PER_EMAIL]
                results = self._process_batch(batch)
                for r in results:
                    if r.startswith("ERROR"):
                        err += 1
                    else:
                        ok += 1
        finally:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    pass

        self.log.info(f"Done. OK={ok} ERR={err} TOTAL={total}"
                      + (" (có lúc bị chặn IP, đã tự xử lý)" if self.ip_blocked else ""))
        return {"total": total, "ok": ok, "err": err, "ip_blocked": self.ip_blocked}

    def _start_driver(self) -> None:
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None
        if self.proxy:
            self._gen = self.proxy.gen
        self.driver = build_driver(proxy=self.proxy.proxy if self.proxy else None,
                                   profile_name=self.profile_name)

    def _switch_ip(self, reason: str) -> None:
        """Có proxy: xoay IP + mở lại Chrome. Không proxy: chờ cho site gỡ chặn."""
        if self.proxy:
            self.log.info(f"[proxy] đổi IP ({reason})")
            for i in range(3):
                try:
                    self.proxy.rotate_from(self._gen)
                    self._start_driver()
                    return
                except Exception as e:
                    self.log.warning(f"[proxy] đổi IP lỗi lần {i + 1}: {e}")
                    time.sleep(30)
            self.log.error("[proxy] không đổi được IP — chuyển sang chờ như không proxy")
        self.log.warning(f"[batch] {reason} — không có proxy, chờ "
                         f"{BLOCK_WAIT_NO_PROXY // 60} phút rồi thử lại")
        end = time.time() + BLOCK_WAIT_NO_PROXY
        while time.time() < end and not self._stop:
            time.sleep(5)

    def _reset_chrome_state(self) -> None:
        """Xóa cookies/storage + đóng tab phụ, chỉ giữ 1 tab về about:blank."""
        try:
            clear_site_data(self.driver)
            handles = list(self.driver.window_handles)
            for h in handles[1:]:
                try:
                    self.driver.switch_to.window(h)
                    self.driver.close()
                except Exception:
                    pass
            self.driver.switch_to.window(self.driver.window_handles[0])
            self.driver.get("about:blank")
            time.sleep(0.5)
        except Exception:
            pass

    def _process_batch(self, batch: list) -> list:
        try:
            return self._do_batch(batch)
        finally:
            self._free_ip()

    def _do_batch(self, batch: list) -> list:
        """Đăng ký 1 email, login, search batch (≤3 row).

        Captcha sai (= IP bị chặn) → đổi IP / chờ rồi thử lại, tối đa MAX_BLOCK_ROUNDS.
        Lỗi khác (mail timeout...) → thử email mới 1 lần.

        batch: list[(store, Row)]
        """
        results: list = []
        vs: Optional[VatSearch] = None
        last_err: Optional[Exception] = None

        if self.proxy and self._gen == self.proxy.gen and (
                self.proxy.signups >= self.rotate_every
                or time.time() > self.proxy.expires_at - 90):
            self._switch_ip(f"đã {self.proxy.signups} signup / IP sắp hết hạn")

        attempt = other_fail = blocked = 0
        while not self._stop:
            attempt += 1
            try:
                self._hold_ip()
                self._reset_chrome_state()
                mail = DomainMail(self.domain, self.master_email, self.master_pass)
                vs = VatSearch(self.driver)
                email_addr = mail.get_fresh_email()
                self.log.info(f"[batch attempt {attempt}] generated email={email_addr}")
                if self.proxy:
                    self.proxy.signups += 1
                # Bị chặn IP thì 4 lần solve cũng sai hết → 2 lần là đủ biết, đỡ đốt CapSolver.
                vs.signup(email_addr, max_captcha_retry=2)
                self.log.info(f"[batch attempt {attempt}] signup submitted")
                try:
                    otl = mail.wait_for_link(timeout=240)
                except TimeoutError:
                    self._mail_miss += 1
                    raise
                self._mail_miss = 0
                self.log.info(f"[batch attempt {attempt}] otl={otl}")
                vs.open_login_link(otl)
                self.log.info(f"[batch attempt {attempt}] logged in")
                last_err = None
                break
            except Exception as e:
                last_err = e
                self._free_ip()  # nhả trước khi đổi IP, không thì tự khoá chính mình
                self.log.warning(f"[batch attempt {attempt}] fail: {e}")
                if self._mail_miss >= MAX_MAIL_MISS:
                    self.log.error(f"DỪNG: {self._mail_miss} lượt signup liên tiếp không có mail "
                                   f"về — kiểm tra forward @{self.domain}")
                    self._stop = True
                    break
                if "captcha_wrong" in str(e):
                    blocked += 1
                    if blocked > MAX_BLOCK_ROUNDS:
                        break
                    self.ip_blocked = True
                    self._switch_ip(f"captcha sai = IP bị chặn (lần {blocked})")
                    continue
                other_fail += 1
                if other_fail >= 3:
                    break
                self.log.info("[batch] sẽ thử lại với email mới...")
                if self.proxy:  # IP proxy chậm/chết (timeout load form) → đổi IP luôn
                    self._switch_ip(f"lỗi {e.__class__.__name__}")
                else:
                    time.sleep(5)

        if last_err:
            for store, row in batch:
                e = f"ERROR: SIGNUP_{last_err.__class__.__name__}"
                self._report(store, row, e)
                results.append(e)
            return results

        for store, row in batch:
            if self._stop:
                break
            assert vs is not None
            results.append(self._process_row(store, row, vs))
        return results

    def _process_row(self, store, row: Row, vs: VatSearch) -> str:
        zipcode = extract_zipcode(row.address)
        self.log.info(f"[{store.label}] Row {row.idx}: {row.ltd!r} | zip={zipcode!r}")
        last_err = ""
        for attempt in (1, 2):
            try:
                vs.select_country(self.country)
                vs.search(row.ltd, zipcode)
                vat = vs.extract_vat_for(row.ltd, self.country)
                if vat:
                    self._save_row(store, row, vat)
                    self.log.info(f"[{store.label}] Row {row.idx} → {vat}")
                    return vat
                last_err = "NO_RESULT"
            except VatInactive as e:
                last_err = f"INACTIVE ({e})"
                break  # có số nhưng đã inactive → không ghi, tra lại cũng vậy
            except NoVatRegistered:
                last_err = "NO_VAT (công ty chưa có số VAT)"
                break  # câu trả lời dứt khoát, tra lại chỉ tốn lượt
            except Exception as e:
                last_err = e.__class__.__name__
                self.log.warning(
                    f"[{store.label}] Row {row.idx} attempt {attempt} fail: {e}")
            if attempt == 1:
                self.log.info(f"[{store.label}] Row {row.idx} retrying ({last_err})...")
                time.sleep(2)
        err = f"ERROR: {last_err}"
        # KHÔNG ghi lỗi vào ô VAT — để trống cho lần chạy sau tra lại.
        self.log.error(f"[{store.label}] Row {row.idx} → {err} (giữ ô VAT trống)")
        self._report(store, row, err)
        return err

    def _save_row(self, store, row: Row, value: str) -> None:
        real = store.write_vat(row.idx, value, ltd=row.ltd)
        if real not in (None, row.idx):
            self.log.warning(f"[{store.label}] sheet bị chèn/xoá dòng: {row.ltd!r} "
                             f"từ dòng {row.idx} → ghi vào dòng {real}")
        store.save()
        self._report(store, row, value)

    def _report(self, store, row: Row, value: str) -> None:
        if self.on_progress:
            try:
                self.on_progress(store.label, row, value)
            except Exception:
                pass
