"""DomainMail — sinh email random @<domain> + poll Gmail master qua IMAP.

User config Namecheap forward `*@<domain>` về Gmail master. Bot:
- gen email random (vd `adamsmit435@example.com`)
- signup vat-search với email đó
- IMAP search inbox Gmail master với `TO:<email>` để lấy OTL link
"""
import email
import random
import re
import time
from email.header import decode_header as _decode_header
from typing import Optional

from imapclient import IMAPClient


LINK_RE = re.compile(r"https://vat-search\.com/account/otl/[A-Za-z0-9_\-]+")

FIRSTS = [
    "adam", "alex", "ben", "brian", "carl", "charlie", "chris", "dan", "daniel",
    "david", "eric", "ethan", "evan", "frank", "george", "greg", "henry", "ian",
    "isaac", "jack", "james", "jason", "jeff", "john", "josh", "kevin", "kyle",
    "liam", "logan", "mark", "mason", "matt", "michael", "nathan", "noah",
    "oliver", "paul", "peter", "philip", "quincy", "richard", "robert", "ryan",
    "sam", "scott", "sean", "simon", "steve", "thomas", "tim", "tom", "victor",
    "walter", "will", "olivia", "emma", "ava", "sophia", "isabella", "mia",
    "amelia", "harper", "evelyn",
]

LASTS = [
    "smith", "jones", "brown", "taylor", "wilson", "davis", "evans", "harris",
    "clark", "lewis", "walker", "young", "allen", "king", "wright", "scott",
    "green", "hill", "baker", "carter", "mitchell", "perez", "roberts", "turner",
    "phillips", "campbell", "parker", "edwards", "collins", "stewart", "morris",
    "rogers", "reed", "cook", "morgan", "bell", "murphy", "bailey", "rivera",
    "cooper", "richard", "cox", "howard", "ward", "torres", "peterson", "gray",
    "ramirez", "james", "watson", "brooks", "kelly", "sanders", "price",
    "bennett", "wood", "barnes", "ross", "henderson", "coleman", "jenkins",
]


def gen_username() -> str:
    f = random.choice(FIRSTS)[:5]
    l = random.choice(LASTS)[:5]
    n = random.randint(100, 999)
    return f"{f}{l}{n}"


def _decode_str(value):
    if value is None:
        return ""
    parts = _decode_header(value)
    out = []
    for part, charset in parts:
        if isinstance(part, bytes):
            out.append(part.decode(charset or "utf-8", errors="ignore"))
        else:
            out.append(part)
    return "".join(out)


def _strip_html(html: str) -> str:
    html = re.sub(r"<(script|style)[^>]*>.*?</(script|style)>", "", html,
                  flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<(br|p|div|tr|li|h[1-6])[^>]*/?>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"<[^>]+>", "", html)
    html = (html.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&#39;", "'"))
    return html


def _extract_body(msg) -> str:
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = str(part.get("Content-Disposition", ""))
            if ct == "text/plain" and "attachment" not in cd:
                payload = part.get_payload(decode=True)
                if payload:
                    body = payload.decode("utf-8", errors="ignore")
                    break
        if not body:
            for part in msg.walk():
                ct = part.get_content_type()
                if ct == "text/html" and "attachment" not in str(part.get("Content-Disposition", "")):
                    payload = part.get_payload(decode=True)
                    if payload:
                        body = _strip_html(payload.decode("utf-8", errors="ignore"))
                        break
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            raw = payload.decode("utf-8", errors="ignore")
            body = _strip_html(raw) if re.search(r"<html|<!doctype", raw, re.IGNORECASE) else raw
    return body


class DomainMail:
    """Mail provider thay thế TempMail. KHÔNG cần Selenium driver."""

    def __init__(self, domain: str, master_email: str, master_pass: str):
        self.domain = domain.strip().lstrip("@").strip()
        self.master_email = master_email
        self.master_pass = master_pass
        self.email: Optional[str] = None

    def get_fresh_email(self) -> str:
        self.email = f"{gen_username()}@{self.domain}"
        return self.email

    def wait_for_link(self, timeout: int = 240) -> str:
        if not self.email:
            raise RuntimeError("Chưa gọi get_fresh_email() trước")
        deadline = time.time() + timeout
        last_err: Optional[Exception] = None
        while time.time() < deadline:
            try:
                with IMAPClient("imap.gmail.com", ssl=True) as srv:
                    srv.login(self.master_email, self.master_pass)
                    # Gmail hay đẩy mail vat-search vào SPAM → tìm cả 2.
                    junk = srv.find_special_folder(b"\\Junk") or "[Gmail]/Spam"
                    for folder in ("INBOX", junk):
                        srv.select_folder(folder, readonly=True)
                        uids = srv.search(["TO", self.email])
                        for uid in sorted(uids, reverse=True)[:5]:
                            raw = srv.fetch([uid], ["RFC822"])[uid][b"RFC822"]
                            msg = email.message_from_bytes(raw)
                            body = _extract_body(msg)
                            m = LINK_RE.search(body)
                            if m:
                                return m.group(0)
            except Exception as e:
                last_err = e
            time.sleep(8)
        raise TimeoutError(
            f"Không thấy mail forward về {self.email} trong {timeout}s (đã tìm cả Spam)"
            + (f" (last err: {last_err})" if last_err else "")
        )
