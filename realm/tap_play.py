"""🎰 Lật ô và 🎡 Vòng Quay bằng Trợ năng (game 2.7 khoá gói tin): vẫn chạy L.run / W.run như cũ, chỉ thay chỗ gửi gói bằng bấm
nút trong bảng của game.

Bảng "Lật Ô" (client UIPoke) và "Xổ Quà" (UISlotMachine): vị trí nút tính từ layout.json của client. Mỗi cú bấm được nhận ra bằng
gói game gửi, không có gói tức là game chưa làm gì (đang chạy hiệu ứng, hụt chạm) nên bấm lại được:
  lật C:5c-03 [ô] · quay C:48-02 / 03 / 04 · làm mới, nạp xu C:54-01 (hỏi giá) rồi C:54-02 (trả).
Chỗ tốn vàng: server báo giá ở S:54-01 trước, đúng món và trong mức fen đặt mới bấm Có. Bật sẵn "Không hỏi lại" trong bảng thì
game tự trả luôn, bot vẫn chạy và nhanh hơn.

Nạp xu: hộp nhập số chỉ có Max, hoặc để trống = 1. Bot không gõ số: nạp hết bằng Max, hoặc nạp từng xu."""
from __future__ import annotations

import struct
import time

from . import legend_lohk as L
from . import legend_spin as W
from . import tap_eye as EYE
from . import tap_place as PL
from .tap_place import H

ICON = {"latoo": (1556, 619), "vongquay": (1810, 619)}         # chỗ trong menu trên máy của Dương, khi dò icon không chắc
CLOSE = (1971, 127)
FLIP_X, FLIP_Y, FLIP_D = 1200, 554, 145.2                       # tâm bảng 5x5, khoảng cách 2 ô; ô 1 ở góc trái trên
FLIP_NEW, FLIP_COIN = (576, 945), (1794, 849)
SPIN_NEW, SPIN_COIN = (701, 880), (1853, 516)              # nút "Đổi 1 lần"; kế bên (518, 880) là "Tự đổi", ở giữa là khe trống
SPIN = {"x1": (1750, 702), "x2": (1750, 811), "x3": (1750, 920)}
RESET_PRICE = 3                                                 # vàng 1 lần đổi bảng Xổ Quà (file VPN 26/12)
SPIN_SECS = 4.5                                                 # quay + úp bảng xong mới bấm tiếp được
YES, NO = (1924, 944), (724, 944)
MAX_X, INPUT_UP = 1409, {"bag": 102, "gold": 193}               # nút Max: cột x, cao hơn nút đồng ý bao nhiêu px
OK_Y = {"bag": 614, "gold": 728}                                # nút đồng ý của hộp nhập số (hộp mua bằng vàng cao hơn)
BLUE = (62, 155, 238)
SINGLES = 40                                                    # nạp từng xu tối đa chừng này lần cho 1 lần gọi


EDGE, LINES = 58, 20                                            # viền tối của ô cách tâm ô 58 px; thấy từ 20 / 50 viền là bảng đang mở


def tile_xy(tile):
    r, c = divmod(tile - 1, 5)
    return FLIP_X + (c - 2) * FLIP_D, FLIP_Y + (r - 2) * FLIP_D


class Board:
    """Bấm nút trong 1 bảng. ``d``: tap_daily.Daily đang chạy, ``icon``: nút mở bảng trong menu lớn."""

    def __init__(self, d, icon, first=None):
        self.d, self.icon, self.first = d, icon, first
        self.ready = 0.0                                        # trước giờ này game còn chạy hiệu ứng, bấm không ăn

    def grid(self):
        """Bảng 5x5 của Lật Ô đang hiện? Hình nền bảng đổi ngẫu nhiên nên tìm viền ô: vạch 4 px tối hơn cả hai bên."""
        d, k = self.d, self.d.high / H * PL.grow(self.d.ratio)
        if d.eye:
            EYE.settle(CLOSE, d.ratio, d.high, d.gray)
        boxes = []
        for t in L.TILES:
            x, y = tile_xy(t)
            for s in (-1, 1):
                for dx in (EDGE, EDGE - 10, EDGE + 10):
                    fx, fy = PL.place(x + s * dx, y, d.ratio)
                    boxes += [round(fx * d.ratio * d.high), round(fy * d.high), max(1, round(2 * k)), max(2, int(60 * k))]
        v = d.look(boxes)
        if not v or len(v) != 450:
            return False
        lum = [sum(v[i:i + 3]) for i in range(0, 450, 3)]
        return sum(lum[i] < 0.75 * min(lum[i + 1], lum[i + 2]) for i in range(0, 150, 3)) >= LINES

    def show(self):
        """Mở bảng. ``first``: gói game gửi khi bảng mở; bảng Lật Ô không gửi gì nên nhìn hình."""
        d, flip = self.d, self.first is None
        if flip and self.grid():
            return True
        for _i in range(2):
            if not d.menu():                                    # bảng khác đang che: bấm X của nó
                if not d._tap(*CLOSE, wait=0.6) or not d.menu():
                    return False
            t0 = time.time()
            if not d._tap(*d.icon(self.icon, ICON[self.icon]), wait=1.2, where=PL.CORNER):
                return False
            if self.grid() if flip else d.sent(*self.first, t0, 4.0) is not None:
                if not flip and d.eye:
                    d.sleep(0.5)
                    EYE.settle(CLOSE, d.ratio, d.high, d.gray)
                return True
        if flip:                                                # không chắc bằng hình thì bấm thử: gói game gửi sẽ cho biết
            d.say("chưa nhận ra bảng Lật Ô bằng hình, bấm thử")
            return True
        d.why = "bảng Xổ Quà không mở"
        return False

    def press(self, xy, op, sub, secs=8.0):
        """Bấm tới khi game gửi gói (op, sub). -> thân gói; RuntimeError nếu game không làm."""
        d = self.d
        d.got.clear()
        if self.ready > time.time():
            d.sleep(self.ready - time.time())
        for again in (False, True):
            if again and not self.show():                       # bảng bị đóng giữa chừng (vào trận, bị che): mở lại 1 lần
                break
            end = time.time() + secs
            while time.time() < end:
                t0 = time.time()
                if not d._tap(*xy, wait=0.05):
                    if not d.calm():                            # game bị che / đang trong trận: đợi về lại
                        raise RuntimeError(d.why or "đã dừng")
                    break
                b = d.sent(op, sub, t0, 1.3)
                if b is not None:
                    return b
        raise RuntimeError(d.why or "bấm mà game không gửi lệnh (túi đầy? đang mở bảng khác?)")

    def pay(self, sell, most, t0):
        """Game vừa hỏi giá (C:54-01 lúc ``t0``): đọc giá rồi bấm Có. ``most``: vàng tối đa (None = không giới hạn). -> số vàng."""
        d = self.d
        q = d.reply(0x54, 0x01, 0, 8.0)
        if not q or len(q) < 3 or struct.unpack_from("<H", q)[0] != sell:
            raise RuntimeError("server không báo giá")
        kind = q[2]
        if kind == 0:
            raise RuntimeError(L.SELL_FAIL.get(q[3], "mã %d" % q[3]) if len(q) > 3 else "server từ chối")
        price = struct.unpack_from("<I", q, 3)[0] if kind in (1, 2, 3) and len(q) >= 7 else 0
        no = ""
        if kind not in (1, 254, 255):
            no = "server đòi trả kiểu %d, không phải vàng" % kind
        elif most is not None and price > most:
            no = "giá %d vàng vượt mức còn lại %d" % (price, most)
        paid = kind == 254
        end = time.time() + 5.0
        while not paid:                                         # game tự trả ("Không hỏi lại") hoặc hiện hộp hỏi
            if d.sent(0x54, 0x02, t0, 0.3) is not None:
                break
            got = d.see("hoi")
            if got is None or time.time() > end:
                raise RuntimeError(d.why or "không thấy hộp hỏi giá")
            if not got["hoi"]:
                d.sleep(0.2)
                continue
            if no:
                d._tap(*NO, wait=0.4)
                raise RuntimeError(no)
            for _i in range(3):
                if not d._tap(*YES, wait=0.05):
                    raise RuntimeError(d.why or "không bấm được")
                if d.sent(0x54, 0x02, t0, 2.5) is not None:
                    paid = True
                    break
                if not (d.see("hoi") or {}).get("hoi"):
                    break
            if not paid:
                raise RuntimeError("bấm Có mà game không gửi lệnh")
        r = d.reply(0x54, 0x02, 0, 8.0)
        if not r or len(r) < 3 or struct.unpack_from("<H", r)[0] != sell:
            raise RuntimeError("server không trả lời")
        if r[2] != 1:
            raise RuntimeError(L.SELL_FAIL.get(r[3], "mã %d" % r[3]) if len(r) > 3 else "server từ chối")
        return price

    # ---- hộp nhập số xu
    def submit(self, kind):
        """y của nút xanh Đồng Ý trong hộp nhập số đang mở, None = không thấy."""
        d, k = self.d, self.d.high / H * PL.grow(self.d.ratio)
        ys = range(OK_Y[kind] - 48, OK_Y[kind] + 49, 8)
        boxes = []
        for y in ys:
            fx, fy = PL.place(1112, y, d.ratio)
            boxes += [int(fx * d.ratio * d.high), int(fy * d.high), max(2, int(20 * k)), max(2, int(6 * k))]
        v = d.look(boxes)
        if not v or len(v) != 3 * len(ys):
            return None
        hit = [y for i, y in enumerate(ys) if all(abs(p - q) <= 26 for p, q in zip(v[3 * i:3 * i + 3], BLUE))]
        return sum(hit) / len(hit) if len(hit) >= 3 else None

    def insert(self, coin, sell, kind, most_n, all_in, most):
        """Nạp xu 1 lần: ``all_in`` = bấm Max, không thì 1 xu. -> (số xu, số vàng)."""
        d = self.d
        d.got.clear()
        if self.ready > time.time():
            d.sleep(self.ready - time.time())
        if self.submit(kind) is not None:
            raise RuntimeError("màn hình đang có hộp khác, đóng nó rồi chạy lại")
        y = None
        for _i in range(3):
            if not d._tap(*coin, wait=0.6):
                raise RuntimeError(d.why or "không bấm được")
            y = self.submit(kind)
            if y is not None:
                break
        if y is None:
            raise RuntimeError("không thấy hộp nhập số xu")
        if all_in and not d._tap(MAX_X, y - INPUT_UP[kind], wait=0.4):
            raise RuntimeError(d.why or "không bấm được")
        t0 = time.time()
        for _i in range(3):                                     # hộp còn nguyên = hụt chạm
            if not d._tap(1200, y, wait=0.05):
                raise RuntimeError(d.why or "không bấm được")
            b = d.sent(0x54, 0x01, t0, 2.0)
            if b is not None or self.submit(kind) is None:
                break
        if b is None or len(b) < 4 or struct.unpack_from("<H", b)[0] != sell:
            raise RuntimeError("game không gửi lệnh nạp xu")
        n = struct.unpack_from("<H", b, len(b) - 2)[0]          # túi: [số]; vàng: 0, [số]
        return n, self.pay(sell, most if n <= most_n else -1, t0)

    def fill(self, res, coin, sell, n, have, room, unit, gold, most):
        """Nạp ``n`` xu: có xu trong túi thì game chỉ cho dùng xu trong túi. Ghi kết quả vào ``res``."""
        kind = "bag" if have > 0 else "gold"
        top = min(room, have if have > 0 else (gold or 0) // unit)
        n = min(int(n), top)
        res["source"] = kind
        if n <= 0:
            res["error"] = "không đủ vàng để mua xu" if kind == "gold" else "không nạp được xu nào"
            return res
        if n < top and n > SINGLES:
            res["error"] = "nạp %d xu phải gõ số: fen nạp tay trong game, hoặc để trống để nạp hết xu trong túi" % n
            return res
        try:
            while res["count"] < n:
                left = None if most is None else most - res["price"]
                got, price = self.insert(coin, sell, kind, n - res["count"], n == top and not res["count"], left)
                res["count"] += got
                res["price"] += price
                res["ok"] = True
                self.d.sleep(0.4)
        except RuntimeError as e:
            res["error"] = str(e)
        return res


class Furnace:
    """Đóng vai LegendClient cho L.run: đọc từ kết nối VPN, ra lệnh bằng cách bấm."""

    def __init__(self, d, c):
        self.c, self.b = c, Board(d, "latoo")

    def __getattr__(self, name):
        return getattr(self.c, name)

    def flip(self, tile):
        self.c.events.clear()
        try:
            b = self.b.press(tile_xy(tile), 0x5C, 0x03)
        except RuntimeError as e:
            return False, str(e), 0
        r = self.c._take("flip", 8)
        self.b.ready = time.time() + 1.0                        # hiệu ứng lật
        if b and b[0] != tile:
            return False, "bấm ô %d mà game lật ô %d, vị trí nút bị lệch" % (tile, b[0]), 0
        return r

    def super_refresh(self, max_price=None):
        self.c.events.clear()
        t0 = time.time()
        b = self.b.press(FLIP_NEW, 0x54, 0x01)
        if len(b) < 2 or struct.unpack_from("<H", b)[0] != L.SELL_SUPER_REFRESH:
            raise RuntimeError("bấm làm mới mà game hỏi mua món khác")
        price = self.b.pay(L.SELL_SUPER_REFRESH, max_price, t0)
        if self.c._take("board", 8) is None:
            raise RuntimeError("không thấy bảng mới")
        self.b.ready = time.time() + 0.4
        return price

    def topup(self, count, source="auto", max_price=None, timeout=8):
        res = {"ok": False, "source": "", "count": 0, "price": 0, "added": 0, "error": ""}
        c, before = self.c, self.c.counter or 0
        have = c.xu_in_bag()
        if source == "bag" and not have:
            res["error"] = "trong túi không có Xu Đỏ"
            return res
        self.b.fill(res, FLIP_COIN, L.XU_SELL, count, have, L.XU_MAX - before, L.XU_PRICE, c.gold, max_price)
        c.wait(lambda: (c.counter or 0) >= before + res["count"], 3)
        res["added"] = (c.counter or 0) - before
        return res


class Wheel(W.Wheel):
    floor = 1                                                   # game chỉ cho làm mới khi còn ít nhất 1 xu quay

    def __init__(self, d, c, log=print):
        super().__init__(c, log)
        self.b = Board(d, "vongquay", (0x48, W.OPEN))
        self.free = False                                       # vừa quay xong: lần làm mới tới miễn phí

    def open(self, timeout=6.0):
        self._clear("board")
        return self.take("board", timeout) if self.b.show() else None

    def reset(self, max_price=None):
        # "Lần sau không nhắc nữa" đang bật thì bấm là trả luôn: hết mức vàng thì đừng bấm, trừ lượt miễn phí ngay sau khi quay
        if max_price is not None and max_price < RESET_PRICE and not self.free:
            raise RuntimeError("hết mức vàng làm mới")
        self.free = False
        self._clear("us1", "us2", "board")
        t0 = time.time()
        b = self.b.press(SPIN_NEW, 0x54, 0x01, 10.0)
        if len(b) < 2 or struct.unpack_from("<H", b)[0] != W.SELL_RESET:
            raise RuntimeError("bấm làm mới mà game hỏi mua món khác")
        price = self.b.pay(W.SELL_RESET, max_price, t0)
        b = self.take("board", 8)
        if b is None:
            raise RuntimeError("không thấy bảng mới")
        return price, b

    def spin(self, mode):
        before = self.board or []
        self._clear("hit", "board")
        self.b.press(SPIN[mode], 0x48, W.MODES[mode][0], 10.0)
        hit = self.take("hit", 8)
        self.b.ready = time.time() + SPIN_SECS
        if hit is None:
            return None
        self.free = True
        self.take("board", 3)
        cells = {e["pos"]: e for e in before}
        return [cells.get(p, {"pos": p, "item": 0, "qty": 0, "tier": 0}) for p in hit]

    def buy(self, n, source="auto", max_price=None):
        res = {"ok": False, "source": "", "count": 0, "price": 0, "added": 0, "error": ""}
        before, have = self.coins or 0, self.bag_coins()
        if source == "bag" and not have:
            res["error"] = "trong túi không có Xu Vàng"
            return res
        self.b.fill(res, SPIN_COIN, W.SELL_COIN, n, have, 999 - before, W.COIN_PRICE, self.gold, max_price)
        end = time.time() + 3
        while time.time() < end and (self.coins or 0) < before + res["count"]:
            time.sleep(0.1)
        res["added"] = (self.coins or 0) - before
        return res


def play(d):
    """Mục "bảng" của Daily.plan: chạy ``opts["job"](d)`` của lohk_api / spin_api rồi đóng bảng. Luôn trả True: việc này tốn vàng nên
    không được để ``item`` chạy lại từ đầu."""
    try:
        d.opts["job"](d)
        d.done.append(d.opts.get("title") or "xong")
    except Exception as e:
        d.skip.append(str(e))
    if not d.stop and d._ok():
        d.sleep(1.0)
        for _i in range(2):
            if not d._tap(*CLOSE, wait=0.6) or not Board(d, "latoo").grid():
                break
    return True
