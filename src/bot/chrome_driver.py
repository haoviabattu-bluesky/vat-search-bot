"""Chrome driver — bot dùng user-data-dir RIÊNG (`.runtime/bot-profile*`).

Không bao giờ đụng profile Chrome cá nhân: Chrome giữ singleton lock trên User Data
folder, và mỗi luồng cần 1 profile độc lập.
"""
from pathlib import Path
import threading

import psutil
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager


def _user_root() -> Path:
    """Cạnh exe khi frozen, project root khi dev."""
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _user_root()
RUNTIME_DIR = PROJECT_ROOT / ".runtime"
BOT_PROFILE = RUNTIME_DIR / "bot-profile"


# ChromeDriverManager().install() gọi powershell dò version Chrome. Đa luồng: chromedriver
# do luồng khác mở cùng lúc thừa kế pipe của powershell đó → communicate() treo mãi
# → chỉ dò 1 LẦN mỗi tiến trình, main gọi trước khi tách luồng.
_INSTALL_LOCK = threading.Lock()
_driver_path = None


def driver_path() -> str:
    global _driver_path
    with _INSTALL_LOCK:
        if _driver_path is None:
            _driver_path = ChromeDriverManager().install()
        return _driver_path


class ProfileBusyError(RuntimeError):
    pass


def _ensure_profile(name: str = BOT_PROFILE.name) -> Path:
    profile = RUNTIME_DIR / name
    profile.mkdir(parents=True, exist_ok=True)
    for lk in ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
        for f in profile.rglob(lk):
            try:
                f.unlink()
            except Exception:
                pass
    return profile


def build_driver(proxy: str = None, profile_name: str = BOT_PROFILE.name) -> webdriver.Chrome:
    """proxy: "host:port" HTTP (proxy xoay whitelist IP, không auth). None = đi thẳng.

    profile_name: thư mục con của .runtime — mỗi luồng PHẢI dùng 1 tên riêng.
    """
    profile = _ensure_profile(profile_name)

    opts = Options()
    opts.add_argument(f"--user-data-dir={profile}")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--window-size=1100,800")
    if proxy:
        opts.add_argument(f"--proxy-server=http://{proxy}")
    # Extension giải captcha làm Chrome SẬP trên trang reCAPTCHA Enterprise → tắt hết,
    # captcha giải qua API.
    opts.add_argument("--disable-extensions")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)

    service = Service(driver_path())
    driver = webdriver.Chrome(service=service, options=opts)
    driver.set_page_load_timeout(60)
    return driver


def clear_site_data(driver: webdriver.Chrome) -> None:
    """Xóa data của temp-mail.io + vat-search.* — không đụng extension."""
    try:
        driver.execute_cdp_cmd("Network.clearBrowserCache", {})
        for origin in (
            "https://temp-mail.io",
            "https://vat-search.eu",
            "https://vat-search.com",
        ):
            try:
                driver.execute_cdp_cmd(
                    "Storage.clearDataForOrigin",
                    {"origin": origin, "storageTypes": "all"},
                )
            except Exception:
                pass
    except Exception:
        pass


clear_history = clear_site_data


def kill_bot_chrome() -> int:
    """Kill chrome.exe đang dùng ĐÚNG .runtime/bot-profile* của bản bot này. Trả về số process killed."""
    target = str(BOT_PROFILE.resolve()).lower()
    killed = 0
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (p.info.get("name") or "").lower()
            if name not in ("chrome.exe", "chrome", "chromedriver.exe", "chromedriver"):
                continue
            cmd = " ".join(p.info.get("cmdline") or []).lower()
            if target in cmd:
                p.kill()
                killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return killed
