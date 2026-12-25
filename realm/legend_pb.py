"""TS Legend: phó bản đơn + đội — quét / đánh hết lượt miễn phí rồi mua thêm lượt tới khi server báo hết lượt mua.

Phó bản đội (capture 09/12/2026 11:27, PB 1 "Thảo Phạt Thiên Sư" và PB 14 "Ngày Tàn Hoạn Quan"):
  * Quét giống PB đơn, không cần phòng: C:2f-05 ``u16 id`` -> S:2f-05 ``00, u16 id, n, n×{u16, u32}`` (8 món).
  * Mua lượt giống PB đơn (sellId 13 + id) nhưng giá 100, 200, 300 vàng; lần 4 lý do 11 (hết lượt mua).
  * Mỗi PB đội có cờ ngày riêng (1 lượt miễn phí / PB).
  * Đánh 1 mình (tạo phòng riêng, không cần mời): realm/legend_team.py đi theo bước nhiệm vụ của PB (nói NPC, vào
    vùng, qua cửa, đánh) tới khi server báo hết PB. Đánh qua 1 lần là có dấu quét: các lượt sau quét được.

Giao thức lấy từ capture PCAPdroid 09/12/2026 11:21 (PB 3 "Khiêu Chiến Đậu Đậu", lv 81-150) và
``Logic/Dungeon.lua`` của client H5 (TSCC). Op viết hex như trên dây (0x2f = 47, 0x54 = 84, 0x0d = 13).

Vào + đánh (lượt miễn phí, chưa có dấu quét):
  * C:2f-02 ``u16 id, u8 0`` (tạo phòng, không mật khẩu) -> S:2f-02 ``u8 kết quả`` (0 = vào; 4 = hết lượt…),
    server đổi map (S:07-00 / S:0c-00 của mình) rồi S:2f-14 ``u16 id``.
  * Client: C:14-08 ``u16 id-1`` (bắt đầu sự kiện), C:0c-01 (đổi map xong), C:07-01.
  * S:14-01 (bước sự kiện) -> C:14-06 (đi tiếp) -> trận: S:0b-fa (đội hình), mỗi lượt S:34-01 -> mỗi đơn vị
    của mình một C:32-01 ``[cột][hàng][cột đích][hàng đích] u16 skill, u8 1..220, u8 ngẫu nhiên``.
  * Trận xong: S:0b-00, rồi S:2f-0c ``u8 kq, u16 id, u8 n, n×{u16 đồ, u32 số}`` (phần thưởng).
  * Rời: C:0d-04 ``i64 roleId`` -> S:2f-0a + về map cũ.

Quét (đã có dấu quét): C:2f-05 ``u16 id`` -> S:2f-05 ``u8 kq`` (0 thì kèm ``u16 id, u8 n, n×{u16, u32}``).
  Mã lỗi: 1 không có PB, 2 sai cấp, 3 đang trong phòng, 4 hết lượt, 8 đang đánh, 9 chưa có dấu quét, 10 thiếu VIP.

Mua lượt (UISell sellId 13): C:54-01 ``u16 13, u16 id`` -> S:54-01 ``u16 13, u8 kind`` (1/2/3 + u32 giá vàng;
  0 + u8 lý do, 11 = đã mua tối đa) -> C:54-02 ``u8 2, u16 13, u16 id`` -> S:2f-04 ``u8 0`` + S:54-02 ``u16 13, u8 1``.
  Capture: giá 50, 100, 150 vàng rồi lần 4 báo lý do 11.
"""
from __future__ import annotations

import random
import struct
import threading
import time

from . import legend_lohk as L

SELL_RESET = 13
ATTACK = 10000            # "Đấu Vật" — đánh thường, không tốn SP

# Dungeon_C.dat (data/ + data-vi/ của client H5 2.4.69): kind 2 = phó bản đơn.
# event = chỉ số sự kiện gửi trong C:14-08 khi vào để đánh (đã thấy ở capture cho PB 3 = id-1; 4 PB "Khiêu Chiến
# Đậu Đậu" dùng chung map 62001). PB không có event thì chỉ quét được.
DUNGEONS = {
    2: {"name": "Khiêu Chiến Đậu Đậu", "lv": (15, 80), "event": 1},
    3: {"name": "Khiêu Chiến Đậu Đậu", "lv": (81, 150), "event": 2},
    4: {"name": "Khiêu Chiến Đậu Đậu", "lv": (151, 200), "event": 3},
    5: {"name": "Khiêu Chiến Đậu Đậu", "lv": (201, 450), "event": 4},
    6: {"name": "Săn Kho Báu", "lv": (15, 80)},
    7: {"name": "Săn Kho Báu", "lv": (81, 150)},
    8: {"name": "Săn Kho Báu", "lv": (151, 200)},
    9: {"name": "Săn Kho Báu", "lv": (201, 450)},
    10: {"name": "Tìm Đậu Đậu", "lv": (15, 80)},
    11: {"name": "Tìm Đậu Đậu", "lv": (81, 150)},
    12: {"name": "Tìm Đậu Đậu", "lv": (151, 200)},
    13: {"name": "Tìm Đậu Đậu", "lv": (201, 450)},
}
# kind 1 = phó bản đội (tối đa 5 người). Bản data-vi có 1, 14, 15, 16.
TEAM = {
    1: {"name": "Thảo Phạt Thiên Sư", "lv": (20, 450), "team": True},
    61: {"name": "Kiếm Các Chiến", "lv": (40, 450), "team": True},
    14: {"name": "Ngày Tàn Hoạn Quan", "lv": (50, 450), "team": True},
    15: {"name": "Đại Chiến Lữ Bố", "lv": (80, 450), "team": True},
    16: {"name": "Hỏa Thiêu Bộc Dương", "lv": (110, 450), "team": True},
    17: {"name": "Tấn Công Giang Đông", "lv": (140, 450), "team": True},
    38: {"name": "Kế Trảm Xa Trụ", "lv": (170, 450), "team": True},
}
# "Bình Định Khăn Vàng" (capture VPN 21/12 18:36, vào 1 mình): mã 60, ngoài bản data-vi cũ. Chưa rõ mấy lượt / ngày: đi tới
# khi server báo hết lượt, tối đa 3. Chỉ đánh
# (chưa thấy quét / mua lượt trong capture nên không thử).
CHAIN = {
    60: {"name": "Bình Định Khăn Vàng", "lv": (1, 450), "team": True, "chain": True, "runs": 3},
}
SOLO = dict(DUNGEONS)
DUNGEONS.update(TEAM)
DUNGEONS.update(CHAIN)

RESULT = {0: "thành công", 1: "không có phó bản này", 2: "không đúng cấp", 3: "đang ở trong phòng phó bản",
          4: "hết lượt", 5: "không vào được (đang ở trong tổ đội thì rời tổ đội trước)", 6: "phòng đầy", 7: "phòng không tồn tại", 8: "đang đánh",
          9: "chưa có dấu quét (phải đánh qua 1 lần)", 10: "thiếu cấp VIP"}
SKIP_DUNGEON = (1, 2, 5)        # PB này không dành cho nhân vật -> bỏ qua

# Cờ ngày (dayilyFlag của Dungeon_C.dat, = missionFlag + 2) -> bước nhiệm vụ server gửi lúc đăng nhập (S:18-06,
# legend_lohk.track_marks). Bước >= 1 = lượt miễn phí hôm nay đã đi. 4 PB cùng tên (4 khung cấp) dùng chung 1 cờ.
# pcap VPN 15/12 08:35: quét PB 4 -> 18-01 12336, PB 8 -> 12344, PB 12 -> 12360, PB 1 -> 12334, PB 14 -> 12454,
# PB 15 -> 12458; đánh PB 16 -> 12462, PB 17 -> 12505 (16/12). Mua lượt -> 18-04 xoá cờ.
# PB 38, 61: server trả "không có phó bản này" (log 16/12) -> không có cờ, Daily bỏ qua khi đã biết dữ liệu server.
DAILY_FLAG = {1: 12334, 14: 12454, 15: 12458, 16: 12462, 17: 12505, 60: 13181}
for _i in range(2, 6):
    DAILY_FLAG[_i] = 12336
for _i in range(6, 10):
    DAILY_FLAG[_i] = 12344
for _i in range(10, 14):
    DAILY_FLAG[_i] = 12360


def fits_level(client, did):
    """Đúng khung cấp của PB? Chưa biết cấp nhân vật thì coi như đúng. Byte Lv của S:03-00 tối đa 200; nhân vật
    chuyển sinh 3 thì cấp thật = Lv + 200 (Role.playerMaxLv, Logic/Dungeon.lua) mà gói này không cho biết -> nhận cả 2."""
    lv = getattr(client, "level", None)
    d = DUNGEONS.get(did)
    if not lv or not d:
        return True
    return any(d["lv"][0] <= x <= d["lv"][1] for x in (lv, lv + 200))


def daily_max(did):
    """Số lượt miễn phí mỗi ngày (tối đa bot đi; PB 60 là 3, còn lại 1)."""
    return DUNGEONS.get(did, {}).get("runs", 1)


def runs_done(client, did):
    """Số lượt hôm nay đã đi theo cờ ngày của server, None khi chưa có dữ liệu / dữ liệu của ngày trước."""
    marks, at = getattr(client, "marks", None), getattr(client, "marks_at", None)
    flag = DAILY_FLAG.get(did)
    if marks is None or flag is None:
        return None
    if at and time.strftime("%Y%m%d", time.localtime(at)) != time.strftime("%Y%m%d"):
        return None
    return marks.get(flag, 0)


def daily_used(client, ids=None, one_per_flag=False):
    """{id: True (lượt miễn phí hôm nay đã đi) / False (chưa đi)} theo dữ liệu server lúc đăng nhập, chỉ các PB
    đúng cấp nhân vật. None khi chưa có dữ liệu (đăng nhập trước khi bot / VPN chạy).
    ``one_per_flag``: mỗi cờ chỉ 1 PB (khung cấp thấp nhất hợp) — để hiện, khỏi lặp PB cùng tên khác khung cấp."""
    marks = getattr(client, "marks", None)
    at = getattr(client, "marks_at", None)
    if marks is None or (at and time.strftime("%Y%m%d", time.localtime(at)) != time.strftime("%Y%m%d")):
        return None                       # chưa có / đăng nhập từ hôm qua (qua ngày server làm mới lượt)
    out, seen = {}, set()
    for did in sorted(ids if ids is not None else ids_for("all")):
        flag = DAILY_FLAG.get(did)
        if flag is None or not fits_level(client, did) or (one_per_flag and flag in seen):
            continue
        seen.add(flag)
        out[did] = marks.get(flag, 0) >= daily_max(did)
    return out


def dname(did):
    d = DUNGEONS.get(did)
    if not d:
        return "PB %d" % did
    if d.get("chain"):
        return "%s (PB %d)" % (d["name"], did)
    return "%s%s (PB %d, lv %d-%d)" % ("[Đội] " if d.get("team") else "", d["name"], did, d["lv"][0], d["lv"][1])


def ids_for(kind="all"):
    """Danh sách id theo loại: "solo", "team", "chain" (Bình Định Khăn Vàng) hoặc "all" (đơn trước, đội sau, không gồm "chain")."""
    if kind == "chain":
        return sorted(CHAIN)
    solo, team = sorted(SOLO), list(TEAM)
    return solo if kind == "solo" else team if kind == "team" else solo + team


# ---------------------------------------------------------------- giải gói
def _body(pkt, op, sub):
    if len(pkt) >= 9 and pkt[6] == op and pkt[7] == sub:
        return pkt[9:]
    return None


def _rewards(b, off):
    """u16 id, u8 n, n×{u16 đồ, u32 số} từ ``off`` -> (id, [(đồ, số)])."""
    if len(b) < off + 3:
        return None, []
    did, n = struct.unpack_from("<HB", b, off)
    out = []
    o = off + 3
    for _ in range(n):
        if len(b) < o + 6:
            break
        out.append(struct.unpack_from("<HI", b, o))
        o += 6
    return did, out


def parse_result(pkt, sub):
    """S:2f-02 (vào) / S:2f-04 (mua lượt) / S:2f-05 (quét) / S:2f-0c (kết thúc) -> dict hoặc None."""
    b = _body(pkt, 0x2F, sub)
    if not b:
        return None
    d = {"code": b[0], "id": None, "rewards": []}
    if b[0] == 0 and sub in (0x05, 0x0C):
        d["id"], d["rewards"] = _rewards(b, 1)
    return d


def parse_roster(pkt, player_id):
    """S:0b-fa -> {"mine": [(c, h)], "foes": [(c, h)]}. Bản ghi (FightField.RoleAppear): u8 warType, u8 kind,
    i64 roleId, u16 idx, i64 masterId, u8 cột, u8 hàng, u32 maxHp, maxSp, hp, sp, … (độ dài thay đổi theo loại)
    -> tìm theo mẫu: nhân vật = roleId của mình + idx + master 0; đồ đệ = master là mình; quái = roleId nhỏ,
    idx = roleId, master 0."""
    b = _body(pkt, 0x0B, 0xFA)
    if b is None:
        return None
    me = struct.pack("<q", player_id) if player_id is not None else None
    mine, foes = [], []
    zero8 = bytes(8)
    for k in range(3, len(b) - 21):
        rid = b[k:k + 8]
        master = b[k + 10:k + 18]
        pos = (b[k + 18], b[k + 19])
        if b[k - 2] not in (1, 2, 3) or pos[0] > 4 or pos[1] > 4:
            continue
        hp, sp, hp2 = struct.unpack_from("<III", b, k + 20) if len(b) >= k + 32 else (0, 0, 1)
        if hp2 > hp or hp == 0:                       # maxHp phải >= hp
            continue
        if me is not None and (rid == me and master == zero8 or master == me):
            if pos not in mine:
                mine.append(pos)
        elif master == zero8 and rid[2:] == bytes(6) and rid[:2] == b[k + 8:k + 10] and rid != zero8:
            if pos not in foes:
                foes.append(pos)
    return {"mine": mine, "foes": foes}


def command(src, dst, skill=ATTACK, rnd=random):
    """C:32-01 lệnh đánh 1 đơn vị (2 byte cuối như client: 1..220 rồi 0..255)."""
    return bytes(src) + bytes(dst) + struct.pack("<H", skill) + bytes([rnd.randint(1, 220), rnd.randint(0, 255)])


# ---------------------------------------------------------------- điều khiển
class Dungeon:
    """Gắn vào 1 LegendClient đã đăng nhập (dùng chung kết nối Lật ô / Hồn)."""

    def __init__(self, client, log=print):
        self.c = client
        self.log = log
        self.ev = []                  # (loại, giá trị)
        self.battle = False
        self.mine, self.foes = [], []
        self.turns = 0
        self.step = 0                 # số S:14-01 (bước sự kiện) đã nhận
        self.lock = threading.Lock()
        self.ai = None                # legend_smartai.Fighter (AUTO thông minh): có thì nó ra lệnh thay đánh thường
        client.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.c.listeners.remove(self.on_packet)
        except ValueError:
            pass

    # gói từ luồng đọc
    def on_packet(self, pkt):
        op, sub = pkt[6], pkt[7]
        if op == 0x2F and sub in (0x02, 0x04, 0x05, 0x0C, 0x0A):
            r = parse_result(pkt, sub) if sub != 0x0A else {"code": 0}
            self.ev.append(("2f%02x" % sub, r))
        elif op == 0x0B and sub == 0xFA:
            r = parse_roster(pkt, self.c.player_id)
            with self.lock:
                self.battle, self.mine, self.foes = True, r["mine"], r["foes"]
        elif op == 0x0B and sub == 0x01 and len(pkt) >= 11:
            pos = (pkt[9], pkt[10])
            with self.lock:
                if pos in self.foes:
                    self.foes.remove(pos)
                if pos in self.mine:
                    self.mine.remove(pos)
        elif op == 0x0B and sub == 0x00:
            self.battle = False
        elif op == 0x34 and sub == 0x01:
            self._act()
        elif op == 0x14 and sub == 0x01:
            from .legend_walk import bot_next
            if bot_next(self.c, bytes(pkt[9:])) or not getattr(self.c, "vpn", False):
                self.step += 1

    def _act(self):
        if self.ai is not None:
            self.turns += 1
            return
        with self.lock:
            mine, foes = list(self.mine), list(self.foes)
        if not mine or not foes:
            return
        self.turns += 1
        tgt = foes[0]
        for src in mine:
            self.c.send(0x32, 0x01, command(src, tgt))

    def _take(self, kind, timeout):
        end = time.time() + timeout
        while time.time() < end and self.c.alive:
            for i, (k, v) in enumerate(self.ev):
                if k == kind:
                    del self.ev[i]
                    return v
            time.sleep(0.05)
        return None

    # thao tác
    def sweep(self, did, timeout=8):
        self.ev.clear()
        self.c.send(0x2F, 0x05, struct.pack("<H", did))
        return self._take("2f05", timeout)

    def buy(self, did, max_price=None, timeout=8):
        """Mua 1 lượt. -> {ok, price, reason, maxed, error}."""
        res = {"ok": False, "price": 0, "maxed": False, "nogold": False, "error": ""}
        with self.c.cv:
            self.c.events = [e for e in self.c.events if e[0] not in ("us1", "us2")]
        self.ev.clear()
        args = struct.pack("<HH", SELL_RESET, did)
        self.c.send(0x54, 0x01, args)
        q = self.c._take("us1", timeout)
        if q is None or q["sell"] != SELL_RESET:
            res["error"] = "server không trả lời khi hỏi giá mua lượt"
            return res
        if q["kind"] == 0:
            res["maxed"] = q.get("reason") == 11
            res["nogold"] = q.get("reason") == 5
            res["error"] = "đã mua tối đa lượt hôm nay" if res["maxed"] else \
                "server từ chối: " + L.SELL_FAIL.get(q.get("reason"), "mã lỗi %s" % q.get("reason"))
            return res
        if q["kind"] not in (1, 2, 3, 254):
            res["error"] = "server đòi trả kiểu %s (chưa hỗ trợ)" % q["kind"]
            return res
        res["price"] = q.get("money", 0)
        if max_price is not None and res["price"] > max_price:
            res["error"] = "giá %d vàng vượt ngân sách còn lại %d" % (res["price"], max_price)
            return res
        gold = getattr(self.c, "gold", None)
        if q["kind"] != 254 and isinstance(gold, int) and res["price"] > gold:
            res["nogold"] = True
            res["error"] = "thiếu vàng: giá %d, còn %d" % (res["price"], gold)
            return res
        self.c.send(0x54, 0x02, bytes([2]) + args)
        r = self.c._take("us2", timeout)
        reset = self._take("2f04", 2)
        if r is None or r["kind"] != 1 or (reset is not None and reset["code"] != 0):
            res["nogold"] = bool(r) and r.get("reason") == 5
            res["error"] = "mua lượt thất bại (%s)" % (L.SELL_FAIL.get(r.get("reason"), r.get("reason")) if r else "không trả lời")
            return res
        res["ok"] = True
        return res

    def fight(self, did, should_stop=lambda: False, timeout=240):
        """Vào PB rồi tự đánh tới khi server báo kết thúc. -> dict {code, rewards, error}."""
        info = DUNGEONS.get(did, {})
        self.ev.clear()
        self.step, self.turns, self.battle = 0, 0, False
        self.c.send(0x2F, 0x02, struct.pack("<HB", did, 0))
        r = self._take("2f02", 8)
        if r is None:
            return {"code": None, "error": "server không trả lời khi vào phó bản"}
        if r["code"] != 0:
            return {"code": r["code"], "error": RESULT.get(r["code"], "mã %s" % r["code"])}
        if "event" not in info:
            self._leave()
            return {"code": None, "error": "chưa biết cách đánh PB này (chỉ quét được)"}
        time.sleep(0.8)
        self.c.send(0x14, 0x08, struct.pack("<H", info["event"]))
        self.c.send(0x0C, 0x01)
        self.c.send(0x07, 0x01)
        end = time.time() + timeout
        seen_step, last_adv = 0, 0.0
        while time.time() < end and self.c.alive:
            if should_stop():
                self._leave()
                return {"code": None, "error": "đã dừng giữa chừng"}
            for i, (k, v) in enumerate(self.ev):
                if k == "2f0c":
                    del self.ev[i]
                    time.sleep(1.0)
                    self._leave(result=True)
                    return {"code": v["code"], "rewards": v["rewards"], "turns": self.turns,
                            "error": "" if v["code"] == 0 else "kết thúc với mã %s" % v["code"]}
            # bước sự kiện mới, không trong trận -> đi tiếp (đúng 1 lần mỗi bước, như client bấm)
            if self.step > seen_step and not self.battle and time.time() - last_adv > 0.8:
                seen_step = self.step
                last_adv = time.time()
                self.c.send(0x14, 0x06)
            time.sleep(0.1)
        self._leave()
        return {"code": None, "error": "quá %ds chưa xong phó bản" % timeout}

    def _leave(self, result=False):
        """Rời phó bản. ``result``: vừa có kết quả nên game đang hiện bảng kết quả."""
        if self.c.player_id is not None and self.c.alive:
            if not (result and getattr(self.c, "signed", False) and self.c.taps.close_result()):
                self.c.send(0x0D, 0x04, struct.pack("<q", self.c.player_id))
            self._take("2f0a", 4)
            time.sleep(1.0)


# ---------------------------------------------------------------- vòng chạy
def run(client, ids=None, mode="sweep", buy=True, max_gold=None, max_buys=None, log=print,
        should_stop=lambda: False, state=None, sleep=time.sleep, smart=False):
    """Với mỗi PB đơn trong ``ids`` (mặc định tất cả): dùng hết lượt (quét; chưa có dấu quét thì đánh) rồi mua
    thêm lượt và dùng tiếp tới khi server báo đã mua tối đa / hết ngân sách ``max_gold``.
    ``mode``: "sweep" (quét, không quét được thì đánh) hoặc "fight" (luôn vào đánh).
    Trả dict tổng kết {dungeons: {id: {...}}, gold, rewards: {đồ: số}}."""
    st = state if state is not None else {}
    st.update(dungeons={}, gold=0, rewards={}, runs=0, bought=0)
    d = Dungeon(client, log=log)
    from .legend_smartai import Fighter          # luôn có: bật / tắt AUTO thông minh lúc đang chạy (client.live_smart)
    d.ai = Fighter(client, smart=smart, log=lambda m: log("  🧠 " + m) if d.ai.smart else None)
    order = list(ids or ids_for("all"))
    try:
        from . import legend_team as LT
        cur = getattr(client, "scene", None)
        here = next((x for x in order if DUNGEONS.get(x, {}).get("team") and LT.known(x)
                     and LT.scene_of(x) == cur), None)
        if here is not None:                    # đang đứng trong PB đội (lần trước bấm Dừng) -> làm PB đó trước
            order.remove(here)
            order.insert(0, here)
    except Exception:
        here = None
    used = daily_used(client, order)
    if used is not None:
        lv = getattr(client, "level", None)
        order = [x for x in order if x in used or x == here]
        order.sort(key=lambda x: (x != here, used.get(x, False)))        # chưa đi lên trước
        show = daily_used(client, order, one_per_flag=True) or {}
        done_n = [dname(x) for x in order if x in show and show[x]]
        todo_n = [dname(x) for x in order if x in show and not show[x]]
        log("📋 Theo server lúc đăng nhập%s: chưa đi %d PB%s · đã đi %d PB%s" % (
            (" (nhân vật cấp %d)" % lv) if lv else "", len(todo_n), (": " + ", ".join(todo_n)) if todo_n else "",
            len(done_n), (" — " + ("mua thêm lượt" if buy else "bỏ qua")) if done_n else ""))
        for x in order:
            if used.get(x):
                st["dungeons"][x] = {"name": dname(x), "swept": 0, "fought": 0, "bought": 0, "gold": 0,
                                     "note": "đã đi hôm nay", "used": True}
    try:
        for did in order:
            if should_stop():
                break
            row = st["dungeons"].setdefault(did, {"name": dname(did), "swept": 0, "fought": 0, "bought": 0,
                                                  "gold": 0, "note": ""})
            buys = 0
            fight_ok = True
            free_used = bool(used and used.get(did)) and did != here
            if free_used and not buy:
                log("  ✓ %s: đã đi hôm nay -> bỏ qua" % dname(did))
                continue
            chain = bool(DUNGEONS.get(did, {}).get("chain"))
            tries = 0
            if chain and not (runs_done(client, did) or 0) >= daily_max(did) and not _in_team_pb(d, did):
                from .legend_rules import fill_lineup
                fill_lineup(client, log=lambda m: log("  " + m), stop=should_stop)
            while not should_stop():
                if chain:
                    n, cap = runs_done(client, did), daily_max(did)
                    if tries >= cap or (n is not None and n >= cap and not _in_team_pb(d, did)):
                        row["note"] = row["note"] or "đủ %d lượt hôm nay" % cap
                        log("  ⏹ %s: đủ %d lượt hôm nay" % (dname(did), cap))
                        break
                    tries += 1
                    log("  🏯 %s: lượt %d/%d" % (dname(did), min(cap, (tries if n is None else n + 1)), cap))
                if free_used:                      # lượt miễn phí đã đi (server) -> khỏi quét thử, mua luôn
                    free_used = False
                    code, res = 4, {}
                else:
                    code, res = _one_run(d, did, "fight" if chain else mode if fight_ok else "sweep", log, should_stop)
                if code == 0:
                    row["swept" if res.get("swept") else "fought"] += 1
                    st["runs"] += 1
                    for iid, qty in res.get("rewards") or []:
                        st["rewards"][iid] = st["rewards"].get(iid, 0) + qty
                    log("  ✅ %s: %s — thưởng %s" % (dname(did), "quét" if res.get("swept") else "đánh xong",
                                                      _fmt(res.get("rewards"))))
                    sleep(0.8)
                    continue
                if code == "lost":                 # PB 60: thua thì đi lượt kế (vẫn trong giới hạn lượt ngày)
                    row["lost"] = row.get("lost", 0) + 1
                    row["note"] = "thua %d lượt" % row["lost"]
                    log("  💀 %s: %s" % (dname(did), res.get("error")))
                    sleep(1.5)
                    continue
                if code == "stopped":
                    log("  ⏸ %s: %s" % (dname(did), res.get("error")))
                    break
                if code in SKIP_DUNGEON:
                    row["note"] = RESULT.get(code, "")
                    log("  ⏭ %s: %s -> bỏ qua" % (dname(did), RESULT.get(code)))
                    break
                if code == "nofight":
                    fight_ok = False
                    row["note"] = res.get("error", "")
                    log("  ⚠️ %s: %s" % (dname(did), row["note"]))
                    break
                if code != 4:
                    row["note"] = res.get("error") or RESULT.get(code, "mã %s" % code)
                    log("  ❌ %s: %s -> sang PB khác" % (dname(did), row["note"]))
                    break
                # hết lượt -> mua thêm
                if not buy or chain:
                    row["note"] = "hết lượt (không mua thêm)"
                    log("  ⏹ %s: hết lượt miễn phí" % dname(did))
                    break
                if max_buys is not None and buys >= max_buys:
                    row["note"] = "đã mua đủ %d lượt theo cài đặt" % max_buys
                    log("  ⏹ %s: %s" % (dname(did), row["note"]))
                    break
                left = None if max_gold is None else max_gold - st["gold"]
                b = d.buy(did, max_price=left)
                if not b["ok"]:
                    row["note"] = b["error"]
                    log("  ⏹ %s: %s" % (dname(did), b["error"]))
                    if left is not None and b["price"] and b["price"] > left:
                        return _done(st, log, "hết ngân sách vàng")
                    if b.get("nogold"):
                        return _done(st, log, "thiếu vàng — dừng")
                    break
                buys += 1
                row["bought"] += 1
                row["gold"] += b["price"]
                st["gold"] += b["price"]
                st["bought"] += 1
                log("  🛒 %s: mua lượt thứ %d giá %d vàng (vàng còn %s)" % (dname(did), buys, b["price"], client.gold))
                sleep(0.8)
        return _done(st, log, "dừng theo yêu cầu" if should_stop() else "xong")
    finally:
        d.detach()
        if d.ai is not None:
            d.ai.detach()


def _in_team_pb(d, did):
    try:
        from . import legend_team as LT
        sc = LT.scene_of(did)
        return sc is not None and getattr(d.c, "scene", None) == sc
    except Exception:
        return False


def _one_run(d, did, mode, log, should_stop):
    """1 lượt: quét được thì quét, không thì đánh. -> (mã, dict)."""
    if mode != "fight" and not _in_team_pb(d, did):
        r = d.sweep(did)
        if r is None:
            return None, {"error": "server không trả lời khi quét"}
        if r["code"] == 0:
            return 0, {"swept": True, "rewards": r["rewards"]}
        if r["code"] == 3:                         # còn kẹt trong phòng: rời rồi thử lại 1 lần
            d.c.send(0x2F, 0x0A)
            time.sleep(1.5)
            r = d.sweep(did)
            if r is not None and r["code"] == 0:
                return 0, {"swept": True, "rewards": r["rewards"]}
        if r is None or r["code"] not in (9, 10):
            return (r["code"] if r else None), {"error": RESULT.get(r["code"]) if r else "không trả lời"}
        log("  %s: %s -> vào đánh" % (dname(did), RESULT[r["code"]]))
    if DUNGEONS.get(did, {}).get("team"):
        from . import legend_team as LT
        if not LT.known(did):
            return "nofight", {"error": "chưa có kịch bản PB đội này — vào game đánh tay 1 lần, sau đó bot quét được"}
        log("  ⚔️ %s: tạo phòng 1 mình, tự đi theo nhiệm vụ PB + đánh..." % dname(did))
        tr = LT.TeamRun(d, log=log)
        try:
            r = tr.run(did, should_stop)
        finally:
            tr.detach()
        if r.get("stopped"):
            return "stopped", r
        if DUNGEONS[did].get("chain") and (r.get("lost") or r.get("fights") and r.get("code") != 0):
            return "lost", r
        if r.get("code") is None and r.get("error"):
            return "nofight", r
        return r.get("code"), r
    if "event" not in DUNGEONS.get(did, {}):
        return "nofight", {"error": "không quét được và chưa biết cách đánh PB này"}
    log("  ⚔️ %s: vào đánh..." % dname(did))
    r = d.fight(did, should_stop)
    return r.get("code"), r


def _fmt(rewards):
    if not rewards:
        return "—"
    return ", ".join("%s x%d" % (L.item_name(i), q) for i, q in rewards)


def _done(st, log, why):
    st["why"] = why
    log("===== TỔNG KẾT PHÓ BẢN (%s) =====\n%s" % (why, summary(st)))
    return st


def summary(st) -> str:
    lines = ["Lượt đã dùng: %d  ·  Mua thêm: %d lượt  ·  Vàng đã tiêu: %d" % (st.get("runs", 0), st.get("bought", 0),
                                                                           st.get("gold", 0))]
    for did, r in sorted((st.get("dungeons") or {}).items()):
        if r["swept"] or r["fought"] or r["bought"]:
            lines.append("• %s: quét %d, đánh %d, mua %d (%d vàng)%s" % (r["name"], r["swept"], r["fought"], r["bought"],
                                                                     r["gold"], ("  — " + r["note"]) if r["note"] else ""))
    rw = st.get("rewards") or {}
    if rw:
        lines.append("Phần thưởng: " + ", ".join("%s x%d" % (L.item_name(i), q) for i, q in sorted(rw.items())))
    return "\n".join(lines)
