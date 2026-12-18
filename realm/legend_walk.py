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
    if is_vpn(c):
        c.pos = (x, y)


def arrive(c, p, timeout=6.0, near=36, sleep=time.sleep, log=None, warped=None, busy=None):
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
        if warped is not None and warped():
            return True
        if busy is not None and busy():
            return True
        sleep(0.1)
    q = getattr(c, "pos", None)
    acted = getattr(c, "last_game_act", 0) >= t0
    if (warped is None or not warped()) and (busy is None or not busy()) and not acted and q == start and start is not None and math.dist(start, p) > near \
            and not getattr(c, "_talk_open", False):
        c._walk_fallback = True
        if log:
            log("⚠️ Game không tự đi theo bot — bot gửi bước đi trực tiếp như trước")
    return q is not None and math.dist(q, p) <= near * 2


def tap_ready():
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").ready())
    except Exception:
        return False


def _tap(fx, fy):
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").tap(float(fx), float(fy)))
    except Exception:
        return False


TAP_AT = (0.30, 0.45)          # vùng giữa-trái màn hình (ngoài bảng nổi bên phải); hộp thoại phủ mặt nạ cả màn hình


def _tap_talk(c, log=None):
    """Đọc hộp thoại như người (0,6–1,6s) rồi chạm thật; game tự gửi C:014-006. Không thấy game gửi trong ~2,5s thì
    chạm lại 1 lần, vẫn không thì bot tự gửi (log báo)."""
    time.sleep(random.uniform(0.6, 1.6))
    for attempt in range(2):
        t0 = time.time()
        if not _tap(*TAP_AT):
            break
        while time.time() - t0 < 2.5:
            if getattr(c, "_game_next", 0) >= t0:
                return
            time.sleep(0.05)
        time.sleep(random.uniform(0.3, 0.7))
    try:
        c.send(0x14, 0x06)
    except Exception:
        pass
    if log and not getattr(c, "_tap_warned", False):
        c._tap_warned = True
        log("⚠️ Chạm hộp thoại không ăn — bot tự đi tiếp (xem lại chỗ chạm / Trợ năng)")


def bot_next(c, b, log=None):
    """Bot có phải tự bấm tiếp (C:014-006) sự kiện S:014-001..006 thân ``b`` không. Bot: mọi kiểu trừ trận (3).
    VPN: game tự bấm tiếp các kiểu không cần người (EventManager.NextEvent). Khung thoại (1): có Trợ năng thì game hiện
    hộp thoại và bot CHẠM OK thật (game tự gửi), không thì GameVpn giấu và bot tự gửi; tương tác (6) luôn giấu + bot gửi."""
    kind = b[4] if len(b) > 4 else -1
    if kind == 3:
        return False
    if is_vpn(c):
        if kind == 1 and tap_ready():
            import threading
            threading.Thread(target=_tap_talk, args=(c, log), daemon=True, name="tap-talk").start()
            return False
        return kind in (1, 6)
    return True


def pace(base=0.4):
    """Nhịp bước như client (0,4s) có lệch nhẹ."""
    return base * random.uniform(0.95, 1.12)
