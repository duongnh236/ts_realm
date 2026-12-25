"""Chế độ "📡 Game thật (VPN)": app game TS Legend chính thức chạy bình thường, VpnService của app mình đứng giữa
(android GameVpn.java) và chuyển nguyên byte giữa game và server thật. Module này nhận bản sao luồng byte hai chiều,
giải khung (c0 91 + XOR 0xAD), dùng lại các bộ đọc gói của bot (legend_lohk / legend_rules / legend_smartai) để hiện
trạng thái, và ghi file .pcap (thay PCAPdroid).

Bước 2: kết nối của game được đăng ký như một "tài khoản" tab ``VPN`` trong legend_session (VpnClient), nên Lật ô
(lohk_api), Ghép / quay hồn (soul_api), Đội hình & Rule dùng lại nguyên code bot: lệnh của bot được CHÈN thành
nguyên gói vào luồng game -> server (GameVpn.inject, chỉ chèn ở ranh giới gói). AUTO thông minh: tới lượt thì đợi
một chút, game / người chơi chưa ra lệnh thì bot ra lệnh (theo rule từng đơn vị); người chơi bấm trước thì bot bỏ lượt.

Java gọi:  start(dir, host, port) · event(cid, "open"|"close", info) · feed(cid, "C"|"S", bytes) · stop()
App gọi (android_api):  vpn_status() -> JSON  ·  vpn_new_file() -> JSON
"""
from __future__ import annotations

import json
import os
import struct
import threading
import time

from . import legend_lohk as LL

XOR = LL.XOR
_LOCK = threading.RLock()
MAX_LINES = 120

# tên gói hay gặp (op, sub) -> chữ, cho danh sách gói gần nhất
NAMES = {
    (0x01, 0x00): "đăng nhập", (0x01, 0x02): "đăng nhập: kết quả", (0x00, 0x00): "ngắt kết nối",
    (0x02, 0x0A): "chữ server", (0x03, 0x00): "nhân vật xuất hiện", (0x07, 0x00): "dịch chuyển",
    (0x0C, 0x00): "đổi map", (0x08, 0x0D): "skill nhân vật", (0x0F, 0x08): "võ tướng mang theo",
    (0x0F, 0x01): "thêm võ tướng", (0x0F, 0x02): "bớt võ tướng", (0x0F, 0x0A): "xe ngựa", (0x0F, 0x0B): "lấy xe ngựa",
    (0x13, 0x01): "ra trận / nghỉ", (0x13, 0x02): "cho nghỉ", (0x13, 0x04): "con dẫn", (0x13, 0x08): "danh sách ra trận",
    (0x0B, 0xFA): "vào trận", (0x0B, 0x00): "hết trận", (0x0B, 0x05): "thêm vào trận", (0x0B, 0x01): "rời trận",
    (0x34, 0x01): "tới lượt", (0x32, 0x01): "lệnh đánh / kết quả", (0x33, 0x01): "đổi chỉ số", (0x35, 0x01): "hết trạng thái",
    (0x35, 0x03): "chết", (0x2F, 0x02): "vào phó bản", (0x2F, 0x0C): "kết quả phó bản", (0x0D, 0x04): "rời phó bản",
    (0x17, 0x01): "túi đồ", (0x14, 0x01): "bước đi",
}


TAB = "VPN"                         # tên "tab" của kết nối game thật trong legend_session / *_api


def _inject(frame: bytes) -> bool:
    """Đưa 1 gói (đã XOR, đủ khung) cho GameVpn chèn vào luồng game -> server. Ngoài Android: không làm gì."""
    try:
        from java import jclass          # Chaquopy
    except ImportError:
        return False
    try:
        return bool(jclass("com.fen.tsrealm.GameVpn").inject(frame))
    except Exception as e:
        _INJECT_ERR[0] = str(e)
        return False


_INJECT_ERR = [""]

# Game từ 2.7 (25/12): mỗi gói có thêm 8 byte xác thực ở cuối. Bot chặn lệnh đánh C:32-01 của game là rớt ngay (pcap 25/12
# 09:01:32) nên lệnh đánh do Trợ năng bấm trong game (tap_fight). Việc khác (phó bản, Daily, Boss, tháp, 2K, quà…) bot gửi
# gói như v1.4.66, KHÔNG có 8 byte đó và không giả nó. Server có nhận hay không thì ``Tap.proof`` ghi lại.
SIG_LEN = 8


from .legend_soul import SoulClient     # noqa: E402


class VpnClient(SoulClient):
    """Kết nối của app game (qua VPN) đóng vai một tài khoản bot: nhận gói server như thường, send() chèn gói vào
    luồng của game. Không tự đăng nhập / đóng kết nối thật (đó là việc của game)."""

    vpn = True

    def __init__(self):
        super().__init__(log=lambda m: None)
        self.alive = False
        self.signed = False              # game có xác thực từng gói: chỉ đọc
        self.taps = None                 # tap_fight.TapTurn: nhận lệnh đánh khi game khoá gói tin
        self.user = "Game thật"
        self.sent_frames = 0
        self.walk_log = []               # [(giờ, (x, y))] các bước C:06-01 game vừa gửi
        self.door_at = 0.0               # giờ game gửi C:14-08 gần nhất (chạm cửa / vùng)

    def connect(self, *a, **k):
        raise RuntimeError("chế độ Game thật: đăng nhập trong app game, không đăng nhập lại từ bot")

    def close(self):
        pass                             # không ngắt kết nối của game

    def send(self, op, sub, body=b""):
        if not self.alive:
            raise ConnectionError("game chưa nối server (VPN)")
        if self.signed and (op, sub) in ((0x32, 0x01), (0x32, 0x02)):
            self.taps.add(body, sub == 0x02)
            return
        if (op, sub) in SWALLOW_REPLY:
            swallow_reply(SWALLOW_REPLY[(op, sub)])
        if not _inject(LL.frame(op, sub, body)):
            raise ConnectionError("không chèn được gói vào kết nối game" + (" (%s)" % _INJECT_ERR[0] if _INJECT_ERR[0] else
                                                                          " (VPN chưa nối game)"))
        self.sent_frames += 1

    # ---- giữ túi hồn của game và của bot khớp nhau
    # Server trả S:120-002 (hồn mới) cho lệnh ghép, game nhận được thì chỉ xoá 3 hồn nguyên liệu mà CHÍNH game đang
    # chọn. Bot ghép (C:120-002 chèn vào) thì game không biết 3 hồn nào đã mất: túi hồn trong game cứ phình ra (pcap
    # 15/12: bot ghép ~140 lần, server còn 47 hồn, game vẫn hiện vài trăm; game bấm ghép bằng hồn đã mất -> lỗi 2).
    # Sau mỗi lần bot ghép được, chèn cho game S:120-009 xoá 3 hồn đó.
    # Ngược lại game tự ghép thì bot phải bỏ 3 hồn game gửi (Tap._frame ghi lại vào game_triple).

    game_triple = None

    # Hồn mới do bot ghép ra: game cũng không thêm vào túi (pcap 15/12 14:29: Quan Vũ Tím có trên server nhưng
    # không thấy trong rương game tới khi đăng nhập lại) -> chèn thêm S:120-008 [1 hồn][nguồn 1 = như lúc đăng nhập].
    last_new_rec = None

    def compound(self, triple, timeout=8):
        self.bot_compounding = True
        self.last_new_rec = None
        try:
            new, err = super().compound(triple, timeout)
        finally:
            self.bot_compounding = False
        if new is not None:
            sns = [s["sn"] for s in triple]
            _to_game(LL.frame(0x78, 0x09, struct.pack("<H%dqB" % len(sns), len(sns), *sns, 0)))
            rec = self.last_new_rec
            if rec is not None:
                _to_game(LL.frame(0x78, 0x08, struct.pack("<H", 1) + rec + b"\x01"))
        return new, err

    def on_packet(self, pkt):
        bot = getattr(self, "bot_compounding", False)
        if bot and len(pkt) >= 9 and pkt[6] == 0x78 and pkt[7] == 0x02:   # giữ trước khi compound() thấy kết quả
            from .legend_soul import SOUL_REC
            if len(pkt) >= 9 + SOUL_REC:
                self.last_new_rec = bytes(pkt[9:9 + SOUL_REC])
        super().on_packet(pkt)
        if len(pkt) < 9 or pkt[6] != 0x78 or bot:
            return
        if pkt[7] == 0xFF:
            self.game_triple = None
        elif pkt[7] == 0x02 and self.game_triple:
            from .legend_soul import parse_compound
            new = parse_compound(pkt)
            with self.cv:
                for sn in self.game_triple:
                    self.souls.pop(sn, None)
                if new is not None:
                    self.souls[new["sn"]] = new
                    self.events = [e for e in self.events if e[0] != "compound"]   # không phải kết quả của bot
            self.game_triple = None


def _to_game(frame: bytes) -> bool:
    """Chèn 1 khung server -> game (đã XOR). Ngoài Android: không làm gì."""
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.GameVpn").injectToGame(frame))
    except Exception:
        return False


_Client = VpnClient


class _Pcap:
    """Ghi pcap RAW IPv4 (linktype 101): mỗi đoạn byte thành 1 gói IP/TCP giả, seq tăng dần theo từng chiều,
    đọc được bằng scripts/dump_pcap.py / gen_tower2k_route.packets như file PCAPdroid."""

    def __init__(self, path, host, port):
        self.path = path
        self.f = open(path, "wb")
        self.f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 101))
        self.srv = bytes(int(x) for x in host.split("."))
        self.port = port
        self.seq = {}
        self.size = 24

    def add(self, cid, d, data):
        cport = 40000 + (cid % 20000)
        key = (cid, d)
        seq = self.seq.get(key, 1000)
        self.seq[key] = (seq + len(data)) & 0xFFFFFFFF
        me = bytes([10, 111, 0, 2])
        src, dst = (me, self.srv) if d == "C" else (self.srv, me)
        sp, dp = (cport, self.port) if d == "C" else (self.port, cport)
        tcp = struct.pack(">HHIIBBHHH", sp, dp, seq, 0, 5 << 4, 0x18, 65535, 0, 0)
        ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 40 + len(data), 0, 0, 64, 6, 0, src, dst)
        pkt = ip + tcp + data
        t = time.time()
        self.f.write(struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(pkt), len(pkt)) + pkt)
        self.size += 16 + len(pkt)

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass


def _mask_login(dec: bytearray):
    """Che tài khoản + mật khẩu trong gói đăng nhập C:01-00 trước khi ghi file (giữ nguyên độ dài)."""
    i = dec.find(b"\xc0\x91")
    while i >= 0 and i + 9 <= len(dec):
        if dec[i + 6:i + 8] == b"\x01\x00":
            o = i + 9 + len(LL.LOGIN_HEAD)
            for _ in range(2):
                if o >= len(dec):
                    return
                n = dec[o]
                for k in range(o + 1, min(o + 1 + n, len(dec))):
                    dec[k] = 0x2A
                o += 1 + n
            return
        i = dec.find(b"\xc0\x91", i + 2)


def unit_name(u):
    from .legend_smartai import npc_info
    d = npc_info(u.npc) if not u.name and u.npc else None
    return u.name or (d[4] if d else str(u.npc or "?"))


class Tap:
    def __init__(self, folder, host, port):
        self.folder, self.host, self.port = folder, host, int(port)
        self.started = time.time()
        self.conns = {}               # cid -> {"open": t, "C": bytes, "S": bytes, "closed": t|None}
        self.buf = {}                 # (cid, d) -> bytearray đã giải XOR
        self.lines = []
        self.said = []
        self.counts = {"C": 0, "S": 0}
        self.frames = {"C": 0, "S": 0}
        self.errors = 0
        self.pcap = None
        self._reset_client()
        self.new_file()

    def _reset_client(self):
        self.c = _Client()
        self.c.tab = TAB
        self.fighter = None
        from .tap_fight import TapTurn
        self.taps = self.c.taps = TapTurn(self)
        self.turn_id = 0
        self._new_turn(False)
        self.auto_turns = 0
        self.auto_skipped = 0
        try:
            from .legend_rules import rules_for
            self.c.rules = rules_for(TAB)
        except Exception:
            pass
        try:
            from .legend_smartai import Fighter

            class TapFighter(Fighter):
                # chỉ ra lệnh khi AUTO 📡 bật nên luôn đánh thông minh: không theo client.live_smart (lg_live_set lúc
                # Boss / PB đang chạy đặt False rồi không ai đặt lại -> bật lại AUTO ở cửa sổ nổi mà toàn Đấu Vật)
                smart = property(lambda self: True)
                by_tap = True

            f = TapFighter(self.c, smart=True, log=lambda m: self._line("🧠 " + m) if AUTO["on"] else None)
            self._real_turn = f._turn
            f._turn = self._auto_turn
            self.fighter = f
        except Exception:
            self.fighter = None
        self.last_battle = None
        self.touched = None           # (giờ, việc) lần cuối bot đụng vào luồng gói: gửi gói của mình / giấu gói server
        self.first_bot = 0.0          # giờ bot gửi gói đầu tiên của phiên game 2.7 này
        self.asked = {}               # gói bot vừa gửi (op, sub) -> giờ
        self.replied = False          # server đã trả lời ít nhất 1 gói của bot
        self.judged = False
        try:
            from . import legend_session as sess
            with sess._LOCK:
                sess._SESS[TAB] = self.c           # Lật ô / Hồn / Rule của tab VPN dùng kết nối này
        except Exception:
            pass

    def _new_turn(self, is_open):
        self.turn_open = is_open      # đã S:34-01, server chưa đánh (S:32-01): còn nhận lệnh
        self.cmds = {}                # ô -> (ô đích, skill) game đã gửi lượt này
        self.acted = set()            # ô đã có lệnh tới server lượt này
        self.bot_acted = False        # bot (AUTO 📡 / PB / 2K / Boss) đã ra lệnh lượt này
        self.game_dropped = False     # lệnh lượt này của game đã bị chặn: game không gửi lại nữa

    @staticmethod
    def _only_ticks(pkt):
        """S:32-01 chỉ có nhịp hiệu ứng đầu lượt (độc / Chú Hồn… tự trúng chính mình): server vẫn đang chờ lệnh
        (pcap 14/12 và 18/12: lệnh gửi sau nhịp này vẫn được nhận)."""
        try:
            from .legend_smartai import parse_actions
            acts = parse_actions(bytes(pkt[9:]))
        except Exception:
            return False
        return bool(acts) and all((dc, dr) == (sc, sr) for sc, sr, _sk, tg in acts for dc, dr, _r, _a in tg)

    def _auto_turn(self):
        """S:34-01 tới lượt: AUTO bật thì đợi ``delay`` giây rồi bot ra lệnh cho đơn vị chưa có lệnh."""
        if AUTO["on"]:
            self._order(AUTO["delay"])

    def resume(self):
        """AUTO vừa bật lại giữa lượt: S:34-01 của lượt này qua rồi và lệnh của game bắt đầu bị chặn, không đánh ngay
        thì server chờ hết giờ (pcap 21/12 19:34: tới 30 giây) = bật mà không chạy."""
        if self.turn_open and self.fighter is not None and self.fighter.battle:
            self._order(0.2)

    def _bot_fighters(self):
        """Bộ đánh của PB / Daily / Boss / tháp / 2K… đang gắn vào kết nối này (không tính của AUTO 📡)."""
        fs = [getattr(fn, "__self__", None) for fn in list(self.c.listeners)]
        return [f for f in fs if f is not self.fighter and hasattr(f, "game_ordered")]

    def _order(self, delay):
        if not self.c.alive:
            return
        if self.c.signed:
            from . import tap_fight
            if not tap_fight.ready():
                return
            if delay <= 1.2:                       # 1,2 = mức mặc định; người chơi tự đặt lâu hơn thì giữ
                delay = min(delay, tap_fight.DELAY)
        elif self._bot_fighters():
            delay = max(delay, 0.5)                # bot (Daily, Boss, tháp…) ra lệnh ngay đầu lượt: đợi thấy lệnh đó
        tid = self.turn_id

        def go():
            time.sleep(delay)
            with _LOCK:
                if tid != self.turn_id:
                    return
                if not (AUTO["on"] or self.game_dropped):
                    return                         # vừa tắt AUTO; lệnh của game đã bị chặn thì bot đánh nốt lượt này
                mine = {u.pos for u in self.fighter.units.values() if u.mine and u.alive}
                if self.bot_acted or (self.acted and mine <= self.acted):
                    self.auto_skipped += 1
                    self._line("🧠 lượt này đã có lệnh — bot bỏ qua")
                    return
                skip = set(self.acted)             # người chơi ra lệnh dở (vd mới nhân vật): bot đánh nốt con còn lại
                self.bot_acted = True
                self.auto_turns += 1
            try:
                self.taps.orders, self.taps.summon = {}, None
                self._real_turn(skip)
                if self.c.signed:
                    # chưa chạm xong thì chưa có lệnh: ô không kịp ra lệnh bị server cho Đấu Vật, không phải server từ
                    # chối skill (trước tính là từ chối: bỏ skill đó tới hết trận, 3 lần thì cấm luôn -> toàn đánh thường)
                    self.fighter.sent, self.fighter.sent_to = {}, {}
                    self.taps.run(tid)
            except Exception as e:
                self._line("🧠 lỗi AUTO: %s" % e)

        threading.Thread(target=go, daemon=True, name="vpn-auto").start()

    def new_file(self):
        if self.pcap is not None:
            self.pcap.close()
        os.makedirs(self.folder, exist_ok=True)
        name = time.strftime("legend_vpn_%Y%m%d_%H%M%S.pcap")
        self.pcap = _Pcap(os.path.join(self.folder, name), self.host, self.port)
        return self.pcap.path

    def event(self, cid, kind, info=""):
        if kind == "open":
            if not any(c.get("closed") is None for c in self.conns.values()):
                self._reset_client()               # phiên mới (game đăng nhập lại): làm lại trạng thái
            self.conns[cid] = {"open": time.time(), "C": 0, "S": 0, "closed": None}
            self.c.alive = True
            self.touched = None
            self._line("🔌 game nối server (#%d) %s" % (cid, info))
        elif kind == "drop":
            self._line("🚫 chặn gói game %s-%s (bot đang đánh)" % (info[:2], info[2:]))
        elif kind == "hide":
            self.touched = (time.time(), "giấu %s khỏi game" % info)
        elif kind == "close":
            c = self.conns.get(cid)
            if c is not None:
                c["closed"] = time.time()
            if not any(v.get("closed") is None for v in self.conns.values()):
                self.c.alive = False
            self._line("⛔ ngắt kết nối #%d %s" % (cid, info))
            self.proof(info)
            self.buf.pop((cid, "C"), None)
            self.buf.pop((cid, "S"), None)

    def feed(self, cid, d, data):
        data = bytes(data)
        bot = d == "I"                             # gói bot chèn vào (GameVpn.inject): tính như chiều game gửi
        if bot:
            d = "C"
        self.counts[d] += len(data)
        c = self.conns.get(cid)
        if c is not None:
            c[d] += len(data)
        dec = bytearray(b ^ XOR for b in data)
        if d == "C":
            m = bytearray(dec)
            _mask_login(m)
            raw = bytes(b ^ XOR for b in m) if m != dec else data
        else:
            raw = data
        try:
            self.pcap.add(cid, d, raw)
        except Exception:
            self.errors += 1
        buf = self.buf.setdefault((cid, "I" if bot else d), bytearray())
        buf += dec
        for pkt in LL.split_frames(buf):
            self._frame(d, pkt, bot)

    def _frame(self, d, pkt, bot=False):
        if len(pkt) < 8:
            return
        self.frames[d] += 1
        op, sub = pkt[6], pkt[7]
        if not self.c.signed and ((op, sub) == (0x8D, 0x03) or d == "C" and not bot and (op, sub) == (0x0A, 0x00) and len(pkt) > 9):
            self.c.signed = True
            self.c._walk_fallback = True         # không chèn được S:06-01 để game tự đi (thiếu 8 byte): bot tự gửi bước đi
            self._line("🔑 game 2.7: đánh trận bằng Trợ năng, chức năng khác gửi gói tin")
        if bot and self.c.signed:
            self.touched = (time.time(), "gửi gói %02x-%02x" % (op, sub))
            self.first_bot = self.first_bot or time.time()
            self.asked[(op, sub)] = time.time()
        elif d == "S" and self.first_bot and not self.judged:
            self._judge(op, sub)
        if self.c.signed and not bot and op != 0x8D and len(pkt) >= 9 + SIG_LEN:
            pkt = pkt[:-SIG_LEN]                 # bỏ 8 byte xác thực để các bộ đọc gói chạy như cũ
        if not (d == "S" and (op, sub) in ((0x34, 0x01), (0x14, 0x01))):     # bỏ bớt gói lặp lại liên tục
            nm = NAMES.get((op, sub), "")
            self._line("%s %02x-%02x %4d%s" % ("🤖" if bot else "⬆" if d == "C" else "⬇", op, sub, len(pkt),
                                               "  " + nm if nm else ""))
        if d == "C" and not bot and (op, sub) == (0x06, 0x01) and len(pkt) >= 14:
            try:
                self.c.pos = struct.unpack_from("<HH", pkt, 10)   # game tự đi: giữ vị trí cho bot (Boss thế giới)
                self.c.walk_log.append((time.time(), self.c.pos))      # legend_walk.follow
                del self.c.walk_log[:-40]
            except Exception:
                pass
        if d == "C" and not bot and (op, sub) == (0x14, 0x08):
            self.c.door_at = time.time()             # game chạm cửa / vùng sự kiện: nhân vật dừng tại đó
        if d == "C" and not bot and (op, sub) not in ((0x06, 0x01), (0x0A, 0x00)):
            self.c.last_game_act = time.time()       # người chơi đang thao tác: 🎁 quà bạn bè đợi rồi mới chèn gói
        if d == "C" and not bot and (op, sub) == (0x14, 0x06):
            self.c._game_next = time.time()          # game tự bấm "đi tiếp" (vd sau khi bot chạm OK hộp thoại)
        if d == "C" and not bot and (op, sub) == (0x78, 0x02) and len(pkt) >= 33:
            self.c.game_triple = struct.unpack_from("<3q", pkt, 9)    # game tự ghép hồn: bot bỏ 3 hồn này khi server trả
        if d == "C" and self.c.signed and not bot:
            self.taps.out.append((time.time(), op, sub, bytes(pkt[9:])))     # tap_fight / tap_setup đợi game gửi lệnh
            del self.taps.out[:-60]
        if (op, sub) in ((0x28, 0x01), (0x28, 0x02)) and (d == "S") == (sub == 1):
            (self.taps.on_keys if sub == 1 else self.taps.on_key_edit)(bytes(pkt[9:]))    # phím tắt của game
        if d == "S" and (op, sub) == (0x28, 0x03):
            self.taps.on_npc_keys(bytes(pkt[9:]))
        if d == "C" and self.c.signed and (op, sub) == (0x32, 0x02):
            self.acted.add(tuple(pkt[9:11]))         # game dùng đồ = lệnh lượt này của ô đó
        if d == "C" and (op, sub) == (0x32, 0x01):
            if not bot and AUTO["on"] and not self.c.signed:
                self.game_dropped = True             # AUTO bật: GameVpn chặn lệnh lượt của game, không tới server
            else:
                # người chơi / auto của game / bot PB · 2K · Boss đã ra lệnh -> AUTO 📡 không ra lệnh lần 2
                # (pcap 14/12: PB ra lệnh ngay đầu lượt, 1,2 giây sau AUTO 📡 gửi thêm 1 bộ lệnh -> buff trùng)
                pos = tuple(pkt[9:11])
                self.acted.add(pos)
                if len(pkt) >= 15:
                    self.cmds[pos] = (tuple(pkt[11:13]), struct.unpack_from("<H", pkt, 13)[0])
                if bot:
                    self.bot_acted = True
                elif self.fighter is not None:       # lệnh cũ của bot còn sót: đừng tưởng server từ chối skill
                    self.fighter.sent.pop(pos, None)
                    self.fighter.sent_to.pop(pos, None)
                    if self.c.signed and pos in self.cmds:      # đánh bằng chạm: lệnh thật là gói game gửi
                        self.fighter.sent_to[pos], self.fighter.sent[pos] = self.cmds[pos]
                if not bot:
                    for f in self._bot_fighters():
                        f.game_ordered(pos)
        if d == "C" and bot and (op, sub) == (0x13, 0x01) and self.turn_open and self.fighter is not None:
            # bot gọi võ tướng = lệnh lượt này của nhân vật: ra thêm lệnh nhân vật là mất lượt gọi (pcap 23/12)
            me = next((u.pos for u in self.fighter.units.values() if u.main), None)
            if me is not None:
                self.acted.add(me)
        if self.c.signed and self.c.player_id and op in (0x02, 0x0B, 0x2F, 0x49, 0x54):
            try:
                from . import tap_count
                tap_count.track(self.c, d, op, sub, bytes(pkt[9:]))
            except Exception:
                self.errors += 1
        if self.c.signed and self.fighter is not None:
            if d == "C" and op == 0x2F and sub in (0x02, 0x0A):     # phòng Boss quân đoàn: trận chỉ ra sẵn 1 võ tướng, phải gọi thêm
                self.fighter.call_pets = sub == 0x02 and struct.unpack_from("<H", pkt, 9)[0] == 220
            elif d == "S" and (op, sub) == (0x13, 0x04) and self.turn_open and any(
                    o == 0x13 and s == 0x01 and time.time() - a < 2 for a, o, s, _b in self.taps.out[-6:]):
                me = next((u.pos for u in self.fighter.units.values() if u.main), None)     # server nhận lệnh gọi võ tướng
                if me is not None:
                    self.acted.add(me)
            elif d == "S" and (op, sub) == (0x0B, 0x00):
                self.fighter.call_pets = False
        if d == "S" and (op, sub) == (0x34, 0x01):
            self.turn_id += 1
            self._new_turn(True)
        elif d == "S" and (op == 0x0B and sub in (0x00, 0xFA) or (op, sub) == (0x32, 0x01) and not self._only_ticks(pkt)):
            self.turn_open = False
        if d == "S":
            try:
                self.c._on(bytes(pkt))
            except Exception:
                self.errors += 1
            if op == 0x0B and sub == 0x00 and self.fighter is not None:
                self.last_battle = self._battle()

    def _judge(self, op, sub):
        """30 giây sau gói đầu tiên bot gửi trong phiên 2.7 mà game còn nối: server nhận gói của bot, hay lờ đi?"""
        at = self.asked.get((op, sub), 0)
        if time.time() - at < 3 and not any(o == op and s == sub and a > at - 3 for a, o, s, _b in self.taps.out):
            self.replied = True                      # trả lời cùng mã với gói bot vừa gửi, mà game thì không gửi gói đó
        if time.time() - self.first_bot > 30:
            self.judged = True
            if self.replied:
                _accepted(True)
            self._line("✅ Game 2.7: server nhận gói bot gửi, không rớt" if self.replied else
                       "⛔ Game 2.7: 30 giây rồi server chưa trả lời gói nào bot gửi")

    def proof(self, info):
        """Game 2.7 vừa rớt: nói rõ có phải ngay sau khi bot đụng vào luồng gói không (file 📤 Xuất log cũng có)."""
        if not self.c.signed or self.touched is None:
            return
        at, what = self.touched
        gap = time.time() - at
        if gap <= 5:
            self._line("⛔ Rớt %.1f giây sau khi bot %s (%s)" % (gap, what, info))
            if time.time() - self.first_bot < 30:
                _accepted(False)

    def _line(self, m):
        line = time.strftime("%H:%M:%S ") + m
        self.lines.append(line)
        del self.lines[:-MAX_LINES]
        if m[:1] not in "⬆⬇🤖":                 # lời của bot giữ riêng: trong thành, dòng gói tin đẩy hết chỉ sau 7 giây
            self.said.append(line)
            del self.said[:-MAX_LINES]
            if m[:1] in "🧠👆⛔✅":                 # lệnh đánh, lần chạm hụt, chỗ bị rớt: có trong file 📤 Xuất log
                try:
                    from . import legend_log
                    legend_log.write("Đánh", m)
                except Exception:
                    pass

    # ---- trạng thái cho app
    def _battle(self):
        f = self.fighter
        if f is None:
            return None
        from .legend_smartai import npc_info
        out = []
        for u in sorted(f.units.values(), key=lambda u: (not u.mine, not u.ally, u.col, u.row)):
            name = u.name
            if not name and u.npc:
                d = npc_info(u.npc)
                name = d[4] if d else str(u.npc)
            flags = [k for k in ("seal", "faint", "vary", "spec") if getattr(u, k, 0)]
            out.append({"name": name or "?", "side": "mine" if u.mine else "ally" if u.ally else "foe",
                        "main": bool(u.main), "hp": u.hp, "maxhp": u.maxhp, "sp": u.sp, "maxsp": u.maxsp,
                        "lv": u.lv, "el": u.el, "pos": list(u.pos), "flags": flags})
        return {"on": bool(f.battle), "turns": f.turns, "battles": f.battles, "units": out}

    def status(self):
        c = self.c
        live = [k for k, v in self.conns.items() if v.get("closed") is None]
        pets = []
        try:
            from . import legend_rules
            r = legend_rules.roster(c)
            for p in r.get("pets") or []:
                pets.append({"name": p.get("name"), "lv": p.get("lv"), "fight": p.get("fight"),
                             "order": p.get("order"), "follow": p.get("follow")})
        except Exception:
            pass
        b = self._battle()
        return {
            "ok": True, "running": True, "host": self.host, "port": self.port,
            "connected": bool(live), "read_only": c.signed, "conns": len(self.conns), "since": int(time.time() - self.started),
            "char": c.char_name or "", "player_id": c.player_id or 0, "login": c.login_code,
            "scene": c.scene, "pos": list(c.pos) if c.pos else None, "gold": c.gold,
            "bytes": dict(self.counts), "frames": dict(self.frames), "errors": self.errors,
            "battle": b if b and (b["on"] or b["units"]) else self.last_battle,
            "pets": pets, "lines": self.lines[-60:],
            "auto": {"on": AUTO["on"], "delay": AUTO["delay"], "turns": self.auto_turns, "skipped": self.auto_skipped},
            "bot_frames": self.c.sent_frames,
            "pcap": self.pcap.path if self.pcap else "", "pcap_size": self.pcap.size if self.pcap else 0,
        }


def _accepted(new=None):
    """Server game 2.7 có nhận gói bot gửi không: True / False / None = chưa biết. ``new``: ghi lại, nhớ qua lần mở app sau."""
    path = os.path.join(os.environ.get("HOME") or ".", "legend_27.json")
    if new is not None:
        _ACCEPT[:] = [new]
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"accepted": new}, f)
        except OSError:
            pass
    elif not _ACCEPT:
        try:
            with open(path, encoding="utf-8") as f:
                _ACCEPT.append(json.load(f).get("accepted"))
        except (OSError, ValueError, AttributeError):
            _ACCEPT.append(None)
    return _ACCEPT[0]


_ACCEPT = []


def may_auto(c):
    """Việc bot tự làm không ai bấm (🎁 quà lúc đăng nhập): game 2.7 thì chỉ khi đã thấy server nhận gói của bot, không thì
    server mà từ chối là vừa đăng nhập đã rớt, đăng nhập lại cũng rớt."""
    return not getattr(c, "signed", False) or _accepted() is True


_TAP = None
_LAST_STOP = None
AUTO = {"on": False, "delay": 1.2}        # AUTO thông minh đánh hộ trong game thật


def start(folder, host, port):
    global _TAP
    with _LOCK:
        if _TAP is not None and _TAP.pcap is not None:
            _TAP.pcap.close()
        _TAP = Tap(str(folder), str(host), int(port))
        return _TAP.pcap.path


def stop():
    global _TAP, _LAST_STOP
    with _LOCK:
        if _TAP is not None:
            _TAP.c.alive = False
            if _TAP.pcap is not None:
                _TAP.pcap.close()
            _LAST_STOP = _TAP.pcap.path if _TAP.pcap else None
        _TAP = None


def event(cid, kind, info=""):
    with _LOCK:
        if _TAP is not None:
            try:
                _TAP.event(int(cid), str(kind), str(info or ""))
            except Exception:
                pass


def feed(cid, d, data):
    with _LOCK:
        if _TAP is not None:
            try:
                _TAP.feed(int(cid), str(d), data)
            except Exception:
                _TAP.errors += 1


# ---- android_api
def vpn_status():
    with _LOCK:
        if _TAP is None:
            return json.dumps({"ok": True, "running": False, "last_pcap": _LAST_STOP or "",
                               "host": LL.HOST, "port": LL.PORT}, ensure_ascii=False)
        return json.dumps(_TAP.status(), ensure_ascii=False)


def vpn_new_file():
    with _LOCK:
        if _TAP is None:
            return json.dumps({"ok": False, "error": "VPN chưa bật"}, ensure_ascii=False)
        return json.dumps({"ok": True, "pcap": _TAP.new_file()}, ensure_ascii=False)


def vpn_target():
    """Máy chủ game mặc định cho VPN (lấy theo bot)."""
    return json.dumps({"ok": True, "host": LL.HOST, "port": LL.PORT}, ensure_ascii=False)


# lệnh bot tự gửi -> khung trả lời của server không chuyển xuống game (game sẽ bật hộp xác nhận treo trên màn hình;
# fen 14/12: mua lượt PB hiện hộp "Đồng ý / Huỷ" không tắt). Bot vẫn đọc khung đó bình thường.
SWALLOW_REPLY = {(0x54, 0x01): 0x5401, (0x54, 0x02): 0x5402}


def swallow_reply(code, secs=8.0):
    try:
        from java import jclass
        jclass("com.fen.tsrealm.GameVpn").swallowReply(int(code), int(secs * 1000))
    except Exception:
        pass


_BOT_BLOCK = []        # gói game bot (Boss / sự kiện…) đang chặn
GAME_CMD = 0x3201      # C:32-01 lệnh lượt của game


def block(codes):
    """Không chuyển các gói game (op << 8 | sub) này lên server (GameVpn.block). Ngoài Android: bỏ qua.
    AUTO 📡 bật thì luôn chặn thêm lệnh lượt C:32-01 của game (xem ``_apply_block``)."""
    _BOT_BLOCK[:] = [int(x) for x in codes]
    _apply_block()


def _apply_block():
    """pcap 16/12 00:17: auto của game gửi C:32-01 (Đấu Vật) ngay 20 ms sau S:34-01 -> AUTO 📡 đợi 1,2 s thấy "người
    chơi đã ra lệnh" nên lượt nào cũng bỏ qua = bật mà không chạy. AUTO bật: chặn lệnh lượt của game, bot ra lệnh.
    AUTO tắt: không chặn, bot cũng không ra lệnh (Fighter.on_packet) — hai bên cùng gửi thì server lấy lệnh tới SAU CÙNG
    của mỗi ô (pcap 23/12: auto của game đè lệnh bot sau 20–50 ms, mất lượt gọi võ tướng)."""
    codes = list(_BOT_BLOCK)
    if AUTO["on"] and GAME_CMD not in codes:
        codes.append(GAME_CMD)                   # game 2.7: GameVpn không chặn gói nào của game, chặn là rớt
    try:
        from java import jarray, jclass, jint
        jclass("com.fen.tsrealm.GameVpn").block(jarray(jint)(codes))
    except Exception:
        pass


def hide_talk(on):
    """GameVpn giấu khung thoại / bảng tương tác của sự kiện khỏi game trong lúc bot tự chạy sự kiện."""
    try:
        from java import jclass
        jclass("com.fen.tsrealm.GameVpn").hideTalk(bool(on))
    except Exception:
        pass


HANDS_OFF = ("📡 Game 2.7: để game mở trên màn hình cho bot bấm lệnh đánh, và đừng tự bấm NPC, chat hay nút rời phó bản "
             "trong lúc bot chạy")


class guard:
    """with guard(c, [mã...], say): khi ``c`` là kết nối game thật (VPN) thì chặn các gói game đó trong lúc bot chạy."""

    def __init__(self, c, codes, say=None, why=""):
        self.c, self.on = c, bool(getattr(c, "vpn", False))
        self.codes, self.say, self.why = codes, say, why

    def __enter__(self):
        if self.on:
            block(self.codes)
            hide_talk(True)
            if self.say and getattr(self.c, "signed", False):
                self.say(HANDS_OFF)
            elif self.say and self.why:
                self.say("📡 Game thật: " + self.why)
        return self

    def __exit__(self, *a):
        if self.on:
            block([])
            hide_talk(False)
        return False


def daily_count(c):
    """Dòng "đã đi mấy / mấy" của Daily hôm nay (tap_count), "" khi chưa biết nhân vật."""
    if not getattr(c, "player_id", None):
        return ""
    try:
        from . import tap_count
        return tap_count.summary(c)
    except Exception:
        return ""


def vpn_overlay():
    """Bản tóm tắt cho cửa sổ nổi trên game (GameOverlay.java): trận, AUTO, Boss / Ải, vài dòng log."""
    t = _TAP
    out = {"running": t is not None, "connected": False, "char": "", "battle": None,
           "auto": {"on": AUTO["on"], "turns": 0, "skipped": 0}, "boss": None, "lines": []}
    if t is not None:
        st = t.status()
        out["read_only"] = st["read_only"]
        from . import tap_fight
        out["tap_ready"] = tap_fight.ready()
        from . import tap_layout
        out["layout_saved"] = tap_layout.known()
        from . import tap_setup
        out["setup"] = tap_setup.running()
        out["count"] = daily_count(t.c) if st["read_only"] else ""
        out["connected"], out["char"] = st["connected"], st["char"]
        out["auto"] = st["auto"]
        b = st.get("battle")
        if b and b.get("on"):
            mine = [u for u in b.get("units") or () if u.get("side") == "mine"]
            foes = [u for u in b.get("units") or () if u.get("side") == "foe" and (u.get("hp") or 0) > 0]
            out["battle"] = {"turns": b.get("turns", 0), "foes": len(foes),
                             "mine": [[u.get("name") or "?", u.get("hp") or 0, u.get("maxhp") or 0,
                                       u.get("sp") or 0, u.get("maxsp") or 0] for u in sorted(mine, key=lambda u: not u.get("main"))[:5]]}
        out["lines"] = [x for x in st["lines"] if not any(k in x for k in ("⬆ ", "⬇ ", "🤖 "))][-4:]
    try:
        from . import boss_api
        r = boss_api._RUNS.get(TAB)
        if r is not None:
            bs = r.st or {}
            out["boss"] = {"running": r.running, "title": bs.get("title", ""), "state": bs.get("state", ""),
                           "fights": bs.get("fights", 0), "wins": bs.get("wins", 0), "losses": bs.get("losses", 0),
                           "max_losses": bs.get("max_losses", 0)}
            if r.running or not out["lines"]:
                out["lines"] = list(r.lines[-4:])
        from . import week_api
        w = week_api._RUNS.get(TAB)
        if w is not None and w.running:
            ws = w.st or {}
            out["boss"] = {"running": True, "title": "📅 " + (dict(week_api.STEPS).get(w.phase) or "PB tuần"),
                           "state": w.note or ws.get("state", ""), "fights": ws.get("fights", 0),
                           "wins": ws.get("wins", 0), "losses": ws.get("losses", 0),
                           "max_losses": ws.get("max_losses", 0)}
            out["lines"] = list(w.lines[-4:])
        from . import daily_api, pb_api
        d, p = daily_api._RUNS.get(TAB), pb_api._RUNS.get(TAB)
        out["daily"] = d is not None and d.running
        if p is not None and p.running:
            out["lines"] = list(p.lines[-4:])
        elif out["daily"] and not (r is not None and r.running):
            out["lines"] = list(d.lines[-4:])
    except Exception:
        pass
    return json.dumps(out, ensure_ascii=False)


def vpn_daily(opts="{}"):
    """Nút 📋 Daily ở cửa sổ nổi: chạy Daily của tab VPN, đang chạy thì dừng. ``opts`` như daily_start."""
    from . import daily_api
    r = daily_api._RUNS.get(TAB)
    if r is not None and r.running:
        daily_api.daily_stop(TAB)
        return json.dumps({"ok": True, "msg": "Đang dừng Daily (xong trận đang đánh)"}, ensure_ascii=False)
    from . import tap_fight
    try:                                         # Android 8-10: gọi thêm võ tướng ở Boss quân đoàn phải nhìn được màn hình
        if AUTO["on"] and '"guild"' in opts and tap_fight._java("askShot"):
            return json.dumps({"ok": False, "msg": "bấm Bắt đầu ngay ở hộp vừa hiện (bot nhìn màn hình để gọi võ tướng), về "
                                                   "game rồi bấm Daily lại"}, ensure_ascii=False)
    except Exception:
        pass
    x = json.loads(daily_api.daily_start(TAB, "", "", opts))
    return json.dumps({"ok": x["ok"], "msg": "Daily đang chạy" if x["ok"] else x["error"]}, ensure_ascii=False)


def vpn_layout(act="view", marks=""):
    """📍 Setup nút đánh (KeySetup.java, tap_layout). ``act``: open = mở bảng kéo (bot ngưng chạm), view = tính lại theo mốc
    đang kéo, save = lưu (mốc rỗng = về vị trí tính sẵn), close = đóng, bot chạm tiếp."""
    from . import tap_layout
    try:
        m = json.loads(marks) if marks else None
    except ValueError:
        m = None
    taps = _TAP.taps if _TAP is not None else None
    if act == "save" and not tap_layout.save(m or {}):
        return json.dumps({"ok": False, "error": "không lưu được vị trí nút"}, ensure_ascii=False)
    if taps is not None:
        taps.paused = act not in ("save", "close")
        if act in ("save", "close"):
            taps.lay = None                             # lượt sau đọc lại vị trí vừa lưu
            if AUTO["on"]:
                _TAP.bot_acted = False                  # lượt này lúc đang setup bot chưa chạm gì
                _TAP.resume()
    return json.dumps(tap_layout.view(m if act == "view" else None), ensure_ascii=False)


def vpn_setup_keys():
    """Nút ⚙ Tự cài phím ở cửa sổ nổi (tap_setup)."""
    from . import tap_setup
    ok, msg = tap_setup.toggle(_TAP)
    return json.dumps({"ok": ok, "msg": msg}, ensure_ascii=False)


def vpn_auto(on="false", delay=""):
    """Công tắc 🧠 AUTO của game thật (app gọi từ AccountPanel.setSmart: ⚔ Đội hình & Rule, tab 📡, cửa sổ nổi là 1).
    Bật: bot ra lệnh mọi trận theo rule. Tắt: bot không ra lệnh trận nào, auto của game / người chơi đánh."""
    with _LOCK:
        was = AUTO["on"]
        AUTO["on"] = str(on).lower() in ("1", "true", "yes", "on")
        _apply_block()
        if AUTO["on"] and not was and _TAP is not None:
            _TAP.taps.wrong, _TAP.taps.refused, _TAP.taps.fights = {}, {}, {}
            from .tap_fight import PACE, START
            _TAP.taps.gap, _TAP.taps.failed = PACE[START], {}
            _TAP.resume()
    try:
        if str(delay).strip():
            AUTO["delay"] = max(0.0, min(10.0, float(delay)))
    except ValueError:
        pass
    return json.dumps({"ok": True, "on": AUTO["on"], "delay": AUTO["delay"]}, ensure_ascii=False)


def legend_export(tab="VPN", folder=""):
    """Gom nhật ký TS Legend của tab (Phó bản, Boss · Ải · Tháp · Boss TG, 2K, 📡 VPN) thành 1 file text + danh sách
    file pcap legend_vpn_*.pcap mới nhất (``folder`` = thư mục captures của GameVpn) để app chép ra Download/TSRealm.
    -> {"ok", "log": đường dẫn, "name", "pcaps": [{"path", "name"}]}"""
    import glob
    tab = str(tab)
    out = []
    for mod, title in (("pb_api", "Phó bản"), ("boss_api", "Boss · Ải · Tháp · Boss TG"), ("ltk_api", "2K"),
                       ("week_api", "PB tuần")):
        try:
            m = __import__("realm." + mod, fromlist=["_RUNS"])
            runs = dict(m._RUNS) if tab == "all" else {tab: m._RUNS.get(tab)}
        except Exception as e:
            out.append("===== %s: lỗi đọc %s" % (title, e))
            continue
        for k, r in sorted(runs.items(), key=lambda kv: str(kv[0])):
            lines = list(getattr(r, "lines", None) or [])
            if lines or tab != "all":
                out.append("===== %s (tab %s) — %d dòng" % (title, k, len(lines)))
                out += lines
    try:
        from . import legend_log
        saved = legend_log.read_all()
        if saved:
            out.append("===== Nhật ký đã lưu (cả các lần chạy trước khi tắt app)")
            out += saved.rstrip("\n").split("\n")
    except Exception:
        pass
    t = _TAP
    if t is not None and getattr(t, "lines", None):
        out.append("===== 📡 Bot làm gì — %d dòng" % len(t.said))
        out += list(t.said)
        out.append("===== 📡 VPN — %d dòng" % len(t.lines))
        out += list(t.lines)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    name = "tslegend_%s_%s.log" % (tab, stamp)
    base = str(folder) or (os.path.dirname(t.pcap.path) if t is not None and t.pcap is not None else ".")
    try:
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    except OSError as e:
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
    pcaps = sorted(glob.glob(os.path.join(base, "legend_vpn_*.pcap")), key=os.path.getmtime)[-3:]
    # 1 file duy nhất để gửi: zip gồm nhật ký + 3 pcap mới nhất
    import zipfile
    zname = "tslegend_export_%s.zip" % stamp
    zpath = os.path.join(base, zname)
    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(path, name)
            for p in pcaps:
                z.write(p, os.path.basename(p))
        os.remove(path)
    except OSError as e:
        return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
    for old in sorted(glob.glob(os.path.join(base, "tslegend_export_*.zip")))[:-1]:
        try:
            os.remove(old)                      # bản cũ đã chép ra Download rồi
        except OSError:
            pass
    return json.dumps({"ok": True, "path": zpath, "name": zname, "pcaps": len(pcaps)}, ensure_ascii=False)
