"""TS Legend: sự kiện theo lệnh chat — 📅 Bách Chiến Đặc Biệt (PB tuần đặc biệt, 40 ải), 🥊 Lôi Đài 40 tầng (40 NPC),
⛩ Vượt Tam Giới (20 cửa), 🌌 Đường Thiên Giới 40 ải (xem phần cuối file).

Giao thức lấy từ capture VPN 14/12/2026 08:54–11:52 (legend_vpn_20261214_085422.pcap, cổng 6613). Lệnh chat gửi
C:02-02 như client (``legend_luanhoi.chat_cmd``). Chữ server S:02-0a = ``u8 kiểu, u8, L(chuỗi mẫu), u8 n, n × {u8 0,
L(đoạn)}``: mẫu có ``%s`` thì ghép các đoạn vào (chữ dài bị chia đoạn ~250 byte). Bảng / hộp thoại có cấu trúc bắt đầu
bằng ``\\x01`` + mã: ``M`` = hộp thoại có nút (``\\x1e`` ngăn nút, ``\\x1f`` ngăn chữ nút / lệnh chat của nút),
``N`` = trạng thái Bách Chiến Đặc Biệt.

📅 Bách Chiến Đặc Biệt (đi theo tổ đội lập ở ngoài, đội trưởng ra lệnh):
  * Xem: ``/ร้อยศึกพิเศษ ข้อมูล`` -> S:02-0a ``\\x01N<ải kế>\\x1f<tổng 40>\\x1f2,3,4,5\\x1f<các ải đã qua 1,2,…>``.
    Ải kế > 40 = đã qua đủ tuần này (1 tuần 1 lần).
  * Đánh: ``/ร้อยศึกพิเศษ เริ่ม <ải>`` -> S:0b-fa vào trận ngay. Hết trận: S:0b-00 rồi S:02-0a ``N`` mới (thắng thì ải
    kế tăng) + hộp thoại "Đã qua ải N! Đánh tiếp ải N+1?" (nút = lệnh "เริ่ม N+1" / "Nghỉ đã"). Mốc 5/10/…/40 có thư
    thưởng (S:53-01). Capture: 40 ải liền, không thua lần nào (chưa thấy gói khi thua -> thua = ải kế không tăng).

🥊 Lôi Đài 40 tầng (người chơi gọi là 40 NPC):
  * Tới đài: C:4d-03 ``u16 4`` (hoạt động 4) -> S:07-00 / S:0c-00 sang map 10991 (990, 330) -> C:0c-01, C:07-01.
  * NPC: C:20-02 ``08`` + C:14-01 ``u16 5`` -> S:14-08 ``00`` + hộp thoại "Khiêu chiến Lôi Đài 40 Tầng · Tầng tiếp: x/40
    · Đã thắng y tầng", nút Tự đánh ``/ท้าเวที ออโต้`` / Đánh từng lượt ``/ท้าเวที รอบ`` / Đóng ``/ท้าเวที ปิด``.
  * Tự đánh: server tự mở trận từng tầng (S:0b-fa), mình vẫn ra lệnh mỗi lượt. Thắng: S:02-0a kiểu 3 "ชนะชั้นที่ N!"
    rồi 5 giây sau tầng kế. Thua / sự kiện đóng / rời đài thì server ngừng tự đánh (chưa thấy gói thua trong capture).
  * Đủ 40 tầng: "ผ่านท้าประลองครบ 40 ชั้นแล้ว!" + hộp thoại "Đã qua đủ 40 tầng!" -> ``/ท้าเวที ปิด``.

⛩ Vượt Tam Giới (20 cửa, thưởng lần đầu mỗi tuần):
  * Vào: C:4d-03 ``09 01`` -> sảnh map 61201 (1150, 780). Đi tới cửa (666, 451) -> C:14-08 ``u16 2`` -> map 61202.
  * Mỗi cửa k là 1 map (61201 + k), tới nơi đứng ở điểm cố định; đi ~100–300 px vào vùng người canh cửa ->
    C:14-08 ``u16 1`` -> S:14-08 ``00`` + hộp thoại "Truyền Thuyết <tên>, người canh cửa k … (đã thắng n)", nút Thách
    đấu ``/สามภพ สู้`` / Mượn anh hồn ``/สามภพ วิญญาณ`` / Phần thưởng ``/สามภพ รางวัล`` / Về thành ``/สามภพ ออก``.
  * Thách đấu -> S:0b-fa. Thắng -> server đưa sang map cửa kế (cửa 20 thắng thì đứng yên). Đội đi theo đội trưởng.
  * Người chơi có lúc đứng 1–2 phút giữa các cửa (bận việc): bot không chờ, làm bước kế ngay (lệch 1–3 giây như người).

Đi bộ: bot tự đăng nhập thì gửi C:06-01 theo đường đã ghi; VPN (game thật) thì cho nhân vật trong game tự đi
(legend_walk.step) và game tự gửi C:14-08 khi bước vào cửa / vùng; không thấy thì bot tự gửi.
"""
from __future__ import annotations

import random
import re
import struct
import time

from . import legend_pb as P
from .legend_luanhoi import chat_cmd
from .legend_smartai import fight_label

# ---------------------------------------------------------------- dữ liệu
BC_TOTAL = 40
BC_INFO = "/ร้อยศึกพิเศษ ข้อมูล"
BC_START = "/ร้อยศึกพิเศษ เริ่ม %d"

LD_ACT = 4                        # C:4d-03 u16: hoạt động Lôi Đài
LD_SCENE = 10991
LD_NPC = 5
LD_TOTAL = 40
LD_AUTO = "/ท้าเวที ออโต้"
LD_CLOSE = "/ท้าเวที ปิด"

TG_ACT = b"\x09\x01"              # C:4d-03 thân y như client
TG_LOBBY = 61201
TG_TOTAL = 20
TG_FIGHT = "/สามภพ สู้"
# map -> (sự kiện C:14-08, đường đi từ điểm tới tới QUÁ vùng của người canh cửa). Đường cũ (14/12) dừng ở chỗ client gửi sự kiện nên thiếu
# 20-100 đơn vị: bot đứng ngay trước vùng, hộp thoại không mở. Sảnh giữ đường 14/12; cửa 1-20 lấy từ file VPN 29/12 07:12-08:07 (Dương đi tay đủ
# 20 cửa, cửa nào C:14-08 cũng nổ trước cuối đường), trừ cửa 10: Dương đi tới (2989, 826) mà vùng không nổ, đoạn cuối là đoán theo
# hướng đường 14/12, không gặp thì nói chuyện NPC (tap_old.TapClient.ghost)
TG_ROUTES = {
    61201: (2, [(1150, 780), (1070, 728), (1002, 672), (917, 639), (830, 613), (746, 576), (675, 519), (637, 480),
                (609, 488), (670, 451), (666, 451)]),
    61202: (1, [(50, 870), (139, 870), (229, 870), (323, 870), (364, 870)]),
    61203: (1, [(610, 810), (705, 793), (798, 785), (895, 775), (890, 690), (987, 690), (1081, 690)]),
    61204: (1, [(1330, 810), (1421, 829), (1509, 846), (1561, 855)]),
    61205: (1, [(1910, 810), (1993, 759), (2075, 715), (2165, 667)]),
    61206: (1, [(2530, 790), (2719, 773)]),
    61207: (1, [(50, 890), (90, 890), (150, 870), (206, 870)]),
    61208: (1, [(650, 710), (745, 690), (835, 670), (918, 650), (965, 641)]),
    61209: (1, [(1290, 750), (1380, 764), (1454, 805), (1514, 861)]),
    61210: (1, [(1910, 770), (2007, 765), (2092, 755)]),
    61211: (1, [(2510, 690), (2510, 787), (2547, 846), (2609, 883), (2702, 889), (2796, 889), (2888, 879),
                (2955, 822), (2975, 805)]),
    61212: (1, [(50, 890), (147, 890), (233, 890), (304, 890)]),
    61213: (1, [(610, 770), (695, 722), (777, 678), (859, 653), (941, 647)]),
    61214: (1, [(1310, 770), (1396, 812), (1465, 863), (1521, 912)]),
    61215: (1, [(1890, 770), (1981, 737), (2063, 692), (2148, 630)]),
    61216: (1, [(2510, 690), (2567, 765), (2625, 809), (2719, 809), (2805, 809), (2902, 808)]),
    61217: (1, [(50, 890), (145, 872), (230, 856), (308, 853)]),
    61218: (1, [(690, 750), (773, 699), (860, 666), (957, 669)]),
    61219: (1, [(1290, 810), (1387, 810), (1473, 810), (1514, 810)]),
    61220: (1, [(1770, 950), (1836, 1020), (1902, 1085), (1985, 1129), (2067, 1154), (2127, 1156)]),
    61221: (1, [(2330, 790), (2378, 869), (2430, 850), (2485, 918), (2565, 955), (2611, 1007), (2697, 1019),
                (2740, 1026)]),
}
TG_GUARDS = ["Trương Giác", "Lưu Bị", "Lữ Bố", "Điêu Thuyền", "Đổng Trác", "Thái Sử Từ", "Tôn Sách", "Điển Vi",
             "Hạ Hầu Đôn", "Quan Vũ", "Trương Phi", "Triệu Vân", "Chu Du", "Mã Siêu", "Tào Tháo", "Trương Liêu",
             "Hoàng Trung", "Lữ Mông", "Tư Mã Ý", "Gia Cát Lượng"]

# S:02-0a không phải câu trả lời cho mình: tin toàn server (kiểu 4/5), bảng có cấu trúc khác
_NOISE_CODES = ("kH", "bb", "J", "AL")


def tg_gate(scene):
    """Map -> số cửa 1..20 (sảnh 61201 = 0), ngoài Tam Giới = None."""
    if scene is None or not (TG_LOBBY <= scene <= TG_LOBBY + TG_TOTAL):
        return None
    return scene - TG_LOBBY


# ---------------------------------------------------------------- giải gói
def parse_msg(pkt):
    """S:02-0a -> (kiểu, chữ đầy đủ) hoặc None. Ghép các đoạn ``%s`` (chữ dài bị chia đoạn ~250 byte)."""
    if len(pkt) < 12 or pkt[6] != 0x02 or pkt[7] != 0x0A:
        return None
    b = bytes(pkt[9:])
    n = b[2]
    fmt = b[3:3 + n]
    o = 3 + n
    args = []
    if o < len(b):
        k = b[o]
        o += 1
        for _ in range(k):
            if o + 2 > len(b):
                break
            ln = b[o + 1]
            args.append(b[o + 2:o + 2 + ln])
            o += 2 + ln
    out = fmt
    for a in args:
        i = out.find(b"%s")
        out = out + a if i < 0 else out[:i] + a + out[i + 2:]
    return b[0], out.decode("utf-8", "replace").replace("\ufeff", "")


def parse_bc(text):
    """``\\x01N<kế>\\x1f<tổng>\\x1f<…>\\x1f<đã qua>`` -> (ải kế, tổng, {ải đã qua}) hoặc None."""
    m = re.match(r"\x01N(\d+)\x1f(\d+)\x1f[^\x1f]*\x1f?([\d,]*)", text or "")
    if not m:
        return None
    done = {int(x) for x in m.group(3).split(",") if x.strip().isdigit()}
    return int(m.group(1)), int(m.group(2)), done


def menu_buttons(text):
    """Hộp thoại ``\\x01M…`` -> (chữ, [(nhãn, lệnh)])."""
    if not text or not text.startswith("\x01M"):
        return None
    parts = text[2:].split("\x1e")
    btns = []
    for p in parts[1:]:
        lab, _, cmd = p.partition("\x1f")
        btns.append((lab.strip(), cmd.strip()))
    return parts[0], btns


def _human(a, b):
    return random.uniform(a, b)


# ---------------------------------------------------------------- theo dõi gói
class _Watch:
    def __init__(self, c):
        self.c = c
        self.msgs = []                  # (giờ, kiểu, chữ)
        self.warps = 0
        self.act = None                 # S:4d-03 u8 kết quả
        c.listeners.append(self._on)

    def detach(self):
        try:
            self.c.listeners.remove(self._on)
        except ValueError:
            pass

    def _on(self, pkt):
        op, sub = pkt[6], pkt[7]
        if op == 0x02 and sub == 0x0A:
            r = parse_msg(pkt)
            if r is not None:
                self.msgs.append((time.time(), r[0], r[1]))
                del self.msgs[:-80]
        elif op == 0x07 and sub == 0x00 and len(pkt) >= 23:
            if struct.unpack_from("<q", pkt, 9)[0] == getattr(self.c, "player_id", None):
                self.warps += 1
        elif op == 0x4D and sub == 0x03 and len(pkt) >= 10:
            self.act = pkt[9]

    def find(self, since, pred):
        for t, k, s in reversed(list(self.msgs)):
            if t >= since and pred(k, s):
                return s
        return None

    def wait_msg(self, since, pred, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            s = self.find(since, pred)
            if s is not None:
                return s
            time.sleep(0.05)
        return self.find(since, pred)

    def reply(self, since):
        """Câu server trả mình (bỏ tin toàn server / bảng khác) kể từ ``since`` — để báo lý do khi lệnh không ăn."""
        def ok(k, s):
            if k in (4, 5):
                return False
            if s.startswith("\x01"):
                return s[1:3] not in _NOISE_CODES and s[1:2] not in ("J",)
            return bool(s.strip())
        s = self.find(since, ok)
        if s and s.startswith("\x01M"):
            s = s[2:].split("\x1e")[0]
        return (s or "").replace("\n", " · ").strip("\x01 ")


class _Ctx:
    """Phần dùng chung: đánh trận (legend_pb.Dungeon + AUTO thông minh), đi bộ, đổi map, ghi trạng thái cho app."""

    def __init__(self, client, st, smart, log, should_stop, sleep):
        from .legend_smartai import Fighter
        self.c = client
        self.st = st
        self.log = log
        self.stop = should_stop
        self.sleep = sleep
        self.vpn = bool(getattr(client, "vpn", False))
        self.d = P.Dungeon(client, log=log)
        shared = getattr(client, "tap_fighter", None)       # game 2.7 (tap_old): dùng bộ đánh của 📡, đừng gắn thêm bộ thứ 2
        f = self.fighter = self.d.ai = shared or Fighter(client, smart=smart, log=lambda m: log("  🧠 " + m) if f.smart or f.call_pets else None)
        self.shared = shared is not None
        self.w = _Watch(client)

        class _Rn:                                  # boss_api đọc st["_runner"].fighter / .d
            pass
        rn = _Rn()
        rn.fighter, rn.d = self.fighter, self.d
        st["_runner"] = rn

    def detach(self):
        self.w.detach()
        self.d.detach()
        if not self.shared:
            self.fighter.detach()
        self.st.pop("_runner", None)

    def say(self, cmd):
        self.c.send(0x02, 0x02, chat_cmd(cmd))

    @property
    def battle(self):
        return bool(self.d.battle or self.fighter.battle)

    def wait_start(self, n0, timeout=8.0):
        """Đợi vào trận (S:0b-fa) sau mốc ``n0`` = fighter.battles lúc gửi lệnh."""
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            if self.battle or self.fighter.battles > n0:
                return True
            time.sleep(0.05)
        return self.battle or self.fighter.battles > n0

    def wait_end(self, timeout=900.0):
        """Đợi hết trận. Bấm Dừng thì vẫn đánh nốt trận đang dở (bỏ giữa chừng = thua)."""
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            if not self.battle:
                return True
            time.sleep(0.1)
        return not self.battle

    def wait_scene(self, cond, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            if cond(getattr(self.c, "scene", None)):
                return True
            time.sleep(0.1)
        return cond(getattr(self.c, "scene", None))

    def after_map(self):
        """Đổi map xong: client báo C:0c-01 + C:07-01 (VPN: game tự gửi)."""
        if not self.vpn:
            self.sleep(_human(0.8, 1.5))
            self.c.send(0x0C, 0x01)
            self.c.send(0x07, 0x01)

    def activity(self, body, want, label, timeout=12.0):
        """Chọn hoạt động (C:4d-03) rồi đợi sang map ``want(scene)``. -> "" hoặc lý do lỗi."""
        t0 = time.time()
        self.w.act = None
        self.c.send(0x4D, 0x03, body)
        end = time.time() + timeout
        while time.time() < end and self.c.alive and not self.stop():
            if want(getattr(self.c, "scene", None)):
                self.after_map()
                return ""
            if self.w.act not in (None, 0):
                break
            time.sleep(0.1)
        if want(getattr(self.c, "scene", None)):
            self.after_map()
            return ""
        why = self.w.reply(t0)
        if self.w.act not in (None, 0):
            return "server từ chối %s (mã %d)%s" % (label, self.w.act, (" — " + why[:120]) if why else
                                                    " — chưa tới giờ sự kiện / đang trong phó bản?")
        return "chưa sang được %s (đang ở map %s)%s" % (label, getattr(self.c, "scene", "?"),
                                                       (" — server: " + why[:120]) if why else "")

    def walk(self, pts, warped=None):
        """Đi theo đường đã ghi tới điểm cuối. Bot: bước ~85 px / 0,4 s. VPN: dắt nhân vật trong game đi
        theo từng đoạn của đường đó (đi vào cửa / vùng thì game tự gửi C:14-08). -> False nếu bị dừng / mất kết nối."""
        from . import legend_walk as W
        from .legend_team import direction
        if not pts:
            return True
        go = getattr(self.c, "tap_walk", None)
        if go is not None:
            return go(pts, warped=warped, stop=self.stop)
        if self.vpn:
            ok = W.follow(self.c, pts, warped=warped, stop=self.stop, sleep=self.sleep, log=self.log)
            return ok or (self.c.alive and not self.stop())
        from .tower2k import resample
        cur = getattr(self.c, "pos", None) or pts[0]
        for p in resample(cur, pts, step=85):
            if self.stop() or not self.c.alive:
                return False
            if warped is not None and warped():
                return True
            if self.battle:
                self.wait_end()
            W.step(self.c, direction(cur, p), p[0], p[1])
            self.c.pos = p
            cur = p
            self.sleep(W.pace(0.4))
        return True


def _stages(st, total, label, names=None):
    st["stages"] = {i: {"name": (label % i) if not names else "%s %d · %s" % (label.split()[0], i, names[i - 1]),
                        "done": 0, "max": 1, "fights": 0, "wins": 0, "losses": 0, "note": ""}
                    for i in range(1, total + 1)}


def _base(st, mode, title, max_losses):
    st.update(mode=mode, title=title, state="Đang chuẩn bị", fights=0, wins=0, losses=0, max_losses=max_losses,
              stages={}, rewards={}, items=[], current=None, why="", floor=None)


def _finish(ctx, st, title, why):
    st["why"] = st["state"] = why
    st["current"] = None
    ctx.log("===== %s: %s — %d trận, thắng %d, thua %d =====" % (title.upper(), why, st["fights"], st["wins"],
                                                              st["losses"]))
    return st


def _won(ctx, st, n, secs):
    r = st["stages"].get(n)
    st["fights"] += 1
    st["wins"] += 1
    if r is not None:
        r["fights"] += 1
        r["wins"] += 1
        r["done"] = 1


def _lost(ctx, st, n):
    r = st["stages"].get(n)
    st["fights"] += 1
    st["losses"] += 1
    if r is not None:
        r["fights"] += 1
        r["losses"] += 1


def _too_many(st):
    return bool(st["max_losses"]) and st["losses"] >= st["max_losses"]


# ---------------------------------------------------------------- 📅 Bách Chiến Đặc Biệt
def run_bachchien(client, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None,
                  sleep=time.sleep):
    """Đánh Bách Chiến Đặc Biệt từ ải kế tới ải 40 (đội trưởng ra lệnh, đội lập sẵn ở mục 👥 Tổ đội)."""
    st = state if state is not None else {}
    title = "Bách Chiến Đặc Biệt"
    _base(st, "bcdb", title, max_losses)
    _stages(st, BC_TOTAL, "Ải %d")
    ctx = _Ctx(client, st, smart, log, should_stop, sleep)
    w = ctx.w
    is_bc = (lambda k, s: s.startswith("\x01N"))

    def info(timeout=5.0):
        t0 = time.time()
        ctx.say(BC_INFO)
        s = w.wait_msg(t0, is_bc, timeout)
        return parse_bc(s) if s else None

    def sync(inf):
        nxt, total, done = inf
        for i, r in st["stages"].items():
            if i in done or i < nxt:
                r["done"] = 1

    try:
        st["state"] = "Đang xem bảng Bách Chiến Đặc Biệt"
        inf = info() or info()
        if inf is None:
            why = w.reply(time.time() - 6)
            return _finish(ctx, st, title, "dừng: server không gửi bảng Bách Chiến Đặc Biệt%s" % (
                (" — server: " + why[:120]) if why else ""))
        sync(inf)
        nxt, total = inf[0], inf[1]
        log("📅 %s: ải kế %d/%d · %s · thua tối đa %s" % (title, min(nxt, total), total,
                                                         fight_label(client, ctx.fighter.smart),
                                                         max_losses or "∞"))
        if nxt > total:
            return _finish(ctx, st, title, "XONG — tuần này đã qua đủ %d ải (1 tuần đi 1 lần)" % total)
        while not should_stop():
            if nxt > total:
                return _finish(ctx, st, title, "XONG — đã qua đủ %d ải tuần này" % total)
            if _too_many(st):
                return _finish(ctx, st, title, "dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            n = nxt
            st["current"] = st["floor"] = n
            st["state"] = "Đang đánh ải %d/%d" % (n, total)
            t0 = time.time()
            n0 = ctx.fighter.battles
            ctx.d.turns = 0
            log("⚔️ Ải %d: vào đánh…" % n)
            ctx.say(BC_START % n)
            if not ctx.wait_start(n0):
                why = w.reply(t0)
                return _finish(ctx, st, title, "dừng: ải %d không vào được trận%s" % (
                    n, (" — server: " + why[:140]) if why else " (chưa lập tổ đội? xem mục 👥 Tổ đội)"))
            if not ctx.wait_end():
                return _finish(ctx, st, title, "mất kết nối" if not client.alive else "quá lâu chưa xong ải %d" % n)
            secs = int(time.time() - t0)
            s = w.wait_msg(t0, is_bc, 6.0)
            got = parse_bc(s) if s else None
            if got is None and client.alive:
                got = info(4.0)
            if got is not None:
                sync(got)
                nxt = got[0]
            if nxt > n:
                _won(ctx, st, n, secs)
                log("✅ QUA ải %d (%d lượt, %ds)" % (n, ctx.d.turns, secs))
            else:
                _lost(ctx, st, n)
                log("💀 THUA ải %d (%d lượt, %ds) — thua %d/%s" % (n, ctx.d.turns, secs, st["losses"],
                                                                   st["max_losses"] or "∞"))
            if not client.alive:
                return _finish(ctx, st, title, "mất kết nối")
            sleep(_human(1.2, 2.8))                  # bấm "Đánh ải kế" như người, không chờ lâu
        return _finish(ctx, st, title, "dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return _finish(ctx, st, title, "lỗi: %s" % e)
    finally:
        ctx.detach()


# ---------------------------------------------------------------- 🥊 Lôi Đài 40 tầng
def parse_ld(text):
    """Hộp thoại Lôi Đài -> {"next": x, "total": 40, "won": y, "all": bool} hoặc None."""
    if not text or "Lôi Đài" not in text:
        return None
    m = re.search(r"Tầng tiếp:\s*(\d+)\s*/\s*(\d+)", text)
    w = re.search(r"Đã thắng\s*(\d+)", text)
    return {"next": int(m.group(1)) if m else None, "total": int(m.group(2)) if m else LD_TOTAL,
            "won": int(w.group(1)) if w else None, "all": "Đã qua đủ" in text}


_LD_WIN = re.compile("ชนะชั้นที่\\s*(\\d+)")
_LD_ALL = "ครบ 40"


def run_loidai(client, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None,
               sleep=time.sleep):
    """Lôi Đài 40 tầng: tới đài, nói NPC, chọn Tự đánh; thua thì mở lại NPC và tự đánh tiếp (tới giới hạn thua)."""
    st = state if state is not None else {}
    title = "Lôi Đài 40 tầng"
    _base(st, "loidai", title, max_losses)
    _stages(st, LD_TOTAL, "Tầng %d")
    ctx = _Ctx(client, st, smart, log, should_stop, sleep)
    w = ctx.w
    is_menu = (lambda k, s: s.startswith("\x01M") and "Lôi Đài" in s)

    def mark(upto):
        for i in range(1, min(upto, LD_TOTAL) + 1):
            st["stages"][i]["done"] = 1

    def open_npc():
        t0 = time.time()
        ctx.c.send(0x20, 0x02, b"\x08")
        ctx.c.send(0x14, 0x01, struct.pack("<H", LD_NPC))
        s = w.wait_msg(t0, is_menu, 5.0)
        return parse_ld(s) if s else None

    try:
        if getattr(client, "scene", None) != LD_SCENE:
            st["state"] = "Đang tới Lôi Đài"
            log("🚶 Tới Lôi Đài (hoạt động 4)…")
            why = ctx.activity(struct.pack("<H", LD_ACT), lambda s: s == LD_SCENE, "Lôi Đài")
            if why:
                return _finish(ctx, st, title, "dừng: " + why)
            sleep(_human(1.5, 3.0))
        while not should_stop():
            if _too_many(st):
                return _finish(ctx, st, title, "dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            st["state"] = "Đang nói chuyện NPC Lôi Đài"
            m = open_npc() or open_npc()
            if m is None:
                why = w.reply(time.time() - 6)
                return _finish(ctx, st, title, "dừng: NPC Lôi Đài không trả lời%s" % (
                    (" — server: " + why[:120]) if why else " (không đứng gần NPC / sự kiện đã đóng?)"))
            if m["all"]:
                mark(LD_TOTAL)
                sleep(_human(0.8, 1.8))
                ctx.say(LD_CLOSE)
                return _finish(ctx, st, title, "XONG — đã qua đủ 40 tầng")
            if m["won"] is not None:
                mark(m["won"])
            nxt = m["next"] or ((m["won"] or 0) + 1)
            log("🥊 %s: tầng kế %d/%d · đã thắng %s tầng · thua tối đa %s" % (
                title, nxt, m["total"], m["won"] if m["won"] is not None else "?", max_losses or "∞"))
            sleep(_human(1.0, 2.2))
            t0 = time.time()
            n0 = ctx.fighter.battles
            ctx.say(LD_AUTO)
            if not ctx.wait_start(n0, 10.0):
                why = w.reply(t0)
                return _finish(ctx, st, title, "dừng: chọn Tự đánh nhưng không vào trận%s" % (
                    (" — server: " + why[:140]) if why else ""))
            # server tự đánh từng tầng: thắng -> "ชนะชั้นที่ N!" rồi 5 giây sau trận kế
            cur, seen, last_end, fin = nxt, t0, time.time(), False
            st["current"] = st["floor"] = cur
            st["state"] = "Đang tự đánh tầng %d/40" % cur
            fight_t0, fights_seen = time.time(), ctx.fighter.battles
            while client.alive:
                if ctx.battle:
                    last_end = time.time()
                    time.sleep(0.2)
                    continue
                if ctx.fighter.battles > fights_seen:     # vừa hết 1 trận
                    fights_seen = ctx.fighter.battles
                    last_end = time.time()
                won = w.find(seen, lambda k, s: bool(_LD_WIN.search(s)))
                if won is not None:
                    seen = time.time()
                    n = int(_LD_WIN.search(won).group(1))
                    _won(ctx, st, n, 0)
                    log("✅ QUA tầng %d (%ds)" % (n, int(time.time() - fight_t0)))
                    fight_t0 = time.time()
                    cur = n + 1
                    st["current"] = st["floor"] = min(cur, LD_TOTAL)
                    st["state"] = "Đang tự đánh tầng %d/40" % min(cur, LD_TOTAL)
                    last_end = time.time()
                    if n >= LD_TOTAL:
                        fin = True
                        break
                if w.find(t0, lambda k, s: _LD_ALL in s or ("Đã qua đủ" in s and "Lôi Đài" in s)):
                    fin = True
                    break
                if should_stop():
                    break
                if time.time() - last_end > 15:            # server không mở trận kế: thua / sự kiện đóng
                    break
                time.sleep(0.2)
            if fin:
                mark(LD_TOTAL)
                sleep(_human(1.0, 2.5))
                ctx.say(LD_CLOSE)
                return _finish(ctx, st, title, "XONG — đã qua đủ 40 tầng")
            if not client.alive:
                return _finish(ctx, st, title, "mất kết nối")
            if should_stop():
                if ctx.wait_end():                       # đánh nốt trận đang dở rồi đóng tự đánh
                    ctx.say(LD_CLOSE)
                    log("⏹ Đã gửi Đóng Lôi Đài — nếu server vẫn tự mở trận kế thì rời đài trong game")
                break
            if ctx.fighter.result == "lost":
                _lost(ctx, st, cur)
                log("💀 THUA tầng %d — thua %d/%s" % (cur, st["losses"], st["max_losses"] or "∞"))
            else:
                log("⏸ Server ngừng tự đánh ở tầng %d — mở lại NPC" % cur)
            sleep(_human(1.5, 3.0))
        return _finish(ctx, st, title, "dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return _finish(ctx, st, title, "lỗi: %s" % e)
    finally:
        ctx.detach()


# ---------------------------------------------------------------- ⛩ Vượt Tam Giới
def parse_tg(text):
    """Hộp thoại người canh cửa -> {"gate": k, "won": n, "name": tên} hoặc None."""
    if not text or "สามภพ" not in text or "người canh cửa" not in text:
        return None
    g = re.search(r"Truyền Thuyết\s+(.+?),\s*người canh cửa\s*(\d+)", text)
    w = re.search(r"đã thắng\s*(\d+)", text)
    return {"gate": int(g.group(2)) if g else None, "name": g.group(1) if g else "",
            "won": int(w.group(1)) if w else None}


def run_tamgioi(client, max_losses=3, smart=True, log=print, should_stop=lambda: False, state=None,
                sleep=time.sleep):
    """Vượt Tam Giới: vào sảnh, qua cửa, đánh lần lượt người canh cửa tới cửa 20 (thua thì đánh lại tới giới hạn)."""
    st = state if state is not None else {}
    title = "Vượt Tam Giới"
    _base(st, "tamgioi", title, max_losses)
    _stages(st, TG_TOTAL, "Cửa %d")
    ctx = _Ctx(client, st, smart, log, should_stop, sleep)
    w = ctx.w
    is_menu = (lambda k, s: s.startswith("\x01M") and "สามภพ" in s and "người canh cửa" in s)

    def mark(n):
        for i in range(1, min(n, TG_TOTAL) + 1):
            st["stages"][i]["done"] = 1

    def trigger(sc, ev, walked_at):
        """Gửi sự kiện của map (VPN: game tự gửi khi bước vào vùng, đợi chút rồi mới tự gửi). -> giờ gửi."""
        if ctx.vpn:
            end = time.time() + (0.3 if hasattr(client, "tap_walk") else 2.5)      # tap_walk đã tự đợi ở cuối đường
            while time.time() < end and client.alive:
                if getattr(client, "scene", None) != sc or w.find(walked_at, is_menu):
                    return walked_at
                time.sleep(0.1)
        t = time.time()
        client.send(0x14, 0x08, struct.pack("<H", ev))
        return t

    def open_guard(sc):
        ev, route = TG_ROUTES[sc]
        t0 = time.time()
        went = ctx.walk(route, warped=lambda: getattr(client, "scene", None) != sc or w.find(t0, is_menu) is not None)
        if not went and (should_stop() or not client.alive or not hasattr(client, "tap_walk")):
            return None                                    # tap_walk vướng dọc đường: vẫn để trigger dò quanh
        sleep(_human(0.2, 0.6))
        t1 = trigger(sc, ev, t0)
        s = w.wait_msg(min(t0, t1), is_menu, 5.0)
        if s is None and client.alive and getattr(client, "scene", None) == sc:
            t2 = time.time()
            client.send(0x14, 0x08, struct.pack("<H", ev))
            s = w.wait_msg(t2, is_menu, 5.0)
        return parse_tg(s) if s else None

    try:
        if tg_gate(getattr(client, "scene", None)) is None:
            st["state"] = "Đang vào Tam Giới"
            log("🚶 Vào Vượt Tam Giới…")
            why = ctx.activity(TG_ACT, lambda s: tg_gate(s) is not None, "Tam Giới")
            if why:
                return _finish(ctx, st, title, "dừng: " + why)
            sleep(_human(1.5, 3.0))
        log("⛩ %s · %s · thua tối đa %s" % (title, fight_label(client, ctx.fighter.smart),
                                             max_losses or "∞"))
        stuck = reenter = 0
        while not should_stop():
            if _too_many(st):
                return _finish(ctx, st, title, "dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            sc = getattr(client, "scene", None)
            k = tg_gate(sc)
            if k is None:                                  # thua bị đưa ra ngoài: vào lại (tối đa 2 lần)
                if reenter >= 2 or not client.alive:
                    return _finish(ctx, st, title, "dừng: đã ra khỏi Tam Giới (map %s)" % sc)
                reenter += 1
                log("↩️ Đang ở ngoài Tam Giới (map %s) — vào lại" % sc)
                why = ctx.activity(TG_ACT, lambda s: tg_gate(s) is not None, "Tam Giới")
                if why:
                    return _finish(ctx, st, title, "dừng: " + why)
                sleep(_human(1.5, 3.0))
                continue
            if k == 0:                                     # sảnh: đi vào cửa
                st["state"] = "Đi vào cửa Tam Giới"
                ev, route = TG_ROUTES[sc]
                w0 = w.warps
                ctx.walk(route, warped=lambda: getattr(client, "scene", None) != sc)
                if getattr(client, "scene", None) == sc:
                    if not (ctx.vpn and ctx.wait_scene(lambda s: s != sc, 2.5)):
                        client.send(0x14, 0x08, struct.pack("<H", ev))
                    ctx.wait_scene(lambda s: s != sc, 8.0)
                if getattr(client, "scene", None) == sc:
                    stuck += 1
                    if stuck >= 3:
                        return _finish(ctx, st, title, "dừng: không qua được cửa ở sảnh Tam Giới")
                    continue
                if w.warps > w0:
                    ctx.after_map()
                sleep(_human(1.0, 2.0))
                continue
            stuck = 0
            st["current"] = st["floor"] = k
            st["state"] = "Đang tới người canh cửa %d" % k
            g = open_guard(sc)
            if g is None:
                if getattr(client, "scene", None) != sc:
                    continue
                g = open_guard(sc)
            if g is None:
                if k == TG_TOTAL and st["stages"][TG_TOTAL - 1]["done"]:
                    return _finish(ctx, st, title, "XONG — người canh cửa 20 không mở hộp thoại nữa (đã qua đủ 20 cửa)")
                return _finish(ctx, st, title, "dừng: người canh cửa %d không trả lời (đứng xa / sự kiện đóng?)" % k)
            if g["won"] is not None:
                mark(g["won"])
                if g["won"] >= TG_TOTAL:
                    return _finish(ctx, st, title, "XONG — đã qua đủ 20 cửa tuần này")
            gate = g["gate"] or k
            st["current"] = st["floor"] = gate
            st["state"] = "Đang đánh cửa %d · %s" % (gate, g["name"] or "")
            sleep(_human(1.0, 2.2))
            t0 = time.time()
            n0 = ctx.fighter.battles
            ctx.d.turns = 0
            log("⚔️ Cửa %d · %s: thách đấu…" % (gate, g["name"] or "?"))
            ctx.say(TG_FIGHT)
            if not ctx.wait_start(n0):
                why = w.reply(t0)
                return _finish(ctx, st, title, "dừng: cửa %d không vào được trận%s" % (
                    gate, (" — server: " + why[:140]) if why else ""))
            if not ctx.wait_end():
                return _finish(ctx, st, title, "mất kết nối" if not client.alive else "quá lâu chưa xong cửa %d" % gate)
            secs = int(time.time() - t0)
            moved = ctx.wait_scene(lambda s: s != sc, 8.0)
            here = tg_gate(getattr(client, "scene", None))
            if moved:                                  # thắng: server đưa sang map cửa kế
                ok = here is not None and here > k
            elif gate >= TG_TOTAL:                     # cửa 20 thắng thì đứng yên, người canh cửa không mở hộp thoại nữa
                ok = ctx.fighter.result == "won"
            elif client.alive and ctx.fighter.result != "lost":
                g2 = open_guard(sc)                    # chưa rõ: hỏi lại người canh cửa (đã thắng n)
                ok = bool(g2 and g2["won"] is not None and g2["won"] >= gate)
            else:
                ok = False
            if ok:
                _won(ctx, st, gate, secs)
                log("✅ QUA cửa %d (%d lượt, %ds)" % (gate, ctx.d.turns, secs))
                if moved:
                    ctx.after_map()
                if gate >= TG_TOTAL:
                    return _finish(ctx, st, title, "XONG — đã qua đủ 20 cửa")
                sleep(_human(1.0, 2.5))               # không đứng chờ như lúc người chơi bận: đi cửa kế luôn
            else:
                _lost(ctx, st, gate)
                log("💀 THUA cửa %d (%d lượt, %ds) — thua %d/%s" % (gate, ctx.d.turns, secs, st["losses"],
                                                                    st["max_losses"] or "∞"))
                if not client.alive:
                    return _finish(ctx, st, title, "mất kết nối")
                sleep(_human(2.0, 4.0))
        return _finish(ctx, st, title, "dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return _finish(ctx, st, title, "lỗi: %s" % e)
    finally:
        ctx.detach()


# ---------------------------------------------------------------- 🌌 Đường Thiên Giới 40 ải
# Capture VPN 15/12/2026 20:03–21:16 (legend_vpn_20261215_194513 + _200511, cổng 6613), đường Thiên Giới, đi 1 mình:
#   * Vào: C:4d-03 ``0a 01`` -> S:07-00 sang map 60962, tới nơi server tự gửi hộp thoại "Đường Thiên Giới 40 ải ·
#     Tầng tiếp: x/40 · Hôm nay đã qua y tầng", nút Tự đánh ``/40พิเศษ heaven ออโต้`` / Đánh từng lượt ``… รอบ`` /
#     Xem thưởng ``… รางวัล`` / Về thành ``/40พิเศษ ออก``. Mở lại hộp thoại: C:20-02 ``08`` + C:14-01 ``u16 1``.
#   * Tự đánh: server tự mở trận từng tầng: S:0b-00 hết trận -> S:14-08 ``00`` -> 5 giây sau S:0b-fa tầng kế (không có
#     câu "thắng tầng N"). Thua: hộp thoại "Thua ở tầng N, thách đấu lại ngay", nút "Đánh lại (tự động)" = cùng lệnh.
#   * Đủ 40: "Hôm nay đã qua đủ 40 tầng!" (thưởng tầng mỗi ngày 1 lần, đường nào cũng được -> T7 đi 1 đường là đủ).
#   * Người chơi thua ở tầng 40 mấy lần rồi đứng vài phút chỉnh đồ: bot không chờ, đánh lại ngay.
#   * Lịch (hộp thoại + wiki): Địa Ngục T5+T7, Thiên Giới T3+T7, 08:00–23:00.
# Capture VPN 19/12/2026 19:04–19:31 (legend_vpn_20261219_174701.pcap, tslegend_export_20261219_193116.zip), Đường Địa
# Ngục, đi 1 mình, qua đủ 40 tầng — server đã đổi cách vào:
#   * C:4d-03 ``0a 01`` KHÔNG sang map nữa mà mở hộp thoại chọn đường "40 Ải Đặc Biệt: Đường Địa Ngục / Đường Thiên
#     Giới · Hôm nay mở cả hai đường, chọn đường đi", nút ``/40พิเศษ hell`` / ``/40พิเศษ heaven`` (chỉ đường đang mở).
#   * Chat lệnh đường -> S:07-00 sang map (Địa Ngục 60961, Thiên Giới 60962) + hộp thoại "Đường Địa Ngục 40 ải · Tầng
#     tiếp: 1/40 · Hôm nay đã qua 0 tầng", nút Tự đánh ``/40พิเศษ hell ออโต้`` / … / Sang Đường Thiên Giới / Về thành.
#   * Mỗi tầng thắng server báo "Thắng tầng N! …"; đủ 40: "Đã qua đủ 40 tầng Đường Địa Ngục!" + hộp thoại "Hôm nay đã qua
#     đủ 40 tầng!" (không còn nút Tự đánh). Thưởng tầng mỗi ngày 1 lần, đường nào cũng được -> T7 đi 1 đường là đủ.
#   * Vẫn giữ cách cũ (4d-03 sang map luôn) phòng server đổi lại.
TT_ACTS = (b"\x0a\x01", b"\x0a\x02")
TT_SCENE = 60962                                 # Đường Thiên Giới
TT_SCENES = {60961: "hell", 60962: "heaven"}     # map -> đường
TT_NPC = 1
TT_TOTAL = 40
TT_KEY = "Đường Thiên Giới"
TT_KEYS = ("Đường Thiên Giới", "Đường Địa Ngục")
TT_TITLE = {"hell": "Đường Địa Ngục 40 ải", "heaven": "Đường Thiên Giới 40 ải"}


def _title_line(text):
    mb = menu_buttons(text)
    return (mb[0].split("\n")[0] if mb else "").strip()


def parse_tt_pick(text):
    """Hộp thoại chọn đường "40 Ải Đặc Biệt: Đường Địa Ngục / Đường Thiên Giới" -> [(đường, lệnh)] hoặc None."""
    mb = menu_buttons(text)
    if not mb or "Ải Đặc Biệt" not in _title_line(text) and "chọn đường" not in mb[0]:
        return None
    out = []
    for lab, cmd in mb[1]:
        if not cmd.startswith("/40"):
            continue
        way = "hell" if "hell" in cmd or "Địa Ngục" in lab else "heaven" if "heaven" in cmd or "Thiên Giới" in lab else ""
        out.append((way, cmd))
    return out or None


def _tt_way(text):
    t = _title_line(text)
    return "hell" if "Địa Ngục" in t else "heaven" if "Thiên Giới" in t else ""


def parse_tt(text):
    """Hộp thoại Đường Thiên Giới -> {"next", "done", "lost", "all", "auto": [lệnh tự đánh], "out": lệnh về thành}."""
    mb = menu_buttons(text)
    title = _title_line(text)
    if not mb or "Ải Đặc Biệt" in title or not any(k in (title or mb[0]) for k in TT_KEYS):
        return None
    body, btns = mb
    m = re.search(r"Tầng tiếp:\s*(\d+)\s*/\s*(\d+)", body)
    d = re.search(r"đã qua\s*(\d+)\s*tầng", body)
    lo = re.search(r"Thua ở tầng\s*(\d+)", body)
    auto = [cmd for lab, cmd in btns if cmd.endswith("ออโต้") or "tự động" in lab.lower() or lab.startswith("Tự đánh")]
    out = next((cmd for lab, cmd in btns if cmd.endswith("ออก")), "")
    return {"next": int(m.group(1)) if m else None, "done": int(d.group(1)) if d else None,
            "lost": int(lo.group(1)) if lo else None, "all": "qua đủ" in body, "auto": [a for a in auto if a],
            "out": out, "body": body, "way": _tt_way(text)}


def _tt_enter(ctx, path, way_cmd, is_menu, timeout=12.0):
    """Vào 40 ải đặc biệt -> (hộp thoại tầng đã parse | None, lý do lỗi | "").

    C:4d-03 ``0a 01``: server mới mở hộp thoại chọn đường -> chat lệnh đường (``path`` hoặc đường đầu tiên) -> sang map;
    server cũ sang map luôn. Không được thì thử ``0a 02``."""
    c, w = ctx.c, ctx.w
    in_map = (lambda sc: sc in TT_SCENES)
    why = ""
    for body in TT_ACTS:
        t0 = time.time()
        w.act = None
        c.send(0x4D, 0x03, body)
        end = t0 + timeout
        picks = None
        while time.time() < end and c.alive and not ctx.stop():
            if in_map(getattr(c, "scene", None)):     # server cũ: sang map luôn, tới nơi tự gửi hộp thoại
                ctx.after_map()
                s = w.wait_msg(t0, is_menu, 5.0)
                return (parse_tt(s) if s else None), ""
            s = w.find(t0, lambda k, x: parse_tt_pick(x) is not None)
            if s is not None:
                picks = parse_tt_pick(s)
                break
            if w.act not in (None, 0):
                break
            time.sleep(0.1)
        if picks:
            cmd = next((cmd for way, cmd in picks if path and way == path), None)
            if cmd is None:
                if path:
                    ctx.log("ℹ️ Hôm nay chưa mở %s — đi %s" % (TT_TITLE.get(path, path), TT_TITLE.get(picks[0][0], picks[0][1])))
                cmd = picks[0][1]
            ctx.log("🧭 Chọn %s (%s)" % (TT_TITLE.get(next((wy for wy, cm in picks if cm == cmd), ""), cmd), cmd))
            ctx.sleep(_human(0.8, 1.8))
            way_cmd[0] = cmd
            t1 = time.time()
            ctx.say(cmd)
            if not ctx.wait_scene(in_map, timeout):
                r = w.reply(t1)
                return None, "chọn đường nhưng chưa sang map 40 ải (đang ở map %s)%s" % (
                    getattr(c, "scene", "?"), (" — server: " + r[:120]) if r else "")
            ctx.after_map()
            s = w.wait_msg(t1, is_menu, 5.0)
            return (parse_tt(s) if s else None), ""
        r = w.reply(t0)
        if w.act not in (None, 0):
            why = "server từ chối 40 ải đặc biệt (mã %d)%s" % (w.act, (" — " + r[:120]) if r else
                                                           " — chưa tới giờ sự kiện / đang trong phó bản?")
        else:
            why = "chưa vào được 40 ải đặc biệt (đang ở map %s)%s" % (getattr(c, "scene", "?"),
                                                                    (" — server: " + r[:120]) if r else "")
        if ctx.stop() or not c.alive:
            break
    return None, why


def run_thiengioi(client, max_losses=0, smart=True, log=print, should_stop=lambda: False, state=None,
                  sleep=time.sleep, path=""):
    """Đường Thiên Giới / Đường Địa Ngục 40 ải: vào map, chọn Tự đánh, server tự mở trận từng tầng; thua thì đánh lại ngay
    (tới giới hạn thua, 0 = không giới hạn) cho tới khi hôm nay qua đủ 40 tầng. ``path`` = "hell" (Địa Ngục) / "heaven"
    (Thiên Giới) / "" (đường đầu tiên server cho chọn — T5 Địa Ngục, T3 Thiên Giới, T7 Địa Ngục)."""
    st = state if state is not None else {}
    path = (path or "").strip().lower()
    title = TT_TITLE.get(path, "Đường Thiên Giới 40 ải")
    _base(st, "thiengioi", title, max_losses)
    _stages(st, TT_TOTAL, "Tầng %d")
    ctx = _Ctx(client, st, smart, log, should_stop, sleep)
    w = ctx.w
    is_menu = (lambda k, s: s.startswith("\x01M") and parse_tt(s) is not None)
    way_cmd = [""]                                   # lệnh đường đã chọn ("/40พิเศษ hell"): mở lại hộp thoại khi cần

    def mark(upto):
        for i in range(1, min(upto, TT_TOTAL) + 1):
            st["stages"][i]["done"] = 1

    def open_npc():
        t0 = time.time()
        client.send(0x20, 0x02, b"\x08")
        client.send(0x14, 0x01, struct.pack("<H", TT_NPC))
        s = w.wait_msg(t0, is_menu, 5.0)
        if s is None and way_cmd[0]:                 # NPC map Địa Ngục chưa có capture: chat lại lệnh đường
            t0 = time.time()
            ctx.say(way_cmd[0])
            s = w.wait_msg(t0, is_menu, 5.0)
        return parse_tt(s) if s else None

    def pick(cmds):
        if not cmds:
            return ""
        return next((x for x in cmds if path and path in x), cmds[0])

    def leave(m):
        if m and m.get("out"):
            sleep(_human(1.0, 2.5))
            ctx.say(m["out"])

    try:
        m = None
        if getattr(client, "scene", None) not in TT_SCENES:
            st["state"] = "Đang vào " + title
            log("🚶 Vào %s…" % ("40 ải đặc biệt" if not path else title))
            m, why = _tt_enter(ctx, path, way_cmd, is_menu)
            if why:
                return _finish(ctx, st, title, "dừng: " + why)
            sleep(_human(1.0, 2.0))
        way = TT_SCENES.get(getattr(client, "scene", None)) or (m or {}).get("way") or path
        if way in TT_TITLE and TT_TITLE[way] != title:
            title = TT_TITLE[way]
            st["title"] = title
        if not way_cmd[0] and way:
            way_cmd[0] = "/40พิเศษ " + way
        log("🌌 %s · %s · thua tối đa %s" % (title, fight_label(client, ctx.fighter.smart),
                                              max_losses or "∞"))
        if m is None and path and way and path != way:
            log("ℹ️ Đang đứng ở %s nên đi đường này (thưởng tầng mỗi ngày 1 lần, đường nào cũng được)" % title)
        cur = 1
        while not should_stop():
            if _too_many(st):
                return _finish(ctx, st, title, "dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            if m is None:
                st["state"] = "Đang mở hộp thoại " + title
                m = open_npc() or open_npc()
            if m is None:
                why = w.reply(time.time() - 6)
                return _finish(ctx, st, title, "dừng: không mở được hộp thoại %s%s" % (title,
                    (" — server: " + why[:120]) if why else " (sự kiện đóng / không ở map 40 ải?)"))
            if m["all"]:
                mark(TT_TOTAL)
                leave(m)
                return _finish(ctx, st, title, "XONG — hôm nay đã qua đủ 40 tầng")
            if m["done"] is not None:
                mark(m["done"])
            cur = m["lost"] or m["next"] or ((m["done"] or 0) + 1)
            cmd = pick(m["auto"])
            if not cmd:
                return _finish(ctx, st, title, "dừng: hộp thoại không có nút Tự đánh — " + m["body"].replace("\n", " · ")[:160])
            st["current"] = st["floor"] = cur
            st["state"] = "Đang tự đánh tầng %d/40" % cur
            log("🌌 %s · tầng kế %d/40 · đã qua %s tầng hôm nay — %s" % (
                title, cur, m["done"] if m["done"] is not None else cur - 1, "đánh lại ngay" if m["lost"] else "Tự đánh"))
            sleep(_human(0.8, 2.0))                      # bấm nút như người (không đứng chỉnh đồ như lúc quay)
            t0 = time.time()
            n0 = ctx.fighter.battles
            ctx.d.turns = 0
            ctx.say(cmd)
            if not ctx.wait_start(n0, 10.0):
                why = w.reply(t0)
                return _finish(ctx, st, title, "dừng: chọn Tự đánh nhưng không vào trận%s" % (
                    (" — server: " + why[:140]) if why else ""))
            m = None
            fight_t0 = time.time()
            # server tự đánh: hết trận mà 5 giây sau có trận mới = thắng tầng đó; có hộp thoại = thua / xong 40
            while client.alive:
                if not ctx.wait_end():
                    return _finish(ctx, st, title, "quá lâu chưa xong tầng %d" % cur)
                end_t = time.time()
                seen = ctx.fighter.battles
                res = ctx.fighter.result
                nxt_menu = None
                while time.time() - end_t < 12 and client.alive:
                    if ctx.battle or ctx.fighter.battles > seen:
                        break
                    s = w.find(end_t - 0.5, is_menu)
                    if s is not None:
                        nxt_menu = parse_tt(s)
                        if nxt_menu is not None:
                            break
                    time.sleep(0.1)
                secs = int(time.time() - fight_t0)
                if nxt_menu is not None and nxt_menu["lost"] is not None:
                    _lost(ctx, st, cur)
                    log("💀 THUA tầng %d (%d lượt, %ds) — thua %d/%s, đánh lại ngay" % (
                        cur, ctx.d.turns, secs, st["losses"], st["max_losses"] or "∞"))
                    m = nxt_menu
                    break
                if nxt_menu is not None and nxt_menu["all"]:
                    _won(ctx, st, cur, secs)
                    log("✅ QUA tầng %d (%d lượt, %ds)" % (cur, ctx.d.turns, secs))
                    m = nxt_menu
                    break
                if ctx.battle or ctx.fighter.battles > seen:
                    _won(ctx, st, cur, secs)
                    log("✅ QUA tầng %d (%d lượt, %ds)" % (cur, ctx.d.turns, secs))
                    cur = min(cur + 1, TT_TOTAL)
                    st["current"] = st["floor"] = cur
                    st["state"] = "Đang tự đánh tầng %d/40" % cur
                    ctx.d.turns = 0
                    fight_t0 = time.time()
                    if should_stop():
                        log("⏹ Dừng: đánh nốt trận đang dở — server vẫn tự mở tầng kế, bấm Đóng / Về thành trong game")
                        ctx.wait_end()
                        break
                    continue
                if nxt_menu is not None:                     # hộp thoại thường (tầng tiếp x/40): bắt đầu lại từ đó
                    m = nxt_menu
                    break
                # không có trận kế, không có hộp thoại: thua mà server im / sự kiện đóng -> mở lại hộp thoại
                if res == "lost":
                    _lost(ctx, st, cur)
                    log("💀 THUA tầng %d (%ds) — thua %d/%s" % (cur, secs, st["losses"], st["max_losses"] or "∞"))
                else:
                    log("⏸ Server ngừng tự đánh ở tầng %d — mở lại hộp thoại" % cur)
                break
            if not client.alive:
                return _finish(ctx, st, title, "mất kết nối")
        return _finish(ctx, st, title, "dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return _finish(ctx, st, title, "lỗi: %s" % e)
    finally:
        ctx.detach()
