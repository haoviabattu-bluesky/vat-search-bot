"""Proxy xoay proxyip.vn — đổi IP exit qua API proxyxoay.shop.

Doc: https://proxyip.vn/?home=apixoay
    GET https://proxyxoay.shop/api/get.php?key=<keyxoay>&nhamang=random&tinhthanh=0&whitelist=<ipv4>
    status=100 → {"proxyhttp": "host:port::", "ip": "<exit ip>", "message": "proxy nay se die sau 1632s"}
    status=101 → {"message": "Con 22s moi co the doi proxy"}  (cooldown ~60s giữa 2 lần đổi)

Proxy xác thực bằng WHITELIST IP (không user/pass) → Chrome chỉ cần
--proxy-server, không cần extension auth. whitelist = IP công khai thật của máy.
"""
import re
import threading
import time
from typing import Optional

import requests

from utils.logger import get_logger


API_URL = "https://proxyxoay.shop/api/get.php"


class ProxyXoayError(RuntimeError):
    pass


def public_ip() -> str:
    """IP công khai thật của máy (đi thẳng, không qua proxy)."""
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            ip = requests.get(url, timeout=10, proxies={"http": None, "https": None}).text.strip()
            if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip):
                return ip
        except requests.RequestException:
            continue
    raise ProxyXoayError("Không lấy được IP công khai để whitelist")


class ProxyXoay:
    def __init__(self, key: str, nhamang: str = "random", tinhthanh: str = "0"):
        self.key = key.strip()
        self.nhamang = nhamang
        self.tinhthanh = tinhthanh
        self.log = get_logger(log_file="vatbot.log")
        self.proxy: Optional[str] = None   # "host:port" (HTTP)
        self.exit_ip: Optional[str] = None
        self.expires_at = 0.0
        # Dùng chung cho nhiều luồng: 1 key = 1 IP tại 1 thời điểm, đổi IP là đổi
        # cho TẤT CẢ → chỉ đổi khi không luồng nào đang giữ phiên.
        self._cond = threading.Condition()
        self._active = 0          # số luồng đang dùng IP
        self._rotating = False
        self.gen = 0              # tăng 1 mỗi lần đổi IP
        self.signups = 0          # số signup trên IP hiện tại (cộng mọi luồng)

    # ---------- phối hợp đa luồng ----------
    def acquire(self) -> int:
        """Bắt đầu dùng IP; chờ nếu đang đổi IP. Trả về gen hiện tại."""
        with self._cond:
            self._cond.wait_for(lambda: not self._rotating)
            self._active += 1
            return self.gen

    def release(self) -> None:
        with self._cond:
            self._active -= 1
            self._cond.notify_all()

    def rotate_from(self, gen: int) -> None:
        """Đổi IP nếu IP vẫn là đời `gen`; luồng khác đã đổi rồi thì dùng luôn.

        Luồng gọi KHÔNG được đang giữ acquire().
        """
        with self._cond:
            self._cond.wait_for(lambda: not self._rotating)
            if self.gen != gen:
                return
            self._rotating = True
            self._cond.wait_for(lambda: self._active == 0)
        done = False
        try:
            self.rotate()
            done = True
        finally:
            with self._cond:
                if done:
                    self.gen += 1
                    self.signups = 0
                self._rotating = False
                self._cond.notify_all()

    def _call(self) -> dict:
        params = {"key": self.key, "nhamang": self.nhamang,
                  "tinhthanh": self.tinhthanh, "whitelist": public_ip()}
        r = requests.get(API_URL, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def rotate(self, max_wait: int = 180) -> str:
        """Lấy IP mới. Đang cooldown (101 'Con Ns') thì chờ rồi gọi lại."""
        deadline = time.time() + max_wait
        while True:
            data = self._call()
            status = data.get("status")
            msg = str(data.get("message", ""))
            if status == 100:
                self.proxy = str(data["proxyhttp"]).split("::")[0]
                self.exit_ip = data.get("ip")
                m = re.search(r"(\d+)\s*s", msg)
                self.expires_at = time.time() + (int(m.group(1)) if m else 1200)
                self.log.info(f"[proxy] IP mới {self.exit_ip} qua {self.proxy} ({msg})")
                return self.proxy
            m = re.search(r"Con\s+(\d+)\s*s", msg)
            if status == 101 and m and time.time() < deadline:
                wait = int(m.group(1)) + 2
                self.log.info(f"[proxy] cooldown — chờ {wait}s để đổi IP")
                time.sleep(wait)
                continue
            raise ProxyXoayError(f"proxyxoay lỗi: {data}")

    def ensure(self) -> str:
        """Proxy hiện tại; chưa có hoặc sắp hết hạn (<90s) thì xoay."""
        if not self.proxy or time.time() > self.expires_at - 90:
            return self.rotate()
        return self.proxy
