"""TS Legend: 🕳 Vực Sâu Địa Tầng (client 永恆地層 / UIEternalDungeon, chữ Thái ``ห้วงลึก``, 100 tầng) — leo từng tầng.

Giao thức (capture VPN 15/12/2026 23:28–00:15, legend_vpn_20261215_232802.pcap, cổng 6613, đi 1 mình tầng 2 -> 38,
không thua lần nào). Cùng bộ gói op 0x30 với 🗼 Tháp Luân Hồi (realm/legend_luanhoi.py), khác cách mở + lệnh chat:

  * Mở: C:4d-03 ``0c 01`` (hoạt động 12, không đổi map) -> S:55-02 bộ đếm 0x02c3 (tầng cao nhất, tối đa 100)
    + S:02-0a ``\\x01oM268`` + ``\\x01oP`` (thưởng từng tầng ``tầng=mã*số,…;``) + ``\\x01oT`` (``b<tầng đã qua tuần
    này>,s0,a0,e0,c0,p1;`` + 5 quái mỗi tầng, ``*`` = boss tầng chẵn chục) + S:30-03 (mở bảng).
  * Bảng xếp hạng: C:30-02 ``u32 tầng`` -> S:30-04 ``u32 tầng, u32 n, n×{L tên, f64 giây}`` (client hỏi, không bắt buộc).
  * Đánh: C:30-01 ``u32 tầng`` -> S:02-0a ``\\x01oS\\x1f<tầng>\\x1f/ห้วงลึก เริ่ม <tầng>\\x1f<tên>\\x1f<ghi chú>`` +
    ``\\x1e``{``item\\x1f<mã>\\x1f\\x1f×n - …`` | luật tầng ``strong/weak/elementUp/burn/poison\\x1f…``} (hộp thoại "Đọc
    trước khi vào trận"); người chơi bấm vào -> C:02-02 lệnh chat trong hộp thoại -> S:0b-fa + S:30-01 ``u8 kq``
    (0 = vào được; theo client Lua: 3 = đang tổ đội, 4 = không đủ điều kiện).
  * Hết trận: S:0b-00 -> S:53-01 thư thưởng (lần đầu thắng tầng trong tuần) -> ``\\x01oT b<tầng mới>`` -> S:30-02
    ``u32 tầng, u8 kq`` (1 = qua). Client hỏi bảng tầng vừa qua + tầng kế rồi đánh tiếp ngay.
  * Thưởng: mỗi tầng 1 lần mỗi tuần qua thư; tầng chẵn chục thêm ``thưởng lần đầu qua tầng (một lần)``. Tầng đặc
    biệt 5/15/25/35… có luật đổi mỗi ngày (hệ mạnh hơn, bị thiêu đốt / trúng độc khi vào trận…).
  * Chưa có capture: thua (đoán như Luân Hồi: S:30-02 kq 0, đánh lại được), reset tốn KNB, cường hoá năng lực
    (C:30-02 ở client Lua — trên server này C:30-02 lại là xem bảng xếp hạng) -> bot không đụng tới.
"""
from __future__ import annotations

import random
import re
import struct
import time

from . import legend_pb as P
from .legend_events import parse_msg
from .legend_luanhoi import COUNTER, chat_cmd
from .legend_smartai import fight_label

ACT = b"\x0c\x01"                    # C:4d-03 thân y như client
TOP = 100
START = "/ห้วงลึก เริ่ม %d"
TITLE = "Vực Sâu Địa Tầng"
CODES = {3: "đang trong tổ đội — rời đội rồi chạy lại", 4: "chưa đủ điều kiện (cấp / chưa mở tính năng)"}
RULES = {"burn": "bị thiêu đốt khi vào trận", "poison": "trúng độc khi vào trận"}


def parse_best(text):
    """``\\x01oTb12,s0,…`` -> 12 (tầng cao nhất đã qua tuần này). Từ 25/12 có thêm ``w``: số đó mới là tầng đã qua tuần
    này (đánh xong tầng 1: ``b50`` giữ nguyên, ``w0`` -> ``w1``)."""
    m = re.match(r"\x01oT[^;]*\bw(\d+)", text or "") or re.match(r"\x01oTb(\d+)", text or "")
    return int(m.group(1)) if m else None


def parse_prizes(text):
    """``\\x01oP1=55501*20;10=46730*1,34595*1;…`` -> {tầng: [(mã, số)]}."""
    if not (text or "").startswith("\x01oP"):
        return None
    out = {}
    for part in text[3:].split(";"):
        fl, _, items = part.partition("=")
        if not fl.strip().isdigit():
            continue
        lst = []
        for it in items.split(","):
            iid, _, n = it.partition("*")
            if iid.strip().isdigit():
                lst.append((int(iid), int(n) if n.strip().isdigit() else 1))
        out[int(fl)] = lst
    return out


def parse_floor(text):
    """Hộp thoại trước trận ``\\x01oS…`` -> {"floor", "cmd", "name", "items": [(mã, số, ghi chú)], "rules": [chữ]}."""
    if not (text or "").startswith("\x01oS"):
        return None
    parts = text.split("\x1e")
    head = parts[0].split("\x1f")
    if len(head) < 3 or not head[1].strip().isdigit():
        return None
    r = {"floor": int(head[1]), "cmd": head[2].strip(), "name": head[3].strip() if len(head) > 3 else "",
         "items": [], "rules": []}
    for p in parts[1:]:
        f = p.split("\x1f")
        if f[0] == "item" and len(f) > 1 and f[1].strip().isdigit():
            m = re.search(r"×\s*(\d+)", f[3] if len(f) > 3 else "")
            r["items"].append((int(f[1]), int(m.group(1)) if m else 1, f[3] if len(f) > 3 else ""))
        elif f[0] not in ("strong", "weak") and len(f) > 2:       # strong/weak = luật cả ngày, lặp lại mọi tầng
            r["rules"].append(RULES.get(f[0]) or f[2].strip())
    return r


def _human(a, b):
    return random.uniform(a, b)


def _iname(iid):
    try:
        from .legend_lohk import item_name
        return item_name(iid) or "đồ %d" % iid
    except Exception:
        return "đồ %d" % iid


class _Watch:
    def __init__(self, c):
        self.c = c
        self.ev = []
        self.best = None
        self.prizes = {}
        self.day = ""                    # luật cả ngày (strong / weak) để log 1 lần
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
            r = parse_msg(pkt)
            if r is None or not r[1].startswith("\x01o"):
                return
            s = r[1]
            if s.startswith("\x01oT"):
                v = parse_best(s)
                if v is not None:
                    self.best = v
            elif s.startswith("\x01oP"):
                self.prizes = parse_prizes(s) or self.prizes
            elif s.startswith("\x01oS"):
                f = parse_floor(s)
                if f is not None:
                    if not self.day:
                        self.day = " · ".join(p.split("\x1f")[2] for p in s.split("\x1e")[1:]
                                              if p.split("\x1f")[0] in ("strong", "weak") and len(p.split("\x1f")) > 2)
                    self.ev.append(("floor", f))

    def take(self, kind, timeout, pred=None):
        end = time.time() + timeout
        while True:
            for i, (k, v) in enumerate(self.ev):
                if k == kind and (pred is None or pred(v)):
                    del self.ev[i]
                    return k, v
            if time.time() >= end or not self.c.alive:
                return None
            time.sleep(0.05)


def run(client, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None, sleep=time.sleep,
        to_floor=TOP):
    """Leo Vực Sâu Địa Tầng từ tầng kế tới ``to_floor`` (mặc định 100); thua đủ ``max_losses`` lần thì dừng (0 = không
    giới hạn). Không reset tầng / cường hoá (tốn KNB, chưa có capture)."""
    st = state if state is not None else {}
    st.update(mode="vucsau", title=TITLE, state="Đang mở Vực Sâu", fights=0, wins=0, losses=0,
              max_losses=max_losses, stages={}, rewards={}, items=[], current=None, why="", floor=None)
    top = max(1, min(TOP, int(to_floor or TOP)))
    d = P.Dungeon(client, log=log)
    from .legend_smartai import Fighter
    fighter = d.ai = Fighter(client, smart=smart, log=lambda m: log("  🧠 " + m) if fighter.smart else None)
    w = _Watch(client)

    class _Rn:                                    # boss_api đọc st["_runner"].fighter / .d
        pass
    rn = _Rn()
    rn.fighter, rn.d = fighter, d
    st["_runner"] = rn
    got = {}                                      # mã đồ -> số (thưởng qua thư)

    def row(fl):
        r = st["stages"].get(fl)
        if r is None:
            r = st["stages"][fl] = {"name": "Tầng %d" % fl, "done": 0, "max": 1, "fights": 0, "wins": 0,
                                    "losses": 0, "note": ""}
        return r

    def done(why):
        st["why"] = st["state"] = why
        st["current"] = None
        log("===== VỰC SÂU ĐỊA TẦNG: %s — %d trận, thắng %d, thua %d =====" % (why, st["fights"], st["wins"],
                                                                           st["losses"]))
        return st

    def best():
        if w.best is not None:
            return w.best
        v = (getattr(client, "counters", None) or {}).get(COUNTER)
        return v[0] if v else None

    def prize_text(fl):
        return ", ".join("%s ×%d" % (_iname(i), n) for i, n in w.prizes.get(fl, []))

    def open_ui():
        """C:4d-03 như bấm Vực Sâu trong bảng Hoạt động -> bảng thưởng + tầng đã qua + S:30-03."""
        w.ev.clear()
        w.best = None
        client.send(0x4D, 0x03, ACT)
        ok = w.take("open", 6) is not None
        sleep(_human(1.2, 3.0))                   # xem bảng như người rồi mới bấm tầng
        return ok

    def add_reward(fl):
        for iid, n in w.prizes.get(fl, []):
            got[iid] = got.get(iid, 0) + n
        st["items"] = [{"name": _iname(i) + " (thư)", "got": n, "bag": 0} for i, n in got.items()]

    try:
        if not open_ui():
            if not client.alive:
                return done("mất kết nối")
            if not open_ui():
                return done("dừng: server không mở Vực Sâu Địa Tầng (S:30-03) — chưa mở tính năng / đang trong "
                            "phó bản / trận?")
        b = best() or 0
        fl = b + 1
        for i in range(max(1, fl - 3), fl):
            row(i)["done"] = 1
        log("🕳 %s · đã qua tầng %d tuần này · đánh từ tầng %d tới %d · %s · thua tối đa %s"
            % (TITLE, b, fl, top, fight_label(client, fighter.smart), max_losses or "∞"))
        while not should_stop():
            if fl > top:
                return done("XONG — đã qua tầng %d" % (fl - 1))
            if st["max_losses"] and st["losses"] >= st["max_losses"]:
                return done("dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            r = row(fl)
            pz = prize_text(fl)
            st["current"], st["floor"] = fl, fl
            st["state"] = "Đang đánh tầng %d/%d%s" % (fl, TOP, (" · thưởng: " + pz) if pz else "")
            w.ev.clear()
            d.ev.clear()
            d.turns, d.battle = 0, False
            t0 = time.time()
            client.send(0x30, 0x01, struct.pack("<I", fl))
            f = w.take("floor", 6, lambda v: v["floor"] == fl)
            cmd = (f[1]["cmd"] if f and f[1]["cmd"].startswith("/") else "") or START % fl
            if f is not None:
                if w.day and not st.get("_day_logged"):
                    st["_day_logged"] = 1
                    log("📜 Luật hôm nay: " + w.day)
                rules = f[1]["rules"]
                log("⚔️ Tầng %d%s%s" % (fl, (" · ⚠️ " + "; ".join(rules)) if rules else "",
                                        (" · 🎁 " + pz) if pz else ""))
                sleep(_human(1.5, 3.5) if rules else _human(0.8, 2.0))      # đọc hộp thoại rồi mới bấm vào trận
            else:
                log("⚔️ Tầng %d: không thấy hộp thoại trước trận — vẫn gửi lệnh vào" % fl)
                sleep(_human(0.6, 1.2))
            client.send(0x02, 0x02, chat_cmd(cmd))
            s = w.take("start", 8)
            if s is None:
                r["note"] = "server không trả lời"
                if not client.alive:
                    return done("mất kết nối")
                log("❌ Tầng %d: server không trả lời khi vào — mở lại bảng" % fl)
                st["losses"] += 1
                r["losses"] += 1
                sleep(_human(2, 4))
                open_ui()
                nb = best()
                fl = (fl - 1 if nb is None else nb) + 1
                continue
            if s[1] != 0:
                r["note"] = "không vào được (mã %d)" % s[1]
                return done("dừng: tầng %d không vào được (mã %d) — %s" % (
                    fl, s[1], CODES.get(s[1], "hết lượt / chưa đủ điều kiện?")))
            res = None
            ended = None
            end = time.time() + 900
            while time.time() < end and client.alive:
                res = w.take("result", 0.5)
                if res is not None:
                    break
                if d.battle or fighter.battle:
                    ended = None
                elif ended is None:
                    ended = time.time()
                elif time.time() - ended > 20:            # hết trận mà không có S:30-02: hỏi lại bảng
                    break
            if res is None and client.alive and time.time() < end:
                open_ui()
                nb = best()
                res = ("result", (fl, 1 if (nb or 0) >= fl else 0)) if nb is not None else None
                if res is not None:
                    log("ℹ️ Tầng %d: không thấy gói kết quả — bảng ghi đã qua tầng %s" % (fl, nb))
            if res is None:
                return done("mất kết nối" if not client.alive else "quá lâu chưa xong tầng %d" % fl)
            got_fl, ok = res[1]
            st["fights"] += 1
            r["fights"] += 1
            secs = int(time.time() - t0)
            if ok:
                st["wins"] += 1
                r["wins"] += 1
                r["done"] = 1
                add_reward(got_fl)
                log("✅ QUA tầng %d (%d lượt, %ds)%s" % (got_fl, d.turns, secs,
                                                        (" · 📬 " + prize_text(got_fl)) if w.prizes.get(got_fl) else ""))
                fl = max(fl, got_fl) + 1
                client.send(0x30, 0x02, struct.pack("<I", got_fl))     # như client: xem bảng tầng vừa qua + tầng kế
                if fl <= TOP:
                    client.send(0x30, 0x02, struct.pack("<I", fl))
                sleep(_human(1.0, 2.5))
            else:
                st["losses"] += 1
                r["losses"] += 1
                log("💀 THUA tầng %d (%d lượt, %ds) — thua %d/%s" % (got_fl, d.turns, secs, st["losses"],
                                                                       st["max_losses"] or "∞"))
                client.send(0x30, 0x02, struct.pack("<I", got_fl))
                sleep(_human(3, 8))
                if not (st["max_losses"] and st["losses"] >= st["max_losses"]):
                    open_ui()                     # như Luân Hồi: thua thì mở lại bảng rồi đánh lại tầng đó
                    nb = best()
                    fl = (fl - 1 if nb is None else nb) + 1
        return done("dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return done("lỗi: %s" % e)
    finally:
        w.detach()
        d.detach()
        fighter.detach()
        st.pop("_runner", None)
        st.pop("_day_logged", None)
