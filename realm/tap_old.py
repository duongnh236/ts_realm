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
from . import tap_place as PL
from .legend_luanhoi import chat_cmd

ROW_OF = {b"\x07\x01": "dianguc", b"\x08\x01": "thienduong", b"\x09\x01": "tamgioi", b"\x0a\x01": "thiengioi"}
SELF = {(0x14, 0x08), (0x14, 0x06), (0x0C, 0x01), (0x07, 0x01), (0x20, 0x02), (0x06, 0x01)}     # game tự gửi
UNIT = 1.8                                  # px màn hình cho 1 đơn vị map, đo trên ảnh lúc zoom thường 25/12
CLOSE_TO = 30                               # tới gần điểm cần tới chừng này (đơn vị map) là đủ


def free(x, y, ratio):
    """Điểm đất (x, y) (px màn cao 1080, tâm màn hình = 1200, 540) có chạm được không: không nằm dưới nút, khung chat của game."""
    return PL.bare(*PL.place(x, y, ratio, PL.GROUND), ratio)


class TapError(Exception):
    pass


class TapClient:
    """Kết nối thật + ``send`` bằng chạm. Đọc gì khác thì lấy thẳng từ kết nối thật."""

    def __init__(self, run):
        # _edge: tâm camera x nhỏ nhất, lớn nhất, y nhỏ nhất, lớn nhất của từng map (học dần); _wide = chưa biết gì về map
        self.__dict__.update(_run=run, _c=run.t.c, _path=[], _edge={}, _wide=(300 * run.ratio, 99999, 300, 99999),
                             tap_fighter=run.t.fighter)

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
            at = self.spot(here, pts[i])
            if at is None:
                if i + 1 < len(pts):                # thử điểm sau của đường
                    i += 1
                    continue
                r.why = "chỗ cần chạm nằm dưới khung chat của game, từ %s tới %s" % (tuple(map(int, here)), pts[i])
                return False
            cam = self.camera(here)
            if not r._tap(*at[0], 0.15, PL.GROUND):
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
                if time.time() - log[-1][0] > 0.6:  # đã dừng hẳn: so chỗ dừng với chỗ định tới
                    self.learn(cam, at[1], c.pos)
            else:
                if still == 2:
                    self._edge.pop(scene, None)
                still += 1
                if still >= 5:
                    r.why = "nhân vật đứng yên ở %s, không đi tới %s được" % (tuple(c.pos or ()), pts[i])
                    return False
        end = time.time() + 1.2                         # bước vào vùng rồi: đợi trận / hộp thoại
        while time.time() < end and not over():
            r.sleep(0.05)
        return True

    def camera(self, pos):
        """Tâm camera (toạ độ map) khi nhân vật đứng ở ``pos``: đi theo nhân vật, bị chặn ở mép map. Mép phải / dưới tuỳ cỡ
        map, bot không biết trước nên học từ chỗ nhân vật dừng (``learn``)."""
        lo_x, hi_x, lo_y, hi_y = self._edge.get(self._c.scene, self._wide)
        return max(lo_x, min(hi_x, pos[0])), max(lo_y, min(hi_y, pos[1] - 35))

    def learn(self, cam, want, got):
        """Chạm để tới ``want`` mà dừng ở ``got``: camera thật lệch đúng chừng đó so với ``cam`` đã tính."""
        e = [got[0] - want[0], got[1] - want[1]]
        if max(map(abs, e)) > 260:                  # xa quá: vướng tường hay bị chặn, không phải do mép map
            return
        edge = list(self._edge.get(self._c.scene, self._wide))
        for k in (0, 1):
            if abs(e[k]) > 20:
                edge[2 * k + (e[k] < 0)] = cam[k] + e[k]
        self._edge[self._c.scene] = edge

    def spot(self, here, to):
        """-> (điểm chạm trên màn 2400x1080, chỗ sẽ tới trên map): điểm bấm được gần ``to`` nhất; None = không có điểm nào
        đưa nhân vật lại gần hơn (đích nằm sau khung chat)."""
        cx, cy = self.camera(here)
        ok = lambda a, b: free(a, b, self._run.ratio)
        x, y = 1200 + (to[0] - cx) * UNIT, 540 + (to[1] - cy) * UNIT
        if ok(x, y):
            return (x, y), to
        best = min(((math.dist((cx + (a - 1200) / UNIT, cy + (b - 540) / UNIT), to), a, b)
                    for a in range(420, 1931, 30) for b in range(210, 871, 30) if ok(a, b)))
        if best[0] > math.dist(here, to) - 15:
            return None
        return best[1:], (cx + (best[1] - 1200) / UNIT, cy + (best[2] - 540) / UNIT)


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
