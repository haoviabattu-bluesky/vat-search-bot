"""Tra VAT DE trên vat-search.eu cho tab "VAT" (cột A).

  python vat_de_search.py 5-15 [--skip 7,11] [--write]
  python vat_de_search.py 5-15 --check     # soát lại cả dòng ĐÃ có VAT, không ghi gì

Bắt buộc TRÙNG TÊN + TRÙNG ZIP + số hiện ĐẬM (nhạt = inactive) + status trang chi tiết "active" + VIES valid. Mặc định chỉ in kết quả; --write mới ghi cột B (ô trống).
Tốn 1 lượt đăng ký email + captcha cho mỗi 3 dòng. Dùng lại proxy/mail/captcha của bot UK.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
import vat_de  # noqa: E402
from bot import settings, worker, zones  # noqa: E402
from bot.excel_store import Row  # noqa: E402
from bot.sheets_store import _retry, _service  # noqa: E402
from bot.vat_search import NoVatRegistered, VatSearch  # noqa: E402
from selenium.webdriver.common.by import By  # noqa: E402

ZIPS, FOUND, INFO = {}, {}, {}
CHECK = False
DE_RE = re.compile(r"DE\s*((?:\d\s?){9})(?!\d)")


class VatSearchDE(VatSearch):
    def _scan(self, ltd, zipc):
        """-> (vat | None, có công ty trùng tên+zip nhưng không số)."""
        import time
        time.sleep(2)
        blank, dead = False, None
        for el in self.driver.find_elements(By.CSS_SELECTOR, "#ergebnisse div[itemscope]")[:15]:
            names = [(x.text or "").strip() for x in el.find_elements(
                By.CSS_SELECTOR, "[itemprop='legalname'], .found-by strong")]
            addr = " ".join((el.text or "").split())
            print(f"    ứng viên cho {ltd!r}: {addr[:160]}", flush=True)
            if vat_de.norm(ltd) not in [vat_de.norm(n) for n in names if n]:
                continue
            if zipc not in re.sub(r"\s", "", addr):
                continue
            num = el.find_element(By.CSS_SELECTOR, "[itemprop='vatID']")
            eyes = num.find_elements(By.CSS_SELECTOR, ".fa-eye")
            if eyes:
                self.driver.execute_script("arguments[0].click();", eyes[0])
            for _ in range(20 if eyes else 1):
                m = DE_RE.search(num.text or "")
                if m:
                    opacity = float(num.value_of_css_property("opacity"))
                    if opacity < 0.9:      # nhạt = inactive; có thể còn bản ghi khác đang active
                        INFO[ltd] = (opacity, "inactive")
                        dead = "DE" + re.sub(r"\s", "", m[1])
                        break
                    href = el.find_element(By.CSS_SELECTOR, "a[href]").get_attribute("href")
                    INFO[ltd] = (opacity, self.detail_status(href))
                    return "DE" + re.sub(r"\s", "", m[1]), False
                time.sleep(0.5)
            if dead and m:
                continue
            if eyes:
                raise RuntimeError("bấm xem số VAT nhưng không hiện")
            blank = True
        return dead, blank and not dead

    def extract_vat_for(self, ltd, cc="de"):
        zipc = ZIPS[ltd]
        vat, blank = self._scan(ltd, zipc)
        if not vat and not blank:      # thử lại chỉ bằng tên
            self.select_country("de")
            self.search(ltd, "")
            vat, blank = self._scan(ltd, zipc)
        if blank:
            raise NoVatRegistered(ltd)
        return vat


class Store:
    label = "VAT"

    def __init__(self, skip, write):
        self.svc, self.skip, self.write = _service(), skip, write

    def iter_pending(self, a=None, b=None):
        for r in vat_de.read_rows(self.svc, a, b):
            if (r["vat"] and not CHECK) or r["row"] in self.skip or not r["zip"]:
                continue
            ZIPS[r["name"]] = r["zip"]
            yield Row(idx=r["row"], ltd=r["name"], address=r["zip"], vat=None)

    def write_vat(self, idx, vat, ltd=None):
        opacity, status = INFO[ltd]
        try:
            valid = vat_de.vies(vat[2:])
        except Exception as e:
            valid = f"lỗi: {str(e)[:60]}"
        ok = opacity > 0.9 and status == "active" and valid is True
        FOUND[idx] = (ltd, vat, f"đậm/nhạt={opacity}", f"status={status}", f"VIES={valid}",
                      "=> DÙNG ĐƯỢC" if ok else "=> KHÔNG GHI")
        if self.write and ok:
            now = (vat_de.read_rows(self.svc, idx, idx) or [None])[0]
            if now and now["name"] == ltd and not now["vat"]:
                _retry(lambda: self.svc.spreadsheets().values().update(
                    spreadsheetId=vat_de.SHEET_ID, range=f"{vat_de.TAB}!B{idx}",
                    valueInputOption="RAW", body={"values": [[vat]]}).execute())
        return idx

    def save(self):
        pass


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    if not (settings.SHEET_ID and settings.MAIL_DOMAIN):
        sys.exit("Thiếu SHEET_ID / MAIL_DOMAIN trong .env")
    a, _, b = sys.argv[1].partition("-")
    skip = set()
    if "--skip" in sys.argv:
        skip = {int(x) for x in sys.argv[sys.argv.index("--skip") + 1].split(",")}
    CHECK = "--check" in sys.argv
    if CHECK and "--write" in sys.argv:
        sys.exit("--check không đi cùng --write")
    worker.VatSearch = VatSearchDE
    lo, hi = int(a), int(b or a)
    r = zones.ZoneRunner(lambda: [Store(skip, "--write" in sys.argv)],
                         max(3, -(-(hi - lo + 1) // 3)), domain=settings.MAIL_DOMAIN,
                         country="de", row_range=(lo, hi))
    print(r.run())
    for k in sorted(FOUND):
        print(k, *FOUND[k], sep=" | ")
