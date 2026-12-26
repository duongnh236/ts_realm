"""TS Legend: Vòng Quay (xổ quà) — làm mới bảng tới khi ô siêu cấp là quà mình muốn rồi quay.

Giao thức (capture VPN 15/12 10:35–10:42, game thật):
  * Mở bảng C:048-005 -> S:048-001 bảng 16 ô, mỗi ô 6 byte ``[mã đồ u16][số lượng u8][ô 1..16][hạng u8][00]``.
    Hạng 1 = siêu cấp (1 ô), 2 (2 ô), 5 (3 ô), 8 (10 ô). S:048-006 ``u16`` = số xu quay đang có.
  * Quay: C:048-002 = quay 1 lần (1 xu), C:048-003 = nhân đôi (2 xu), C:048-004 = quay 3 lần (6 xu)
    -> S:048-002 ``[n][ô x n]`` = các ô trúng của bảng TRƯỚC khi quay, rồi S:048-001 bảng mới + S:048-006 xu.
  * Làm mới bảng = UISell sellId 41: C:054-001 ``29 00`` -> S:054-001 ``29 00 01 [giá u32]`` (3 vàng) hoặc
    ``29 00 fe`` (miễn phí); C:054-002 ``02 29 00`` -> S:048-001 bảng mới + S:054-002 ``29 00 01``.
  * Mua xu quay = UISell sellId 11: bằng vật phẩm Xu Vàng (0x79c3) trong túi C:054-001 ``0b 00 [n u16]`` ->
    ``0b 00 ff [mã u16][n u16]``, C:054-002 ``01 0b 00 [ô túi] [n u16]``; bằng vàng C:054-001 ``0b 00 00 00 [n u16]``
    -> ``0b 00 01 [giá u32]`` (9 vàng / xu), C:054-002 ``02 0b 00 00 00 [n u16]``.
"""
from __future__ import annotations

import random
import struct
import threading
import time

from . import legend_lohk as L

OPEN = 0x05
MODES = {"x1": (0x02, 1, "quay 1 lần"), "x2": (0x03, 2, "nhân đôi"), "x3": (0x04, 6, "quay 3 lần")}
SELL_RESET = 41
SELL_COIN = 11
COIN_ITEM = 0x79C3          # Xu Vàng
COIN_PRICE = 9
TOP = 1
TIER_NAME = {1: "siêu cấp", 2: "cao", 5: "khá", 8: "thường"}


def parse_board(body: bytes):
    out = []
    for i in range(0, len(body) - 5, 6):
        iid, qty, pos, tier = struct.unpack_from("<HBBB", body, i)
        out.append({"pos": pos, "item": iid, "qty": qty, "tier": tier})
    return sorted(out, key=lambda e: e["pos"])


def top_cell(board):
    return next((e for e in board or [] if e["tier"] == TOP), None)


def describe(e):
    return "%s x%d" % (L.item_name(e["item"]), e["qty"])


def _human(a, b):
    return random.uniform(a, b)


class Wheel:
    """Theo dõi bảng / xu quay / kết quả trên kết nối TS Legend (bot hoặc VPN)."""

    def __init__(self, c, log=print):
        self.c = c
        self.log = log
        self.board = None
        self.coins = None
        self.cv = threading.Condition()
        self.ev = []                       # ("board"|"hit"|"us1"|"us2", dữ liệu)
        c.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass

    def _on(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = bytes(pkt[9:])
        with self.cv:
            if op == 0x48 and sub == 0x01:
                self.board = parse_board(b)
                self.ev.append(("board", self.board))
            elif op == 0x48 and sub == 0x06 and len(b) >= 2:
                self.coins = struct.unpack_from("<H", b, 0)[0]
            elif op == 0x48 and sub == 0x02 and b:
                self.ev.append(("hit", list(b[1:1 + b[0]])))
            elif op == 0x54:
                u = L.parse_uisell(pkt)
                if u is not None and u["sell"] in (SELL_RESET, SELL_COIN):
                    self.ev.append(("us%d" % u["sub"], u))
            else:
                return
            self.cv.notify_all()

    def _clear(self, *kinds):
        with self.cv:
            self.ev = [e for e in self.ev if e[0] not in kinds]

    def take(self, kind, timeout):
        end = time.time() + timeout
        with self.cv:
            while True:
                for i, (k, v) in enumerate(self.ev):
                    if k == kind:
                        del self.ev[i]
                        return v
                left = end - time.time()
                if left <= 0 or not self.c.alive:
                    return None
                self.cv.wait(min(left, 0.5))

    @property
    def gold(self):
        return getattr(self.c, "gold", None)

    def bag_coins(self):
        items = getattr(self.c, "items", None) or {}
        return sum(q for i, q in list(items.values()) if i == COIN_ITEM and q > 0)

    def _coin_slot(self):
        items = getattr(self.c, "items", None) or {}
        for k in sorted(items):
            i, q = items[k]
            if i == COIN_ITEM and q > 0:
                return k, q
        return None, 0

    def open(self, timeout=6.0):
        self._clear("board")
        self.c.send(0x48, OPEN)
        return self.take("board", timeout)

    def reset(self, max_price=None):
        """Làm mới bảng. -> (giá, bảng mới) ; giá 0 = miễn phí. Lỗi thì raise RuntimeError."""
        self._clear("us1", "us2", "board")
        self.c.send(0x54, 0x01, struct.pack("<H", SELL_RESET))
        q = self.take("us1", 8)
        if q is None:
            raise RuntimeError("server không báo giá làm mới bảng")
        k = q["kind"]
        if k == 0:
            raise RuntimeError("không làm mới được: " + L.SELL_FAIL.get(q.get("reason"), "mã %s" % q.get("reason")))
        price = q.get("money", 0) if k in (1, 2, 3) else 0
        if k not in (1, 2, 3, 254):
            raise RuntimeError("server trả kiểu giá lạ %s" % k)
        if max_price is not None and price > max_price:
            raise RuntimeError("giá làm mới %s vàng vượt giới hạn còn lại %s" % (price, max_price))
        time.sleep(_human(0.15, 0.4))
        self.c.send(0x54, 0x02, struct.pack("<BH", 2, SELL_RESET))
        b = self.take("board", 8)
        r = self.take("us2", 2)
        if b is None or (r is not None and r["kind"] != 1):
            raise RuntimeError("làm mới thất bại%s" % (
                (": " + L.SELL_FAIL.get(r.get("reason"), "mã %s" % r.get("reason"))) if r else ""))
        return price, b

    def spin(self, mode):
        """Quay theo ``mode`` (x1 / x2 / x3). -> list ô trúng (dict của bảng trước khi quay) hoặc None."""
        sub = MODES[mode][0]
        before = self.board or []
        self._clear("hit", "board")
        self.c.send(0x48, sub)
        hit = self.take("hit", 8)
        if hit is None:
            return None
        self.take("board", 3)
        cells = {e["pos"]: e for e in before}
        return [cells.get(p, {"pos": p, "item": 0, "qty": 0, "tier": 0}) for p in hit]

    def buy(self, n, source="auto", max_price=None):
        """Mua ``n`` xu quay: source "bag" (Xu Vàng trong túi), "gold" (9 vàng / xu) hoặc "auto" (túi trước).
        -> dict {ok, source, count, price, added, error}."""
        res = {"ok": False, "source": "", "count": 0, "price": 0, "added": 0, "error": ""}
        slot, slot_q = self._coin_slot()
        if source == "auto":
            source = "bag" if slot is not None else "gold"
        n = int(n)
        if source == "bag":
            if slot is None:
                res["error"] = "trong túi không có Xu Vàng"
                return res
            n = min(n, slot_q)
            args = struct.pack("<H", n)
        else:
            if self.gold is not None:
                n = min(n, self.gold // COIN_PRICE)
            args = struct.pack("<HH", 0, n)
        if n <= 0:
            res["error"] = "không đủ vàng để mua xu" if source == "gold" else "không mua được xu nào"
            return res
        res.update(source=source, count=n)
        before = self.coins
        self._clear("us1", "us2")
        self.c.send(0x54, 0x01, struct.pack("<H", SELL_COIN) + args)
        q = self.take("us1", 8)
        if q is None:
            res["error"] = "server không trả lời khi hỏi giá xu"
            return res
        k = q["kind"]
        if k == 0:
            res["error"] = "server từ chối: " + L.SELL_FAIL.get(q.get("reason"), "mã %s" % q.get("reason"))
            return res
        if k == 255:
            if slot is None:
                res["error"] = "server muốn dùng Xu Vàng trong túi nhưng không thấy ô túi"
                return res
            confirm = struct.pack("<BHB", 1, SELL_COIN, slot) + args
        elif k in (1, 2, 3, 254):
            res["price"] = q.get("money", 0)
            if source == "bag":
                res["error"] = "server đòi trả %s vàng thay vì dùng Xu Vàng trong túi — đã huỷ" % res["price"]
                return res
            if max_price is not None and res["price"] > max_price:
                res["error"] = "giá %s vàng vượt giới hạn %s — đã huỷ" % (res["price"], max_price)
                return res
            confirm = struct.pack("<BH", 2, SELL_COIN) + args
        else:
            res["error"] = "server trả kiểu lạ %s" % k
            return res
        time.sleep(_human(0.2, 0.5))
        self.c.send(0x54, 0x02, confirm)
        r = self.take("us2", 8)
        if r is None:
            res["error"] = "server không trả lời khi mua xu"
            return res
        if r["kind"] != 1:
            res["error"] = "mua thất bại: " + L.SELL_FAIL.get(r.get("reason"), "mã %s" % r.get("reason"))
            return res
        end = time.time() + 3
        while time.time() < end and self.coins == before:
            time.sleep(0.1)
        res["ok"] = True
        res["added"] = (self.coins - before) if self.coins is not None and before is not None else n
        return res


def run(c, want=(), mode="x3", target=1, max_gold=None, max_spins=None, auto_buy=False, buy_gold=0,
        log=print, should_stop=lambda: False, state=None, on_board=None, wheel=None):
    """Làm mới tới khi ô siêu cấp là quà trong ``want`` (rỗng = siêu cấp nào cũng được), rồi quay ``mode``.
    Dừng khi trúng siêu cấp đủ ``target`` lần (0 = không giới hạn), hết vàng ngân sách ``max_gold`` để làm mới,
    hết xu quay (``auto_buy``: mua Xu Vàng trong túi trước, rồi vàng tối đa ``buy_gold``), hoặc bấm Dừng."""
    st = state if state is not None else {}
    st.update({"reason": "", "resets": 0, "free": 0, "spins": 0, "wins": [], "gold_spent": 0, "buy_gold": 0,
               "coins_spent": 0, "bought": 0, "got": {}})
    want = set(want or ())
    w = wheel or Wheel(c, log=log)
    cost, floor = MODES[mode][1], getattr(w, "floor", 0)
    label = MODES[mode][2]

    def good(board):
        t = top_cell(board)
        return t is not None and (not want or t["item"] in want)

    def note(board):
        if on_board:
            try:
                on_board(board)
            except Exception:
                pass

    def stop(reason):
        st["reason"] = reason
        log("⏹ Dừng: " + reason)
        return st

    try:
        if w.open() is None and w.board is None:
            return stop("không mở được bảng Vòng Quay")
        note(w.board)
        t = top_cell(w.board)
        log("🎡 Vòng Quay: %s xu quay, vàng %s, Xu Vàng trong túi %d · siêu cấp hiện tại: %s"
            % (w.coins, w.gold, w.bag_coins(), describe(t) if t else "—"))
        quiet = 0
        while True:
            if should_stop():
                return stop("đã bấm Dừng")
            if not c.alive:
                return stop("mất kết nối")
            if target and len(st["wins"]) >= target:
                return stop("đã trúng siêu cấp %d lần" % len(st["wins"]))
            ok = good(w.board)
            if not ok and (w.coins or 0) >= floor:
                left = None if max_gold is None else max_gold - st["gold_spent"]
                if left is not None and left <= 0:
                    return stop("hết ngân sách vàng làm mới (%d vàng)" % max_gold)
                try:
                    price, b = w.reset(left)
                except RuntimeError as e:
                    return stop(str(e))
                st["resets"] += 1
                st["gold_spent"] += price
                st["free"] += price == 0
                note(b)
                t = top_cell(b)
                quiet += 1
                if good(b) or quiet >= 20:
                    log("🔄 Làm mới lần %d (%s) -> siêu cấp: %s" % (st["resets"], "%d vàng" % price if price else "miễn phí",
                                                                  describe(t) if t else "—"))
                    quiet = 0
                time.sleep(_human(0.6, 1.3))
                continue
            if ok and max_spins is not None and st["spins"] >= max_spins:
                return stop("đủ %d lần quay" % max_spins)
            if (w.coins or 0) < (cost if ok else floor):
                if not auto_buy:
                    return stop("hết xu quay (còn %s, cần %d để %s)" % (w.coins, cost, label))
                need = max(1, cost - (w.coins or 0))
                if w.bag_coins() > 0:
                    res = w.buy(w.bag_coins(), "bag")
                else:
                    left = buy_gold - st["buy_gold"]
                    n = max(need, min(left // COIN_PRICE, 30))
                    if left < need * COIN_PRICE:
                        return stop("hết xu quay và hết ngân sách mua xu (%d/%d vàng)" % (st["buy_gold"], buy_gold))
                    res = w.buy(n, "gold", max_price=left)
                    if res["ok"]:
                        st["buy_gold"] += res["price"]
                if not res["ok"]:
                    return stop("mua xu không được: " + res["error"])
                st["bought"] += res["added"]
                log("🪙 Mua %d xu quay (%s) -> có %s xu" % (res["added"], "Xu Vàng trong túi" if res["source"] == "bag"
                                                           else "%d vàng" % res["price"], w.coins))
                time.sleep(_human(0.5, 1.0))
                continue
            t = top_cell(w.board)
            c0 = w.coins
            try:
                hits = w.spin(mode)
            except RuntimeError as e:                           # bấm trên màn hình (tap_play)
                return stop(str(e))
            if hits is None:
                return stop("server không trả kết quả quay (hết xu?)")
            st["spins"] += 1
            st["coins_spent"] += max(0, (c0 or 0) - (w.coins or 0))
            for e in hits:
                k = L.item_name(e["item"])
                st["got"][k] = st["got"].get(k, 0) + e["qty"] * (2 if mode == "x2" else 1)
            top = [e for e in hits if e["tier"] == TOP]
            log("🎡 %s (siêu cấp: %s) -> %s · còn %s xu" % (label, describe(t),
                                                         ", ".join(("⭐" if e["tier"] == TOP else "") + describe(e)
                                                                   for e in hits), w.coins))
            if top:
                st["wins"].append({"name": describe(top[0]), "time": time.strftime("%H:%M:%S"), "mode": label})
                log("🌟 TRÚNG SIÊU CẤP: %s" % describe(top[0]))
            note(w.board)
            time.sleep(_human(1.0, 2.0))
    finally:
        if wheel is None:
            w.detach()
