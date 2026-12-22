"""TS Legend: 📅 Phó bản tuần thường (Bách Chiến Thiên Quan, 40 ải) — tạo phòng, chờ đúng người, kích người lạ, bắt đầu.
PB tuần đặc biệt (Bách Chiến Đặc Biệt) ở legend_events.run_bachchien; week_api nối 2 cái liền nhau.

Giao thức lấy từ capture VPN 21/12/2026 (legend_vpn_20261221_194652.pcap, đội 2 người, 18:52–20:02) và
Logic/Dungeon.lua của client. Op viết hex như trên dây (0x2f = 47):
  * Mã PB 18..37 = ải 1..20, 39..58 = ải 21..40 (38 không thuộc PB tuần). Cờ đã qua của tuần (S:18-01 lúc thắng,
    S:18-06 lúc đăng nhập): 12722, 12724, … (ải 1..20) và 13000, 13002, … (ải 21..40).
  * Đang có tổ đội thì rời trước: C:0d-04 ``i64 đội trưởng``.
  * C:2f-02 ``u16 mã, u8 0`` -> S:2f-02 ``u8 kq``. Rao kênh thế giới: C:2f-09 ``02`` (client chặn < 20 giây/lần).
    Mời bạn bè: C:2f-08 ``i64``. Kích: C:2f-11 ``i64``.
  * Người vào: S:2f-0d ``i64, L tên, …``. Sẵn sàng: S:2f-0b ``i64, u8``. Ra: S:2f-0a ``i64, u8 lý do``.
  * Mọi người sẵn sàng -> C:2f-0c -> S:2f-0b của chủ phòng (đếm 5 giây) -> S:2f-14 ``u16 mã``, S:07-00 sang map 62015.
  * Server tự mở trận từng ải (cách nhau ~7 giây), không cần gửi gì ngoài lệnh đánh; mỗi ải 1 gói S:2f-14.
  * Hết ải 40: S:2f-0c ``00, u16 58, n, n×{u16, u32}`` -> C:0d-04 -> S:2f-0a lý do 3, về map cũ, tổ đội tự tan.
Chưa có trong capture: kích, mời bạn, thua giữa chừng, vào lại từ ải dở (viết theo client).
"""
from __future__ import annotations

import datetime
import struct
import time

from . import legend_events as E
from . import legend_pb as P
from .tower2k import norm

STAGES = list(range(18, 38)) + list(range(39, 59))      # mã PB theo thứ tự ải 1..40
TOTAL = len(STAGES)
FLAGS = [12722 + 2 * i for i in range(20)] + [13000 + 2 * i for i in range(20)]
RECRUIT_GAP = 25.0               # giây giữa 2 lần rao kênh thế giới (client: tối thiểu 20)
INVITE_GAP = 25.0
KICK_GAP = 3.0
START_WAIT = 25.0                # bấm bắt đầu xong mà chưa vào map -> coi như chưa bắt đầu được
IDLE_MAX = 120.0                 # trong PB mà không có trận nào lâu quá -> ra vào lại
LEAVE = {0: "tự rời", 1: "bị kích", 2: "mất kết nối", 3: "rời phó bản", 4: "mất kết nối"}


def stage_of(did):
    """Mã PB -> ải 1..40, không phải PB tuần -> None."""
    return STAGES.index(did) + 1 if did in STAGES else None


def _week(ts):
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=7)
    return d.isocalendar()[:2]


def done_stages(client, now=None):
    """{ải đã qua tuần này} theo server, None khi chưa có dữ liệu (đăng nhập từ tuần trước / VPN bật giữa chừng)."""
    marks, at = getattr(client, "marks", None), getattr(client, "marks_at", None)
    if marks is None or not at or _week(at) != _week(time.time() if now is None else now):
        return None
    return {i + 1 for i, f in enumerate(FLAGS) if marks.get(f, 0) >= 1}


def _name(b, off):
    n = b[off]
    return bytes(b[off + 1:off + 1 + n]).decode("utf-8", "replace").strip("\ufeff \x00")


class Room:
    """Theo dõi phòng, tổ đội và người chơi quanh đây từ gói server."""

    def __init__(self, client):
        self.c = client
        self.players = {}            # i64 -> {"name", "ready"} người khác trong phòng
        self.seen = {}               # tên chuẩn hoá -> i64 (người chơi thấy trên map)
        self.lead = None             # đội trưởng của tổ đội mình đang ở
        self.stage = None            # ải đang chạy (S:2f-14)
        self.stages = 0              # số gói S:2f-14 đã nhận
        self.passed = set()          # ải vừa qua (S:18-01)
        self.out = None              # mình bị đưa khỏi phòng: lý do
        self.end = None              # S:2f-0c -> {"code", "rewards"}
        self.create = None           # S:2f-02 kq
        self.fail = None             # S:2f-13 kq (không đủ điều kiện)
        client.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.c.listeners.remove(self.on_packet)
        except ValueError:
            pass

    def reset(self):
        self.players = {}
        self.stage = self.out = self.end = self.create = self.fail = None

    def on_packet(self, pkt):
        op, sub, b = pkt[6], pkt[7], bytes(pkt[9:])
        me = self.c.player_id
        if op == 0x2F:
            if sub == 0x02 and b:
                self.create = b[0]
            elif sub == 0x0D and len(b) >= 9:
                rid = struct.unpack_from("<q", b)[0]
                if rid != me:
                    self.players[rid] = {"name": _name(b, 8), "ready": False}
            elif sub == 0x0B and len(b) >= 9:
                rid = struct.unpack_from("<q", b)[0]
                if rid in self.players:
                    self.players[rid]["ready"] = b[8] != 0
            elif sub == 0x0A and len(b) >= 9:
                rid = struct.unpack_from("<q", b)[0]
                self.players.pop(rid, None)
                if rid == me:
                    self.out = b[8]
            elif sub == 0x14 and len(b) >= 2:
                n = stage_of(struct.unpack_from("<H", b)[0])
                if n is not None:
                    self.stage = n
                    self.stages += 1
            elif sub == 0x0C:
                self.end = P.parse_result(pkt, 0x0C)
            elif sub == 0x13 and b:
                self.fail = b[0]
        elif op == 0x18 and sub == 0x01 and len(b) >= 3:
            f = struct.unpack_from("<H", b)[0]
            if f in FLAGS:
                self.passed.add(FLAGS.index(f) + 1)
        elif op == 0x03 and sub == 0x00 and len(b) >= 46:
            nm = _name(b, 44)
            if nm:
                self.seen[norm(nm)] = struct.unpack_from("<q", b)[0]
        elif op == 0x0D:
            if sub == 0x05 and len(b) >= 16:
                lead, rid = struct.unpack_from("<qq", b)
                if me in (lead, rid):
                    self.lead = lead
            elif sub == 0x04 and len(b) >= 8:
                if struct.unpack_from("<q", b)[0] in (me, self.lead):
                    self.lead = None

    def id_of(self, name):
        """i64 của người tên ``name``: bạn bè trước, rồi người đang thấy trên map."""
        want = norm(name)
        for rid, f in list((getattr(self.c, "friends", None) or {}).items()):
            if norm(f.get("name")) == want:
                return rid
        return self.seen.get(want)


def room_view(room, names):
    """[{name, state, ok}] cho app: người cần mời, rồi người lạ đang bị kích."""
    inside = {norm(p["name"]): p for p in list(room.players.values())}
    out = []
    for n in names:
        p = inside.pop(norm(n), None)
        out.append({"name": n, "ok": bool(p and p["ready"]),
                    "state": "chưa vào phòng" if p is None else "sẵn sàng" if p["ready"] else "đã vào, chờ bấm Sẵn sàng"})
    out += [{"name": p["name"], "ok": False, "state": "người lạ, đang kích"} for p in inside.values()]
    return out


def _wait(ctx, cond, timeout):
    end = time.time() + timeout
    while time.time() < end and ctx.c.alive:
        if cond():
            return True
        time.sleep(0.05)
    return bool(cond())


def leave_party(ctx, room, lead=None):
    lead = lead or room.lead
    if lead is None:
        return
    ctx.log("👥 Đang ở trong tổ đội -> rời đội để tạo phòng")
    ctx.c.send(0x0D, 0x04, struct.pack("<q", lead))
    ctx.sleep(1.5)
    room.lead = None


def open_room(ctx, room, first, known):
    """Tạo phòng ở ải ``first``. ``known`` = biết chắc ải nào chưa đi; không biết thì hết lượt ải này thử ải kế.
    -> (ải của phòng, "") | (None, lý do) | (0, "") khi tuần này đã đi hết."""
    n, retried = first, False
    while ctx.c.alive and not ctx.stop():
        room.reset()
        ctx.c.send(0x2F, 0x02, struct.pack("<HB", STAGES[n - 1], 0))
        _wait(ctx, lambda: room.create is not None, 8.0)
        code = room.create
        if code == 0:
            return n, ""
        if code == 4:                                   # hết lượt ải này trong tuần
            if known:
                return None, "server báo ải %d hết lượt" % n
            if n >= TOTAL:
                return 0, ""
            n += 1
            ctx.sleep(1.0)
            continue
        if code in (3, 5) and not retried:              # còn kẹt phòng / tổ đội cũ
            retried = True
            if code == 3:
                ctx.c.send(0x2F, 0x0A)
                ctx.sleep(1.5)
            else:
                leave_party(ctx, room, room.lead or ctx.c.player_id)
            continue
        return None, "không tạo được phòng ải %d: %s" % (
            n, "server không trả lời" if code is None else P.RESULT.get(code, "mã %d" % code))
    return None, "dừng theo yêu cầu" if ctx.c.alive else "mất kết nối"


def fill_room(ctx, room, names, st, go, recruit, extra_ids):
    """Mời / rao, kích người lạ, đủ người + sẵn sàng thì bắt đầu. -> "" khi đã vào map PB, không thì lý do."""
    c, log = ctx.c, ctx.log
    want = {norm(n) for n in names}
    ids0 = {norm(k): v for k, v in (extra_ids or {}).items()}
    last_rec = last_inv = 0.0
    kicked, entered, invited = {}, set(), set()
    while c.alive and not ctx.stop():
        now = time.time()
        if room.out is not None:
            return "phòng bị đóng (%s)" % LEAVE.get(room.out, "mã %d" % room.out)
        players = dict(room.players)
        inside = {norm(p["name"]): p for p in players.values()}
        st["room"] = room_view(room, names)
        strangers = {rid: p for rid, p in players.items() if norm(p["name"]) not in want}
        for rid, p in strangers.items():
            if now - kicked.get(rid, 0) >= KICK_GAP:
                if rid not in kicked:
                    log("🚫 %s không có trong danh sách -> kích ra" % p["name"])
                kicked[rid] = now
                c.send(0x2F, 0x11, struct.pack("<q", rid))
        for rid in [r for r in kicked if r not in players]:
            kicked.pop(rid)
        for n in names:
            if norm(n) in inside and n not in entered:
                log("✅ %s đã vào phòng" % n)
        entered = {n for n in names if norm(n) in inside}
        missing = [n for n in names if norm(n) not in inside]
        waiting = [n for n in names if norm(n) in inside and not inside[norm(n)]["ready"]]
        forced = go.is_set()
        ready = not strangers and not waiting and (not missing or (forced and (players or not names)))
        if ready:
            log("▶ %s -> bắt đầu" % ("Đủ người, sẵn sàng" if not missing else "Bấm Vào luôn"))
            st["state"] = "Đang bắt đầu"
            s0, room.fail = room.stages, None
            c.send(0x2F, 0x0C)
            _wait(ctx, lambda: room.stages > s0 or room.fail is not None or room.out is not None, START_WAIT)
            if room.stages > s0:
                go.clear()
                ctx.after_map()
                return ""
            if room.fail is not None:
                return "server không cho bắt đầu: %s" % (
                    "chưa cho võ tướng ra trận" if room.fail == 3 else "chưa đủ điều kiện (mã %d)" % room.fail)
            if c.alive and room.out is None:
                log("⚠️ Bấm bắt đầu mà chưa vào được, thử lại")
            continue
        if forced and missing and not players:
            go.clear()
            log("⚠️ Phòng chưa có ai, chưa vào được")
        if missing:
            st["state"] = "Chờ %s vào phòng" % ", ".join(missing)
            if now - last_inv >= INVITE_GAP:
                last_inv = now
                for n in missing:
                    rid = ids0.get(norm(n)) or room.id_of(n)
                    if rid is not None:
                        c.send(0x2F, 0x08, struct.pack("<q", rid))
                        if n not in invited:
                            log("✉️ Mời %s" % n)
                            invited.add(n)
                    elif n not in invited:
                        invited.add(n)
                        log("🔎 %s chưa có trong bạn bè / quanh đây%s" % (
                            n, ", chờ vào từ kênh thế giới" if recruit else " -> kết bạn hoặc bật rao kênh thế giới"))
            if recruit and now - last_rec >= RECRUIT_GAP:
                if not last_rec:
                    log("📢 Rao phòng lên kênh thế giới (lặp lại mỗi %d giây tới khi đủ người)" % RECRUIT_GAP)
                last_rec = now
                c.send(0x2F, 0x09, b"\x02")
        elif waiting:
            st["state"] = "Chờ %s bấm Sẵn sàng" % ", ".join(waiting)
        time.sleep(0.2)
    return "dừng theo yêu cầu" if c.alive else "mất kết nối"


def play(ctx, room, st, sync):
    """Đánh liền các ải tới khi server báo kết thúc. -> ("end", kq) | ("out"|"idle"|"stop"|"dead", lý do)."""
    c = ctx.c
    last, cur, t0 = time.time(), None, time.time()
    while c.alive:
        sync()
        if room.stage != cur and room.stage is not None:
            cur, t0 = room.stage, time.time()
            st["current"] = st["floor"] = cur
            st["state"] = "Đang đánh ải %d/%d" % (cur, TOTAL)
            ctx.log("⚔️ Ải %d/%d" % (cur, TOTAL))
            last = time.time()
        if ctx.battle:
            last = time.time()
        elif room.end is not None:
            return "end", room.end
        elif room.out is not None:
            return "out", "bị đưa ra khỏi phó bản (%s)" % LEAVE.get(room.out, "mã %d" % room.out)
        elif ctx.stop():
            return "stop", "dừng theo yêu cầu"
        elif time.time() - last > IDLE_MAX:
            return "idle", "đứng %d giây không có trận" % IDLE_MAX
        time.sleep(0.1)
    return "dead", "mất kết nối"


def run_normal(client, names, go, recruit=True, max_losses=3, smart=True, log=print, should_stop=lambda: False,
               state=None, sleep=time.sleep, party_lead=None, extra_ids=None):
    """PB tuần thường từ ải chưa qua đầu tiên tới ải 40. st["state"] bắt đầu bằng "XONG" khi đã qua hết."""
    st = state if state is not None else {}
    title = "PB tuần thường"
    E._base(st, "week", title, max_losses)
    E._stages(st, TOTAL, "Ải %d")
    st["room"] = []
    ctx = E._Ctx(client, st, smart, log, should_stop, sleep)
    room = Room(client)
    room.lead = party_lead
    won = set()

    def sync():
        for n in sorted(room.passed - won):
            won.add(n)
            E._won(ctx, st, n, 0)
            log("✅ QUA ải %d/%d" % (n, TOTAL))

    def finish(why):
        st["room"] = []
        if why != "dừng theo yêu cầu" and not why.startswith(("XONG", "dừng:", "lỗi:", "mất kết nối")):
            why = "dừng: " + why
        return E._finish(ctx, st, title, why)

    try:
        while not should_stop():
            if E._too_many(st):
                return finish("dừng: đã thua %d lần (giới hạn %d)" % (st["losses"], st["max_losses"]))
            done = done_stages(client)
            for n in (done or set()) | won:
                st["stages"][n]["done"] = 1
            left = [n for n in range(1, TOTAL + 1) if not st["stages"][n]["done"]]
            if not left:
                return finish("XONG — đã qua đủ %d ải tuần này" % TOTAL)
            if not getattr(client, "vpn", False):       # xin lại danh sách người quanh đây để có mã người cần mời
                client.send(0x0C, 0x01)
                client.send(0x07, 0x01)
            leave_party(ctx, room)
            st["state"] = "Đang tạo phòng"
            n, why = open_room(ctx, room, left[0], done is not None)
            if n == 0:
                return finish("XONG — tuần này đã đi hết lượt")
            if n is None:
                return finish(why)
            for k in range(1, n):
                st["stages"][k]["done"] = 1
            log("🚪 Đã tạo phòng ải %d, chờ: %s" % (n, ", ".join(names) or "(đi 1 mình)"))
            why = fill_room(ctx, room, names, st, go, recruit, extra_ids)
            if why:
                if client.alive and room.out is None:
                    client.send(0x2F, 0x0A)             # rời phòng, không để phòng treo
                if why.startswith("phòng bị đóng"):
                    log("↩️ %s -> tạo lại" % why)
                    sleep(3.0)
                    continue
                return finish(why)
            st["room"] = []
            kind, res = play(ctx, room, st, sync)
            sleep(0.5)
            sync()
            if kind == "dead":
                return finish("mất kết nối")
            if kind != "out":
                sc = getattr(client, "scene", None)
                sleep(E._human(1.0, 2.0))
                client.send(0x0D, 0x04, struct.pack("<q", client.player_id))
                _wait(ctx, lambda: room.out is not None, 5.0)
                ctx.wait_scene(lambda s: s != sc, 5.0)
            room.lead = None                            # hết PB thì tổ đội của phòng tự tan
            ctx.after_map()
            if kind == "stop":
                return finish(res)
            if kind == "end" and res and res["code"] == 0:
                for iid, q in res["rewards"]:
                    st["rewards"][iid] = st["rewards"].get(iid, 0) + q
                log("🎁 Thưởng: %s" % P._fmt(res["rewards"]))
                if TOTAL in won:
                    return finish("XONG — đã qua đủ %d ải tuần này" % TOTAL)
            n = room.stage or n
            E._lost(ctx, st, n)
            log("💀 Dừng ở ải %d (%s) — thua %d/%s, tạo phòng lại" % (
                n, res if isinstance(res, str) else "thua trận", st["losses"], st["max_losses"] or "∞"))
            sleep(3.0)
        return finish("dừng theo yêu cầu")
    except Exception as e:
        log("Lỗi: %s" % e)
        return finish("lỗi: %s" % e)
    finally:
        room.detach()
        ctx.detach()


def special_left(client, log=print, timeout=5.0):
    """Ải kế của PB tuần đặc biệt: (kế, tổng) hoặc None khi server không trả lời. Xem trước khi mời tổ đội."""
    w = E._Watch(client)
    try:
        for _ in range(2):
            t0 = time.time()
            client.send(0x02, 0x02, E.chat_cmd(E.BC_INFO))
            got = E.parse_bc(w.wait_msg(t0, lambda k, s: s.startswith("\x01N"), timeout) or "")
            if got:
                return got[0], got[1]
        return None
    finally:
        w.detach()


class Guest:
    """Tab bot khác trong app có tên trong danh sách mời: tự vào phòng của chủ phòng, sẵn sàng, tự đánh."""

    def __init__(self, client, owner, smart=True, log=print):
        self.st = {}
        self.owner = owner
        self.log = log
        self.c = client
        self.ctx = E._Ctx(client, self.st, smart, log, lambda: False, time.sleep)
        client.listeners.append(self.on_packet)

    def detach(self):
        try:
            self.c.listeners.remove(self.on_packet)
        except ValueError:
            pass
        self.ctx.detach()

    def on_packet(self, pkt):
        op, sub, b = pkt[6], pkt[7], bytes(pkt[9:])
        if op == 0x2F and sub == 0x0F and len(b) >= 14:
            rid, _did, own = struct.unpack_from("<IHq", b)
            if own == self.owner:
                self.log("🚪 Nhận lời mời -> vào phòng")
                self.c.send(0x2F, 0x03, struct.pack("<IB", rid, 0))
        elif op == 0x2F and sub == 0x03 and b:
            if b[0] == 0:
                self.log("👍 Đã vào phòng, bấm Sẵn sàng")
                self.c.send(0x2F, 0x0B)
            else:
                self.log("⚠️ Không vào được phòng: %s" % P.RESULT.get(b[0], "mã %d" % b[0]))
        elif op == 0x2F and sub == 0x0C:
            self.c.send(0x0D, 0x04, struct.pack("<q", self.c.player_id))
        elif op == 0x07 and sub == 0x00 and len(b) >= 14 and not self.ctx.vpn \
                and struct.unpack_from("<q", b)[0] == self.c.player_id:
            self.c.send(0x0C, 0x01)
            self.c.send(0x07, 0x01)
