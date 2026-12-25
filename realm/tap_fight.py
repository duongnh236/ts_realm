"""Đánh trận bằng Trợ năng: game 2.7 không cho chèn gói nên bot chạm lên màn hình như người bấm, game tự gửi C:32-01.

Bộ chọn lệnh (legend_smartai.Fighter) giữ nguyên: VpnClient.send(0x32, 0x01) đưa lệnh vào đây thay vì chèn gói. Hết bộ
lệnh của lượt thì ``run`` chạm theo đúng thứ tự game hỏi (FightField.NextControlMan): nhân vật trước, rồi võ tướng theo ô
cột * 5 + hàng. Mỗi đơn vị: [Tấn công] hoặc [Kỹ năng] -> (nhân vật: tab hệ) -> ô skill -> chạm đích. Xong 1 đơn vị phải
thấy game gửi C:32-01 của đúng ô đó (đọc qua VPN) mới chạm tiếp; không thấy thì huỷ chọn, bấm
lại (TRIES lần), vẫn không được thì thử đánh thường; lượt sau lại tự bấm từ đầu.

Vị trí nút: tap_layout.json, tỉ lệ 0..1 của màn hình (đo từ ảnh chụp). Chưa có file thì không chạm gì.
"""
from __future__ import annotations

import json
import os
import struct
import time

from .legend_smartai import ATTACK, skill, skill_name

LAYOUT = os.path.join(os.path.dirname(__file__), "tap_layout.json")
TRIES = 3                       # số lần bấm lại 1 lệnh game chưa nhận
SLOTS = 8                       # bảng skill của game: 8 ô / trang (UISkillPick)
NEED = ["attack", "skill"] + ["slot%d" % i for i in range(1, SLOTS + 1)]


def layout():
    """{"attack": [x, y], "skill": …, "slot1".."slot8", "el1".."el8" (không có 6), "u<cột>_<hàng>";
    không bắt buộc: "cancel" (huỷ chọn đích), "prev" / "next" (lật trang skill),
    "hk1".. (hàng phím tắt skill), "it1".. (hàng phím tắt đồ)} hoặc None."""
    try:
        with open(LAYOUT, encoding="utf-8") as f:
            d = json.load(f)
        return d if all(k in d for k in NEED) else None
    except (OSError, ValueError):
        return None


def game_front():
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").gameFront())
    except Exception:
        return False


def ready():
    from .legend_walk import tap_ready
    return tap_ready() and layout() is not None


class TapTurn:
    def __init__(self, tap, press=None, front=game_front, lay=None):
        from .legend_walk import _tap
        self.t = tap                    # vpn_tap.Tap
        self.press, self.front = press or _tap, front
        self.lay = lay
        self.orders = {}                # ô -> (ô đích, skill)
        self.keys = {"hk": [], "it": []}    # phím tắt của game: mã skill / mã đồ theo ô (S:40-01)
        self.page = 0                   # trang bảng skill game đang nhớ (UISkillPick.nowPage, chung nhân vật + võ tướng)
        self.shift = {}                 # (đơn vị, hệ) -> lệch ô skill đo được (game có skill bot không biết)

    def add(self, body, item=False):
        """Lệnh của bộ chọn lệnh. Dùng đồ: skill = ("item", mã đồ)."""
        v = struct.unpack_from("<H", body, 4)[0]
        self.orders[tuple(body[0:2])] = (tuple(body[2:4]), ("item", v) if item else v)

    def on_keys(self, b):
        """S:40-01: 2 khối (skill, đồ), mỗi khối [số trang][số phím] + mã u16. Chỉ trang 1 hiện sẵn trên màn hình."""
        o = 0
        for name in ("hk", "it"):
            if o + 2 > len(b):
                return
            pages, n = b[o], b[o + 1]
            o += 2
            if o + 2 * pages * n > len(b):
                return
            if pages * n:
                self.keys[name] = list(struct.unpack_from("<%dH" % n, b, o))
            o += 2 * pages * n

    def on_key_edit(self, b):
        """C:40-02 người chơi đổi phím tắt: loại (1 skill, 2 đồ), trang, phím, mã."""
        ks = self.keys.get({1: "hk", 2: "it"}.get(b[0] if b else 0))
        if ks is not None and len(b) >= 5 and b[1] == 1 and 1 <= b[2] <= len(ks):
            ks[b[2] - 1] = struct.unpack_from("<H", b, 3)[0]

    def _hot(self, name, v):
        ks = self.keys[name]
        k = "%s%d" % (name, ks.index(v) + 1) if v in ks else ""
        return k if k in self.lay else None

    # ---- ô skill trên bảng của game
    def _list(self, u, sid):
        """(tab hệ | 0, danh sách skill theo thứ tự ô). Nhân vật: từng hệ, mã tăng dần; võ tướng: thứ tự của game."""
        f = self.t.fighter
        if u.main:
            el = (skill(sid) or {}).get("el", 0)
            return el, sorted(s for s, lv in f.my_skills.items() if lv and (skill(s) or {}).get("el") == el)
        from .legend_smartai import pet_skills
        sks = list(pet_skills(u.npc, f.pets.get(u.npc)))
        return 0, sks + [k for k in f.extras_of(u) if k not in sks]

    def _steps(self, u, sid, later=False):
        """-> (danh sách điểm chạm trước khi chọn đích, khoá lệch, ô, danh sách) — không tới được skill thì đánh thường."""
        if isinstance(sid, tuple):
            k = self._hot("it", sid[1])
            if k:
                return [k], None, 0, []
            self._say("👆 đồ %d chưa có ở phím tắt trong game: đánh thường" % sid[1])
        elif sid != ATTACK:
            k = self._hot("hk", sid) if u.main else None
            if k:
                return [k], None, 0, []
            el, sks = self._list(u, sid)
            key = ("nv" if u.main else u.npc, el)
            if sid in sks:
                n = sks.index(sid) + self.shift.get(key, 0)
                if not u.main and self.page:         # bảng skill đang ở trang sau, võ tướng không có nút lật: dùng phím tắt
                    if n >= 0 and "hk%d" % (n + 1) in self.lay and n < 5:
                        return ["hk%d" % (n + 1)], key, n, sks
                    self._say("👆 bảng skill của game đang ở trang sau: %s đánh thường" % u.npc)
                    return ["attack"], None, 0, []
                last = (max(len(sks) - 1, n)) // SLOTS       # trang cuối; game nhớ trang đang mở: lùi về trang 1 rồi lật
                if n >= SLOTS and later and "hk1" not in self.lay:
                    self._say("👆 %s ở trang sau: kéo skill này ra phím tắt trong game để bot dùng được" % skill_name(sid))
                    return ["attack"], None, 0, []
                if n >= 0 and (not el or "el%d" % el in self.lay) and (not last or {"prev", "next"} <= set(self.lay)):
                    return (["skill"] + (["el%d" % el] if el else []) + ["prev"] * last + ["next"] * (n // SLOTS)
                            + ["slot%d" % (n % SLOTS + 1)]), key, n, sks
            self._say("👆 không tìm thấy ô của %s: đánh thường" % skill_name(sid))
        return ["attack"], None, 0, []

    def _say(self, m):
        self.t._line(m)

    def _ok(self, tid):
        from . import vpn_tap as V
        return (V.AUTO["on"] and self.t.c.alive and self.t.turn_open and tid == self.t.turn_id
                and self.t.fighter.battle and self.front())

    def _wait(self, tid, secs, done=lambda: False):
        end = time.time() + secs
        while time.time() < end:
            if done():
                return True
            if not self._ok(tid):
                return False
            time.sleep(0.05)
        return done() or None

    def _press_all(self, tid, pos, names):
        """Chạm lần lượt ``names`` rồi đợi game gửi lệnh của ô ``pos``. Lệnh tới muộn của lần bấm trước cũng tính."""
        for name in names:
            if pos in self.t.acted:
                return True
            if not self._ok(tid) or not self.press(*self.lay[name]):
                return False
            if name != names[-1] and self._wait(tid, 0.45, lambda: pos in self.t.acted):
                return True
        return bool(self._wait(tid, 2.0, lambda: pos in self.t.acted))

    def run(self, tid):
        """Chạm hết lệnh của lượt ``tid``. False = dừng giữa chừng."""
        orders, self.orders = self.orders, {}
        self.lay = self.lay or layout()
        if not self.lay or not orders:
            return False
        if not self.front():
            self._say("👆 game không ở phía trước màn hình: bot không chạm")
            return False
        units = self.t.fighter.units
        for pos in sorted(orders, key=lambda p: (not (units.get(p) and units[p].main), p[0] * 5 + p[1])):
            u, (tpos, sid) = units.get(pos), orders[pos]
            if u is None or pos in self.t.acted:
                continue
            tgt = "u%d_%d" % tpos
            if tgt not in self.lay:
                self._say("👆 chưa có vị trí ô %s trên màn hình" % (tpos,))
                return False
            steps, key, n, sks = self._steps(
                u, sid, any(p != pos and s != ATTACK and p not in self.t.acted for p, (_t, s) in orders.items()))
            done = False
            for k in range(TRIES + 1):
                if k == TRIES:                       # hết lượt thử skill: đánh thường để khỏi mất lượt
                    if steps == ["attack"]:
                        break
                    steps, key = ["attack"], None
                if k:
                    self._say("👆 game chưa nhận lệnh ô %s: bấm lại lần %d" % (pos, k))
                done = self._press_all(tid, pos, (["cancel"] if k and "cancel" in self.lay else []) + steps + [tgt])
                if u.main and any(x.startswith("slot") for x in steps):
                    self.page = steps.count("next")
                if done or not self._ok(tid):
                    break
            if not done:
                if self.t.turn_open and tid == self.t.turn_id:
                    self._say("👆 bấm %d lần game vẫn chưa nhận: lượt sau bot tự bấm lại" % (TRIES + 1))
                return False
            got = self.t.cmds.get(pos, (None, None))[1]
            if key and got != sid and got in sks:
                self.shift[key] = n - sks.index(got)
                self._say("👆 chạm trúng %s thay vì %s: đã chỉnh lại ô cho lượt sau" % (skill_name(got), skill_name(sid)))
        return True
