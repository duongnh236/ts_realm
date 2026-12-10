"""Chế độ "📡 Game thật (VPN)": app game TS Legend chính thức chạy bình thường, VpnService của app mình đứng giữa
(android GameVpn.java) và chuyển nguyên byte giữa game và server thật. Bước 1 CHỈ ĐỌC: module này nhận bản sao
luồng byte hai chiều, giải khung (c0 91 + XOR 0xAD), dùng lại các bộ đọc gói của bot (legend_lohk / legend_rules /
legend_smartai) để hiện trạng thái, và ghi file .pcap (thay PCAPdroid). Không gửi / sửa gói nào.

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


class _Client(LL.LegendClient):
    """LegendClient không có socket: chỉ nhận gói server để cập nhật trạng thái. send() không làm gì (bước 1)."""

    def __init__(self):
        super().__init__(log=lambda m: None)
        self.alive = True

    def send(self, *a, **k):       # tuyệt đối không gửi gì trong chế độ chỉ đọc
        return None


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


class Tap:
    def __init__(self, folder, host, port):
        self.folder, self.host, self.port = folder, host, int(port)
        self.started = time.time()
        self.conns = {}               # cid -> {"open": t, "C": bytes, "S": bytes, "closed": t|None}
        self.buf = {}                 # (cid, d) -> bytearray đã giải XOR
        self.lines = []
        self.counts = {"C": 0, "S": 0}
        self.frames = {"C": 0, "S": 0}
        self.errors = 0
        self.pcap = None
        self._reset_client()
        self.new_file()

    def _reset_client(self):
        self.c = _Client()
        self.fighter = None
        try:
            from .legend_smartai import Fighter
            f = Fighter(self.c, smart=False)
            f._turn = lambda: None                 # chỉ theo dõi trận, không ra lệnh
            self.fighter = f
        except Exception:
            self.fighter = None
        self.last_battle = None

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
            self._line("🔌 game nối server (#%d) %s" % (cid, info))
        elif kind == "close":
            c = self.conns.get(cid)
            if c is not None:
                c["closed"] = time.time()
            self._line("⛔ ngắt kết nối #%d %s" % (cid, info))
            self.buf.pop((cid, "C"), None)
            self.buf.pop((cid, "S"), None)

    def feed(self, cid, d, data):
        data = bytes(data)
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
        buf = self.buf.setdefault((cid, d), bytearray())
        buf += dec
        for pkt in LL.split_frames(buf):
            self._frame(d, pkt)

    def _frame(self, d, pkt):
        if len(pkt) < 8:
            return
        self.frames[d] += 1
        op, sub = pkt[6], pkt[7]
        if not (d == "S" and (op, sub) in ((0x34, 0x01), (0x14, 0x01))):     # bỏ bớt gói lặp lại liên tục
            nm = NAMES.get((op, sub), "")
            self._line("%s %02x-%02x %4d%s" % ("⬆" if d == "C" else "⬇", op, sub, len(pkt), "  " + nm if nm else ""))
        if d == "S":
            try:
                self.c._on(bytes(pkt))
            except Exception:
                self.errors += 1
            if op == 0x0B and sub == 0x00 and self.fighter is not None:
                self.last_battle = self._battle()

    def _line(self, m):
        self.lines.append(time.strftime("%H:%M:%S ") + m)
        del self.lines[:-MAX_LINES]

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
            "connected": bool(live), "conns": len(self.conns), "since": int(time.time() - self.started),
            "char": c.char_name or "", "player_id": c.player_id or 0, "login": c.login_code,
            "scene": c.scene, "pos": list(c.pos) if c.pos else None, "gold": c.gold,
            "bytes": dict(self.counts), "frames": dict(self.frames), "errors": self.errors,
            "battle": b if b and (b["on"] or b["units"]) else self.last_battle,
            "pets": pets, "lines": self.lines[-60:],
            "pcap": self.pcap.path if self.pcap else "", "pcap_size": self.pcap.size if self.pcap else 0,
        }


_TAP = None
_LAST_STOP = None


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
