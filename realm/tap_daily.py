"""📋 Daily bằng Trợ năng (game 2.7 khoá gói tin): quét phó bản đội / đơn còn lượt, nhận + phái lại Vận tiêu.

Chỉ bấm nút trong bảng, không đi đường, không vào trận. Mỗi cú bấm có hậu quả (Quét, Có, Nhận, Xuất phát) đều nhìn màn hình
trước (``SEE``: màu vài vùng nhỏ, TapService.colors) và không bấm mù lần 2, vì chỗ đó lúc khác là nút tốn vàng: "Có" nằm gần
trùng "Mua thêm", "Nhận" lúc chuyến chưa xong là "Tăng Tốc". Không chắc thì dừng. Kết quả đọc từ gói tin qua VPN:
  C:2f-05 [mã u16] -> S:2f-05 (quét) · C:56-05 [chỗ] -> S:56-05 01 (nhận) · C:56-02 [ô tướng] -> S:56-02 01 (phái).
Làm xong mục nào game tự nhận quà nhiệm vụ ngày của mục đó (C:5b-02), bot khỏi bấm.

Vị trí đo trên màn 2400x1080 ngày 25/12.
"""
from __future__ import annotations

import struct
import threading
import time

from . import legend_pb as P
from .tap_setup import H, Setup

VIP = {16: 3, 17: 5}                        # quét nhanh khoá theo cấp VIP: phải vào đánh
MENU, PB_BTN, ESC_BTN = (2330, 1010), (1552, 1000), (1682, 872)
CARD = [(x, y) for y in (264, 444, 624) for x in (900, 1660)]
# loại -> (tab, nút Quét nhanh, thứ tự thẻ: các mã phó bản của thẻ)
PB = {"team": ((720, 172), (1368, 940), [(1,), (14,), (15,), (16,), (17,)]),
      "solo": ((952, 172), (1620, 940), [(2, 3, 4, 5), (6, 7, 8, 9), (10, 11, 12, 13)])}
SLOT_X = (620, 1006, 1392)                  # 3 chỗ vận tiêu miễn phí; chỗ 4 phải mua, không đụng

TOL = 14                                    # lệch cho phép mỗi kênh màu; nền bảng gần như không đổi giữa các ảnh
# tên -> [(x, y, rộng, cao, (R, G, B) lúc ĐÚNG)], mọi vùng phải đúng. Đo trên ~100 ảnh màn hình thật ngày 25/12.
SEE = {
    "menu": [(1712, 1016, 24, 24, (254, 252, 226)), (1808, 338, 24, 24, (232, 224, 187))],
    "pb": [(448, 42, 60, 24, (156, 204, 246))],                     # khung "Bảng nhiệm vụ", không có hộp thoại
    "hoi": [(740, 1015, 60, 24, (75, 77, 86)), (1100, 930, 60, 24, (247, 252, 248))],     # hộp xác nhận quét
    "tab_team": [(644, 196, 24, 12, (63, 174, 241))],
    "tab_solo": [(876, 196, 24, 12, (64, 175, 242))],
    "quet_team": [(1276, 940, 24, 24, (115, 162, 224))],            # xám 147,151,156 = khoá VIP
    "quet_solo": [(1530, 940, 24, 24, (135, 167, 220))],
    "vantieu": [(1955, 146, 60, 24, (110, 133, 125))],
    "nhan": [(1754, 898, 60, 24, (74, 157, 228))],                  # Tăng Tốc (tốn vàng) = 124,157,184
    "trong": [(1754, 898, 60, 24, (223, 232, 234)), (1662, 620, 60, 24, (229, 241, 241))],
    "xuatphat": [(1412, 808, 60, 24, (70, 164, 231))],
}
for _k in range(5):                         # thẻ thứ k đang chọn (nền vàng)
    SEE["the%d" % _k] = [((952, 1660)[_k % 2] + 208, 300 + 180 * (_k // 2), 60, 24, (255, 244, 214))]


def _colors(boxes):
    try:
        from java import jarray, jclass, jint
        svc = jclass("com.fen.tsrealm.TapService")
        for again in (True, False):
            v = svc.colors(jarray(jint)(boxes))
            if v is not None:
                return [int(x) for x in v]
            if again:
                time.sleep(0.8)             # chụp dày quá thì Android từ chối (có máy bắt cách nhau 1 giây)
    except Exception:
        pass
    return None


class Daily(Setup):
    def __init__(self, tap, look=None, **kw):
        super().__init__(tap, **kw)
        self.look = look or _colors
        self.high = int(H)

    def say(self, m):
        self.state = m
        self.t._line("📋 " + m)

    # ---- nhìn
    def see(self, *names):
        """{tên: đúng?} theo màu trên màn hình; không chụp được thì None."""
        boxes, k = [], self.high / H
        areas = [(n, a) for n in names for a in SEE[n]]
        for _n, (x, y, w, h, _c) in areas:
            fx, fy = self._at(x, y)
            boxes += [int(fx * self.ratio * self.high), int(fy * self.high), max(2, int(w * k)), max(2, int(h * k))]
        v = self.look(boxes)
        if not v or len(v) != 3 * len(areas):
            self.why = "không chụp được màn hình: tắt rồi bật lại Trợ năng cho TS Realm"
            return None
        out, self.rgb = {n: True for n in names}, {}
        for i, (n, a) in enumerate(areas):
            c = tuple(v[3 * i:3 * i + 3])
            self.rgb.setdefault(n, []).append(c)
            if any(abs(p - q) > TOL for p, q in zip(c, a[4])):
                out[n] = False
        return out

    def wait_see(self, name, secs=5.0, want=True):
        """Đợi vùng ``name`` thành ``want``."""
        end = time.time() + secs
        while True:
            if not self._ok():
                return False
            got = self.see(name)
            if got is None:
                return False
            if got[name] == want:
                return True
            if time.time() > end:
                self.why = "màn hình không như dự tính (%s %s)" % (name, self.rgb[name])
                return False
            self.sleep(0.1)

    def tap_see(self, xy, name, wait=0.25):
        """Bấm nút vô hại (mở menu, đổi tab, chọn thẻ…) rồi đợi thấy ``name``; không thấy thì bấm lại 1 lần."""
        for secs in (3.0, 5.0):
            if not self._tap(*xy, wait=wait):
                return False
            if self.wait_see(name, secs):
                return True
        return False

    # ---- gói
    def sent(self, op, sub, since, secs):
        """Thân gói game gửi sau ``since``, hoặc None."""
        end = time.time() + secs
        while True:
            for at, o, s, b in list(self.taps.out):
                if at >= since and (o, s) == (op, sub):
                    return b
            if time.time() > end:
                return None
            self.sleep(0.1)

    def reply(self, op, sub, n0, secs):
        end = time.time() + secs
        while True:
            for o, s, b in self.got[n0:]:
                if (o, s) == (op, sub):
                    return b
            if time.time() > end:
                return None
            self.sleep(0.1)

    def _listen(self, pkt):
        if pkt[6] in (0x2F, 0x56, 0x1F):
            self.got.append((pkt[6], pkt[7], bytes(pkt[9:])))

    # ---- mở bảng
    def menu(self):
        got = self.see("menu")
        if got is None:
            return False
        return got["menu"] or self.tap_see(MENU, "menu", 0.4)

    def open(self, btn, name, op, sub):
        for secs in (3.0, 5.0):                             # hụt chạm thì bấm lại 1 lần
            t0 = time.time()
            if not self.menu() or not self._tap(*btn, wait=0.1):
                return False
            if self.sent(op, sub, t0, secs) is not None:
                return self.wait_see(name)
        self.why = "bảng %s không mở" % name
        return False

    # ---- quét phó bản
    def sweep(self, kind):
        tab, btn, cards = PB[kind]
        used = P.daily_used(self.t.c, [i for c in cards for i in c])
        if used is None:
            self.skip.append("chưa biết PB nào còn lượt, đăng nhập lại game khi VPN đang bật")
            return True
        todo = []
        for k, ids in enumerate(cards):
            left = [i for i in ids if used.get(i) is False]
            if left and left[0] in VIP:
                self.skip.append("%s cần VIP%d để quét" % (P.DUNGEONS[left[0]]["name"], VIP[left[0]]))
            elif left:
                todo.append((k, ids))
        if not todo:
            return True
        if not self.pb_open:
            if not self.open(PB_BTN, "pb", 0x2F, 0x01):
                return False
            self.pb_open = True
        got = self.see("tab_" + kind)                       # bảng nhớ tab lần trước: đúng tab rồi thì khỏi bấm
        if got is None or not (got["tab_" + kind] or self.tap_see(tab, "tab_" + kind)):
            return False
        for k, ids in todo:
            name = P.DUNGEONS[ids[0]]["name"]
            if not self.tap_see(CARD[k], "the%d" % k):
                return False
            if not self.wait_see("quet_" + kind, 1.5):
                if not self._ok():
                    return False
                self.why = ""
                self.skip.append("%s không quét được" % name)
                continue
            if not self.tap_see(btn, "hoi"):
                return False
            t0, n0 = time.time(), len(self.got)
            if not self._tap(1924, 944, 0.1):                       # Có
                return False
            b = self.sent(0x2F, 0x05, t0, 3.0)
            # game chưa gửi lệnh mà hộp hỏi còn nguyên = hụt chạm: bấm lại đúng 1 lần
            if b is None and (self.see("hoi") or {}).get("hoi"):
                if not self._tap(1924, 944, 0.1):
                    return False
                b = self.sent(0x2F, 0x05, t0, 3.0)
            r = self.reply(0x2F, 0x05, n0, 4.0) if b else None
            if not r:
                self.why = "%s: game không gửi lệnh quét" % name
                return False
            did = struct.unpack_from("<H", b)[0] if len(b) >= 2 else 0
            if r[0] == 0:
                self.swept += 1
                self.say("✓ quét %s" % P.DUNGEONS.get(did, {}).get("name", name))
            else:
                self.skip.append("%s: %s" % (name, P.RESULT.get(r[0], "lỗi %d" % r[0])))
            if not self.wait_see("hoi", want=False):
                return False
            self.sleep(0.2)
        return True

    # ---- vận tiêu
    def trips(self, b):
        """S:56-03 -> {chỗ: giờ xong (OLE)} chỉ chỗ đang có chuyến."""
        out = {}
        for k in range(b[0] if b else 0):
            r = b[1 + 21 * k:22 + 21 * k]
            if len(r) < 21:
                break
            end = struct.unpack_from("<d", r, 9)[0]
            if end > 0:
                out[r[0]] = end
        return out

    def escort(self):
        from .daily_api import _ole_now
        n0 = len(self.got)
        if not self.open(ESC_BTN, "vantieu", 0x56, 0x01):
            return False
        b = self.reply(0x56, 0x03, n0, 3.0)
        if b is None:
            self.why = "không đọc được các chuyến vận tiêu"
            return False
        trips = self.trips(b)
        took = sent = 0
        for slot in (1, 2, 3):
            end = trips.get(slot)
            if end is not None and end > _ole_now():
                self.skip.append("vận tiêu chỗ %d còn %d phút" % (slot, (end - _ole_now()) * 1440 + 1))
                continue
            if not self._tap(SLOT_X[slot - 1], 276, 0.4):
                return False
            if end is not None:
                if not self.wait_see("nhan"):                       # cùng chỗ này lúc chưa xong là Tăng Tốc (tốn vàng)
                    return False
                n0 = len(self.got)
                if not self._tap(1680, 892, 0.1):
                    return False
                r = self.reply(0x56, 0x05, n0, 4.0)
                if not r or r[0] != 1:
                    self.why = "nhận vận tiêu chỗ %d không được%s" % (slot, ": túi đầy" if r and r[0] == 5 else "")
                    return False
                took += 1
                self.say("✓ nhận vận tiêu chỗ %d" % slot)
                self.sleep(0.6)
                if not self._tap(SLOT_X[slot - 1], 276, 0.4):       # nhận xong bảng tự nhảy sang chuyến khác
                    return False
            # phái lại: dùng tướng game gợi ý sẵn (đứng đầu danh sách). Hết lượt miễn phí thì game mời mua: không bấm
            used, most = (getattr(self.t.c, "counters", None) or {}).get(8, (99, 0))
            if used >= most:
                if not self.full:
                    self.full = True
                    self.skip.append("vận tiêu hết lượt phái miễn phí hôm nay")
                continue
            if not self.wait_see("trong") or not self.tap_see((1682, 586), "xuatphat"):
                return False
            n0 = len(self.got)
            if not self._tap(1472, 776, 0.1):
                return False
            r = self.reply(0x56, 0x02, n0, 4.0)
            if not r or r[0] != 1:
                self.why = "phái vận tiêu chỗ %d không được" % slot
                return False
            sent += 1
            self.say("✓ phái vận tiêu chỗ %d" % slot)
            self.sleep(0.4)
        if took or sent:
            self.done.append("vận tiêu nhận %d, phái %d" % (took, sent))
        return self._tap(1955, 146, 0.4)

    # ---- chạy
    def _run(self):
        from . import tap_fight as TF
        self.began, self.why, self.slow = time.time(), "", 0
        self.got, self.done, self.skip = [], [], []
        self.pb_open = self.full = False
        self.swept = 0
        if self.ratio is None:
            self.ratio, self.high = float(TF._java("ratio")), int(TF._java("high"))
        c = self.t.c
        c.listeners.append(self._listen)
        try:
            self.say("bắt đầu, đừng chạm màn hình")
            ok = self.sweep("team") and self.sweep("solo")
            if ok and self.pb_open:
                ok = self._tap(2002, 66, 0.5)
            ok = ok and self.escort()
            if ok and (self.see("menu") or {}).get("menu"):
                self._tap(*MENU, wait=0.3)
        finally:
            c.listeners.remove(self._listen)
        if self.swept:
            self.done.insert(0, "quét %d phó bản" % self.swept)
        for m in self.skip:
            self.say("· " + m)
        self.say(("✅ " if ok else "⏹ ngưng: %s. " % (self.why or "không rõ")) + ("đã " + ", ".join(self.done) if self.done else "không có gì để làm"))


_RUN = None


def running():
    return _RUN is not None and _RUN.running


def toggle(tap):
    """Bấm 📋 Daily: chạy; đang chạy thì dừng. -> (ok, câu báo)."""
    global _RUN
    from . import tap_fight as TF
    from . import tap_setup as TS
    if running():
        _RUN.stop = True
        return True, "đang dừng"
    if tap is None or not tap.c.alive:
        return False, "chưa thấy game nối server (bật VPN trước khi đăng nhập game)"
    if not TF.ready():
        return False, "bật Trợ năng cho TS Realm trước"
    if tap.fighter is not None and tap.fighter.battle:
        return False, "đang trong trận, đánh xong hãy bấm"
    if TS.running():
        return False, "đang cài phím, đợi xong đã"
    _RUN = Daily(tap)
    _RUN.running = True
    threading.Thread(target=_RUN.run, daemon=True, name="tap-daily").start()
    return True, "bắt đầu"
