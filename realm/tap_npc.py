"""🗣 Nói chuyện với 1 NPC đứng cạnh chỗ game vừa đưa tới (Boss Thế Giới, Chủ Đài Chiến của 40 NPC), trên mọi cỡ màn hình.

Camera đi theo nhân vật nhưng chặn ở mép map, nên cùng một NPC mà màn 16:9 thấy lệch hẳn so với màn 20:9: chỗ chạm phải tính từ toạ độ
NPC trên map (28/12, máy 1280x720: chạm theo chỗ đo của máy 2400x1080 thì trúng đất, 10 lần đều hụt). Ba cách, thay nhau tới khi game
gửi C:14-01 đúng mã NPC: chạm vào NPC, bấm nút ngắm của game (chọn NPC trong tầm, client Lua TargetManager), lại gần thêm rồi làm lại.
Chạm hụt thì nhân vật bước tới đúng chỗ vừa chạm, nhờ vậy biết camera thật đang lệch bao nhiêu và sửa ngay cho cú sau.
"""
from __future__ import annotations

import math
import struct
import time
from collections import namedtuple

from . import tap_eye as EYE
from . import tap_place as PL

UNIT = 1.8                                  # px cho 1 đơn vị map trên màn cao 1080
AIM = (2333, 889)                           # nút ngắm (đổi mục tiêu) ở góc phải dưới
SAY_WORD, SAY_DOWN = (2177, 860), 38        # chữ "Nói" dưới icon: hàng 2 và 3 nút lệch nhau 38 px ngang
RANGE = 100                                 # đứng gần hơn chừng này (đơn vị map) thì chắc chắn trong tầm nói

# at: toạ độ NPC; wide: bề ngang map; stand: chỗ game đưa tới. Tính ngược từ chỗ chạm trúng trên máy 2400x1080 (25/12) và chỗ nhân
# vật bước tới khi chạm hụt trên máy 1280x720 (28/12)
Npc = namedtuple("Npc", "name id at wide stand")
WORLD = Npc("Boss thế giới", 45, (1936, 1195), 2446, (1930, 1310))
LOIDAI = Npc("Chủ Đài Chiến", 5, (1010, 186), 1370, (990, 330))


def camera(npc, pos, ratio):
    """Tâm camera (toạ độ map) khi nhân vật đứng ở ``pos``."""
    half = 300 * PL.shape(ratio)
    right = npc.wide - half - 10
    return (max(half, min(right, pos[0])) if right > half else npc.wide / 2), max(300, pos[1] - 35)


def spot(npc, pos, ratio, off=(0, 0)):
    """Chỗ NPC trên màn 2400x1080 (neo GROUND). ``off``: camera thật lệch bao nhiêu so với tính."""
    cx, cy = camera(npc, pos, ratio)
    return PL.W / 2 + (npc.at[0] - cx - off[0]) * UNIT, PL.H / 2 + (npc.at[1] - cy - off[1]) * UNIT


def say_at(r):
    """Hàng nút của NPC đang hiện: chỗ nút Nói (tỉ lệ màn hình). None = không có; hàng nút của người chơi khác cũng là None."""
    from .tap_daily import SAY
    from .tap_event import LD_SAY
    got = r.see("noi_ld", "noi_npc", "noi_nguoi")
    if not got or got["noi_nguoi"]:
        return None
    if EYE.ready():                         # theo chữ, vì số nút trong hàng làm nút Nói xê dịch
        at = r.spot(("Nói",), *SAY_WORD, PL.CORNER, (70, 30))
        if at:
            up = r._at(0, SAY_DOWN, PL.CORNER)[1] - r._at(0, 0, PL.CORNER)[1]
            return at[0], at[1] - up
        if r.eye:
            return None
    xy = LD_SAY if got["noi_ld"] else SAY if got["noi_npc"] else None
    return xy and r._at(*xy, PL.CORNER)


def aim(r):
    """Bấm nút ngắm rồi bấm Nói nếu hiện. -> giống ``say``."""
    if not r._tap(*AIM, 0.25, PL.CORNER):
        return None
    return say(r)


def say(r, secs=0.0):
    """Đợi hàng nút của NPC rồi bấm Nói. -> mã NPC game gửi (C:14-01), None = không có nút Nói."""
    end = time.time() + secs
    while True:
        at = say_at(r)
        if at or time.time() >= end or not r._ok():
            break
        r.sleep(0.1)
    t0 = time.time()
    if not at or not r._ok() or not r.press(*at):
        return None
    return _id(r.sent(0x14, 0x01, t0, 2.0))


def _id(b):
    return struct.unpack_from("<H", b)[0] if b is not None and len(b) >= 2 else None


def _walked(r, since):
    """Nhân vật vừa bước sau ``since``: đợi đứng lại. -> chỗ đứng, None = không bước."""
    log = r.t.c.walk_log
    if not log or log[-1][0] <= since:
        return None
    end = time.time() + 4
    while time.time() < end and time.time() - log[-1][0] < 0.6 and r._ok():
        r.sleep(0.1)
    return log[-1][1]


def _touch(r, npc):
    """Chạm vào NPC. -> mã NPC game gửi, None = chưa nói được."""
    pos = r.t.c.pos or npc.stand
    off = r.cam.get(npc.name, (0, 0))
    x, y = spot(npc, pos, r.ratio, off)
    if not PL.bare(*PL.place(x, y, r.ratio, PL.GROUND), r.ratio, chat=False):
        return None
    t0 = time.time()
    if not r._tap(x, y, 0.2, PL.GROUND):
        return None
    walk = lambda: bool(r.t.c.walk_log) and r.t.c.walk_log[-1][0] > t0
    r._until(lambda: walk() or r.sent(0x14, 0x01, t0, 0) is not None, 0.5)
    to = _walked(r, t0)
    got = _id(r.sent(0x14, 0x01, t0, 0))    # NPC ở xa: game tự đi tới rồi tự nói
    if got is not None:
        return got
    got = say(r, 0.3)
    if got is None and to:                  # chạm trúng đất: chỗ bước tới cho biết camera lệch bao nhiêu
        dx, dy = to[0] - npc.at[0], to[1] - npc.at[1]
        if 25 < math.hypot(dx, dy) < 250:
            r.cam[npc.name] = off[0] + dx, off[1] + dy
    return got


def _closer(r, npc):
    """Đi bộ lại gần NPC. -> mã NPC nếu nói được luôn."""
    from .tap_old import TapClient
    near = lambda: math.dist(r.t.c.pos or npc.stand, npc.at) < RANGE
    if not near():
        r.say("lại gần %s" % npc.name)
        TapClient(r).tap_walk([npc.at], near, keep=False)
        r.why = ""
    return aim(r)


def talk(r, npc, want, secs=35.0):
    """Mở hộp thoại của ``npc``. ``want(chữ)``: đúng là chữ server trả lời. -> chữ đó, None = không được (lý do ở ``r.why``)."""
    from .tap_daily import MENU
    f, t0, k = r.t.fighter, time.time(), 0
    while time.time() - t0 < secs:
        got = r.see("menu")
        if got is None or not r._ok():
            return None
        if f.battle:
            r.why = "đang vào trận"
            return None
        if got["menu"]:                     # menu đang mở che NPC: thu lại
            if not r._tap(*MENU, wait=0.4):
                return None
            continue
        t1 = time.time()
        who = say(r)
        if who is None:
            who = (_touch, lambda r, _n: aim(r), _touch, _closer)[k % 4](r, npc)
            k += 1
        if who == npc.id:
            r._until(lambda: r.heard(t1, want), 4.0)
            text = r.heard(t1, want)
            if text:
                r.why = ""
                r.sleep(0.4)                # đợi hộp vẽ xong
                return text
        elif who is not None:
            r.say("nói nhầm NPC khác, đóng lại")
            r.sleep(0.5)
            r.clear()
            r._tap(*AIM, 0.25, PL.CORNER)       # chọn người kế, không thì vòng sau lại nói đúng NPC đó
        elif k % 4 == 0:
            r.clear()                       # bảng lạ đang che
    r.why = r.why or "không nói chuyện được với %s" % npc.name
    return None
