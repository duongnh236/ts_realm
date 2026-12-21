"""📆 Lịch sự kiện TS Legend lấy từ wiki chính thức (https://cdn.tsmth.org/wiki/vi.html#events-schedule).

Trang wiki giấu nội dung trong <script id="data" data-k="KEY"> = base64(JSON XOR KEY); thẻ "events-schedule" có
bảng HTML [Sự kiện | Ngày | Giờ | Làm gì], giờ Việt Nam. Wiki cập nhật liên tục nên app tải lại mỗi vài giờ,
lưu bản gần nhất vào $HOME/event_schedule.json để dùng khi mất mạng.

    event_schedule(force) -> {"ok", "updated", "fetched_at", "refreshing", "error", "events": [
        {name, days: "Thứ 2 · Thứ 6", mask (bit0 = T2 … bit6 = CN), start "08:00" | "", end, note, mode}]}
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import threading
import time

URL = "https://cdn.tsmth.org/wiki/vi.html"
MAX_AGE = 3 * 3600
_LOCK = threading.Lock()
_STATE = {"refreshing": False, "error": ""}

# Tên sự kiện trên wiki -> chế độ bot đã làm được: có chế độ thì bảng 📆 Hoạt động hiện nút "Đi ngay" (hôm nay, đang
# mở) và bấm là chạy luôn — loidai/tower/vucsau/tamgioi/thiengioi/dianguc/thienduong/bcdb ở 🎪 Hoạt động, world/bossdb ở 📋 Daily, 2k ở 🗼 2K.
# Sự kiện chưa có chế độ (Đại Chiến Nuốt Chửng, Đấu Trường Đỉnh Cao, Loạn Đấu, …) chỉ hiện giờ / trạng thái.
_MODES = (("40 NPC", "loidai"), ("Boss TG", "world"), ("Boss thế giới", "world"), ("Boss Đặc Biệt", "bossdb"),
          ("Tam Giới", "tamgioi"), ("Luân Hồi", "tower"), ("Vực Sâu", "vucsau"), ("Thiên Giới", "thiengioi"),
          ("Bách Chiến", "bcdb"), ("Nhị Kiều", "2k"), ("Đường Địa Ngục", "thiengioi"), ("40 Ải Đặc Biệt", "thiengioi"), ("Tháp Địa Ngục", "dianguc"), ("18 Tầng Địa Ngục", "dianguc"),
          ("Tháp Thiên Đường", "thienduong"), ("18 Tầng Thiên Đường", "thienduong"))

# Có trong bảng Hoạt động của game (ảnh chụp 15/12 14:53) mà wiki chưa ghi: thêm vào nếu wiki không có tên chứa khoá.
# (khoá, tên, mask, giờ mở, giờ đóng, ghi chú) — "" = cả ngày; 2 khung giờ = 2 dòng.
EXTRA = (
    ("Thiên Giới", "Đường Thiên Giới 40 ải", 0x22, "08:00", "23:00", "T3 · T7 (T7 đi 1 đường là đủ thưởng) · Lv 15+"),
    ("Thiên Giới", "Đường Địa Ngục 40 ải", 0x28, "08:00", "23:00", "T5 · T7 (T7 đi 1 đường là đủ thưởng) · Lv 15+"),
    ("Vực Sâu", "Vực Sâu Địa Tầng", 0x7F, "", "", "Lv 15+"),
    ("Luân Hồi", "Tháp Luân Hồi", 0x7F, "", "", "Lv 15+"),
    ("Nuốt Chửng", "Đại Chiến Nuốt Chửng", 0x7F, "12:00", "13:00", "khung trưa · Lv 15+"),
    ("Nuốt Chửng", "Đại Chiến Nuốt Chửng", 0x7F, "19:00", "20:00", "khung tối · Lv 15+"),
    ("Boss Đặc Biệt", "Boss Đặc Biệt (nhiều cấp)", 0x7F, "", "", "3 lượt/ngày — bot đánh ở 📋 Daily"),
    ("Lang Gia", "Công Thành › Lang Gia", 0x20, "19:00", "21:00", "Lv 120+"),
    ("Đại Mạc", "Công Thành › Đại Mạc", 0x20, "19:00", "21:00", "Lv 120+"),
)


def _mode(name):
    return next((v for key, v in _MODES if key.lower() in name.lower()), None)


def merge_extra(events):
    names = " | ".join(e["name"].lower() for e in events)
    out = list(events)
    for key, name, mask, a, b, note in EXTRA:
        if key.lower() in names:
            continue
        days = "Hằng ngày" if mask == 0x7F else " · ".join(
            ("Chủ nhật" if i == 6 else "Thứ %d" % (i + 2)) for i in range(7) if mask >> i & 1)
        out.append({"name": name, "days": days, "mask": mask, "start": a, "end": b, "note": note, "mode": _mode(name),
                    "extra": True})
    return out
_DAY = {"2": 0, "3": 1, "4": 2, "5": 3, "6": 4, "7": 5}


def _cache_path():
    return os.path.join(os.environ.get("HOME") or ".", "event_schedule.json")


def _text(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _mask(days):
    d = days.lower()
    if "hằng ngày" in d or "mỗi ngày" in d:
        return 0x7F
    m = 0
    for n in re.findall(r"thứ\s*([2-7])", d):
        m |= 1 << _DAY[n]
    if "chủ nhật" in d:
        m |= 1 << 6
    return m


def parse(page):
    """HTML trang wiki -> (ngày cập nhật, [sự kiện])."""
    m = re.search(r'<script type="text/plain" id="data" data-k="([^"]+)">([^<]+)</script>', page)
    if not m:
        raise ValueError("không thấy dữ liệu wiki")
    k = m.group(1).encode()
    raw = base64.b64decode(m.group(2).strip())
    data = json.loads(bytes(c ^ k[i % len(k)] for i, c in enumerate(raw)).decode("utf-8"))
    card = data.get("events-schedule") or {}
    body = card.get("html") or ""
    events = []
    for row in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 3:
            continue
        name, days, hours = cells[0], cells[1], cells[2]
        note = cells[3] if len(cells) > 3 else ""
        hm = re.findall(r"(\d{1,2}:\d{2})", hours)
        start, end = (hm[0].zfill(5), hm[1].zfill(5)) if len(hm) >= 2 else ("", "")
        mode = _mode(name)
        # "Địa Ngục Thứ 5 · Thứ 7 — Thiên Đường Thứ 3 · Thứ 7": tách từng phần thành sự kiện riêng
        parts = [p.strip() for p in re.split(r"\s+[—-]\s+", days)] if "—" in days else [days]
        for p in parts:
            label = re.split(r"\s*(?:Thứ|Chủ nhật|Hằng ngày)", p, maxsplit=1)[0].strip() if len(parts) > 1 else ""
            events.append({"name": ("Tháp " + label) if label else name, "days": p[len(label):].strip() if label else p,
                           "mask": _mask(p), "start": start, "end": end, "note": note, "mode": mode})
    return card.get("chg") or "", merge_extra(events)


def _load_cache():
    try:
        with open(_cache_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _refresh():
    try:
        import urllib.request
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            page = r.read().decode("utf-8", "replace")
        updated, events = parse(page)
        if not events:
            raise ValueError("bảng lịch trống")
        with open(_cache_path(), "w", encoding="utf-8") as f:
            json.dump({"updated": updated, "fetched_at": time.time(), "events": events}, f, ensure_ascii=False)
        _STATE["error"] = ""
    except Exception as e:
        _STATE["error"] = str(e)[:200]
    finally:
        with _LOCK:
            _STATE["refreshing"] = False


def event_schedule(force=False):
    """Trả ngay bản đã lưu; cũ quá MAX_AGE (hoặc force) thì tải lại ở luồng nền — gọi lại sau vài giây để lấy bản mới.
    Chế độ bot tính lại theo _MODES hiện tại (bản lưu cũ từ app cũ cũng có nút Đi ngay mới)."""
    c = _load_cache() or {}
    stale = force in (True, 1, "1", "true") or time.time() - float(c.get("fetched_at") or 0) > MAX_AGE
    with _LOCK:
        if stale and not _STATE["refreshing"]:
            _STATE["refreshing"] = True
            threading.Thread(target=_refresh, name="event-schedule", daemon=True).start()
        refreshing = _STATE["refreshing"]
    return json.dumps({"ok": bool(c.get("events")), "updated": c.get("updated", ""), "fetched_at": c.get("fetched_at", 0),
                       "refreshing": refreshing, "error": _STATE["error"], "events": merge_extra([dict(e, mode=_mode(e.get("name", ""))) for e in c.get("events", []) if not e.get("extra")])},
                      ensure_ascii=False)
