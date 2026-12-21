"""📆 Lịch hoạt động TS Legend theo SERVER game (thay cho wiki cdn.tsmth.org — trang wiki không còn đáng tin cho bot).

Server gửi lúc đăng nhập (và khi một hoạt động mở / đóng) cho từng mã hoạt động (pcap VPN 06/12 → 21/12):
    S:077-001 (4d-01)  ``u16 mã, f64 bắt đầu, f64 kết thúc``  — ngày kiểu OLE (số ngày từ 30/12/1899), giờ UTC, 0 = không có
    S:077-002 (4d-02)  ``u16 mã, u8 trạng thái``             — 0 sắp mở (lần kế tiếp) · 1 đang mở · 2 tắt · 3 sắp mở (báo trước)
Đó là lần mở KẾ TIẾP của từng hoạt động (cái client dùng để vẽ bảng "Hoạt động" và nút Đi). Bot:
  * ``track(pkt)`` (legend_lohk gọi trong luồng đọc) ghi vào $HOME/legend_activity.json: trạng thái mới nhất + học dần
    các khung giờ đã thấy theo thứ trong tuần (server chỉ nói lần kế tiếp, nên đăng nhập vài ngày là đủ cả tuần).
  * ``event_schedule()`` = bảng tuần gốc (SERVER_ACTS, lấy từ hơn 30 file quay 06–21/12) + khung giờ server đã báo;
    hôm nay thì server là chuẩn: hoạt động bị tắt (2) thì ẩn, khung giờ hôm nay server không còn mở thì bỏ.
Hoạt động riêng của server này (Tháp Địa Ngục, Thang Thiên, 40 ải đặc biệt, Vực Sâu…) vào bằng mã ≥ 256 và không
nằm trong S:077-001, nên vẫn theo bảng CUSTOM (chữ server: "Địa Ngục T5+T7 · Thiên Giới T3+T7 · 08:00-23:00").

    event_schedule(force) -> {"ok", "updated", "fetched_at", "refreshing", "error", "source", "events": [
        {name, days: "Thứ 2 · Thứ 6", mask (bit0 = T2 … bit6 = CN), start "08:00" | "", end, note, mode}]}
"""
from __future__ import annotations

import json
import os
import struct
import threading
import time

VN = 7 * 3600
OLE0 = -2209161600              # 30/12/1899 00:00 UTC (epoch giây)
KEEP_SEEN = 28 * 86400          # khung giờ học được giữ 4 tuần
FRESH = 36 * 3600               # trạng thái server cũ hơn thế thì chỉ dùng bảng tuần
_LOCK = threading.Lock()
_MEM = {"data": None, "timer": None}

ALL = 0x7F
# mã S:077-001 -> (tên, chế độ bot, ghi chú, khung giờ gốc [(mask, mở, đóng)]) — mask bit0 = T2 … bit6 = CN, giờ VN.
# Đối chiếu từng lần mở kế tiếp server báo trong pcap 06–21/12 với bảng Hoạt động trong game.
SERVER_ACTS = {
    1: ("Tháp Luyện › Nhị Kiều", "2k", "Leo tháp, qua tầng nào nhận đồ tầng đó (thư)", [(0x44, "08:00", "23:00")]),
    2: ("Lôi Đài › Đội", None, "", [(0x02, "19:00", "21:00")]),
    3: ("Lôi Đài › Loạn Đấu", None, "", [(0x10, "20:00", "22:00")]),
    4: ("Lôi Đài › 40 NPC", "loidai", "Leo 40 tầng đánh NPC", [(0x11, "08:00", "23:00")]),
    5: ("Boss TG", "world", "Cùng đánh boss thế giới — bot đánh ở 📋 Daily", [(ALL, "00:00", "23:30")]),
    20: ("Chiến Trường › Đoàn Chiến", None, "Quân đoàn tranh cứ điểm", [(0x08, "21:30", "22:00")]),
    21: ("Đấu Trường Tử Thần TSL", None, "Lv 100+", [(0x41, "22:00", "23:00")]),
    30: ("Công Thành Chiến", None, "Đại Huyện · Chân Định · Lâm Truy · Lv 120+", [(0x20, "19:00", "21:00")]),
    31: ("Công Thành Chiến", None, "Đại Huyện · Chân Định · Lâm Truy · Lv 120+", [(0x20, "19:00", "21:00")]),
    32: ("Công Thành Chiến", None, "Đại Huyện · Chân Định · Lâm Truy · Lv 120+", [(0x20, "19:00", "21:00")]),
    37: ("Lôi Đài › Tiên Đấu", None, "Lv 65+", [(0x04, "19:00", "21:00")]),
    63: ("Đấu Trường Đỉnh Cao", None, "Đóng tổng kết 04:59–05:01", [(ALL, "05:01", "04:59")]),
    97: ("Đại Chiến Nuốt Chửng", None, "Lv 15+", [(ALL, "12:00", "13:00"), (0x5F, "19:00", "20:00")]),
}

# Không có trong S:077-001 (mã riêng ≥ 256 của server) -> (tên, chế độ, mask, mở, đóng, ghi chú); "" = cả ngày.
CUSTOM = (
    ("Giải máy chủ", None, 0x4A, "08:00", "20:00", "Đăng ký 08:00–19:30, đấu 20:00 · T3 Duo · T5 Đội 5 · CN Đơn"),
    ("18 Tầng Địa Ngục", "dianguc", 0x28, "08:00", "23:00", "Chuyển sinh 3+"),
    ("18 Tầng Thiên Đường", "thienduong", 0x22, "08:00", "23:00", "Chuyển sinh 3+"),
    ("Đường Thiên Giới 40 ải", "thiengioi", 0x22, "08:00", "23:00", "T3 · T7 (T7 đi 1 đường là đủ thưởng) · Lv 15+"),
    ("Đường Địa Ngục 40 ải", "thiengioi", 0x28, "08:00", "23:00", "T5 · T7 (T7 đi 1 đường là đủ thưởng) · Lv 15+"),
    ("Vượt Tam Giới 20 cửa", "tamgioi", ALL, "", "", "Thưởng lần đầu mỗi tuần, làm mới thứ Hai"),
    ("Vực Sâu Địa Tầng", "vucsau", ALL, "", "", "Lv 15+"),
    ("Tháp Luân Hồi", "tower", ALL, "", "", "Lv 15+"),
    ("Boss Đặc Biệt (nhiều cấp)", "bossdb", ALL, "", "", "3 lượt/ngày — bot đánh ở 📋 Daily"),
    ("Săn Ba Đậu Yêu", None, ALL, "", "", "Nộp thẻ ngày/tuần cho Thợ Săn Ba Đậu Yêu"),
)

# Tên -> chế độ bot (bảng cũ còn lưu tên khác) — có chế độ thì bảng hiện nút "Đi ngay".
_MODES = (("40 NPC", "loidai"), ("Boss TG", "world"), ("Boss thế giới", "world"), ("Boss Đặc Biệt", "bossdb"),
          ("Tam Giới", "tamgioi"), ("Luân Hồi", "tower"), ("Vực Sâu", "vucsau"), ("Thiên Giới", "thiengioi"),
          ("Bách Chiến", "bcdb"), ("Nhị Kiều", "2k"), ("Đường Địa Ngục", "thiengioi"), ("40 Ải Đặc Biệt", "thiengioi"),
          ("Tháp Địa Ngục", "dianguc"), ("18 Tầng Địa Ngục", "dianguc"),
          ("Tháp Thiên Đường", "thienduong"), ("18 Tầng Thiên Đường", "thienduong"))


def _mode(name):
    return next((v for key, v in _MODES if key.lower() in name.lower()), None)


def _days(mask):
    if mask == ALL:
        return "Hằng ngày"
    return " · ".join(("Chủ nhật" if i == 6 else "Thứ %d" % (i + 2)) for i in range(7) if mask >> i & 1)


def _path():
    return os.path.join(os.environ.get("HOME") or ".", "legend_activity.json")


def _ole(x):
    """f64 ngày OLE (UTC) -> epoch giây; 0 -> 0."""
    return 0 if not x else int(round(OLE0 + x * 86400))


def _vn(ts):
    """epoch -> (thứ 0 = T2, "HH:MM", số ngày VN)."""
    t = int(ts) + VN
    day = t // 86400
    return (day + 3) % 7, "%02d:%02d" % (t % 86400 // 3600, t % 3600 // 60), day


# ---------- ghi từ gói server ----------
def _load():
    if _MEM["data"] is None:
        try:
            with open(_path(), encoding="utf-8") as f:
                _MEM["data"] = json.load(f)
        except Exception:
            _MEM["data"] = {}
        _MEM["data"].setdefault("acts", {})
        _MEM["data"].setdefault("seen", {})
    return _MEM["data"]


def _flush():
    with _LOCK:
        _MEM["timer"] = None
        d = _MEM["data"]
        if d is None:
            return
        try:
            tmp = _path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, _path())
        except OSError:
            pass


def _learn(d, aid, s, e, now):
    """Nhớ khung giờ một lần mở (theo thứ VN) — chỉ khung < 24 giờ trong vòng 8 ngày (bỏ mốc 'luôn mở')."""
    if not s or not e or e <= s or e - s >= 86400 or s > now + 8 * 86400 or e < now - 8 * 86400:
        return
    wd, a, _ = _vn(s)
    _, b, _ = _vn(e)
    d["seen"].setdefault(str(aid), {})["%d %s" % (wd, a)] = [b, int(now)]


def track(pkt, now=None):
    """Gói thô (pkt[6] = op, pkt[7] = sub, thân từ pkt[9]) — chỉ nhận S:4d-01 / S:4d-02."""
    if len(pkt) < 9 or pkt[6] != 0x4D or pkt[7] not in (1, 2):
        return
    b = bytes(pkt[9:])
    now = time.time() if now is None else now
    with _LOCK:
        d = _load()
        if pkt[7] == 1 and len(b) >= 18:
            aid, a, e = struct.unpack_from("<Hdd", b)
            s, e = _ole(a), _ole(e)
            r = d["acts"].setdefault(str(aid), {})
            r.update(s=s, e=e, at=int(now))
            _learn(d, aid, s, e, now)
        elif pkt[7] == 2 and len(b) >= 3:
            aid, st = struct.unpack_from("<HB", b)
            d["acts"].setdefault(str(aid), {}).update(st=st, at=int(now))
        else:
            return
        d["at"] = int(now)
        if _MEM["timer"] is None:                   # đăng nhập gửi ~45 cặp liền -> ghi file 1 lần
            t = threading.Timer(1.0, _flush)
            t.daemon = True
            _MEM["timer"] = t
            t.start()


# ---------- dựng bảng ----------
def _server_events(d, now):
    today_wd, now_hm, today = _vn(now)
    out = []
    for aid, (name, mode, note, seed) in SERVER_ACTS.items():
        slots = {}
        for mask, a, b in seed:
            slots[(a, b)] = slots.get((a, b), 0) | mask
        for k, (b, at) in (d.get("seen", {}).get(str(aid)) or {}).items():
            if now - at > KEEP_SEEN:
                continue
            wd, a = k.split(" ", 1)
            slots[(a, b)] = slots.get((a, b), 0) | 1 << int(wd)
        r = (d.get("acts") or {}).get(str(aid)) or {}
        fresh = r and now - r.get("at", 0) < FRESH
        if fresh and r.get("st") == 2 and not r.get("s"):
            continue                                # server tắt hẳn (không có giờ mở kế tiếp), vd Lôi Đài Đội từ 19/12
        if fresh and _vn(r.get("at", 0))[2] == today and r.get("s"):
            s, e = r["s"], r.get("e") or 0
            if not (s <= now < e):                  # đang không mở: khung hôm nay mở sau lúc đó mà server không báo -> bỏ
                nxt_day = _vn(s)[2]
                nxt_hm = _vn(s)[1]
                seen_hm = _vn(r["at"])[1]
                for (a, b), mask in list(slots.items()):
                    if not (mask >> today_wd & 1) or a < seen_hm:
                        continue
                    if nxt_day > today or (nxt_day == today and a < nxt_hm):
                        slots[(a, b)] = mask & ~(1 << today_wd)
        for (a, b), mask in slots.items():
            if mask:
                out.append({"name": name, "days": _days(mask), "mask": mask, "start": a, "end": b, "note": note,
                            "mode": mode, "id": aid})
    # cùng tên + cùng khung (Công Thành 30/31/32) -> 1 dòng
    uniq, seen = [], set()
    for ev in out:
        k = (ev["name"], ev["start"], ev["end"], ev["mask"])
        if k not in seen:
            seen.add(k)
            uniq.append(ev)
    return uniq


def build(now=None, data=None):
    now = time.time() if now is None else now
    if data is None:
        with _LOCK:
            data = json.loads(json.dumps(_load()))
    evs = _server_events(data, now)
    for name, mode, mask, a, b, note in CUSTOM:
        evs.append({"name": name, "days": _days(mask), "mask": mask, "start": a, "end": b, "note": note, "mode": mode})
    return evs


def event_schedule(force=False):
    """Bảng tuần + trạng thái server lần đăng nhập TS Legend gần nhất (không cần mạng). ``force`` chỉ đọc lại file."""
    if force in (True, 1, "1", "true"):
        with _LOCK:
            if _MEM["timer"] is None:
                _MEM["data"] = None
    with _LOCK:
        at = int(_load().get("at") or 0)
    now = time.time()
    if not at:
        upd = "chưa đăng nhập TS Legend lần nào — đang dùng bảng tuần có sẵn"
    elif now - at > FRESH:
        upd = "server báo lần cuối %s — đăng nhập TS Legend để cập nhật" % time.strftime("%H:%M %d/%m", time.gmtime(at + VN))
    else:
        upd = "server báo lúc %s" % time.strftime("%H:%M %d/%m", time.gmtime(at + VN))
    return json.dumps({"ok": True, "updated": upd, "fetched_at": at, "refreshing": False, "error": "",
                       "source": "server", "events": build(now)}, ensure_ascii=False)
