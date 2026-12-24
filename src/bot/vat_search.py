import re
import time
from typing import Optional

from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .captcha_api import AchiCaptchaApi
from .capsolver_api import CapSolverApi


SIGNUP_URL = "https://vat-search.eu/signup"
SITEKEY = "6LcI-JwsAAAAAD_vQoj-nwUVJt_q5EIRDhV9pFCV"  # vat-search.eu enterprise V2 checkbox
ACHI_OK_RE = re.compile(r"solved\s+with\s+AchiCaptcha", re.I)

# VAT format khác nhau theo quốc gia:
#   UK (GB): GB + 9 chữ số (đôi khi có nhóm cách)
#   DE     : DE + 9 chữ số (USt-IdNr)
# Chỉ cho phép khoảng trắng CÙNG DÒNG ([ \t]) giữa các nhóm số: \s* cũ ăn qua xuống dòng
# → dính số đầu tên công ty dòng dưới. 9 số, hoặc 12 số liền (kèm mã chi nhánh).
VAT_RE = re.compile(r"GB[ \t]?[0-9]{3}[ \t]?[0-9]{4}[ \t]?[0-9]{2}(?:[0-9]{3})?(?![0-9])")  # giữ tên cũ = GB
COUNTRY_VAT_RE = {
    "gb": VAT_RE,
    "de": re.compile(r"DE\s*[0-9]{9}"),
}
# Map nhãn UI → mã country code dùng cho select#cc trên vat-search
COUNTRY_CODES = {"UK": "gb", "DE": "de"}


def norm_name(name: str) -> str:
    """Chuẩn hoá tên công ty để so khớp: LIMITED=LTD, &=AND, bỏ dấu câu/khoảng trắng."""
    s = re.sub(r"\bLIMITED\b", "LTD", (name or "").upper()).replace("&", " AND ")
    return re.sub(r"[^A-Z0-9]", "", s)


class NoVatRegistered(RuntimeError):
    """Trang CÓ công ty này nhưng để trống số VAT ("no VAT ID available")."""


class VatInactive(NoVatRegistered):
    """Công ty có số VAT nhưng đã INACTIVE (số hiện nhạt / status trang chi tiết đỏ)."""


class VatSearch:
    def __init__(self, driver: webdriver.Chrome):
        self.driver = driver
        self.wait = WebDriverWait(driver, 30)

    def signup(self, email: str, max_captcha_retry: int = 4) -> None:
        """Đăng ký vat-search. Retry tự động nếu captcha solve sai."""
        import logging
        log = logging.getLogger("vatbot")
        last_status = ""
        for attempt in range(1, max_captcha_retry + 1):
            log.info(f"Signup attempt {attempt}/{max_captcha_retry} for {email}")
            self.driver.get(SIGNUP_URL)
            name_in = self.wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "#contact_name"))
            )
            name_in.clear()
            name_in.send_keys(email)
            email_in = self.driver.find_element(By.CSS_SELECTOR, "#contact_email")
            email_in.clear()
            email_in.send_keys(email)
            try:
                box = self.driver.find_element(By.CSS_SELECTOR, "#gtc_check")
                if not box.is_selected():
                    self.driver.execute_script("arguments[0].click();", box)
            except NoSuchElementException:
                pass

            WebDriverWait(self.driver, 30).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "iframe[src*='recaptcha']"))
            )
            time.sleep(1)
            self._solve_captcha_via_api()

            self.driver.execute_script(
                "document.querySelectorAll('div[style*=\"z-index: 2000000000\"], div[style*=\"z-index:2000000000\"]')"
                ".forEach(d => d.remove());"
            )
            # form.submit() qua execute_script CHẶN chờ trang đích load xong (giới hạn
            # bởi page_load_timeout). Khi token captcha bị từ chối → trang reload chậm
            # → treo 60s rồi văng TimeoutException ra ngoài vòng retry. Giảm timeout +
            # bắt lỗi, rồi POLL current_url: URL đổi sang /signup/success ngay khi điều
            # hướng bắt đầu, kể cả lúc trang load chậm → bắt được success không cần chờ load.
            self.driver.set_page_load_timeout(20)
            try:
                self.driver.execute_script("document.getElementById('form').submit();")
            except TimeoutException:
                log.warning(f"Submit/điều hướng chậm >20s (attempt {attempt}) — kiểm tra URL")
            finally:
                self.driver.set_page_load_timeout(60)

            cur_url = ""
            for _ in range(15):  # poll ~15s
                try:
                    cur_url = self.driver.current_url
                except TimeoutException:
                    cur_url = ""
                if "/signup/success" in cur_url:
                    log.info(f"Signup OK ({cur_url})")
                    return
                time.sleep(1)

            try:
                page_low = (self.driver.page_source or "").lower()
            except TimeoutException:
                page_low = ""
            if "captcha was not solved" in page_low or "captcha" in page_low and "incorrect" in page_low:
                last_status = "captcha_wrong"
                log.warning(f"Captcha sai (attempt {attempt}) — solve lại với mail {email}")
            else:
                last_status = f"unexpected_url={cur_url}"
                log.warning(f"Signup không thành công (attempt {attempt}): {cur_url}")
            time.sleep(2)
        raise RuntimeError(f"Signup fail sau {max_captcha_retry} lần ({last_status})")

    def _solve_captcha_via_api(self) -> None:
        import logging
        log = logging.getLogger("vatbot")
        sitekey = self._read_sitekey() or SITEKEY
        # CapSolver = primary: AchiCaptcha trả error 12 (không giải nổi reCAPTCHA
        # Enterprise của vat-search) và cú detour này còn làm renderer treo 60s.
        # CapSolver giải Enterprise ~16s, token đã verify được /signup/success.
        try:
            token = CapSolverApi().solve_recaptcha_v2(
                website_url=SIGNUP_URL,
                website_key=sitekey,
                is_enterprise=True,
            )
        except Exception as e:
            log.warning(f"CapSolver lỗi ({e}) — fallback sang AchiCaptcha")
            token = AchiCaptchaApi().solve_recaptcha_v2(
                website_url=SIGNUP_URL,
                website_key=sitekey,
                is_enterprise=True,
            )
        self.driver.execute_script(
            """
            const tok = arguments[0];
            document.querySelectorAll('textarea[id^="g-recaptcha-response"], textarea[name="g-recaptcha-response"]').forEach(t => {
                t.style.display = '';
                t.value = tok;
                t.dispatchEvent(new Event('change', {bubbles: true}));
            });
            if (!document.querySelector('textarea[name="g-recaptcha-response"]')) {
                const ta = document.createElement('textarea');
                ta.name = 'g-recaptcha-response';
                ta.id = 'g-recaptcha-response';
                ta.value = tok;
                document.forms[0].appendChild(ta);
            }
            """,
            token,
        )

    def _read_sitekey(self) -> Optional[str]:
        try:
            el = self.driver.find_element(By.CSS_SELECTOR, "[data-sitekey]")
            return el.get_attribute("data-sitekey")
        except NoSuchElementException:
            return None

    def _wait_achicaptcha(self, timeout: int) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            # 1) Page text "solved with AchiCaptcha"
            try:
                if ACHI_OK_RE.search(self.driver.page_source):
                    return
            except Exception:
                pass
            # 2) g-recaptcha-response textarea có value (nghĩa là captcha solved)
            try:
                val = self.driver.execute_script(
                    "var t=document.querySelector('textarea[name=\"g-recaptcha-response\"],#g-recaptcha-response');"
                    "return t? t.value : '';"
                )
                if val and len(val) > 20:
                    return
            except Exception:
                pass
            # 3) Checkbox state in reCAPTCHA iframe
            try:
                for fr in self.driver.find_elements(By.CSS_SELECTOR, "iframe[src*='recaptcha']"):
                    try:
                        self.driver.switch_to.frame(fr)
                        chk = self.driver.find_elements(By.CSS_SELECTOR, "span.recaptcha-checkbox-checked")
                        self.driver.switch_to.default_content()
                        if chk:
                            return
                    except Exception:
                        self.driver.switch_to.default_content()
            except Exception:
                self.driver.switch_to.default_content()
            time.sleep(2)
        raise TimeoutError(f"AchiCaptcha không solve được trong {timeout}s")

    def open_login_link(self, otl_url: str) -> None:
        self.driver.get(otl_url)
        login = self.wait.until(
            EC.element_to_be_clickable(
                (By.XPATH, "//main//button[contains(translate(.,'LOG IN','log in'),'log in')]"
                           " | //article//button[contains(translate(.,'LOG IN','log in'),'log in')]"
                           " | //button[contains(translate(.,'LOG IN','log in'),'log in')]")
            )
        )
        self.driver.execute_script("arguments[0].click();", login)
        time.sleep(3)
        WebDriverWait(self.driver, 30).until(
            lambda d: "/account/otl/" not in d.current_url
        )
        # Lưu domain login (vat-search.com hoặc .eu) để search trên đúng domain đó
        from urllib.parse import urlparse
        u = urlparse(self.driver.current_url)
        self.search_domain = f"{u.scheme}://{u.netloc}"

    def goto_search_page(self) -> None:
        """Về home page TRÊN domain đã login để giữ session."""
        url = getattr(self, "search_domain", "https://vat-search.com") + "/"
        self.driver.get(url)
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "select#cc")))

    def select_country(self, cc: str = "gb") -> None:
        """Chọn quốc gia trên select#cc. cc: 'gb' (UK) hoặc 'de' (Germany)."""
        cc = (cc or "gb").lower()
        self.goto_search_page()
        self.driver.execute_script(
            "const s=document.getElementById('cc');"
            "s.value=arguments[0];"
            "s.dispatchEvent(new Event('change',{bubbles:true}));",
            cc,
        )
        time.sleep(0.5)

    def select_country_gb(self) -> None:
        """Backward-compat alias."""
        self.select_country("gb")

    def search(self, ltd: str, zipcode: str) -> None:
        who = self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#wer")))
        who.clear()
        who.send_keys(ltd)
        try:
            where = self.driver.find_element(By.CSS_SELECTOR, "#wo")
            where.clear()
            where.send_keys(zipcode)
        except NoSuchElementException:
            pass
        # Trigger search bằng cách gọi hàm JS trực tiếp (page có function suchen)
        try:
            self.driver.execute_script("if (typeof suchen==='function') suchen('click');")
        except Exception:
            pass
        # Backup: click button
        try:
            btn = self.driver.find_element(By.XPATH, "//button[@onclick=\"suchen('click')\"]")
            self.driver.execute_script("arguments[0].click();", btn)
        except NoSuchElementException:
            pass
        # Đợi #ergebnisse load xong (loader.svg biến mất)
        try:
            WebDriverWait(self.driver, 30).until(
                lambda d: "loader.svg" not in (
                    d.execute_script(
                        "const el=document.getElementById('ergebnisse');"
                        "return el ? el.innerHTML : '';"
                    ) or ""
                )
            )
        except Exception:
            pass
        time.sleep(1.5)

    def extract_vat_for(self, ltd: str, cc: str = "gb") -> Optional[str]:
        """VAT của kết quả TRÙNG TÊN `ltd`. Không lấy VAT của công ty khác trong danh sách.

        Bản cũ lấy số VAT đầu tiên trên trang: công ty cần tìm không có VAT thì vớ phải
        số của công ty dưới.
        Raise NoVatRegistered nếu trùng tên mà trống số; None nếu không có ai trùng tên.
        DE: tên trên sheet hay khác cách viết → giữ cách cũ (extract_first_vat).
        """
        cc = (cc or "gb").lower()
        if cc != "gb":
            return self.extract_first_vat(cc)
        import logging
        log = logging.getLogger("vatbot")
        time.sleep(2)
        seen, blank, dead = [], False, []
        for el in self.driver.find_elements(By.CSS_SELECTOR, "#ergebnisse div[itemscope]"):
            # tên hiện tại + tên đăng ký ("Found by company register entry")
            names = [(x.text or "").strip() for x in el.find_elements(
                By.CSS_SELECTOR, "[itemprop='legalname'], .found-by strong")]
            seen.append(" / ".join(names))
            if norm_name(ltd) not in [norm_name(x) for x in names if x]:
                continue
            num = el.find_element(By.CSS_SELECTOR, "[itemprop='vatID']")
            # Số bị che bằng ảnh mờ (tên file ảnh là SỐ GIẢ) → bấm mắt của ĐÚNG công ty này.
            eyes = num.find_elements(By.CSS_SELECTOR, ".fa-eye")
            if eyes:
                self.driver.execute_script("arguments[0].click();", eyes[0])
            for _ in range(20 if eyes else 1):
                m = VAT_RE.search(num.text or "")
                if m:
                    vat = re.sub(r"\s+", " ", m.group(0)).strip()
                    # Số nhạt = inactive. Cùng tên có thể có nhiều bản ghi → xem tiếp bản sau.
                    if float(num.value_of_css_property("opacity")) < 0.9:
                        dead.append(vat)
                        break
                    self._require_active(ltd, vat, el)
                    return vat
                time.sleep(0.5)
            if dead and m:
                continue
            if eyes:
                msg = self.driver.execute_script(
                    "const e=document.getElementById('error_msg'); return e ? e.innerText : '';")
                raise RuntimeError(f"bấm xem số VAT của {ltd!r} nhưng không hiện: {(msg or '')[:150]}")
            blank = True
        if dead:
            raise VatInactive(f"{ltd}: {', '.join(dead)} hiện nhạt")
        if blank:
            raise NoVatRegistered(f"{ltd}: có trên vat-search nhưng không có số VAT")
        log.warning(f"Không kết quả nào trùng tên {ltd!r}; trang trả: {seen[:5]}")
        return None

    def detail_status(self, href):
        """Status đang HIỂN THỊ ở trang chi tiết: active / inactive / National Registration Only / '?'."""
        self.driver.get(href)
        last = "?"
        for _ in range(20):
            cell = self.driver.find_elements(By.CSS_SELECTOR, "#vat_status")
            if not cell:
                time.sleep(0.5)
                continue
            shown = [x.text.strip() for x in cell[0].find_elements(
                By.CSS_SELECTOR, ".vat_active, .vat_inactive, .vat_semiactive") if x.is_displayed()]
            busy = any(x.is_displayed() for x in self.driver.find_elements(By.CSS_SELECTOR, "#load_update object"))
            if len(shown) == 1:
                last = shown[0]
                if not busy:
                    break
            time.sleep(0.5)
        return last

    def _require_active(self, ltd: str, vat: str, el) -> None:
        """Số hiện đậm: soát thêm trang chi tiết, ghi inactive thì raise VatInactive."""
        import logging
        status = "?"
        try:
            href = el.find_element(By.CSS_SELECTOR, "a[href]").get_attribute("href")
            status = self.detail_status(href)
        except Exception as e:
            logging.getLogger("vatbot").warning(f"Không mở được trang chi tiết {ltd!r}: {e}")
        logging.getLogger("vatbot").info(f"{ltd!r} {vat}: status={status}")
        if status == "inactive":
            raise VatInactive(f"{ltd}: {vat} trang chi tiết ghi inactive")

    def extract_first_vat(self, cc: str = "gb") -> Optional[str]:
        """Lấy VAT của kết quả đầu tiên. Click eye icon trước nếu có.

        cc quyết định regex VAT: 'gb' → GB+9 số, 'de' → DE+9 số.
        """
        vat_re = COUNTRY_VAT_RE.get((cc or "gb").lower(), VAT_RE)
        time.sleep(2)
        # Click eye icon đầu tiên (reveal hidden VAT)
        try:
            eyes = self.driver.find_elements(
                By.XPATH,
                "//*[contains(@class,'eye') or contains(@class,'reveal') or contains(@title,'show') or contains(@aria-label,'show')]",
            )
            if eyes:
                self.driver.execute_script("arguments[0].click();", eyes[0])
                time.sleep(1.5)
        except Exception:
            pass
        # Lấy text body, regex VAT đầu tiên
        body_text = self.driver.execute_script("return document.body.innerText || '';") or ""
        m = vat_re.search(body_text)
        if m:
            return re.sub(r"\s+", " ", m.group(0)).strip()
        # Dump HTML để debug
        try:
            from pathlib import Path
            Path("vatbot.resultdump.html").write_text(self.driver.page_source, encoding="utf-8", errors="replace")
        except Exception:
            pass
        return None
