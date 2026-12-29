"""🎪 Chạy logic event cũ (legend_events, legend_hell, legend_heaven) trong game 2.7 bằng cách bấm nút.

Logic cũ gọi ``client.send(...)``; game 2.7 không nhận gói của bot, nên ``TapClient`` đổi từng lệnh thành thao tác trên màn
hình và để game tự gửi gói:
  C:4d-03 (chọn hoạt động) -> bấm Vào ở đúng dòng bảng Hoạt động · C:02-02 (lệnh chat) -> bấm nút có lệnh đó trong hộp thoại
  đang mở · đi bộ -> kéo cần gạt từng đoạn theo đường đã ghi · C:14-08 (chạm vùng), C:0c-01, C:07-01 -> game tự gửi khi nhân
  vật bước vào vùng / sang map, bot không làm gì.
Lệnh nào chưa biết bấm thế nào thì dừng (``TapError``), không bấm đại.
"""
from __future__ import annotations

import math
import time

from . import legend_events as E
from . import tap_eye as EYE
from . import tap_place as PL
from .legend_luanhoi import chat_cmd

ROW_OF = {b"\x07\x01": "dianguc", b"\x08\x01": "thienduong", b"\x09\x01": "tamgioi", b"\x0a\x01": "thiengioi"}
SELF = {(0x14, 0x08), (0x14, 0x06), (0x0C, 0x01), (0x07, 0x01), (0x20, 0x02), (0x06, 0x01)}     # game tự gửi
UNIT = 1.8                                  # px màn hình cho 1 đơn vị map, đo trên ảnh lúc zoom thường 25/12
# (map, thân C:14-01) -> NPC phải chạm trúng mới vào trận. Tầng 18 Địa Ngục ải 2: 2 lần đi tay đứng ở (699, 369), (658, 383) rồi bấm
NPC_NEAR = {(60928, b"\x02\x00"): (678, 345)}
AIM, AIMS = (2333, 889), 6                  # nút ngắm ở mép phải (đổi mục tiêu), số lần bấm thử
CLOSE_TO = 25                               # tới gần điểm cần tới chừng này (đơn vị map) là đủ
STICK, REACH = (1480, 500), 320             # chỗ nhấn cần gạt (đất trống, ngoài khung chat) và quãng kéo, px trên máy đo
DEAD = 30 * 1.815 / REACH                   # phần đầu quãng kéo game chưa tính là gạt (minTouchMoveValue = 30 đơn vị giao diện)
SPEED = 223.0                               # đơn vị map / giây, trung vị đo từ các file VPN 25-26/12
LEG = 2.0                                   # giây đi nhiều nhất một lần kéo, rồi xem lại vị trí thật
SEARCH = ((60, 0), (120, 0), (180, 0), (240, 0), (150, 90), (60, 90), (60, -90), (150, -90), (0, 0))   # dò người canh cửa Tam Giới: (tới trước, sang bên)
GHOST, NO_GHOST = b"\x02\x00", "/สามภพ วิญญาณ 0"       # NPC Mượn anh hồn ở mọi cửa, lệnh nút "Không mang anh hồn"
GHOST_NEAR = {61211: (2484, 746), 61221: (2350, 737)}     # chỗ Dương đứng lúc nói chuyện NPC đó, cửa khác thì về chỗ vừa vào
DODGE = (0, 0, 40, -40, 80, -80)            # vướng tường thì lần sau gạt lệch bấy nhiêu độ


def _spirits(s):
    """Hộp thoại Mượn anh hồn."""
    return s.startswith("\x01M") and NO_GHOST in s


def free(x, y, ratio):
    """Điểm đất (x, y) (px màn cao 1080, tâm màn hình = 1200, 540) có chạm được không: không nằm dưới nút, khung chat của game."""
    return PL.bare(*PL.place(x, y, ratio, PL.GROUND), ratio)


class TapError(Exception):
    pass


class TapClient:
    """Kết nối thật + ``send`` bằng chạm. Đọc gì khác thì lấy thẳng từ kết nối thật."""

    def __init__(self, run):
        self.__dict__.update(_run=run, _c=run.t.c, _path=[], _since=0.0, tap_fighter=run.t.fighter)

    def __getattr__(self, k):
        return getattr(self.__dict__["_c"], k)

    def __setattr__(self, k, v):
        setattr(self._c, k, v)

    def send(self, op, sub, body=b""):
        r, body = self._run, bytes(body)
        if (op, sub) == (0x14, 0x08) and self._path:
            return self.search() if E.tg_gate(self._c.scene) else self.again()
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
        if (op, sub) == (0x14, 0x01):
            near = NPC_NEAR.get((self._c.scene, body))
            if near is None and self.tap_fighter.result == "lost" and self._path:
                return self.again()                 # vừa thua ở đây: bước vào vùng lại là đánh lại, khỏi chạm NPC
            if not self.talk(body) and near is not None:
                self.seek(near)
            return
        raise TapError("chưa biết bấm lệnh %02x-%02x" % (op, sub))

    def talk(self, npc):
        """Nói chuyện NPC đang đứng cạnh mà không cần biết NPC ở đâu trên màn hình: nút ngắm của game chọn lần lượt người / NPC
        trong tầm, NPC trước (client Lua TargetManager.ChangeTarget), hàng nút hiện ra thì bấm Nói. ``npc``: thân C:14-01 mong
        đợi. -> True = game đã gửi đúng NPC đó."""
        r, f, n0 = self._run, self.tap_fighter, self.tap_fighter.battles
        for _i in range(AIMS):
            if not r._ok() or f.battle or f.battles > n0:
                return f.battle or f.battles > n0
            if not r._tap(*AIM, 0.4, PL.CORNER):
                return False
            got = self.say_it()
            if got is not None:
                if got[:2] == npc[:2]:
                    return True
                r.say("nói nhầm NPC khác")
                return False
        r.say("bấm nút ngắm mà không thấy nút Nói")
        return False

    def say_it(self):
        """Hàng nút của NPC đang hiện thì bấm Nói. -> thân C:14-01 game gửi, None = không có nút Nói."""
        from .tap_daily import SAY
        from .tap_event import LD_SAY
        r = self._run
        got = r.see("noi_ld", "noi_npc", "noi_nguoi") or {}
        xy = LD_SAY if got.get("noi_ld") else SAY if got.get("noi_npc") and not got.get("noi_nguoi") else None
        t0 = time.time()
        if xy is None or not r._tap(*xy, 0.1):
            return None
        b = r.sent(0x14, 0x01, t0, 2.5)
        return bytes(b) if b is not None else None

    def seek(self, near):
        """NPC chỉ biết đứng quanh ``near``: chạm dần từ đó ra tới khi trúng (vào trận). Chạm hụt thì nhân vật bước tới chỗ
        vừa chạm nên mỗi lần tính lại theo chỗ đang đứng."""
        r, c, f, n0 = self._run, self._c, self.tap_fighter, self.tap_fighter.battles
        spots = sorted(((near[0] + 40 * i, near[1] + 35 * j) for i in range(-2, 3) for j in range(-2, 3)),
                       key=lambda p: math.dist(p, near))
        r.say("tìm chỗ chạm NPC")
        for sx, sy in spots:
            if not r._ok() or f.battle or f.battles > n0:
                return
            here = c.pos or near
            x = 1200 + (sx - max(300 * PL.shape(r.ratio), here[0])) * UNIT        # camera đi theo nhân vật, chặn ở mép trái / trên của map
            y = 540 + (sy - max(300, here[1] - 35)) * UNIT
            if not free(x, y, r.ratio):
                continue
            if not r._tap(x, y, 0.3, PL.GROUND):
                return
            end = time.time() + 1.5
            while time.time() < end and not f.battle and f.battles == n0:
                if self.say_it() is not None:               # trúng NPC thì mới hiện hàng nút, bấm Nói mới vào trận
                    end = time.time() + 4.0
                    while time.time() < end and not f.battle and f.battles == n0:
                        r.sleep(0.05)
                    break
                r.sleep(0.05)

    def again(self):
        """Đứng trong vùng rồi mà game không báo chạm (vừa thua xong, hoặc dừng hụt): lùi ra rồi bước vào lại."""
        r, f, t0, n0 = self._run, self.tap_fighter, time.time(), self.tap_fighter.battles
        end, pts = self._path[-1], self._path[:-1]
        back = next((p for p in reversed(pts) if math.dist(p, end) >= 110), None) or \
            max(pts, key=lambda p: math.dist(p, end), default=None)         # đường ngắn: lùi được bao nhiêu hay bấy nhiêu
        over = lambda: f.battle or f.battles > n0 or r.heard(t0, E.menu_buttons) is not None
        if back is not None and self.tap_walk([back], over, keep=False) and not over():
            self.tap_walk([end], over, keep=False)

    def search(self):
        """Tam Giới: đi hết đường đã ghi mà hộp thoại người canh cửa chưa mở -> vùng nằm xa hơn cuối đường. Đi thẳng tiếp theo
        hướng vừa đi, rồi dò 2 bên, tới khi hộp thoại mở. 29/12 cửa 3: đường chỉ dài 94 đơn vị nên ``again`` không có điểm nào để lùi
        và bot đứng im; cửa 4: người chơi còn đi quá cuối đường ~108 đơn vị mới gặp."""
        r, t0, scene, n0 = self._run, self._since, self._c.scene, self.tap_fighter.battles
        path, f = self._path, self.tap_fighter
        a, end = path[-2] if len(path) > 1 else self._c.pos or path[-1], path[-1]
        way = math.atan2(end[1] - a[1], end[0] - a[0])
        over = lambda: (self._c.scene != scene or f.battle or f.battles > n0
                        or r.heard(t0, lambda s: s.startswith("\x01M") and "สามภพ" in s and "người canh cửa" in s) is not None)
        r.say("chưa gặp người canh cửa, đi thêm về phía trước")
        for far, side in SEARCH:
            if not r._ok() or over():
                return
            p = (end[0] + math.cos(way) * far - math.sin(way) * side, end[1] + math.sin(way) * far + math.cos(way) * side)
            self.tap_walk([(max(20, int(p[0])), max(20, int(p[1])))], over, keep=False, turns=2)
        if not over() and r._ok():
            self.ghost(path, over)

    def ghost(self, path, over):
        """Đường vòng khi vùng của người canh cửa không nổ: NPC Mượn anh hồn (mã 2) đứng cạnh chỗ vừa vào cửa. 29/12 cửa 10 Dương đi hết map không gặp
        ai, nói chuyện NPC này rồi chọn "Không mang anh hồn" thì server gửi luôn hộp thoại Thách đấu. Bảng anh hồn của game chưa có ảnh nào nên tìm
        nút theo chữ, không thấy thì nhờ người chơi. Đang mang anh hồn thì không bấm (bấm là bỏ anh hồn đó)."""
        r, t0 = self._run, time.time()
        r.say("không gặp người canh cửa, quay lại nói chuyện NPC Mượn anh hồn")
        self.tap_walk([GHOST_NEAR.get(self._c.scene, path[0])], over, keep=False)
        if over() or not self.talk(GHOST):
            if not over():
                r.say("không nói chuyện được với NPC Mượn anh hồn, đang ở %s" % (self._c.pos,))
            return
        r._until(lambda: r.heard(t0, _spirits), 4.0)
        text = r.heard(t0, _spirits)
        held = next((c for lab, c in E.menu_buttons(text)[1] if lab.startswith("✓")), "") if text else ""
        if held == NO_GHOST:
            r.sleep(0.8)                                    # đợi bảng vẽ xong
            for _k in range(2):
                r.fresh()
                at = r.spot(("Không mang", "~Không mang"), 1200, 540, None, (900, 480)) if EYE.ready() else None
                if at and r._ok() and r.press(*at) and r._until(over, 3.0):
                    return
        if not over() and r._ok():
            r.say("👉 fen chọn anh hồn (hoặc Không mang anh hồn) trong bảng đang mở giúp, bot đánh tiếp")
            r._until(over, 180.0)

    def tap_walk(self, pts, warped=None, stop=None, keep=True, turns=len(DODGE)):
        """Đi theo đường ``pts`` tới điểm cuối bằng cần gạt. -> False = bị dừng hoặc nhân vật không chịu đi.

        Cần gạt: nhấn giữ một chỗ đất trống rồi kéo thì nhân vật đi thẳng theo hướng kéo tới khi nhả (client Lua
        UIJoystick), nên không cần chỗ muốn tới có nằm dưới khung chat hay không, cũng không cần biết camera đang ở đâu.
        Lúc kéo, C:06-01 báo đúng chỗ đang đứng (chạm đất thì báo trước ~1 giây)."""
        r, c = self._run, self._c
        pts = [tuple(p) for p in pts]
        if keep:
            self.__dict__.update(_path=pts, _since=time.time())
        scene, over = c.scene, lambda: c.scene != scene or bool(warped and warped())
        here = c.pos or pts[0]
        i = min(range(len(pts)), key=lambda j: math.dist(here, pts[j]))
        still = 0
        while i < len(pts):
            if over():
                return True
            if not r._ok() or stop and stop():
                return False
            far = math.dist(here, pts[i])
            if far <= CLOSE_TO:
                i += 1
                continue
            secs = min(far / SPEED, LEG)
            t0, turn = time.time(), DODGE[still % len(DODGE)]
            way = math.atan2(pts[i][1] - here[1], pts[i][0] - here[0]) + math.radians(turn)
            if not self.push(way, secs):
                r.why = r.why or "không kéo được cần gạt"
                return False
            up = t0 + secs / (1 - DEAD)                     # lúc nhả
            end = up + 0.6                                  # nhả rồi game gửi thêm 1 bước cuối ở nhịp 0,4 giây kế tiếp
            while time.time() < end:
                if over():
                    return True
                if not r._ok() or stop and stop():
                    return False
                at = c.walk_log[-1][0] if c.walk_log else 0
                if at > up:
                    break
                r.sleep(0.05)
            now, at = c.pos or here, c.walk_log[-1][0] if c.walk_log else 0
            if t0 < at < up:                                # không có bước cuối: tính nốt đoạn từ bước gần nhất tới lúc nhả
                more = SPEED * min(up - at, 0.42)
                now = (now[0] + math.cos(way) * more, now[1] + math.sin(way) * more)
            here = now
            if far - math.dist(now, pts[i]) >= 8:
                still = 0
                continue
            still += 1
            if still > turns:
                r.why = "nhân vật đứng yên ở %s, không đi tới %s được" % (tuple(map(int, now)), pts[i])
                if keep:
                    r.say(r.why)
                return False
        end = time.time() + 1.2                         # bước vào vùng rồi: đợi trận / hộp thoại
        while time.time() < end and not over():
            r.sleep(0.05)
        return True

    def push(self, angle, secs):
        """Kéo cần gạt theo ``angle`` (radian, y hướng xuống) sao cho nhân vật đi chừng ``secs`` giây."""
        ratio = self._run.ratio
        x, y = PL.place(*STICK, ratio)
        far = REACH * PL.grow(ratio) / PL.H
        return self._run.drag(x, y, x + math.cos(angle) * far / ratio, y + math.sin(angle) * far, int(1000 * secs / (1 - DEAD)))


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
