"""Chạy ĐA LUỒNG: chia khoảng dòng thành các vùng `split` dòng, mỗi luồng 1 Chrome + 1 profile.

Dùng chung cho CLI (main.py --split) và GUI. Tối đa MAX_PARALLEL luồng cùng lúc, vùng còn
lại xếp hàng: cả bọn dùng CHUNG 1 proxy xoay (1 key = 1 IP) nên thêm luồng không nhanh hơn.
"""
import os
import queue
import threading
import time
from typing import Callable, Optional

from dotenv import load_dotenv

from .chrome_driver import driver_path
from .proxy_xoay import ProxyXoay
from .worker import BotWorker, _user_root
from utils.logger import get_logger


MAX_PARALLEL = 3


class ZoneRunner:
    """Cùng interface với BotWorker: collect_pending / run / stop."""

    def __init__(self, make_stores: Callable[[], list], split: int, domain: str,
                 country: str = "gb", row_range: Optional[tuple] = None,
                 on_progress=None, proxy_key: Optional[str] = None,
                 rotate_every: Optional[int] = None):
        self.make_stores = make_stores   # store riêng mỗi luồng: httplib2 không thread-safe
        self.domain, self.country = domain, country
        self.on_progress, self.rotate_every = on_progress, rotate_every
        self.log = get_logger(log_file="vatbot.log")
        load_dotenv(_user_root() / ".env")
        key = os.getenv("PROXYXOAY_KEY", "") if proxy_key is None else proxy_key
        self.proxy = ProxyXoay(key) if key.strip() else None
        start, end = row_range or (2, None)
        if end is None:
            end = max(st.total_rows() for st in make_stores())
        self.zones = [(a, min(a + split - 1, end)) for a in range(start, end + 1, split)]
        self._workers: list = []
        self._stop = False

    def stop(self) -> None:
        self._stop = True
        for w in list(self._workers):
            w.stop()

    def collect_pending(self, max_rows: Optional[int] = None) -> list:
        lo, hi = self.zones[0][0], self.zones[-1][1]
        return [(st, r) for st in self.make_stores() for r in st.iter_pending(lo, hi)]

    def _thread(self, no: int, todo: "queue.Queue", results: dict) -> None:
        while not self._stop:
            try:
                zone = todo.get_nowait()
            except queue.Empty:
                return
            try:
                w = BotWorker(self.make_stores(), domain=self.domain, country=self.country,
                              row_range=zone, proxy=self.proxy, proxy_key="",
                              rotate_every=self.rotate_every, on_progress=self.on_progress,
                              profile_name="bot-profile" if no == 1 else f"bot-profile-{no}")
                self._workers.append(w)
                if self._stop:
                    w.stop()
                results[zone] = w.run()
            except Exception as e:
                self.log.exception(f"vùng {zone} chết: {e}")
                results[zone] = {"total": 0, "ok": 0, "err": 0, "fatal": str(e)}

    def run(self) -> dict:
        driver_path()  # phải xong TRƯỚC khi tách luồng (xem chrome_driver.py)
        todo: "queue.Queue" = queue.Queue()
        for z in self.zones:
            todo.put(z)
        results: dict = {}
        threads = [threading.Thread(target=self._thread, args=(i, todo, results),
                                    name=f"V{i}", daemon=True)
                   for i in range(1, min(MAX_PARALLEL, len(self.zones)) + 1)]
        for t in threads:
            t.start()
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.stop()
            for t in threads:
                t.join()
        for z in self.zones:
            self.log.info(f"KẾT QUẢ dòng {z[0]}-{z[1]}: {results.get(z, 'chưa chạy')}")
        fatal = [f"dòng {z[0]}-{z[1]}: {r['fatal']}" for z, r in results.items() if r.get("fatal")]
        if fatal and len(fatal) == len(results):
            raise RuntimeError("; ".join(fatal))
        return {k: sum(r.get(k, 0) for r in results.values()) for k in ("total", "ok", "err")}
