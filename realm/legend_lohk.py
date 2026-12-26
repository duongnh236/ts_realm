"""TS Legend: tự làm mới (siêu cấp) + lật ô Lò luyện Hoàng Kim tới khi trúng ô Hoàng Kim (hạng 4).

Giao thức lấy từ capture PCAPdroid 06/12 00:27 (máy thật, server TS Legend):
  * TCP 45.77.41.161:6613, khung ``c0 91 [len u16 LE cả khung] 00 00 | op sub 00 | thân``, XOR 0xAD
    (giống TS Realm / ts_bot).
  * Đăng nhập C:001-000 = ``02 01 01 00 00 00 00 00 01`` + L(tài khoản) + L(mật khẩu) + đuôi cố định
    (L = 1 byte độ dài + UTF-8). Server đẩy luôn bảng Lò Hoàng Kim sau đăng nhập.
  * Giữ kết nối: C:010-000 mỗi 5s.
  * S:092-001 ``u16`` = số đếm của lò (964 -> 963 -> 960 -> 955 -> 948 khi lật: tốn 1, 3, 5, 7...).
  * S:092-002 = bảng 25 quà: ``n u8`` + n x 11B {stt u8, hạng u8 (4 = Hoàng Kim), mã đồ u16,
    số lượng u32, 00, 01 00}. Bảng KHÔNG nói ô nào chứa quà nào.
  * Lật: C:092-003 ``[ô]`` -> S:092-003 ``01 [stt quà trúng] [ô]`` (server chọn lúc lật).
  * Siêu cấp làm mới: C:084-001 ``2e 00`` (hỏi giá) -> S:084-001 ``2e 00 01 [giá u32]``;
    C:084-002 ``02 2e 00`` -> S:092-002 bảng mới + S:084-002 ``2e 00 01``.

Xu đỏ (UIPoke.lua / Logic/UISell.lua / Common/protocal.lua của client H5 trong offline_core.pak):
  * Xu đỏ trong lò = S:092-001 (tối đa 999). Vật phẩm "Xu Đỏ" trong túi = mã 29507.
  * Nạp = "介消" sellId 44: C:084-001 ``u16 44`` + args -> S:084-001 ``u16 sellId, u8 kind``:
    kind 0 = lỗi (+u8 lý do +u32), 1/2/3 = trả tiền (+u32 giá), 255 = dùng vật phẩm (+u16 mã +u16 số).
    Xác nhận C:084-002: kind 255 -> ``01 u16 44 u8 ô_túi`` + args; trả tiền -> ``02 u16 44`` + args.
    args: nạp từ túi = ``u16 số``; mua bằng vàng = ``u16 0, u16 số`` (9 vàng / xu).
    Kết quả S:084-002 ``u16 sellId, u8 1`` (0 = lỗi + u8 lý do + u32).
  * Túi đồ: S:023-005 ``u8 mới, u16 n`` + n x {u8 ô, ThingData}, S:023-008 ``u8 ô, ThingData, u8``,
    S:023-009 ``u8 ô, i32 số bớt``. ThingData bắt đầu ``u16 mã, i32 số lượng``.
  * Vàng = S:035-005 ``u32 thực, u32 khoá``.

Vì không biết trước ô nào là Hoàng Kim, cách làm: làm mới tới khi quà Hoàng Kim là món mình muốn
(``want``, rỗng = món Hoàng Kim nào cũng được), lật vài ô (mặc định 3, rẻ nhất: 1+3+5 điểm), không
trúng thì làm mới rồi lặp lại tới khi trúng quà hạng 4.

Chạy trên Mac:
    python3 -m realm.legend_lohk --user TEN --target 600 --gold 2000 --per-board 3
    (mật khẩu hỏi khi chạy, hoặc biến môi trường TSL_PASS)
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import random
import socket
import struct
import sys
import threading
import time

HOST, PORT = "45.77.41.161", 6613
XOR = 0xAD
LOGIN_HEAD = bytes.fromhex("020101000000000001")
# Đuôi gói đăng nhập: "CV" + L(phiên bản client) + "GL" 01 "LP" 01. Server so phiên bản với bản vá mới nhất:
# cũ hơn thì gửi S:002-010 "bản vá chưa mới nhất" rồi ngắt S:000-000 mã 0x11. Bản vá 07/12/2026 nâng tối
# thiểu lên 2.4.811 (2.4.807 của capture 06/12 bị từ chối). Đổi được bằng biến môi trường TSL_VERSION;
# bị từ chối thì connect() tự dò phiên bản tối thiểu bằng tài khoản giả rồi đăng nhập lại.
CLIENT_VERSION = os.environ.get("TSL_VERSION") or "2.4.811"
KICK_OLD_PATCH = 0x11    # S:000-000 mã ngắt: client cũ
# S:001-002 mã kết quả và S:000-000 mã ngắt (Common/protocal.lua của client H5)
LOGIN_FAIL = {1: "sai tài khoản hoặc mật khẩu", 2: "DB không phản hồi", 3: "sai mã server",
              4: "tài khoản có ký tự không hợp lệ", 5: "mật khẩu có ký tự không hợp lệ", 6: "sai phiên bản",
              7: "không có tài khoản này", 8: "sai cách đăng nhập", 9: "server bảo trì", 10: "tài khoản bị khoá",
              11: "độ dài tài khoản/mật khẩu sai", 12: "đăng nhập trùng", 13: "đang chờ lưu dữ liệu",
              14: "server đầy", 15: "đang xử lý đăng nhập / bị từ chối", 16: "login server không phản hồi",
              17: "lỗi hệ thống"}
KICK_REASON = {3: "sai 3 lần", 0x11: "sai phiên bản client", 19: "đăng nhập trùng", 34: "đang online ở server khác",
               45: "tài khoản bị khoá", 60: "server bảo trì", 90: "đăng nhập quá nhanh"}


# Bản vá 07/12 (capture 09/12 09:10, game 2.4.811) thêm thẻ "LS" L=0x21: 01 + token 32 byte. Thiếu token thì
# tài khoản thật bị S:002-010 "client cũ (E-AC1)" + S:001-002 mã 15. Token không phải sha256/hmac đơn giản của
# tài khoản/mật khẩu/phiên bản; gửi lại đúng token của capture thì server nhận (thử 09/12, dùng lại được nhiều
# lần). Đổi bằng biến môi trường TSL_LS (hex 33 byte) khi game đổi token.
LOGIN_LS = bytes.fromhex(os.environ.get("TSL_LS") or
                         "01a5c1bbaf11bcce204259687fd76dce79ccd28604c09d4c23e62ae64035e6723d")
# Sau S:001-002 mã 0 client gửi C:141-005 (8d-05); server giữ S:092-001/002 (bảng lò) tới khi nhận gói này.
LOGIN_ACK_8D05 = bytes.fromhex("010102000000000000000000")


def login_tail(version: str, ls: bytes = None) -> bytes:
    v = version.encode("ascii")
    tail = b"CV" + bytes([len(v)]) + v + bytes.fromhex("474c014c5001")
    if ls:
        tail += b"LS" + bytes([len(ls)]) + ls
    return tail


LOGIN_TAIL = login_tail(CLIENT_VERSION, LOGIN_LS)
SELL_SUPER_REFRESH = 0x2E
TOP_TIER = 4
BOARD_REC = 11
TILES = range(1, 26)
XU_ITEM = 29507          # vật phẩm Xu Đỏ trong túi
XU_SELL = 44             # sellId nạp xu đỏ
XU_MAX = 999             # lò chứa tối đa
XU_PRICE = 9             # vàng / xu khi mua
SELL_FAIL = {1: "không có dữ liệu", 2: "cấp chưa đủ", 4: "giá sai", 5: "không đủ tiền", 6: "trừ tiền thất bại",
             7: "trừ vật phẩm thất bại", 10: "kiểm tra vật phẩm lỗi", 11: "đã đạt tối đa"}


# ---------------------------------------------------------------- khung gói
def frame(op: int, sub: int, body: bytes = b"") -> bytes:
    raw = b"\xc0\x91" + struct.pack("<H", 9 + len(body)) + b"\x00\x00" + bytes([op, sub, 0]) + body
    return bytes(b ^ XOR for b in raw)


def _l(text: str) -> bytes:
    raw = str(text).encode("utf-8")
    if len(raw) > 255:
        raise ValueError("chuỗi quá dài")
    return bytes([len(raw)]) + raw


def login_packet(account: str, password: str, version: str = None) -> bytes:
    return frame(0x01, 0x00, LOGIN_HEAD + _l(account) + _l(password) + login_tail(version or CLIENT_VERSION, LOGIN_LS))


def parse_login(pkt: bytes):
    """S:001-002 -> mã kết quả đăng nhập (0 = vào được, 7 = sai tài khoản/mật khẩu)."""
    if len(pkt) >= 10 and pkt[6] == 0x01 and pkt[7] == 0x02:
        return pkt[9]
    return None


def parse_text(pkt: bytes):
    """S:002-010 thông báo chữ của server (vd "bản vá chưa mới nhất", "client cũ (E-AC1)")."""
    if len(pkt) >= 10 and pkt[6] == 0x02 and pkt[7] == 0x0A:
        body = pkt[9:]
        i = body.find(b"\xef\xbb\xbf")
        body = body[i + 3:] if i >= 0 else body[3:]
        return body.decode("utf-8", "replace").strip()
    return None


def parse_kick(pkt: bytes):
    """S:000-000 -> mã lý do server ngắt kết nối (0x11 = client cũ, phải cập nhật)."""
    if len(pkt) >= 10 and pkt[6] == 0x00 and pkt[7] == 0x00:
        return pkt[9]
    return None


def _try_version(version, host, port, timeout=6):
    """Đăng nhập tài khoản giả với ``version``: True = server qua bước kiểm tra phiên bản
    (trả S:001-002), False = bị đá vì bản cũ, None = không rõ (mạng)."""
    try:
        s = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return None
    try:
        s.settimeout(timeout)
        s.sendall(login_packet("zzprobe%04d" % random.randint(0, 9999), "x", version))
        buf, end = bytearray(), time.time() + timeout
        while time.time() < end:
            try:
                d = s.recv(65536)
            except (socket.timeout, OSError):
                return None
            if not d:
                return False
            buf += bytes(b ^ XOR for b in d)
            for pkt in split_frames(buf):
                if parse_login(pkt) is not None:
                    return True
                if parse_kick(pkt) is not None:
                    return False
        return None
    finally:
        s.close()


def detect_version(host=HOST, port=PORT, start=None, limit=3000):
    """Tìm phiên bản 2.4.x nhỏ nhất server nhận (chia đôi, ~12 lần nối). Không tìm được thì None."""
    try:
        lo = int((start or CLIENT_VERSION).split(".")[2])
    except (IndexError, ValueError):
        lo = 0
    hi = None
    for cand in (lo + 50, lo + 200, limit):
        r = _try_version("2.4.%d" % cand, host, port)
        if r is None:
            return None
        if r:
            hi = cand
            break
        lo = cand
    if hi is None:
        return None
    while hi - lo > 1:
        m = (lo + hi) // 2
        r = _try_version("2.4.%d" % m, host, port)
        if r is None:
            return None
        if r:
            hi = m
        else:
            lo = m
    return "2.4.%d" % hi


def split_frames(buf: bytearray):
    """Cắt các khung đã giải XOR khỏi ``buf`` (đã XOR sẵn). Trả list khung, giữ phần dở trong buf."""
    out = []
    while True:
        i = buf.find(b"\xc0\x91")
        if i < 0:
            del buf[:max(0, len(buf) - 1)]
            return out
        if i:
            del buf[:i]
        if len(buf) < 4:
            return out
        n = struct.unpack_from("<H", buf, 2)[0]
        if n < 7:
            del buf[:2]
            continue
        if len(buf) < n:
            return out
        out.append(bytes(buf[:n]))
        del buf[:n]


# ---------------------------------------------------------------- giải gói lò
def parse_board(pkt: bytes):
    """S:092-002 -> list dict {idx, tier, item, qty}, sai định dạng thì None."""
    if len(pkt) < 10 or pkt[6] != 0x5C or pkt[7] != 0x02:
        return None
    n = pkt[9]
    body = pkt[10:]
    if len(body) < n * BOARD_REC:
        return None
    out = []
    for k in range(n):
        r = body[k * BOARD_REC:(k + 1) * BOARD_REC]
        out.append({"idx": r[0], "tier": r[1], "item": struct.unpack_from("<H", r, 2)[0],
                    "qty": struct.unpack_from("<I", r, 4)[0], "pos": r[8]})   # pos: ô đã lật ra quà này (0 = chưa)
    return out


def parse_counter(pkt: bytes):
    if len(pkt) >= 11 and pkt[6] == 0x5C and pkt[7] == 0x01:
        return struct.unpack_from("<H", pkt, 9)[0]
    return None


def parse_flip(pkt: bytes):
    """S:092-003 -> (True, stt quà, ô) hoặc (False, mã lỗi, 0).
    Mã lỗi (UIPoke.lua): 2 mặc định, 3 ô đã lật, 4 thiếu xu đỏ, 5 bảng đã hết ô, 6 sai."""
    if len(pkt) >= 12 and pkt[6] == 0x5C and pkt[7] == 0x03 and pkt[9] == 1:
        return True, pkt[10], pkt[11]
    if len(pkt) >= 11 and pkt[6] == 0x5C and pkt[7] == 0x03 and pkt[9] != 1:
        return False, pkt[10], 0
    return None


def opened_tiles(board):
    """Các ô đã lật trên bảng (theo byte ô của từng quà trong S:092-002)."""
    return {e["pos"] for e in board or [] if e.get("pos")}


FLIP_FAIL = {2: "lỗi", 3: "ô đã lật rồi", 4: "không đủ xu đỏ", 5: "bảng đã lật hết ô", 6: "ô không hợp lệ"}


def parse_sell(pkt: bytes, sub: int):
    """S:084-00x của sellId siêu cấp làm mới -> (ok, giá hoặc None)."""
    if len(pkt) >= 12 and pkt[6] == 0x54 and pkt[7] == sub and pkt[9] == SELL_SUPER_REFRESH:
        ok = pkt[11] == 1
        price = struct.unpack_from("<I", pkt, 12)[0] if sub == 1 and len(pkt) >= 16 else None
        return ok, price
    return None


def parse_gold(pkt: bytes):
    """S:035-005 ``u32`` = vàng của nhân vật (capture: 9202 lúc đăng nhập, -5 mỗi lần làm mới)."""
    if len(pkt) >= 13 and pkt[6] == 0x23 and pkt[7] == 0x05:
        return struct.unpack_from("<I", pkt, 9)[0]
    return None


def parse_uisell(pkt: bytes):
    """S:084-001 / S:084-002 (mọi sellId) -> dict {sub, sell, kind/result, money, item, count, reason}."""
    if len(pkt) < 12 or pkt[6] != 0x54 or pkt[7] not in (1, 2):
        return None
    b = pkt[9:]
    sell, k = struct.unpack_from("<H", b, 0)[0], b[2]
    d = {"sub": pkt[7], "sell": sell, "kind": k}
    rest = b[3:]
    if k == 0 and len(rest) >= 1:
        d["reason"] = rest[0]
    elif pkt[7] == 1 and k in (1, 2, 3) and len(rest) >= 4:
        d["money"] = struct.unpack_from("<I", rest, 0)[0]
    elif pkt[7] == 1 and k == 255 and len(rest) >= 4:
        d["item"], d["count"] = struct.unpack_from("<HH", rest, 0)
    return d


def _thing(b, off, rec):
    """(mã, số lượng) từ ThingData dài ``rec`` byte (bản mới số lượng i32, bản cũ 18 byte u16)."""
    iid = struct.unpack_from("<H", b, off)[0]
    qty = struct.unpack_from("<i", b, off + 2)[0] if rec >= 20 else struct.unpack_from("<H", b, off + 2)[0]
    return iid, qty


def parse_bag_all(pkt: bytes):
    """S:023-005 -> {ô: (mã, số lượng)} hoặc None. Độ dài ThingData tính từ độ dài gói."""
    if len(pkt) < 12 or pkt[6] != 0x17 or pkt[7] != 0x05:
        return None
    b = pkt[9:]
    n = struct.unpack_from("<H", b, 1)[0]
    if n == 0:
        return {}
    rest = len(b) - 3
    if rest <= 0 or rest % n:
        return None
    rec = rest // n - 1
    if rec < 6:
        return None
    out = {}
    for i in range(n):
        off = 3 + i * (rec + 1)
        out[b[off]] = _thing(b, off + 1, rec)
    return out


def parse_bag_set(pkt: bytes):
    """S:023-008 -> (ô, mã, số lượng)."""
    if len(pkt) < 9 + 8 or pkt[6] != 0x17 or pkt[7] != 0x08:
        return None
    b = pkt[9:]
    rec = len(b) - 2
    iid, qty = _thing(b, 1, rec)
    return b[0], iid, qty


def parse_self_scene(pkt: bytes, player_id):
    """S:07-00 (dịch chuyển) / S:0c-00 (đổi map) của chính mình -> (scene, x, y)."""
    if player_id is None or len(pkt) < 23 or (pkt[6], pkt[7]) not in ((0x07, 0x00), (0x0C, 0x00)):
        return None
    if struct.unpack_from("<q", pkt, 9)[0] != player_id:
        return None
    return struct.unpack_from("<HHH", pkt, 17)


def parse_bag_del(pkt: bytes):
    """S:023-009 -> (ô, số bớt)."""
    if len(pkt) < 14 or pkt[6] != 0x17 or pkt[7] != 0x09:
        return None
    return pkt[9], struct.unpack_from("<i", pkt, 10)[0]


def top_prize(board):
    tops = [e for e in board or [] if e["tier"] >= TOP_TIER]
    return tops[0] if tops else None


def wanted(board, want) -> bool:
    top = top_prize(board)
    return top is not None and (not want or top["item"] in want)


# ---------------------------------------------------------------- tên đồ
_NAMES = None


def item_name(iid: int) -> str:
    global _NAMES
    if _NAMES is None:
        _NAMES = {}
        here = os.path.dirname(os.path.abspath(__file__))
        for p in (os.path.join(here, "..", "android", "app", "build", "gameassets", "train_bot_data",
                               "items_gamedata.json"),
                  os.path.join(here, "items_gamedata.json")):
            try:
                with open(p, encoding="utf-8") as f:
                    _NAMES = {int(k, 16): v.get("name", "") for k, v in json.load(f).items()}
                break
            except (OSError, ValueError):
                continue
        if not _NAMES:
            try:                                   # app Android: dữ liệu nằm trong assets của train_bot
                from train_bot import client as _tb
                raw = _tb._load_json_data_file("items_gamedata.json") or {}
                _NAMES = {int(k, 16): v.get("name", "") for k, v in raw.items()}
            except Exception:
                _NAMES = {}
    return _NAMES.get(iid) or hex(iid)


def describe(e) -> str:
    return "%s x%d (hạng %d)" % (item_name(e["item"]), e["qty"], e["tier"])


# ---------------------------------------------------------------- client
# Gói server gửi lúc đăng nhập mà AUTO thông minh (gắn vào sau) cần: S:008-013 skill nhân vật, S:015-008 võ tướng
# mang theo (trang bị: vũ khí chuyên dụng). Giữ gói cuối để Fighter đọc lại.
KEEP_LAST = {(0x08, 0x0D), (0x0F, 0x08)}


def track_marks(c, pkt):
    """Bước nhiệm vụ (MarkManager của client, op 24 = 0x18). Phó bản dùng mã "dayilyFlag" của Dungeon_C.dat:
    bước >= số lượt/ngày (1) = lượt miễn phí hôm nay đã đi (pcap VPN 14-16/12).
      S:18-06 lúc đăng nhập ``u32 n, n x (u8 idx, u16 mã, u8 bước)``; S:18-01 ``u16 mã, u8 +bước``;
      S:18-02 ``u16 mã, u8 -bước``; S:18-04 ``u16 mã`` xoá (mua thêm lượt PB -> server xoá cờ ngày)."""
    b = bytes(pkt[9:])
    sub = pkt[7]
    if sub == 0x06 and len(b) >= 4:
        n = struct.unpack_from("<I", b)[0]
        m = {}
        for i in range(n):
            o = 4 + 4 * i
            if len(b) < o + 4:
                break
            _idx, mid, step = struct.unpack_from("<BHB", b, o)
            m[mid] = step
        c.marks = m
        c.marks_at = time.time()
        return
    if c.marks is None or len(b) < 2:
        return
    mid = struct.unpack_from("<H", b)[0]
    if sub == 0x01 and len(b) >= 3:
        c.marks[mid] = min(255, c.marks.get(mid, 0) + b[2])
    elif sub == 0x02:
        left = c.marks.get(mid, 0) - (b[2] if len(b) >= 3 else 255)
        if left > 0:
            c.marks[mid] = left
        else:
            c.marks.pop(mid, None)
    elif sub == 0x04:
        c.marks.pop(mid, None)


def parse_jiugongge(pkt):
    """S:05b-01 lúc đăng nhập: ``u8 số nhóm``, mỗi nhóm ``u16 nhóm, u8 ?, 9 x (u16 mã, u32 ?, u8 đã nhận quà)``.
    Nhóm 1 = 9 nhiệm vụ hằng ngày (mã 47..55). -> {mã: bool} của nhóm 1 hoặc None."""
    b = bytes(pkt[9:])
    if not b:
        return None
    o = 1
    for _ in range(b[0]):
        if len(b) < o + 3 + 9 * 7:
            return None
        grp = struct.unpack_from("<H", b, o)[0]
        o += 3
        rows = {}
        for _k in range(9):
            mid, _x, flag = struct.unpack_from("<HIB", b, o)
            rows[mid] = bool(flag)
            o += 7
        if grp == 1:
            return rows
    return None


class LegendClient:
    def __init__(self, host=HOST, port=PORT, log=print):
        self.host, self.port, self.log = host, port, log
        self.sock = None
        self.buf = bytearray()
        self.board = None
        self.counter = None
        self.gold = None
        self.items = {}           # ô túi -> [mã, số lượng]
        self.cv = threading.Condition()
        self.events = []          # (kind, value)
        self.alive = False
        self.login_code = None    # S:001-002 (0 = đăng nhập được)
        self.kick = None          # S:000-000 mã ngắt
        self.server_text = None   # S:002-010 lúc đăng nhập (lý do bị từ chối)
        self.player_id = None     # i64 roleId của nhân vật (S:001-002 mã 0)
        self.listeners = []       # hàm(pkt) nhận mọi gói (vd phó bản legend_pb), gọi trong luồng đọc
        self.scene = None         # map đang đứng + toạ độ (S:07-00 / S:0c-00 của chính mình), cho 2K
        self.pos = None
        self.char_name = None     # tên nhân vật (S:03-00 của chính mình)
        self.last_pkts = {}       # (op, sub) -> gói cuối (KEEP_LAST): skill nhân vật, võ tướng mang theo…
        self.level = None         # cấp nhân vật (S:03-00 của chính mình, byte Lv)
        self.marks = None         # bước nhiệm vụ server gửi lúc đăng nhập (S:18-06) + cập nhật 18-01/02/04: mã -> bước
        self.marks_at = None      # lúc nhận S:18-06 (đăng nhập)
        self.jgg = None           # bảng nhiệm vụ hằng ngày S:05b-01: mã nhiệm vụ -> đã nhận quà (bool)

    # mạng
    def connect(self, account, password, timeout=15, auto_version=True):
        global CLIENT_VERSION
        self._login(account, password, timeout)
        if self.kick == KICK_OLD_PATCH and auto_version:
            self.log("⚠️ server báo client %s đã cũ (bản vá mới) -> dò phiên bản mới..." % CLIENT_VERSION)
            v = detect_version(self.host, self.port)
            if v:
                self.log("  server nhận phiên bản %s -> đăng nhập lại" % v)
                CLIENT_VERSION = v
                self._login(account, password, timeout)
        if self.board is None:
            self.close()
            said = (" — server nói: \"%s\"" % self.server_text) if self.server_text else ""
            if self.kick == KICK_OLD_PATCH:
                raise RuntimeError("server TS Legend từ chối phiên bản client %s (bản vá mới, mã 0x11) — "
                                   "cần cập nhật phiên bản trong bot%s" % (CLIENT_VERSION, said))
            if self.login_code:
                raise RuntimeError("đăng nhập TS Legend bị từ chối: %s (mã %d)%s"
                                   % (LOGIN_FAIL.get(self.login_code, "lỗi"), self.login_code, said))
            if self.kick is not None:
                raise RuntimeError("server TS Legend ngắt kết nối khi đăng nhập: %s (mã %d)%s"
                                   % (KICK_REASON.get(self.kick, "?"), self.kick, said))
            if self.login_code == 0:
                raise RuntimeError("đã đăng nhập nhưng không nhận được bảng Lò Hoàng Kim")
            raise RuntimeError("server TS Legend không trả lời đăng nhập")
        self.send(0x0C, 0x01)
        self.send(0x01, 0x10)
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _login(self, account, password, timeout):
        if self.sock is not None:
            self.close()
        self.buf = bytearray()
        self.board, self.login_code, self.kick, self.server_text = None, None, None, None
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(1.0)
        self.alive = True
        threading.Thread(target=self._reader, args=(self.sock,), daemon=True).start()
        self.sock.sendall(login_packet(account, password))
        end = time.time() + timeout
        self.wait(lambda: self.board is not None or self.login_code is not None or self.kick is not None, timeout)
        if self.login_code == 0 and self.board is None and self.kick is None:
            try:
                self.send(0x8D, 0x05, LOGIN_ACK_8D05)     # server chỉ gửi bảng lò sau gói này
            except OSError:
                return
            self.wait(lambda: self.board is not None or self.kick is not None, max(1.0, end - time.time()))

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except Exception:
            pass

    def send(self, op, sub, body=b""):
        self.sock.sendall(frame(op, sub, body))

    def _heartbeat(self):
        while self.alive:
            time.sleep(5)
            try:
                self.send(0x0A, 0x00)
            except OSError:
                self.alive = False

    def _reader(self, sock=None):
        sock = sock or self.sock
        while self.alive and sock is self.sock:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            self.buf += bytes(b ^ XOR for b in data)
            for pkt in split_frames(self.buf):
                try:
                    self._on(pkt)
                except Exception as e:             # gói lạ không được làm chết luồng đọc
                    self.log("⚠️ lỗi đọc gói %02x-%02x: %s" % (pkt[6], pkt[7], e))
        if sock is not self.sock:
            return
        self.alive = False
        with self.cv:
            self.cv.notify_all()

    def _on(self, pkt):
        with self.cv:
            lc = parse_login(pkt)
            if lc is not None:
                self.login_code = lc
                if lc == 0 and len(pkt) >= 22:
                    self.player_id = struct.unpack_from("<q", pkt, 14)[0]
            k = parse_kick(pkt)
            if k is not None:
                self.kick = k
            t = parse_text(pkt)
            if t and self.board is None:
                self.server_text = t
            b = parse_board(pkt)
            if b is not None:
                self.board = b
                self.events.append(("board", b))
            c = parse_counter(pkt)
            if c is not None:
                self.counter = c
            g = parse_gold(pkt)
            if g is not None:
                self.gold = g
            f = parse_flip(pkt)
            if f is not None:
                for e in self.board or [] if f[0] else []:      # ô vừa lật, kể cả người chơi tự lật trong game (VPN)
                    if e["idx"] == f[1]:
                        e["pos"] = f[2]
                self.events.append(("flip", f))
            for sub in (1, 2):
                s = parse_sell(pkt, sub)
                if s is not None:
                    self.events.append(("sell%d" % sub, s))
            u = parse_uisell(pkt)
            if u is not None and u["sell"] != SELL_SUPER_REFRESH:
                self.events.append(("us%d" % u["sub"], u))
            bag = parse_bag_all(pkt)
            if bag is not None:
                self.items = {k: list(v) for k, v in bag.items()}
            bs = parse_bag_set(pkt)
            if bs is not None:
                self.items[bs[0]] = [bs[1], bs[2]]
            here = parse_self_scene(pkt, self.player_id)
            if here is not None:
                self.scene, self.pos = here[0], (here[1], here[2])
            if self.player_id is not None and pkt[6] == 0x03 and pkt[7] == 0x00 and len(pkt) >= 54 \
                    and struct.unpack_from("<q", pkt, 9)[0] == self.player_id:
                n = pkt[53]
                self.char_name = bytes(pkt[54:54 + n]).decode("utf-8", "replace") or self.char_name
                self.level = pkt[20]
            if pkt[6] == 0x18:
                track_marks(self, pkt)
            if pkt[6] == 0x4D and pkt[7] in (0x01, 0x02):    # lịch hoạt động của server (📆 event_schedule)
                try:
                    from . import event_schedule
                    event_schedule.track(pkt)
                except Exception:
                    pass
            if (pkt[6], pkt[7]) == (0x5B, 0x01):
                j = parse_jiugongge(pkt)
                if j is not None:
                    self.jgg = j
            if (pkt[6], pkt[7]) == (0x5B, 0x02) and len(pkt) >= 13 and pkt[9:12] == b"\x01\x01\x00" and \
                    getattr(self, "jgg", None) is not None:      # vừa xong + nhận quà ô 1..9 (mã 47..55)
                self.jgg[46 + pkt[12]] = True
            if pkt[6] in (0x0F, 0x13) or (pkt[6] == 0x0B and pkt[7] in (0xFA, 0x00)):   # đội hình (legend_rules)
                try:
                    from . import legend_rules
                    legend_rules.track(self, pkt)
                except Exception:
                    pass
            if pkt[6] == 0x17 or (pkt[6], pkt[7]) == (0x0F, 0x08):   # túi đồ / đồ đang mặc (tủ đồ)
                try:
                    from . import legend_items
                    legend_items.track(self, pkt)
                except Exception:
                    pass
            if pkt[6] == 0x55 and pkt[7] in (0x01, 0x02):    # bộ đếm (tầng Tháp Luân Hồi đã qua...)
                try:
                    from . import legend_luanhoi
                    legend_luanhoi.track(self, pkt)
                except Exception:
                    pass
            if pkt[6] in (0x0E, 0x53):                       # bạn bè (quà) / thư (legend_gifts)
                try:
                    from . import legend_gifts
                    legend_gifts.track(self, pkt)
                except Exception:
                    pass
            if (pkt[6], pkt[7]) in KEEP_LAST and len(pkt) >= 9:   # gói lúc đăng nhập mà tính năng vào sau cần
                self.last_pkts[(pkt[6], pkt[7])] = bytes(pkt)
            bd = parse_bag_del(pkt)
            if bd is not None and bd[0] in self.items:
                self.items[bd[0]][1] -= bd[1]
                if self.items[bd[0]][1] <= 0:
                    del self.items[bd[0]]
            for fn in list(self.listeners):
                try:
                    fn(pkt)
                except Exception as e:             # lỗi của 1 tính năng không được làm hỏng luồng đọc
                    self.log("⚠️ lỗi xử lý gói %02x-%02x: %s" % (pkt[6], pkt[7], e))
            self.cv.notify_all()

    def wait(self, cond, timeout):
        end = time.time() + timeout
        with self.cv:
            while not cond():
                left = end - time.time()
                if left <= 0 or not self.alive:
                    return cond()
                self.cv.wait(left)
            return True

    def _take(self, kind, timeout):
        got = []

        def ready():
            for i, (k, v) in enumerate(self.events):
                if k == kind:
                    got.append(v)
                    del self.events[i]
                    return True
            return False
        return got[0] if self.wait(ready, timeout) else None

    # chức năng
    def super_refresh(self, max_price=None):
        self.events.clear()
        self.send(0x54, 0x01, bytes([SELL_SUPER_REFRESH, 0]))
        r = self._take("sell1", 8)
        if not r or not r[0]:
            raise RuntimeError("server không báo giá siêu cấp làm mới")
        if max_price is not None and r[1] is not None and r[1] > max_price:
            raise RuntimeError("giá làm mới %s > giới hạn %s" % (r[1], max_price))
        self.send(0x54, 0x02, bytes([2, SELL_SUPER_REFRESH, 0]))
        b = self._take("board", 8)
        ok = self._take("sell2", 3)
        if b is None or (ok is not None and not ok[0]):
            raise RuntimeError("làm mới thất bại (hết tiền/vật phẩm?)")
        return r[1]

    def flip(self, tile):
        self.events.clear()
        self.send(0x5C, 0x03, bytes([tile]))
        return self._take("flip", 8)

    # xu đỏ
    def xu_in_bag(self):
        with self.cv:
            return sum(q for i, q in self.items.values() if i == XU_ITEM and q > 0)

    def _xu_slot(self):
        with self.cv:
            for k in sorted(self.items):
                i, q = self.items[k]
                if i == XU_ITEM and q > 0:
                    return k, q
        return None, 0

    def topup(self, count, source="auto", max_price=None, timeout=8):
        """Nạp xu đỏ vào lò: ``source`` "bag" (Xu Đỏ trong túi), "gold" (mua 9 vàng/xu) hoặc "auto"
        (túi trước). Không vượt 999 xu trong lò. ``max_price``: giá vàng tối đa chấp nhận.
        Trả dict {ok, source, count, price, added, error}."""
        res = {"ok": False, "source": "", "count": 0, "price": 0, "added": 0, "error": ""}
        room = XU_MAX - (self.counter or 0)
        if room <= 0:
            res["error"] = "lò đã đầy %d xu đỏ" % XU_MAX
            return res
        slot, slot_q = self._xu_slot()
        if source == "auto":
            source = "bag" if slot is not None else "gold"
        n = min(int(count), room)
        if source == "bag":
            if slot is None:
                res["error"] = "trong túi không có Xu Đỏ"
                return res
            n = min(n, slot_q)
            args = struct.pack("<H", n)
        else:
            if self.gold is not None:
                n = min(n, self.gold // XU_PRICE)
            args = struct.pack("<HH", 0, n)
        if n <= 0:
            res["error"] = "không đủ vàng để mua xu đỏ" if source == "gold" else "không nạp được xu nào"
            return res
        res.update(source=source, count=n)
        before = self.counter
        with self.cv:
            self.events = [e for e in self.events if e[0] not in ("us1", "us2")]
        self.send(0x54, 0x01, struct.pack("<H", XU_SELL) + args)
        q = self._take("us1", timeout)
        if q is None:
            res["error"] = "server không trả lời khi hỏi giá nạp xu"
            return res
        if q["kind"] == 0:
            res["error"] = "server từ chối: " + SELL_FAIL.get(q.get("reason"), "mã lỗi %s" % q.get("reason"))
            return res
        if q["kind"] == 255:
            if slot is None:
                res["error"] = "server muốn dùng Xu Đỏ trong túi nhưng không thấy ô túi"
                return res
            confirm = struct.pack("<BHB", 1, XU_SELL, slot) + args
        elif q["kind"] in (1, 2, 3):
            res["price"] = q.get("money", 0)
            if source == "bag":
                res["error"] = "server đòi trả %s vàng thay vì dùng xu trong túi — đã huỷ" % res["price"]
                return res
            if max_price is not None and res["price"] > max_price:
                res["error"] = "giá %s vàng vượt giới hạn %s — đã huỷ" % (res["price"], max_price)
                return res
            confirm = struct.pack("<BH", 2, XU_SELL) + args
        elif q["kind"] == 254:
            confirm = struct.pack("<BH", 2, XU_SELL) + args
        else:
            res["error"] = "server trả kiểu lạ %s" % q["kind"]
            return res
        self.send(0x54, 0x02, confirm)
        r = self._take("us2", timeout)
        if r is None:
            res["error"] = "server không trả lời khi nạp xu"
            return res
        if r["kind"] != 1:
            res["error"] = "nạp thất bại: " + SELL_FAIL.get(r.get("reason"), "mã lỗi %s" % r.get("reason"))
            return res
        self.wait(lambda: self.counter != before, 3)
        res["ok"] = True
        res["added"] = (self.counter or 0) - (before or 0) if self.counter is not None and before is not None else n
        return res


TICKET = 0xFF8B          # Làm Mới Hoàng Kim
_sleep = time.sleep      # test thay bằng hàm rỗng


def run(account, password, want=(TICKET,), max_refresh=None, max_flips=None, max_price=None, log=print,
        client=None, flips_per_board=3, max_points=None, log_file=None,
        target_item=TICKET, target_qty=None, max_gold=None, should_stop=None, on_client=None,
        state=None, quiet_refresh=False, prize=None, on_board=None, topup=None, prize_tier=TOP_TIER):
    """Lật Lò Hoàng Kim theo bảng:

    * ``prize`` (mã đồ) = quà đặc biệt người dùng chọn: bảng có quà này (hạng nào cũng được) thì lật,
      không có thì làm mới; trúng quà này mới là giải đặc biệt, ``target_qty`` đếm số lượng quà này.
      ``prize=None`` = kiểu cũ dưới đây (đặc biệt = quà Hoàng Kim hạng 4, lọc theo ``want``).
      ``target_item=None`` thì ``target_qty`` đếm số lần trúng giải đặc biệt.
    ``on_board(board)``: gọi mỗi khi có bảng mới (app ghi lại các món đã thấy cho dropdown).
    ``topup(cost)``: hết xu đỏ thì gọi để tự nạp, trả số xu đã nạp (0 = không nạp được -> dừng).

    * Bảng mà quà Hoàng Kim (hạng 4) không thuộc ``want`` -> siêu cấp làm mới luôn (tốn vàng).
    * Bảng đạt -> lật ngẫu nhiên tối đa ``flips_per_board`` ô (tốn xu đỏ 1, 3, 5...); trúng Hoàng Kim
      hoặc lật đủ thì làm mới bảng.
    * Cộng dồn số ``target_item`` trúng được (mọi hạng). Dừng khi đủ ``target_qty``, hết vàng
      (``max_gold`` hoặc server từ chối làm mới), hết xu đỏ (điểm lò < giá lần lật tiếp), hoặc
      chạm ``max_refresh`` / ``max_flips`` / ``max_points``.
    ``state``: dict để bên ngoài đọc trạng thái lúc đang chạy (app). ``quiet_refresh``: chỉ ghi log
    làm mới khi ra bảng đạt hoặc mỗi 20 lần (bớt log).
    Trả dict trạng thái (``reason`` = lý do dừng, ``wins`` = các lần trúng Hoàng Kim)."""
    c = client or LegendClient(log=log)
    if on_client:
        on_client(c)
    halted = should_stop or (lambda: False)
    st = state if state is not None else {}
    st.update({"reason": "", "got": 0, "won_top": 0, "boards": 0, "refresh": 0, "gold_spent": 0,
               "xu_start": None, "xu_now": None, "xu_spent": 0, "flips": [], "price": 5,
               "gold_now": None, "wins": [], "xu_added": 0})
    rng = random.Random()
    want = set(want or ())
    if prize is not None:
        target_item = prize
    special_name = item_name(prize) if prize is not None else "quà Hoàng Kim"
    st["prize_name"] = special_name
    count_name = item_name(target_item) if target_item is not None else "lần trúng " + special_name
    st["count_name"] = count_name

    def board_ok(board):
        # quà đặc biệt đã bị lật ra trước đó (pos != 0) thì bảng này không còn đáng lật
        if prize is not None:
            return any(is_special(e) and not e.get("pos") for e in board or [])
        top = top_prize(board)
        return wanted(board, want) and not top.get("pos")

    def is_special(e):
        # giải đặc biệt = món đã chọn nằm ở ô Hoàng Kim (hạng 4). Cùng món ở hạng thấp (vd Làm Mới
        # Hoàng Kim x10 hạng 3) chỉ là quà thường: vẫn cộng vào tổng, nhưng không báo trúng, không bỏ bảng.
        if prize is not None:
            return e["item"] == prize and (prize_tier is None or e["tier"] >= prize_tier)
        return e["tier"] >= TOP_TIER

    seen_boards = set()

    def note_board():
        if on_board and c.board is not None and id(c.board) not in seen_boards:
            seen_boards.add(id(c.board))
            try:
                on_board(c.board)
            except Exception:
                pass

    def stop(reason):
        st["reason"] = reason
        return st

    def sync_xu():
        st["xu_now"] = c.counter
        st["gold_now"] = getattr(c, "gold", None)
        if st["xu_start"] is not None and c.counter is not None:
            st["xu_spent"] = st["xu_start"] + st["xu_added"] - c.counter

    try:
        if client is None:
            c.connect(account, password)
        st["xu_start"] = c.counter
        sync_xu()
        top = top_prize(c.board)
        log("Đăng nhập xong. Xu đỏ: %s. Vàng: %s. Hoàng Kim hiện tại: %s"
            % (c.counter, getattr(c, "gold", None), describe(top) if top else "không có"))

        def refresh():
            if max_refresh is not None and st["refresh"] >= max_refresh:
                return "đủ %d lần làm mới" % max_refresh
            gold = getattr(c, "gold", None)
            if gold is not None and gold < st["price"]:
                return "hết vàng (còn %d, làm mới cần %d)" % (gold, st["price"])
            try:
                price = c.super_refresh(max_price)
            except RuntimeError as e:
                if halted():
                    return "bấm dừng"
                return "hết vàng / làm mới lỗi: %s" % e
            st["refresh"] += 1
            st["gold_spent"] += int(price or 0)
            st["price"] = int(price or st["price"])
            t = top_prize(c.board)
            sync_xu()
            note_board()
            if not quiet_refresh or board_ok(c.board) or st["refresh"] % 20 == 0:
                log("Làm mới #%d (-%s vàng, đã tiêu %d, còn %s): Hoàng Kim = %s"
                    % (st["refresh"], price, st["gold_spent"], st["gold_now"], describe(t) if t else "-"))
            return None

        def gold_left_ok():
            return max_gold is None or st["gold_spent"] + st["price"] <= max_gold

        while True:
            if halted():
                return stop("bấm dừng")
            if target_qty is not None and st["got"] >= target_qty:
                return stop("đủ %d %s" % (target_qty, count_name))
            note_board()
            if board_ok(c.board):
                st["boards"] += 1
                cur_board = c.board
                by_idx = {e["idx"]: e for e in c.board}
                if prize is not None:
                    hit = next(e for e in c.board if is_special(e))
                    log("Bảng #%d: có %s -> lật %d ô" % (st["boards"], describe(hit), flips_per_board))
                else:
                    log("Bảng #%d: Hoàng Kim = %s -> lật %d ô" % (st["boards"], describe(top_prize(c.board)), flips_per_board))
                tiles = rng.sample(list(TILES), len(TILES))
                opened = opened_tiles(c.board)          # ô đã lật từ trước (game, lần chạy trước...)
                if opened:
                    log("  Bảng đã lật sẵn %d ô (%s) -> bỏ qua các ô này"
                        % (len(opened), ", ".join(str(t) for t in sorted(opened))))
                n = 0
                retried_xu = False
                while n < flips_per_board:
                    if halted():
                        return stop("bấm dừng")
                    if c.board is not cur_board:           # server gửi bảng mới giữa chừng
                        break
                    free = [t for t in tiles if t not in opened]
                    if not free:
                        log("  Bảng đã lật hết ô -> làm mới")
                        break
                    cost = 2 * len(opened) + 1
                    if max_flips is not None and len(st["flips"]) >= max_flips:
                        return stop("đủ %d lần lật" % max_flips)
                    if c.counter is not None and c.counter < cost and topup is not None:
                        added = topup(cost) or 0
                        st["xu_added"] += added
                        sync_xu()
                    if c.counter is not None and c.counter < cost:
                        return stop("hết xu đỏ (còn %s, lần lật tiếp cần %d)" % (c.counter, cost))
                    if max_points is not None and st["xu_spent"] + cost > max_points:
                        return stop("chạm giới hạn %d xu đỏ" % max_points)
                    tile = free[0]
                    r = c.flip(tile)
                    if r is None:
                        return stop("server không trả lời khi lật ô %d" % tile)
                    ok, idx, pos = r
                    sync_xu()
                    if not ok:
                        why = FLIP_FAIL.get(idx, "mã %s" % idx)
                        if idx == 3:                       # ô đã lật: đánh dấu, lật ô khác
                            opened.add(tile)
                            log("  Ô %d đã lật rồi -> chọn ô khác" % tile)
                            continue
                        if idx == 5:
                            log("  Bảng đã lật hết ô -> làm mới")
                            break
                        if idx == 4 and topup is not None and not retried_xu:
                            retried_xu = True
                            st["xu_added"] += topup(cost + 2) or 0
                            sync_xu()
                            continue
                        return stop("lật ô %d không được: %s" % (tile, idx if isinstance(idx, str) else why))
                    retried_xu = False
                    opened.add(pos or tile)
                    n += 1
                    e = by_idx.get(idx, {"idx": idx, "tier": 0, "item": 0, "qty": 0})
                    e["pos"] = pos or tile
                    st["flips"].append({"board": st["boards"], "n": n, "tile": tile, **e})
                    if target_item is not None and e["item"] == target_item:
                        st["got"] += e["qty"]
                    elif target_item is None and is_special(e):
                        st["got"] += 1
                    if log_file:
                        try:
                            with open(log_file, "a", encoding="utf-8") as f:
                                f.write(json.dumps({"t": int(time.time()), "board": [[x["idx"], x["tier"], x["item"], x["qty"]] for x in c.board],
                                                    "n": n, "tile": tile, "won": idx, "xu": c.counter}) + "\n")
                        except OSError:
                            pass
                    log("  Ô %d -> %s | xu đỏ còn %s | đã có %d %s"
                        % (tile, describe(e), c.counter, st["got"], count_name))
                    if is_special(e):
                        st["won_top"] += 1
                        st["wins"].append({"t": time.strftime("%H:%M:%S"), "board": st["boards"], "n": n,
                                           "tile": tile, "item": e["item"], "qty": e["qty"],
                                           "name": item_name(e["item"]), "refresh": st["refresh"]})
                        log("  🏆 TRÚNG %s: %s" % ("HOÀNG KIM" if prize is None else special_name.upper(), describe(e)))
                        break
                    if target_qty is not None and st["got"] >= target_qty:
                        break
                    _sleep(0.8)
                if target_qty is not None and st["got"] >= target_qty:
                    continue
                if c.board is not cur_board:
                    _sleep(0.5)
                    log("  Server tự đổi bảng mới -> không cần làm mới")
                    continue
            if not gold_left_ok():
                return stop("chạm giới hạn %d vàng" % max_gold)
            why = refresh()
            if why:
                return stop(why)
    finally:
        sync_xu()
        if client is None:
            c.close()


def prizes(st):
    """Gộp quà đã nhận theo món: [(tên, tổng số lượng, số lần trúng)] nhiều nhất trước."""
    agg = {}
    for f in st["flips"]:
        k = f["item"]
        q, n = agg.get(k, (0, 0))
        agg[k] = (q + f["qty"], n + 1)
    return sorted(((item_name(k), q, n) for k, (q, n) in agg.items()), key=lambda r: -r[1])


def summary(st) -> str:
    lines = ["Dừng: %s" % st["reason"],
             "Trúng: %d %s (%d lần trúng giải đặc biệt: %s)"
             % (st["got"], st.get("count_name") or item_name(TICKET), st["won_top"], st.get("prize_name") or "quà Hoàng Kim"),
             "Xu đỏ: tiêu %d, còn %s%s" % (st["xu_spent"], st["xu_now"],
                                           ", đã nạp thêm %d" % st["xu_added"] if st.get("xu_added") else ""),
             "Vàng: tiêu %d, còn %s (%d lần làm mới)" % (st["gold_spent"], st.get("gold_now"), st["refresh"]),
             "Bảng đã lật: %d, tổng ô lật: %d" % (st["boards"], len(st["flips"])),
             "Giải đặc biệt: %d lần" % len(st.get("wins") or [])]
    lines += ["  🏆 %s  %s x%d (bảng %d, lần lật %d)" % (w["t"], w["name"], w["qty"], w["board"], w["n"])
              for w in st.get("wins") or []]
    lines += ["Quà đã nhận:"]
    got = prizes(st)
    lines += ["  - %s x%d (%d lần)" % r for r in got] or ["  (chưa có)"]
    return "\n".join(lines)


def _ids(text):
    out = set()
    for s in filter(None, (text or "").replace(" ", "").split(",")):
        out.add(int(s, 16) if not s.isdigit() else int(s))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="TS Legend: lật ô Lò Hoàng Kim")
    ap.add_argument("--user", required=True)
    ap.add_argument("--target", type=int, default=None, help="đủ bao nhiêu vé Làm Mới Hoàng Kim thì dừng (vd 600)")
    ap.add_argument("--gold", type=int, default=None, help="tiêu tối đa bao nhiêu vàng để làm mới")
    ap.add_argument("--xu", type=int, default=None, help="số xu đỏ được dùng để lật (vd 500); trống = tới khi hết")
    ap.add_argument("--per-board", type=int, default=3, help="số ô lật mỗi bảng rồi làm mới")
    ap.add_argument("--prize", default="ff8b", help="quà đặc biệt (mã hex, vd ff8b = Làm Mới Hoàng Kim); 'any' = quà Hoàng Kim hạng 4 nào cũng được")
    ap.add_argument("--want", default="all", help="chỉ lật bảng có Hoàng Kim là các mã này (hex); 'all' = bảng nào cũng lật")
    ap.add_argument("--max-refresh", type=int, default=None)
    ap.add_argument("--max-price", type=int, default=None, help="dừng nếu giá làm mới cao hơn")
    ap.add_argument("--log", default="runtime/lohk_flips.jsonl", help="file ghi kết quả từng ô")
    a = ap.parse_args(argv)
    pw = os.environ.get("TSL_PASS") or getpass.getpass("Mật khẩu: ")
    want = set() if a.want.strip().lower() == "all" else _ids(a.want)
    prize = None if a.prize.strip().lower() in ("any", "all", "") else int(a.prize, 16)
    st = run(a.user, pw, want, a.max_refresh, None, a.max_price, flips_per_board=a.per_board, prize=prize,
             max_points=a.xu, log_file=a.log, target_qty=a.target, max_gold=a.gold)
    print("\n===== TỔNG KẾT =====\n" + summary(st))


if __name__ == "__main__":
    sys.exit(main())
