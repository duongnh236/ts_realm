"""TS Legend: bước đi của bot giống người, dùng chung cho PB đội, Boss thế giới, 2K…

  * Bot (tự đăng nhập): gửi C:006-001 ``u8 hướng, u16 x, u16 y`` từng điểm cách ~85px, ~0,4s một bước (như client:
    MoveController.PalyerMoveTime = 0.4, mỗi lần gửi điểm kế tiếp theo tốc độ nhân vật).
  * Game thật (VPN): KHÔNG tự gửi C:006-001 nữa (game không biết, nhân vật đứng yên trên màn hình rồi "biến" tới chỗ
    mới, server còn thấy game gửi lại vị trí cũ). Bot chèn cho game S:006-001 ``i64 mã nhân vật, u8 hướng, u16 x,
    u16 y`` (gói "người chơi di chuyển"; với chính nhân vật, RoleController:Move -> MoveController.MoveToLocalTarget
    tìm đường + đi + tự gửi C:006-001 mỗi 0,4s) -> nhân vật đi thật trên màn hình, gói đi bộ do chính game gửi.
    Game đi tới cửa thì tự gửi C:014-008 (EEventTrigger.MeetDoor) như người.
"""
from __future__ import annotations

import math
import random
import struct
import time


def is_vpn(c):
    return bool(getattr(c, "vpn", False))


def _down(frame):
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.GameVpn").injectToGame(frame))
    except Exception:
        return False


def step(c, d, x, y):
    """1 bước tới (x, y). VPN: cho game tự đi tới đó (hiện trên màn hình)."""
    x, y = int(x), int(y)
    if is_vpn(c) and not getattr(c, "_walk_fallback", False) and getattr(c, "player_id", None):
        from .legend_lohk import frame
        if _down(frame(0x06, 0x01, struct.pack("<qBHH", c.player_id, d & 0xFF, x, y))):
            c._walk_target = (x, y)
            return
    c.send(0x06, 0x01, struct.pack("<BHH", d & 0xFF, x, y))


def arrive(c, p, timeout=6.0, near=36, sleep=time.sleep, log=None):
    """VPN: đợi nhân vật trong game đi tới gần ``p`` (vị trí lấy từ C:006-001 game tự gửi). Bot: không đợi.
    Game không đi (gói S:006-001 không ăn) thì từ đó về sau bot tự gửi C:006-001 như cũ."""
    if not is_vpn(c) or getattr(c, "_walk_fallback", False):
        return True
    start = getattr(c, "pos", None)
    t0 = time.time()
    while time.time() - t0 < timeout and getattr(c, "alive", True):
        q = getattr(c, "pos", None)
        if q is not None and math.dist(q, p) <= near:
            return True
        sleep(0.1)
    q = getattr(c, "pos", None)
    if q == start and start is not None and math.dist(start, p) > near:
        c._walk_fallback = True
        if log:
            log("⚠️ Game không tự đi theo bot — bot gửi bước đi trực tiếp như trước")
    return q is not None and math.dist(q, p) <= near * 2


def bot_next(c, b):
    """Bot có phải tự bấm tiếp (C:014-006) sự kiện S:014-001..006 thân ``b`` không. Bot: mọi kiểu trừ trận (3).
    VPN: game tự bấm tiếp các kiểu không cần người (EventManager.NextEvent) -> bot chỉ bấm khung thoại (1) / tương tác
    (6) mà GameVpn đã giấu khỏi game; bấm trùng thì server lệch bước, game còn treo hộp thoại."""
    kind = b[4] if len(b) > 4 else -1
    if kind == 3:
        return False
    if is_vpn(c):
        return kind in (1, 6)
    return True


def pace(base=0.4):
    """Nhịp bước như client (0,4s) có lệch nhẹ."""
    return base * random.uniform(0.95, 1.12)
