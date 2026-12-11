"""TS Legend: 🗼 Tháp Luân Hồi (หอวัฏสงสาร, 100 tầng) — leo từng tầng, thua quá số lần cài đặt thì dừng.

Giao thức (capture PCAPdroid 11/12/2026 09:19, cổng 6613, leo Hỏa tầng 14 -> 34):

  * Tới tháp (người chơi làm trước): C:02-02 ``/หอวัฏ ปราสาท`` ("Đến lâu đài Tháp Luân Hồi") -> S:0c-00 chính mình
    sang map 0xee35 (990, 1270) -> client C:0c-01 (tải map xong); đứng đó ~30s rồi mới bấm NPC (không cần đi bộ).
  * Về: C:44-01 ``u16 map cũ, u8 0`` -> S:0c-00 về map cũ.
  * Mở: C:20-02 ``08`` + C:14-01 ``01 00`` -> S:02-0a hộp thoại (chữ Thái): "100 tầng: chọn hệ — quái mọi tầng
    là hệ đã chọn · đổi hệ mỗi lần vào · tầng đã qua dùng chung mọi hệ · hôm nay: hệ <A> đánh mạnh · hệ <B> đánh
    yếu", nút ``Thổ/Thủy/Hỏa/Phong`` = lệnh chat ``/หอวัฏ ธาตุ 1..4``.
  * Chọn hệ: C:02-02 ``/หอวัฏ ธาตุ <hệ>`` -> S:55-02 bộ đếm 0x02c3 = tầng cao nhất đã qua (tối đa 100) + S:30-03.
  * Bảng xếp hạng tầng: C:30-02 ``u32 tầng`` -> S:30-04 ``u32 tầng, u32 n, n×{L tên, f64 giây}`` (không bắt buộc).
  * Đánh: C:30-01 ``u32 tầng`` rồi C:02-02 ``/หอวัฏ เริ่ม <tầng>`` -> S:0b-fa (vào trận) + S:30-01 ``u8 kq`` (0 = ok).
  * Hết trận: S:0b-00, S:41-0a, S:14-08, rồi S:30-02 ``u32 tầng, u8 kq`` (1 = qua, 0 = thua) + S:55-02 tầng mới.
    Qua thì client đánh luôn tầng sau (30-02/30-01/lệnh "เริ่ม"); thua thì client mở lại từ bước Mở.
  * Thua không mất gì (capture: thua tầng 34 ba lần liên tiếp, vẫn đánh lại được).
"""
from __future__ import annotations

import re
import struct
import time

from . import legend_pb as P

import random

SCENE = 0xEE35                      # lâu đài Tháp Luân Hồi
COUNTER = 0x02C3                    # S:55-0x: tầng cao nhất đã qua (dùng chung mọi hệ)
TOP = 100
ELEMENTS = {1: "Thổ", 2: "Thủy", 3: "Hỏa", 4: "Phong"}
_THAI_EL = {"ดิน": 1, "น้ำ": 2, "ไฟ": 3, "ลม": 4}


def chat_cmd(text):
    """C:02-02 lệnh chat như client: u8 số byte + UTF-16LE + 00 00 (kênh 0x14 đã nằm trong u8 đầu với lệnh boss)."""
    raw = text.encode("utf-16-le")
    return bytes([len(raw)]) + raw + b"\x00\x00"


def weak_element(text):
    """Hệ "đánh yếu" hôm nay trong hộp thoại (ธาตุ<x>ตีเบา) -> 1..4 hoặc None."""
    m = re.search("ธาตุ(ดิน|น้ำ|ไฟ|ลม)ตีเบา", text or "")
    return _THAI_EL.get(m.group(1)) if m else None


def track(c, pkt):
    """S:55-01 (đăng nhập) / S:55-02: bộ đếm u16 mã, u32 giá trị, u32 tối đa -> c.counters."""
    if len(pkt) < 11 or pkt[6] != 0x55 or pkt[7] not in (0x01, 0x02):
        return
    b = bytes(pkt[9:])
    try:
        if pkt[7] == 0x01:
            n, o = struct.unpack_from("<I", b)[0], 4
        else:
            n, o = struct.unpack_from("<H", b)[0], 2
        cs = c.__dict__.setdefault("counters", {})
        for _ in range(n):
            if o + 10 > len(b):
                break
            k, v, mx = struct.unpack_from("<HII", b, o)
            cs[k] = (v, mx)
            o += 10
    except struct.error:
        pass


class _Watch:
    def __init__(self, c):
        self.c = c
        self.ev = []
        self.dialog = ""
        c.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass

    def _on(self, pkt):
        op, sub = pkt[6], pkt[7]
        b = bytes(pkt[9:])
        if op == 0x30 and sub == 0x03:
            self.ev.append(("open", None))
        elif op == 0x30 and sub == 0x01 and b:
            self.ev.append(("start", b[0]))
        elif op == 0x30 and sub == 0x02 and len(b) >= 5:
            self.ev.append(("result", (struct.unpack_from("<I", b)[0], b[4])))
        elif op == 0x02 and sub == 0x0A:
            t = b.decode("utf-8", "replace")
            if "หอวัฏ" in t:
                self.dialog = t
                self.ev.append(("dialog", t))

    def take(self, kind, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            for i, (k, v) in enumerate(self.ev):
                if k == kind:
                    del self.ev[i]
                    return k, v
            time.sleep(0.05)
        return None


def floor_done(c):
    v = (getattr(c, "counters", None) or {}).get(COUNTER)
    return v[0] if v else None


def _human(a, b):
    return random.uniform(a, b)


def run(client, element=0, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None,
        sleep=time.sleep, to_floor=TOP):
    """Leo tháp tới ``to_floor`` (mặc định 100). ``element`` 1..4, 0 = tự chọn hệ "đánh yếu" hôm nay."""
    st = state if state is not None else {}
    st.update(mode="tower", title="Tháp Luân Hồi", state="Đang mở tháp", fights=0, wins=0, losses=0,
              max_losses=max_losses, stages={}, rewards={}, items=[], current=None, why="", floor=None)
    d = P.Dungeon(client, log=log)
    from .legend_smartai import Fighter
    fighter = d.ai = Fighter(client, smart=smart, log=lambda m: log("  🧠 " + m) if fighter.smart else None)
    w = _Watch(client)

    class _Rn:                                    # boss_api đọc st["_runner"].fighter / .d
        pass
    rn = _Rn()
    rn.fighter, rn.d = fighter, d
    st["_runner"] = rn
    el = {"v": element}

    def row(fl):
        r = st["stages"].get(fl)
        if r is None:
            r = st["stages"][fl] = {"name": "Tầng %d" % fl, "done": 0, "max": 1, "fights": 0, "wins": 0,
                                    "losses": 0, "note": ""}
        return r

    def done(why):
        st["why"] = st["state"] = why
        st["current"] = None
        log("===== THÁP LUÂN HỒI: %s — %d trận, thắng %d, thua %d =====" % (why, st["fights"], st["wins"],
                                                                         st["losses"]))
        return st

    vpn = bool(getattr(client, "vpn", False))
    home = {"scene": None}

    def go_tower():
        """Như người chơi: lệnh "Đến lâu đài Tháp Luân Hồi", đợi sang map, đứng 1 lúc rồi mới bấm NPC."""
        if getattr(client, "scene", None) == SCENE:
            return True
        home["scene"] = getattr(client, "scene", None)
        st["state"] = "Đang tới lâu đài Tháp Luân Hồi"
        log("🚶 Tới lâu đài Tháp Luân Hồi…")
        client.send(0x02, 0x02, chat_cmd("/หอวัฏ ปราสาท"))
        end = time.time() + 10
        while time.time() < end and client.alive and getattr(client, "scene", None) != SCENE:
            sleep(0.1)
        if getattr(client, "scene", None) != SCENE:
            log("⚠️ chưa thấy sang map tháp — thử mở tháp tại chỗ")
            return False
        if not vpn:                               # VPN: game tự gửi "tải map xong"
            sleep(_human(1.0, 1.8))
            client.send(0x0C, 0x01)
        wait = _human(6, 12)
        log("🏯 Đã tới tháp — đứng %ds như người rồi mới nói chuyện NPC" % wait)
        sleep(wait)
        return True

    def go_home():
        if home["scene"] and getattr(client, "scene", None) == SCENE and client.alive:
            sleep(_human(3, 8))
            client.send(0x44, 0x01, struct.pack("<HB", home["scene"], 0))
            log("🚶 Rời tháp, về map cũ")

    def open_tower():
        w.ev.clear()
        client.send(0x20, 0x02, b"\x08")
        client.send(0x14, 0x01, b"\x01\x00")
        r = w.take("dialog", 5)
        sleep(_human(1.5, 3.5))                   # đọc hộp thoại rồi mới chọn hệ
        if el["v"] not in ELEMENTS:
            weak = weak_element(r[1] if r else w.dialog)
            el["v"] = weak or 3
            log("🗼 Chọn hệ %s%s" % (ELEMENTS[el["v"]], " (hôm nay hệ này đánh yếu)" if weak else ""))
        client.send(0x02, 0x02, chat_cmd("/หอวัฏ ธาตุ %d" % el["v"]))
        if w.take("open", 6) is None:
            log("⚠️ server chưa mở bảng tháp (S:30-03) — vẫn thử đánh")
        client.send(0x30, 0x02, struct.pack("<I", (floor_done(client) or 0) + 1))
        sleep(_human(1.2, 3.5))

    try:
        go_tower()
        open_tower()
        fl = (floor_done(client) or 0) + 1
        log("🗼 Tháp Luân Hồi · hệ %s · đã qua tầng %s · đánh từ tầng %d tới %d · thua tối đa %s"
            % (ELEMENTS.get(el["v"], "?"), fl - 1, fl, to_floor, max_losses or "∞"))
        while not should_stop():
            if fl > min(TOP, to_floor):
                return done("XONG — đã tới tầng %d" % (fl - 1))
            if st["max_losses"] and st["losses"] >= st["max_losses"]:
                return done("dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            r = row(fl)
            st["current"], st["floor"] = fl, fl
            st["state"] = "Đang đánh tầng %d" % fl
            log("⚔️ Tầng %d: vào đánh…" % fl)
            w.ev.clear()
            d.ev.clear()
            d.turns, d.battle = 0, False
            t0 = time.time()
            client.send(0x30, 0x01, struct.pack("<I", fl))
            sleep(_human(0.9, 2.2))
            client.send(0x02, 0x02, chat_cmd("/หอวัฏ เริ่ม %d" % fl))
            s = w.take("start", 8)
            if s is None:
                r["note"] = "server không trả lời"
                log("❌ Tầng %d: server không trả lời khi vào — mở lại tháp" % fl)
                if not client.alive:
                    return done("mất kết nối")
                st["losses"] += 1
                open_tower()
                continue
            if s[1] != 0:
                r["note"] = "không vào được (mã %d)" % s[1]
                return done("dừng: tầng %d không vào được (mã %d) — hết lượt / chưa đủ điều kiện?" % (fl, s[1]))
            res = None
            end = time.time() + 600
            while time.time() < end and client.alive:
                res = w.take("result", 0.5)
                if res is not None:
                    break
            if res is None:
                return done("mất kết nối" if not client.alive else "quá 10 phút chưa xong tầng %d" % fl)
            got_fl, ok = res[1]
            st["fights"] += 1
            r["fights"] += 1
            secs = int(time.time() - t0)
            if ok:
                st["wins"] += 1
                r["wins"] += 1
                r["done"] = 1
                log("✅ QUA tầng %d (%d lượt, %ds)" % (got_fl, d.turns, secs))
                fl = max(fl, got_fl) + 1
                client.send(0x30, 0x02, struct.pack("<I", got_fl))     # như client: xem bảng tầng vừa qua + tầng sau
                client.send(0x30, 0x02, struct.pack("<I", fl))
                sleep(_human(0.9, 2.0))
            else:
                st["losses"] += 1
                r["losses"] += 1
                log("💀 THUA tầng %d (%d lượt, %ds) — thua %d/%s" % (got_fl, d.turns, secs, st["losses"],
                                                                       st["max_losses"] or "∞"))
                client.send(0x30, 0x02, struct.pack("<I", got_fl))
                sleep(_human(3, 10))
                if not (st["max_losses"] and st["losses"] >= st["max_losses"]):
                    open_tower()                  # như client: thua thì mở lại tháp rồi đánh lại
        return done("dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return done("lỗi: %s" % e)
    finally:
        try:
            if client.alive:
                go_home()
        except Exception:
            pass
        w.detach()
        d.detach()
        fighter.detach()
        st.pop("_runner", None)
