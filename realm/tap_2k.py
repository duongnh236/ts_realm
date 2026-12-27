"""🗼 2K bằng Trợ năng (game 2.7): vào tháp rồi leo theo đúng đường Dương tự đi hết 34 tầng ngày 27/12 (tap_2k_route.json).
Đang đứng trong tháp thì leo tiếp từ đó.

Vào tháp: S.Kiện -> dòng Nhị Kiều (tap_event.find_blank: dòng duy nhất không có icon quà, thứ 4 và Chủ nhật 08:00-23:00) -> Vào
(C:4d-03 ``01 00``) -> sảnh 12921 -> cổng -> điểm tập trung 12922. Mời đội: tap_party.

Leo: đi bộ = kéo cần gạt (tap_old.TapClient.tap_walk). Bước vào vùng quái / cổng thì game tự gửi C:14-08 ``u16 vùng``; mọi thứ
tính theo số vùng đó chứ không theo chỗ bot định tới, nên lỡ chạm vùng khác giữa đường cũng không đếm lệch. Vùng đã đánh rồi chỉ
trả S:14-08, không có trang thoại. Client không báo lại cùng một vùng trong 6 giây sau khi sự kiện hết (EventManager.bumpTimeGap),
và phải ra hẳn ngoài rồi bước vào lại.

Trang thoại thường: chạm khung thoại 1 lần, game tự gửi C:14-06 (client Lua UICheck, chạm chỗ nào cũng qua trang). NPC lên tầng
(12934, 12939, 12949, 12954): nói lần đầu chỉ kể chuyện, lần 2 mới ra bảng chọn (trang kiểu 6), dòng đầu = mã 30 = lên tầng."""
from __future__ import annotations

import json
import math
import os
import time

from . import tower2k as tk
from .legend_tower2k import LegendTower
from .tap_old import AIM, TapClient, TapError
from . import tap_place as PL

ACTIVITY = b"\x01\x00"          # mã hoạt động Nhị Kiều trong C:4d-03
TALK = (1300, 1000)             # khung thoại ở đáy màn hình; chỉ chạm khi server vừa gửi trang thoại
TALK_PAGE, ASK_PAGE = 1, 6      # kiểu trang S:14-01..06: 1 = nói, chạm để qua; 0 tự qua; 3 vào trận, 5 chờ cả đội, 6 hỏi
CHOOSE, UP = (974, 936), b"\x1e"   # dòng đầu khi bảng có 1 hoặc 2 lựa chọn; mã 30 của C:14-09 = dòng đầu = lên tầng
NPC_WAIT = 600                  # giây chờ người chơi chạm NPC
AGAIN = 6.5                     # giây phải đợi mới chạm lại được cùng một vùng
BACK = 150                      # lùi ra bấy nhiêu đơn vị map là khỏi vùng
AIMS = 8                        # số lần bấm nút ngắm để tìm NPC (cả đội cũng nằm trong danh sách ngắm)
ROUNDS = 3                      # số lần đi lại cả tầng khi cổng / NPC chưa cho lên
TOP = 12959
_ROUTE = {}


def route():
    """{map: {"in": chỗ đứng lúc vào, "st": [bước]}}. Bước: ["z", vùng, đường, chỗ chạm, chỗ bước kế] = điểm có trận, "t" = vùng
    chỉ có thoại, ["g", vùng, đường, chỗ chạm, map tới] = cổng, ["n", npc, đường, map tới]."""
    if not _ROUTE:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "tap_2k_route.json")) as f:
            _ROUTE.update({int(k): v for k, v in json.load(f).items()})
    return _ROUTE


def goal(step):
    """Điểm phải đi tới của một bước: nằm hẳn trong vùng, không dừng ở mép."""
    path = step[2]
    if step[0] == "n":
        return tuple(path[-1])
    hit = tuple(step[3])
    if step[0] == "g":                          # cổng: đi tiếp cùng hướng thêm 1 đoạn cho chắc
        a = path[-1]
        d = math.dist(a, hit) or 1.0
        return tuple(hit[i] + (hit[i] - a[i]) * 40 / d for i in (0, 1))
    far = math.dist(hit, step[4])               # bước kế có thể đã ra khỏi vùng (đi sau trận): lấy tối đa 60 đơn vị về phía đó
    return tuple(hit[i] + (step[4][i] - hit[i]) * min(1.0, 60 / far) for i in (0, 1)) if far else hit


def line(steps):
    """-> (đường gấp khúc của cả tầng, chỉ số điểm cuối của từng bước trên đường đó)."""
    pts, ends = [], []
    for s in steps:
        for p in list(s[2]) + [goal(s)]:
            if not pts or tuple(p) != pts[-1]:
                pts.append(tuple(p))
        ends.append(len(pts) - 1)
    return pts, ends


def way(pts, end, pos):
    """Đường từ ``pos`` tới ``pts[end]`` men theo đường của tầng, đi tới hoặc đi lùi; không cắt ngang tường."""
    if not pos:
        return pts[:end + 1]
    best = None
    for i in range(max(1, len(pts) - 1)):
        a, b = pts[i], pts[min(i + 1, len(pts) - 1)]
        n = math.dist(a, b) ** 2
        k = max(0.0, min(1.0, ((pos[0] - a[0]) * (b[0] - a[0]) + (pos[1] - a[1]) * (b[1] - a[1])) / n)) if n else 0.0
        q = (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)
        d = (round(math.dist(q, pos) / 25), abs(i + k - end))       # gần như nhau thì lấy đoạn sát đích hơn
        if best is None or d < best[0]:
            best = (d, i + k, q)
    at, q = best[1:]
    rest = pts[math.floor(at) + 1:end + 1] if at <= end else pts[end:math.ceil(at)][::-1]
    return [q if math.dist(q, pos) > 25 else tuple(pos)] + rest


class TapTower(LegendTower):
    """LegendTower mà mọi lệnh là cú bấm trên màn hình."""

    def __init__(self, daily):
        self.run = daily
        super().__init__(TapClient(daily), label=getattr(daily.t.c, "char_name", None) or "VPN", log=daily.say)
        self.booked = self.fighter.battles      # số trận đã ghi kết quả
        self._pressed = self.closed_at = 0.0
        for ent, name in list(getattr(daily.t.c, "seen_names", {}).items()):    # người đã xuất hiện từ trước khi bấm chạy
            self._realm_names.setdefault(ent, name)
            self.entity_names.setdefault(ent, set()).add(name)
        self.pages = 0                          # số trang thoại đã nhận
        self.zone, self.touches = None, 0       # vùng game vừa báo chạm: (giờ, số vùng); tổng số lần chạm

    @property
    def pos(self):
        return self.lc.pos

    @pos.setter
    def pos(self, _v):                          # chỗ đứng thật do game báo (C:06-01)
        pass

    def _dialog(self, sub, b, pkt):
        super()._dialog(sub, b, pkt)
        if 0x01 <= sub <= 0x06:
            self.pages += 1
            self._gate_choice_pending = len(b) >= 5 and b[4] == ASK_PAGE
        elif sub in (0x07, 0x08):
            self.closed_at, self._gate_choice_pending = time.time(), False

    def note(self):
        """Ghi nhận các vùng game vừa báo chạm."""
        for at, op, sub, b in list(self.run.taps.out):
            if (op, sub) == (0x14, 0x08) and len(b) >= 2 and (self.zone is None or at > self.zone[0]):
                self.zone = (at, int.from_bytes(b[:2], "little"))
                self.touches += 1

    def busy(self):
        """Đang có trận / thoại, hoặc có trận chưa ghi kết quả."""
        self.note()
        return self.fighter.battle or self.fighter.battles > self.booked or self._tk_dialog_open

    def _talk(self):
        """Đang có trang thoại chờ chạm thì chạm qua, mỗi trang 1 lần; 5 giây còn nguyên trang đó thì chạm lại."""
        if self._tk_dialog_open and self._tk_page_type == TALK_PAGE and not self.fighter.battle \
                and time.time() - self._tk_page_at > 0.8 and (self._pressed < self._tk_page_at or time.time() - self._pressed > 5):
            self._pressed = time.time()
            self.run._tap(*TALK, wait=0.2)

    def _wait(self, cond, secs):
        end = time.time() + secs
        while time.time() < end and not cond():
            if not self.run._ok():
                return False
            self.note()
            self._talk()
            self.run.sleep(0.1)
        return bool(cond())

    def settle(self):
        """Đợi hết trận và hết thoại (tự chạm qua trang); dừng khi hiện bảng chọn. -> False = bị dừng."""
        f = self.fighter
        while self.run._ok():
            self.note()
            now = time.time()
            if f.battle:
                self.run.sleep(0.2)
                continue
            if self._tk_dialog_open:
                if self._gate_choice_pending:
                    return True
                if now - max(self._tk_page_at, f.ended_at or 0) > 45:       # lỡ mất gói kết thúc
                    self._tk_dialog_open = False
                self._talk()
            elif now - (f.ended_at or 0) >= 1.5 and now - self.closed_at >= 0.6:
                return True
            self.run.sleep(0.1)
        return False


class Climb:
    """Leo từ map đang đứng tới hết tháp. ``st`` là dict app đọc mỗi giây (như tower2k.Climb)."""

    def __init__(self, t, daily, stop, st, max_fails):
        self.t, self.daily, self.stop, self.st, self.max_fails = t, daily, stop, st, max_fails
        self.why = ""

    def ok(self):
        return not self.stop.is_set() and self.daily._ok()

    def go(self, pts, end, idx=None):
        """Đi men theo đường tầng tới ``pts[end]``; vào trận, gặp thoại, chạm vùng ``idx`` hoặc sang map thì thôi."""
        t, n, here = self.t, self.t.touches, self.t.current_map
        hit = lambda: t.busy() or t.current_map != here or (t.touches > n and t.zone[1] == idx)
        ok = t.lc.tap_walk(way(pts, end, t.pos), hit, self.stop.is_set)
        if not ok and self.ok() and self.daily.why:
            self.t.log("2K: " + self.daily.why)
        if self.ok():
            self.daily.why = ""
        return hit()

    def touch(self, pts, end, idx):
        """Bước vào vùng ``idx``. -> True = game đã báo chạm một vùng nào đó, có trận / thoại, hoặc đã sang map."""
        t, here = self.t, self.t.current_map
        last = t.zone if t.zone and t.zone[1] == idx else None
        if last is not None and t.pos and math.dist(t.pos, pts[end]) < BACK:       # đang đứng sẵn trong vùng: ra ngoài, đợi, vào lại
            away = next((p for p in reversed(pts[:end]) if math.dist(p, pts[end]) >= BACK), pts[0])
            t.lc.tap_walk([away], lambda: t.busy() or t.current_map != here, self.stop.is_set)
            t._wait(t.busy, max(0.0, max(last[0], t.closed_at) + AGAIN - time.time()))
            if t.busy() or not self.ok():
                return self.ok()
        if self.go(pts, end, idx):
            return True
        x, y = pts[end]
        for far in (50, 95):                    # tới chỗ rồi mà game không báo: dò quanh đó
            for k in range(8):
                if not self.ok():
                    return False
                spot = (x + far * math.cos(k * math.pi / 4), y + far * math.sin(k * math.pi / 4))
                n = t.touches
                hit = lambda: t.busy() or t.current_map != here or (t.touches > n and t.zone[1] == idx)
                t.lc.tap_walk([spot], hit, self.stop.is_set)
                self.daily.why = "" if self.ok() else self.daily.why
                if hit():
                    return True
        return False

    def book(self, idx, done):
        """Ghi kết quả các trận vừa xong vào đúng vùng game đã báo. -> False = thua quá số lần."""
        t, f = self.t, self.t.fighter
        while t.booked < f.battles:
            t.booked += 1
            z = t.zone[1] if t.zone else idx
            if t.booked == f.battles and f.result == "lost":
                done.discard(z)
                self.fails[z] = self.fails.get(z, 0) + 1
                self.st.update(fails=self.fails[z], state="Thua, thử lại %d/%d" % (self.fails[z], self.max_fails))
                t.log("2K: %s thua trận điểm %s, lần %d/%d" % (tk.floor_label(t.current_map), z, self.fails[z], self.max_fails))
                if self.fails[z] >= self.max_fails:
                    self.why = "thua %d lần ở %s, đứng tại chỗ" % (self.fails[z], tk.floor_label(t.current_map))
                    return False
            else:
                done.add(z)
                self.won += 1
                self.st.update(won=self.won, fails=0)
                t.log("2K: thắng điểm %s (%d/%d)" % (z, self.won, self.st.get("fights") or 0))
        return True

    def floor(self, scene, resume):
        """Đi hết một map. -> True = đã sang map khác, False = ``self.why``."""
        t, steps = self.t, route()[scene]["st"]
        pts, ends = line(steps)
        fights, t0 = sum(1 for s in steps if s[0] == "z"), time.time()
        n, total = tk.floor_no(scene)
        done, rounds, miss = set(), 0, {}
        self.won, self.fails = 0, {}
        self.st.update(phase="run", scene=scene, floor_no=n, floors=total, name=tk.scene_name(scene), label=tk.floor_label(scene),
                       fights=fights, won=0, fails=0, max_fails=self.max_fails, state="Đang leo")
        t.log("2K: %s, %d trận" % (tk.floor_label(scene), fights))
        if resume and t.pos:                    # đứng giữa tầng: coi như các điểm phía sau lưng đã đánh, cổng không cho lên mới quay lại
            left = way(pts, len(pts) - 1, t.pos)
            done |= {s[1] for s, e in zip(steps, ends) if s[0] in "zt" and pts[e] not in left}
        while self.ok():
            if not t.settle():
                break
            if not self.book(None, done):
                return False
            if t.current_map != scene:
                h = self.st.setdefault("history", [])
                h.append({"scene": scene, "label": tk.floor_label(scene), "fights": self.won, "secs": int(time.time() - t0)})
                del h[:-40]
                return True
            i = next(i for i, s in enumerate(steps) if s[0] in "gn" or s[1] not in done)
            kind, idx = steps[i][:2]
            if kind == "n":
                self.st["state"] = "Nói chuyện NPC lên tầng"
                self.go(pts, ends[i])
                if t.busy() or self.speak(idx, scene, rounds >= 1):
                    continue
            else:
                self.st["state"] = "Đi ra cổng" if kind == "g" else "Đi tới trận %d/%d" % (min(self.won + 1, fights), fights)
                hit = self.touch(pts, ends[i], idx)
                if not self.ok():
                    break
                if hit and kind == "g":
                    if not t.busy() and t.zone and t.zone[1] == idx:
                        t._wait(lambda: t.busy() or t.current_map != scene, 6.0)
                    if t.busy() or t.current_map != scene or t.zone and t.zone[1] != idx:
                        if t.busy() and t.zone and t.zone[1] == idx:        # cổng có thoại: đợi qua hết rồi mới biết có sang map không
                            t.settle()
                            t._wait(lambda: t.current_map != scene or t.fighter.battle, 6.0)
                            if t.current_map == scene and t.fighter.battles == t.booked:
                                hit = False
                        if hit:
                            continue
                elif hit:
                    z = t.zone[1] if t.zone else idx
                    t._wait(t.busy, 2.5)                    # vùng đã đánh thì game báo chạm mà không có gì
                    if not t.settle() or not self.book(idx, done):
                        break
                    if self.fails.get(z, 0) == 0 or z in done:
                        done.add(z)
                    continue
                else:
                    miss[idx] = miss.get(idx, 0) + 1
                    if miss[idx] < 2:
                        continue
                    t.log("2K: không chạm được điểm %s, đi tiếp" % idx)
                    done.add(idx)
                    continue
            rounds += 1                         # cổng / NPC chưa cho lên: còn sót trận ở đâu đó
            if rounds >= ROUNDS:
                self.why = "không lên được tầng ở %s, đứng tại chỗ" % tk.floor_label(scene)
                return False
            t.log("2K: %s chưa cho lên, đi lại các điểm lần %d" % (tk.floor_label(scene), rounds))
            done.clear()
            miss.clear()
        self.why = self.why or self.daily.why or ("đã bấm dừng" if self.stop.is_set() else "mất kết nối")
        return False

    def speak(self, npc, scene, last):
        """Nói chuyện tới khi sang map; nhầm NPC khác đứng cạnh thì nói cho xong rồi ngắm tiếp. ``last``: không được thì nhờ người
        chơi. -> True = đã sang map."""
        t, d = self.t, self.daily
        said = 0
        for _i in range(AIMS + 4):
            if not self.ok() or t.current_map != scene or t.fighter.battle:
                return True
            got = t.lc.say_it()                 # hàng nút của NPC đang hiện sẵn thì khỏi ngắm lại
            if got is None:
                if not d._tap(*AIM, 0.4, PL.CORNER):
                    return False
                continue
            t._wait(lambda: t._tk_dialog_open or t.current_map != scene, 3.0)
            if not t.settle():
                return False
            if t._gate_choice_pending and t.current_map == scene:
                self.choose(scene)
            elif t.current_map == scene:
                t._wait(lambda: t.current_map != scene, 1.5)
            if t.current_map != scene:
                return True
            if int.from_bytes(got[:2], "little") == npc:
                said += 1
                if said >= 3:
                    break
            else:                               # NPC khác: lần sau ngắm sang mục tiêu kế
                d._tap(*AIM, 0.4, PL.CORNER)
        if not last:
            return False
        t.log("👉 Fen chạm NPC trong game và chọn lên tầng giúp, qua tầng là bot leo tiếp")
        self.st["state"] = "Chờ fen chạm NPC"
        end = time.time() + NPC_WAIT
        while time.time() < end and self.ok() and t.current_map == scene:      # người chơi đang bấm: bot không chạm gì
            d.sleep(0.3)
        return t.current_map != scene

    def choose(self, scene):
        """Bảng chọn của NPC lên tầng: bấm dòng đầu."""
        t, d = self.t, self.daily
        d.sleep(1.0)
        name = next((n for n, yes in (d.see("chon", "chon1") or {}).items() if yes), None)
        if name is None:
            t.log("2K: bảng chọn khác hình đã biết, bot không bấm")
            t._wait(lambda: t.current_map != scene, 30.0)       # cho người chơi chọn
            t._gate_choice_pending = t._tk_dialog_open = False
            return
        b = d.press_send(CHOOSE, name, 0x14, 0x09)
        if b is not None and b[:1] != UP:
            t.log("2K: chọn dòng đầu mà game gửi mã %d" % b[0])
        t._gate_choice_pending = False
        t._wait(lambda: t.current_map != scene, 20.0)

    def start(self):
        """-> (xong?, lý do)."""
        t, resume = self.t, True
        t.booked = t.fighter.battles - bool(t.fighter.battle)
        while self.ok():
            scene = t.current_map
            if scene not in route():
                self.why = "đang ở map %s, không phải tầng 2K" % scene
                break
            if not self.floor(scene, resume):
                break
            resume = False
            if scene == TOP and t.current_map == tk.ENTRY_MAP:
                self.st.update(phase="done", why="xong", state="✅ Xong 2K, đã về sảnh")
                t.log("2K: XONG, đã về sảnh")
                return True, "xong"
            if t.current_map == tk.ENTRY_MAP:
                self.why = "bị đưa ra khỏi tháp"
                break
            self.daily.sleep(2.0)               # đợi game vẽ map
        self.why = self.why or self.daily.why or "đã dừng"
        self.st.update(phase="stopped", why=self.why, state="Dừng: " + self.why)
        return False, self.why


def enter(t, daily, stop):
    """Đưa nhân vật tới điểm tập trung 12922; đang ở tầng nào của tháp thì ở nguyên. -> True, None = hôm nay chưa mở, False."""
    if t.current_map in route() and t.current_map != tk.ENTRY_MAP:
        return True
    if t.current_map != tk.ENTRY_MAP:
        row = daily.find_blank()
        if row is None:
            if daily.row_missing and daily._ok():
                daily.shut((2002, 66), "hoatdong")
                return None
            return False
        b = daily.press_send(row, "hoatdong", 0x4D, 0x03)
        if b is None or bytes(b[:2]) != ACTIVITY:
            daily.why = daily.why if b is None else "bấm nhầm dòng trong bảng Hoạt động"
            return False
        if not t._wait(lambda: t.current_map == tk.ENTRY_MAP, 25.0):
            daily.why = daily.why or "server không đưa tới sảnh 2K"
            return False
        daily.sleep(2.5)                        # đợi game vẽ map
    c = Climb(t, daily, stop, {}, 1)
    if c.floor(tk.ENTRY_MAP, False) and t.current_map == tk.START_MAP:
        return True
    daily.why = daily.why or "không qua được cổng vào tháp 2K"
    return False


def gather(t, daily, stop):
    """Bấm Tập trung (có tên người cần mời): mời đủ đội rồi leo, hoặc bấm Chạy luôn. -> False = ``daily.why``."""
    from . import tap_party as TP
    o = daily.opts
    names, go = o.get("names") or [], o.get("go")
    if not names or go is None or t.current_map != tk.START_MAP:
        return True
    full = TP.gather(daily, t, names, go, stop, o["status"], auto=bool(o.get("auto")))
    return full or go.is_set()


def climb(daily):
    """Mục "2k" của Daily.plan. -> True = xong, False = ``daily.why``."""
    import threading
    o, stop = daily.opts, threading.Event()
    st = o.get("status") if o.get("status") is not None else {}
    o["status"], daily.why = st, ""
    daily.inside, t = True, TapTower(daily)
    watch = threading.Thread(target=lambda: _watch(daily, stop), daemon=True, name="tap-2k")
    watch.start()
    try:
        st.update(phase="run", state="Vào tháp")
        got = enter(t, daily, stop)
        if not got:
            if got is None:
                daily.why = ""
                st.update(phase="stopped", state="2K hôm nay chưa mở")
                daily.skip.append("2K chưa mở (thứ 4 và Chủ nhật, 08:00 tới 23:00)")
            else:
                st.update(phase="stopped", state="Không vào được tháp 2K: " + daily.why)
            return got is None
        if gather(t, daily, stop):
            st.update(phase="run", state="Bắt đầu leo")
            done, why = Climb(t, daily, stop, st, o.get("max_fails") or tk.MAX_FAILS).start()
        else:
            done, why = False, daily.why or "đã dừng"
    except TapError as e:
        done, why = False, str(e)
    finally:
        stop.set()
        t.detach()
        daily.inside, daily.began = False, time.time()
    if done:
        daily.done.append("leo xong 2K")
        return True
    why = daily.why or why
    st.update(phase="stopped", state="Dừng: " + why)
    if daily.stop or not daily._ok():
        daily.why = why
        return False
    daily.skip.append("2K: " + why)             # thua đủ số lần, kẹt: đứng tại chỗ, đừng tự leo lại
    return True


def _watch(daily, stop):
    """Bấm Dừng hoặc rớt mạng thì dừng Climb."""
    while not stop.is_set():
        if daily.stop or not daily.t.c.alive:
            stop.set()
        time.sleep(0.2)
