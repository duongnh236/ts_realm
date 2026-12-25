"""🎪 Chạy logic event cũ (legend_events, legend_hell, legend_heaven) trong game 2.7 bằng cách bấm nút.

Logic cũ gọi ``client.send(...)``; game 2.7 không nhận gói của bot, nên ``TapClient`` đổi từng lệnh thành thao tác trên màn
hình và để game tự gửi gói:
  C:4d-03 (chọn hoạt động) -> bấm Vào ở đúng dòng bảng Hoạt động · C:02-02 (lệnh chat) -> bấm nút có lệnh đó trong hộp thoại
  đang mở · đi bộ -> chạm đất từng đoạn theo đường đã ghi · C:14-08 (chạm vùng), C:0c-01, C:07-01 -> game tự gửi khi nhân
  vật bước vào vùng / sang map, bot không làm gì.
Lệnh nào chưa biết bấm thế nào thì dừng (``TapError``), không bấm đại.
"""
from __future__ import annotations

import math
import time

from . import legend_events as E
from .legend_luanhoi import chat_cmd

ROW_OF = {b"\x07\x01": "dianguc", b"\x08\x01": "thienduong", b"\x09\x01": "tamgioi", b"\x0a\x01": "thiengioi"}
SELF = {(0x14, 0x08), (0x14, 0x06), (0x0C, 0x01), (0x07, 0x01), (0x20, 0x02), (0x06, 0x01)}     # game tự gửi
BOX = (420, 1930, 210, 870)                 # vùng chạm đất được: ngoài khoảng này là nút của game
CLOSE_TO = 30                               # tới gần điểm cần tới chừng này (đơn vị map) là đủ


class TapError(Exception):
    pass


class TapClient:
    """Kết nối thật + ``send`` bằng chạm. Đọc gì khác thì lấy thẳng từ kết nối thật."""

    def __init__(self, run):
        self.__dict__.update(_run=run, _c=run.t.c, _path=[], tap_fighter=run.t.fighter)

    def __getattr__(self, k):
        return getattr(self.__dict__["_c"], k)

    def __setattr__(self, k, v):
        setattr(self._c, k, v)

    def send(self, op, sub, body=b""):
        r, body = self._run, bytes(body)
        if (op, sub) == (0x14, 0x08) and self._path:
            return self.again()
        if (op, sub) in SELF:
            return
        if (op, sub) == (0x4D, 0x03) and body in ROW_OF:
            xy = r.find_row(ROW_OF[body])
            if xy is None and not r.row_missing:
                raise TapError(r.why or "không mở được bảng Hoạt động")
            if xy is None or xy == "tắt":
                r.shut((2002, 66), "hoatdong")
                r.closed = True
                raise TapError("hôm nay chưa mở")
            b = r.press_send(xy, "hoatdong", op, sub)
            if b is None or bytes(b[:2]) != body:
                raise TapError(r.why or "bấm nhầm dòng trong bảng Hoạt động")
            return
        if (op, sub) == (0x02, 0x02):
            for _at, s in reversed(r.msgs):         # hộp thoại mới nhất có nút mang lệnh này
                mb = E.menu_buttons(s)
                if mb:
                    cmd = next((c for _lab, c in mb[1] if chat_cmd(c) == body), None)
                    if cmd is None:
                        break
                    r.sleep(0.6)
                    if not r.click(s, cmd):
                        raise TapError(r.why)
                    return
            raise TapError("không có hộp thoại nào mang nút cần bấm")
        if (op, sub) == (0x14, 0x01) and self.tap_fighter.result == "lost" and self._path:
            return self.again()                     # vừa thua ở đây: bước vào vùng lại là đánh lại, khỏi chạm NPC
        if (op, sub) == (0x14, 0x01):
            r.say("chưa biết chỗ chạm NPC này, đợi xem game có tự mở hộp thoại không")
            return
        raise TapError("chưa biết bấm lệnh %02x-%02x" % (op, sub))

    def again(self):
        """Đứng trong vùng rồi mà game không báo chạm (vừa thua xong, hoặc dừng hụt): lùi ra rồi bước vào lại."""
        r, f, t0, n0 = self._run, self.tap_fighter, time.time(), self.tap_fighter.battles
        end, pts = self._path[-1], self._path[:-1]
        back = next((p for p in reversed(pts) if math.dist(p, end) >= 110), None)
        over = lambda: f.battle or f.battles > n0 or r.heard(t0, E.menu_buttons) is not None
        if back is not None and self.tap_walk([back], over, keep=False) and not over():
            self.tap_walk([end], over, keep=False)

    def tap_walk(self, pts, warped=None, stop=None, keep=True):
        """Đi theo đường ``pts`` tới điểm cuối bằng cách chạm đất. -> False = bị dừng hoặc nhân vật không chịu đi."""
        r, c = self._run, self._c
        pts = [tuple(p) for p in pts]
        if keep:
            self.__dict__["_path"] = pts
        scene, over = c.scene, lambda: bool(warped and warped())
        here = c.pos or pts[0]
        i = min(range(len(pts)), key=lambda j: math.dist(here, pts[j]))
        still = 0
        while i < len(pts):
            if over() or c.scene != scene:
                return True
            if not r._ok() or stop and stop():
                return False
            here = c.pos or here
            if math.dist(here, pts[i]) <= CLOSE_TO:
                i += 1
                continue
            t0 = time.time()
            x, y = self.spot(here, pts[i])
            if not r._tap(x, y, 0.15):
                return False
            moved = False
            while time.time() - t0 < 8:                 # đi tới khi game thôi gửi bước đi
                if over() or c.scene != scene:
                    return True
                if not r._ok() or stop and stop():
                    return False
                log = c.walk_log
                if log and log[-1][0] > t0:
                    moved = True
                    if time.time() - log[-1][0] > 0.7 or math.dist(c.pos, pts[i]) <= CLOSE_TO:
                        break
                elif time.time() - t0 > 1.5:            # game không nhận cú chạm
                    break
                r.sleep(0.05)
            if moved and math.dist(c.pos, pts[i]) < math.dist(here, pts[i]) - 8:
                still = 0
            else:
                still += 1
                if still >= 5:
                    r.why = "nhân vật đứng yên ở %s, không đi tới %s được" % (tuple(c.pos or ()), pts[i])
                    return False
        end = time.time() + 1.2                         # bước vào vùng rồi: đợi trận / hộp thoại
        while time.time() < end and not over():
            r.sleep(0.05)
        return True

    def spot(self, here, to):
        """Điểm chạm trên màn (2400x1080) để đi từ ``here`` về phía ``to``; xa quá thì chạm ở mép vùng chạm được."""
        fx, fy = self._run.feet(self._c.scene, here)
        dx, dy = (to[0] - here[0]) * self._run.unit, (to[1] - here[1]) * self._run.unit
        k = 1.0
        for d, a, lo, hi in ((dx, fx, BOX[0], BOX[1]), (dy, fy, BOX[2], BOX[3])):
            if a + d > hi:
                k = min(k, max(0.0, (hi - a) / d))
            elif a + d < lo:
                k = min(k, max(0.0, (lo - a) / d))
        return fx + dx * k, fy + dy * k


def run(daily, mode, path=""):
    """Chạy event ``mode`` bằng logic cũ. -> True = xong hoặc bỏ qua, False = lỗi (``daily.why``)."""
    from . import boss_api
    if mode == "dianguc":
        from . import legend_hell as M
    elif mode == "thienduong":
        from . import legend_heaven as M
    else:
        M = E
    st, title = {}, boss_api._title(mode)
    most = daily.opts.get("max_losses", 3)
    daily.closed, daily.inside = False, True
    kw = {"path": path} if mode == "thiengioi" else {}
    try:
        getattr(M, boss_api.EVENTS[mode][2])(
            TapClient(daily), max_losses=most, log=daily.say, state=st, sleep=daily.sleep,
            should_stop=lambda: daily.stop or not daily.t.c.alive, **kw)
    finally:
        daily.inside, daily.began = False, time.time()
    s = str(st.get("state") or "")
    if s.startswith("XONG"):
        daily.done.append("%s: %s" % (title, s[4:].strip(" —")))
        return True
    rows = st.get("stages") or {}
    if rows and all(r.get("done") for r in rows.values()):      # xong hết, chỉ không bấm được Về thành
        daily.done.append("%s: qua đủ" % title)
        daily.say("%s qua đủ rồi, bot chưa biết nút về thành: fen tự bấm Về thành trong game" % title)
        return True
    if daily.closed:
        daily.skip.append("%s: hôm nay chưa mở" % title)
        return True
    if "đã thua" in s:
        daily.skip.append("%s: %s" % (title, s))
        return True
    daily.why = s or "không rõ"
    return False
