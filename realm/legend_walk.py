"""TS Legend: bước đi của bot giống người, dùng chung cho PB đội, Boss thế giới, 2K…

  * Bot (tự đăng nhập): gửi C:006-001 ``u8 hướng, u16 x, u16 y`` từng điểm cách ~85px, ~0,4s một bước (như client:
    MoveController.PalyerMoveTime = 0.4, mỗi lần gửi điểm kế tiếp theo tốc độ nhân vật).
  * Game thật (VPN): KHÔNG tự gửi C:006-001 nữa (game không biết, nhân vật đứng yên trên màn hình rồi "biến" tới chỗ
    mới, server còn thấy game gửi lại vị trí cũ). Bot chèn cho game S:006-001 ``i64 mã nhân vật, u8 hướng, u16 x,
    u16 y`` (gói "người chơi di chuyển"; với chính nhân vật, RoleController:Move -> MoveController.MoveToLocalTarget
    đi THẲNG tới đó, KHÔNG tìm đường + tự gửi C:006-001 mỗi 0,4s; đường dài phải đi từng đoạn: ``follow``) -> nhân vật đi thật trên màn hình, gói đi bộ do chính game gửi.
    Game đi tới cửa thì tự gửi C:014-008 (EEventTrigger.MeetDoor) như người.
"""
from __future__ import annotations

import math
import random
import struct
import time


def is_vpn(c):
    return bool(getattr(c, "vpn", False))


def game_walks(c):
    """Nhân vật do game tự đi (bot chèn S:006-001). False: bot tự gửi từng bước C:006-001 — bot tự đăng nhập, hoặc game 2.7
    / game không chịu đi theo (``_walk_fallback``)."""
    return is_vpn(c) and not getattr(c, "_walk_fallback", False)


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


def _simplify(pts, tol=10.0):
    """Bỏ điểm nằm gần như thẳng hàng (lệch <= ``tol`` px) để bớt số lần đổi đích, giữ nguyên đường vòng tường."""
    if len(pts) < 3:
        return list(pts)
    a, b = pts[0], pts[-1]
    k, far = 0, 0.0
    for i in range(1, len(pts) - 1):
        d = _off_line(pts[i], a, b)
        if d > far:
            k, far = i, d
    if far <= tol:
        return [a, b]
    return _simplify(pts[:k + 1], tol)[:-1] + _simplify(pts[k:], tol)


def _off_line(q, a, b):
    """Khoảng cách từ ``q`` tới đoạn a–b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / float(n)))
    return math.dist(q, (a[0] + t * dx, a[1] + t * dy))


def _toward(a, b, px):
    """Điểm cách ``a`` ``px`` về phía ``b`` (không quá ``b``)."""
    n = math.dist(a, b)
    return b if n <= px or n == 0 else (a[0] + (b[0] - a[0]) * px / n, a[1] + (b[1] - a[1]) * px / n)


def follow(c, pts, warped=None, stop=None, sleep=time.sleep, log=None):
    """Game thật (VPN): dắt nhân vật đi HẾT đường ``pts`` (đường người đã đi, vòng qua tường), từng đoạn một.

    Vì sao không gửi mỗi điểm cuối: protocolTable[6][1] của game gọi ``Move(position, nil, true)`` = isMoveStraight, đi
    THẲNG bỏ qua vật cản (pcap 22/12: xuyên tường cả 18 tầng). Chạm cửa / vùng sự kiện thì EventManager.TriggerEvent gọi
    StopMove: nhân vật đứng luôn tại đó (pcap 22/12: đứng ~14 giây) -> ở đây đi tiếp ngay.

    Vị trí game báo (C:06-01) đi trước vị trí thật ``speed`` px (~1 giây, MoveController.GetNextPosition) nên giờ tới
    nơi tính theo quãng đường / tốc độ, không theo gói đó.
    -> True: tới nơi hoặc ``warped()``; False: bị dừng / game không chịu đi."""
    from .legend_lohk import frame
    from .legend_team import direction
    over = (lambda: warped is not None and warped())
    dead = (lambda: not getattr(c, "alive", True) or (stop is not None and stop()))

    def quiet(gap, limit):
        """Đợi nhân vật đứng yên (game thôi gửi bước đi) rồi vị trí báo mới là vị trí thật."""
        end = time.time() + limit
        while time.time() < end and not over() and not dead():
            log_ = c.walk_log
            if not log_ or time.time() - log_[-1][0] >= gap:
                return
            sleep(0.05)

    def plan():
        q = getattr(c, "pos", None) or pts[0]
        i = min(range(len(pts)), key=lambda j: math.dist(q, pts[j]))
        if i + 1 < len(pts) and _off_line(q, pts[i], pts[i + 1]) + 5 < math.dist(q, pts[i]):
            i += 1                                       # đang đứng giữa 2 điểm: đi tới điểm sau
        return tuple(q), [q] + [tuple(p) for p in pts[i:]]

    quiet(0.5, 1.5)
    at, path = plan()
    path = _simplify(path)[1:]
    speed = float(getattr(c, "walk_speed", 0) or 225.0)
    k = tries = resent = 0
    while k < len(path):
        if over():
            return True
        if dead():
            return False
        p, last = path[k], k == len(path) - 1
        if math.dist(at, p) < 14:
            k += 1
            continue
        tries += 1
        if tries > 60:
            return False
        t0 = time.time()
        x, y = int(p[0]), int(p[1])
        if not getattr(c, "player_id", None) or not _down(frame(0x06, 0x01, struct.pack(
                "<qBHH", c.player_id, direction(at, p) & 0xFF, x, y))):
            return False
        c._walk_target = (x, y)
        hit = lost = off = False
        while True:
            now = time.time()
            if over():
                return True
            if dead():
                return False
            seen = [q for t, q in list(c.walk_log) if t > t0]
            if c.door_at > t0:
                hit = True
                break
            if seen:
                t1, q = next((t, q) for t, q in reversed(list(c.walk_log)) if t > t0)
                if _off_line(q, at, p) > 60:             # người chơi tự bấm đi chỗ khác
                    off = True
                    break
                if math.dist(q, p) > 30:
                    v = math.dist(at, q) / (1.0 + t1 - t0)
                    if 120 <= v <= 700:
                        speed = c.walk_speed = v
            need = math.dist(at, p) / speed
            if now - t0 >= need + (0.35 if last else -0.05):
                break
            if not seen and now - t0 > 1.2:              # game chưa nhận (đang tải map, đang mở hộp thoại…)
                lost = True
                break
            sleep(0.03)
        if hit:                                          # chạm vùng: game đã dừng. Vào trận / sang map thì xong
            at = _toward(at, p, speed * max(0.0, c.door_at - t0))
            end = time.time() + 0.5
            while time.time() < end and not over() and not dead():
                sleep(0.03)
        elif lost:
            resent += 1
            if resent >= 4:
                if log:
                    log("⚠️ Game không nhận lệnh đi — đang đứng yên")
                return False
            sleep(0.5)
        elif off:
            quiet(0.8, 8.0)
            at, path = plan()
            path, k = _simplify(path)[1:], 0
        else:
            at, resent, k = p, 0, k + 1
    return True


def tap_ready():
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").ready())
    except Exception:
        return False


def _tap_at(fx, fy):
    """Chạm đúng điểm (nút nhỏ trong trận), không lệch ngẫu nhiên như ``_tap``."""
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").tapAt(float(fx), float(fy)))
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
