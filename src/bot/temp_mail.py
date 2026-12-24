import re
import time
from typing import Optional

from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


URL = "https://temp-mail.io/en"
LINK_RE = re.compile(r"https://vat-search\.com/account/otl/[A-Za-z0-9_\-]+")


class TempMail:
    def __init__(self, driver: webdriver.Chrome):
        self.driver = driver
        self.wait = WebDriverWait(driver, 30)
        self.email: Optional[str] = None

    def open(self) -> None:
        self.driver.get(URL)
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[id^='email']")))

    def _read_email_input(self) -> str:
        el = self.driver.find_element(By.CSS_SELECTOR, "input[id^='email']")
        return (el.get_attribute("value") or "").strip()

    def get_fresh_email(self) -> str:
        self.open()
        try:
            del_btn = self.driver.find_element(
                By.XPATH, "//button[.//span[normalize-space()='delete'] or normalize-space()='delete']"
            )
            del_btn.click()
            time.sleep(2)
            try:
                confirm = WebDriverWait(self.driver, 5).until(
                    EC.element_to_be_clickable(
                        (By.XPATH, "//button[contains(translate(., 'DELETE', 'delete'),'delete')]")
                    )
                )
                confirm.click()
            except TimeoutException:
                pass
        except NoSuchElementException:
            pass

        deadline = time.time() + 20
        prev = self._read_email_input()
        while time.time() < deadline:
            cur = self._read_email_input()
            if cur and "@" in cur:
                self.email = cur
                return cur
            if cur != prev:
                self.email = cur
                return cur
            time.sleep(0.5)

        cur = self._read_email_input()
        if cur:
            self.email = cur
            return cur
        raise RuntimeError("Không lấy được email từ temp-mail.io")

    def wait_for_link(self, timeout: int = 240) -> str:
        deadline = time.time() + timeout
        attempt = 0
        while time.time() < deadline:
            attempt += 1
            # Mỗi 30s reload page để force fetch mail (refresh JS có thể không chạy)
            if attempt % 6 == 1:
                try:
                    self.driver.refresh()
                    time.sleep(2)
                except Exception:
                    pass
            else:
                # Click refresh nút trong UI
                for sel in ("[data-qa='refresh-button']", "button[title*='efresh']"):
                    try:
                        btn = self.driver.find_element(By.CSS_SELECTOR, sel)
                        self.driver.execute_script("arguments[0].click();", btn)
                        break
                    except NoSuchElementException:
                        continue
                time.sleep(4)

            # Mở mail VAT-Search nếu thấy
            try:
                items = self.driver.find_elements(By.XPATH, "//*[contains(text(),'VAT-Search')]")
                if items:
                    self.driver.execute_script("arguments[0].click();", items[0])
                    time.sleep(2)
            except Exception:
                pass

            body = self.driver.page_source
            m = LINK_RE.search(body)
            if m:
                return m.group(0)
        # Dump HTML để debug
        try:
            from pathlib import Path
            dump = Path("vatbot.maildump.html")
            dump.write_text(self.driver.page_source, encoding="utf-8", errors="replace")
        except Exception:
            pass
        raise TimeoutError(f"Không thấy mail VAT-Search trong {timeout}s (HTML dump: vatbot.maildump.html)")
