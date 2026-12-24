"""Tìm VAT DE cho tab "VAT" (cột A = khối thông tin GmbH, cột B = VAT ghi ra).

  python vat_de.py list 3-4            # đọc dòng, tách tên / HRB / zip / VAT đã có
  python vat_de.py check 4 <URL>       # tải Impressum, đối chiếu tên+HRB+zip, kiểm VIES (không ghi)
  python vat_de.py check 4 <URL> --write   # như trên, đạt hết thì ghi vào cột B

Chỉ ghi khi: trang có đúng HRB và zip hoặc tên của dòng, có ĐÚNG 1 số DE, VIES báo valid.
Ô B đã có giá trị thì không ghi đè. Không có lệnh xoá nào.
"""
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from bot import settings  # noqa: E402
from bot.sheets_store import _retry, _service  # noqa: E402

SHEET_ID = settings.SHEET_ID
TAB = os.getenv("DE_TAB", "").strip() or "VAT"
VIES = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"


def norm(s):
    return re.sub(r"[^A-Z0-9ÄÖÜß]", "", (s or "").upper())


def read_rows(svc, a, b):
    vals = _retry(lambda: svc.spreadsheets().values().get(
        spreadsheetId=SHEET_ID, range=f"{TAB}!A{a}:B{b}").execute()).get("values", [])
    out = []
    for i, r in enumerate(vals):
        cell = (r[0] if r else "").strip()
        if not cell:
            continue
        reg = re.search(r"\bHR([AB])\s*(\d+)", cell)
        z = re.search(r"\b(\d{5})[ \t]+[A-ZÄÖÜ]", re.sub(r"\bHR[AB]\s*\d+", "", cell))
        out.append({"row": a + i, "cell": cell, "name": cell.splitlines()[0].strip(),
                    "hr": f"HR{reg[1]} {reg[2]}" if reg else "", "zip": z[1] if z else "",
                    "vat": r[1].strip() if len(r) > 1 else ""})
    return out


def vies(num):
    req = urllib.request.Request(
        VIES, json.dumps({"countryCode": "DE", "vatNumber": num}).encode(),
        {"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=40))
    if "valid" not in d:
        raise RuntimeError(f"VIES không trả kết quả (thử lại sau): {d}")
    return d["valid"]


def check(svc, row, url, write):
    rec = (read_rows(svc, row, row) or [None])[0]
    if not rec:
        sys.exit(f"Dòng {row}: cột A trống")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
    raw = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))
    kind, num = rec["hr"].split() if rec["hr"] else ("", "")
    ok_hr = bool(num and re.search(rf"{kind}[\s:.\-]*(?:Nr\.?\s*)?{num}(?!\d)", text, re.I))
    ok_zip = bool(rec["zip"] and re.search(rf"(?<!\d){rec['zip']}(?!\d)", text))
    ok_name = norm(rec["name"]) in norm(text)
    vats = sorted({re.sub(r"\D", "", m) for m in re.findall(r"\bDE(?:[\s.]?\d){9}(?!\d)", text)})
    print(f"Dòng {row}: {rec['name']} | {rec['hr']} | {rec['zip']}")
    print(f"  tên={ok_name} HRB={ok_hr} zip={ok_zip} VAT={['DE' + v for v in vats]}")
    if not (ok_hr and (ok_name or ok_zip) and len(vats) == 1):
        sys.exit("  KHÔNG ĐẠT đối chiếu → không ghi")
    valid = vies(vats[0])
    print(f"  VIES valid={valid}")
    if not valid:
        sys.exit("  VIES báo không hợp lệ → không ghi")
    vat = "DE" + vats[0]
    if not write:
        return
    now = (read_rows(svc, row, row) or [None])[0]  # sheet hay bị chèn dòng: đọc lại ngay trước khi ghi
    if not now or now["cell"] != rec["cell"]:
        sys.exit("  Dòng đã bị đổi trong lúc chạy → không ghi")
    if now["vat"]:
        sys.exit(f"  B{row} đã có {now['vat']} → không ghi đè")
    _retry(lambda: svc.spreadsheets().values().update(
        spreadsheetId=SHEET_ID, range=f"{TAB}!B{row}", valueInputOption="RAW",
        body={"values": [[vat]]}).execute())
    print(f"  ĐÃ GHI B{row} = {vat}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    if not SHEET_ID:
        sys.exit("Thiếu SHEET_ID trong .env")
    s = _service()
    if sys.argv[1] == "list":
        a, _, b = sys.argv[2].partition("-")
        for r in read_rows(s, int(a), int(b or a)):
            print(f"{r['row']} | {r['name']} | {r['hr']} | {r['zip']} | VAT={r['vat'] or '(trống)'}")
    elif sys.argv[1] == "check" and len(sys.argv) >= 4:
        check(s, int(sys.argv[2]), sys.argv[3], "--write" in sys.argv)
    else:
        sys.exit(__doc__)
