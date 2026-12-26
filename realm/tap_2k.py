"""🗼 2K bằng Trợ năng (game 2.7): vào tháp rồi leo theo đúng tuyến đường và thứ tự trận của tower2k.Climb; đang đứng trong
tháp thì leo tiếp từ đó.

Vào tháp: S.Kiện -> dòng Nhị Kiều (tap_event.find_blank: dòng duy nhất không có icon quà, thứ 4 và Chủ nhật 08:00-23:00) -> Vào
(C:4d-03 ``01 00``) -> sảnh 12921 -> cổng -> điểm tập trung 12922. Mời đội chưa biết đường bấm: bot chờ người chơi mời tay.
Đi bộ = kéo cần gạt (tap_old.TapClient.tap_walk); bước vào vùng quái / cổng thì game tự báo server. Trang thoại thường: chạm
khung thoại 1 lần, game tự gửi C:14-06 (client Lua UICheck, chạm chỗ nào cũng qua trang). Mấy tầng lên bằng cách nói chuyện với
NPC (12934, 12939, 12949, 12954): bấm nút ngắm rồi nút Nói (TapClient.talk); không được thì chờ người chơi làm."""
from __future__ import annotations

import math
import time

from . import tower2k as tk
from .legend_tower2k import LegendTower
from .tap_old import TapClient, TapError

ACTIVITY = b"\x01\x00"          # mã hoạt động Nhị Kiều trong C:4d-03
TALK = (1300, 1000)             # khung thoại ở đáy màn hình; chỉ chạm khi server vừa gửi trang thoại
TALK_PAGE = 1                   # kiểu trang S:14-01..06: 1 = nói, chạm để qua; 3 vào trận, 5 chờ cả đội, 6 hỏi
CHOOSE, UP = (974, 936), b"\x1e"   # dòng đầu khi bảng có 2 lựa chọn; mã 30 của C:14-09 = dòng đầu = lên tầng
NPC_WAIT = 600                  # giây chờ người chơi chạm NPC


def way(steps, path, pos):
    """Đường đi thật tới cuối ``path``: các điểm của tầng nối lại từ điểm gần chỗ đang đứng nhất, tới hoặc lùi. Đánh lại từ đầu
    tầng thì đi ngược đường cũ, không cắt ngang tường."""
    pts, end = [], None
    for s in steps:
        p = [tuple(q) for q in s.get("path") or ()]
        pts += p
        if end is None and p and p[-len(path):] == path:
            end = len(pts) - 1
    if end is None or not pos:
        return path
    at = min(range(len(pts)), key=lambda i: (math.dist(pts[i], pos), abs(end - i)))
    return pts[at:end + 1] if at <= end else pts[end:at + 1][::-1]


class TapTower(LegendTower):
    """LegendTower mà mọi lệnh là cú bấm trên màn hình."""

    def __init__(self, daily):
        self.run = daily
        super().__init__(TapClient(daily), label=getattr(daily.t.c, "char_name", None) or "VPN", log=daily.say)
        self._n0 = self.fighter.battles
        self._pressed = 0.0
        self._asked = set()                     # tầng đã thử NPC mà chưa lên được

    @property
    def pos(self):
        return self.lc.pos

    @pos.setter
    def pos(self, _v):                          # chỗ đứng thật do game báo (C:06-01)
        pass

    def _met(self):
        return self.fighter.battle or self.fighter.battles > self._n0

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
            self._talk()
            self.run.sleep(0.1)
        return bool(cond())

    def _wait_combat_clear(self, idle=3.0, cap=300.0):
        """Đợi hết trận rồi hết thoại sau trận."""
        f = self.fighter
        self._wait(lambda: not f.battle and time.time() - (f.ended_at or 0) >= min(idle, 1.5) and not self._tk_dialog_open, cap)
        return not f.battle

    def _adv_dialog_until_idle(self, min_n=3, gap=0.4, idle=1.5, max_wait=25.0):
        self._wait(lambda: not self._tk_dialog_open, max_wait)
        return 0

    def tap_walk(self, path, stop):
        path = [tuple(p) for p in path]
        self._wait_combat_clear()
        self._n0, self._from = self.fighter.battles, self.current_map
        if not path:
            return True
        steps = next((f["steps"] for f in tk.climb_floors() if f["scene"] == self.current_map), ())
        ok = self.lc.tap_walk(way(steps, path, self.pos), lambda: self._met() or self._tk_dialog_open, stop.is_set)
        if not ok and self.run.why and self.run._ok():
            self.log("2K: " + self.run.why)
            self.run.why = ""
        return ok

    def _touch(self, idx, cond):
        """Bước vào vùng rồi mà chưa thấy gì: lùi ra bước vào lại."""
        if self._wait(lambda: cond() or self._tk_dialog_open, 1.0):
            return
        self.lc.send(0x14, 0x08, int(idx).to_bytes(2, "little"))

    def fight_one(self, idx, stop, heal=None, lost_check=None):
        f = self.fighter
        self._touch(idx, self._met)
        if not self._wait(self._met, 20.0 if self._tk_dialog_open else 4.0):
            return None
        self._wait_combat_clear(cap=900.0)
        if not self.running or stop.is_set() or f.battle:
            return None
        res = f.result or "won"
        if lost_check is not None and lost_check():
            res = "lost"
        self.log("2K: trận idx %d %s" % (idx, "thắng" if res == "won" else "THUA"))
        return res

    def _gate(self, x, y, idx, expected_map, timeout, presses_gap=0.7):
        gone = lambda: self.current_map != self._from
        self._touch(idx, gone)
        return self._wait(gone, timeout) and expected_map in (None, self.current_map)

    def ask(self, npc, secs=25.0):
        """Nói chuyện NPC đang đứng cạnh, bấm qua các trang tới bảng lựa chọn hoặc sang map. -> False = không mở được thoại."""
        here = self.current_map
        self._wait_combat_clear()
        self._gate_choice_pending = False
        return self.lc.talk(int(npc).to_bytes(2, "little")) and \
            self._wait(lambda: self._gate_choice_pending or self.current_map != here, secs)

    def tap_npc(self, npc, to, stop):
        """NPC lên tầng: bot tự nói chuyện và chọn dòng đầu (mã 30) khi bảng có đúng 2 lựa chọn (hình "chon"); không được thì đợi
        người chơi làm."""
        here = self.current_map
        if self.ask(npc) and self.current_map == here:
            self.run.sleep(1.0)
            if (self.run.see("chon") or {}).get("chon"):
                b = self.run.press_send(CHOOSE, "chon", 0x14, 0x09)
                if b is not None and b[:1] != UP:
                    self.log("2K: chọn dòng đầu mà game gửi mã %d" % b[0])
                self._wait(lambda: self.current_map != here, 25.0)
        self.run.why = ""
        if self.current_map != here:
            return self.current_map == to
        if stop.is_set() or not self.running:
            return False
        if here not in self._asked:                 # có thể còn sót trận nên NPC chưa cho lên: Climb đi lại tầng 1 vòng đã
            self._asked.add(here)
            return False
        self.log("👉 Fen chạm NPC trong game và chọn lên tầng giúp, qua tầng là bot leo tiếp")
        here = self.current_map
        end = time.time() + NPC_WAIT
        while time.time() < end and self.running and not stop.is_set():     # người chơi đang bấm: bot không chạm gì
            if self.current_map != here:
                return self.current_map == to
            time.sleep(0.3)
        return False

    def finish_last_floor(self, steps, beaten):
        npc = next((s for s in steps if s["act"] == "npc"), None)
        opened = False
        if npc is not None:
            self.tap_walk(npc["path"], self._stop_ev())
            opened = self.ask(npc["npc"])
            self.run.why = ""
        self.log("👉 Xong boss tầng cuối: " + ("bảng lựa chọn đang mở, fen chọn dòng gọi Nam / Bắc Đẩu Tinh Quân nhận quà" if opened
                 else "fen chạm boss trong game để gọi Nam / Bắc Đẩu Tinh Quân nhận quà"))
        return True


def enter(t, daily, stop):
    """Đưa nhân vật tới điểm tập trung 12922; đang ở tầng nào của tháp thì ở nguyên. -> True, None = hôm nay chưa mở, False."""
    if t.current_map in [f["scene"] for f in tk.climb_floors()]:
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
    gate = tk.route()[0]["steps"][0]
    for _i in range(2):
        t.tap_walk(gate["path"], stop)
        if t.current_map != tk.ENTRY_MAP or t._gate(*gate["path"][-1], gate["idx"], tk.START_MAP, 60.0):
            break
    if t.current_map == tk.START_MAP:
        return True
    daily.why = daily.why or "không qua được cổng vào tháp 2K"
    return False


def gather(t, daily, stop):
    """Bấm Tập trung (có tên người cần mời): chờ người chơi mời tay đủ đội hoặc bấm Chạy luôn."""
    o = daily.opts
    want, go, st = o.get("want") or 0, o.get("go"), o["status"]
    if not want or go is None or t.current_map != tk.START_MAP:
        return
    daily.say("👉 Tới điểm tập trung 2K: fen mời %d người vào đội bằng tay, đủ đội là bot leo, hoặc bấm Chạy luôn" % want)
    st.update(phase="gather", state="Chờ fen mời đội")
    while not stop.is_set() and not go.is_set() and not (o.get("auto") and len(t.party_members) > want):
        st["party_size"] = len(t.party_members) or 1
        daily.sleep(0.5)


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
        inside = t.current_map not in (tk.START_MAP, tk.ENTRY_MAP) and t.current_map in tk.tower_scenes()
        got = enter(t, daily, stop)
        if not got:
            if got is None:
                daily.why = ""
                st.update(phase="stopped", state="2K hôm nay chưa mở")
                daily.skip.append("2K chưa mở (thứ 4 và Chủ nhật, 08:00 tới 23:00)")
            else:
                st.update(phase="stopped", state="Không vào được tháp 2K: " + daily.why)
            return got is None
        gather(t, daily, stop)
        st.update(phase="run", state="Bắt đầu leo", resume=inside)
        done, why = tk.Climb(t, stop, max_fails=o.get("max_fails") or tk.MAX_FAILS, status=st, say=daily.say).run()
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
