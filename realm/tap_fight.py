"""Đánh trận bằng Trợ năng: game 2.7 không cho chèn gói nên bot chạm lên màn hình như người bấm, game tự gửi C:32-01.

Bộ chọn lệnh (legend_smartai.Fighter) giữ nguyên: VpnClient.send(0x32, 0x01) đưa lệnh vào đây thay vì chèn gói. Hết bộ
lệnh của lượt thì ``run`` chạm theo đúng thứ tự game hỏi (FightField.NextControlMan): nhân vật trước, rồi võ tướng theo ô
cột * 5 + hàng. Mỗi đơn vị: [Tấn công] hoặc [Kỹ năng] -> (nhân vật: tab hệ) -> ô skill -> chạm đích. Xong 1 đơn vị phải
thấy game gửi C:32-01 của đúng ô đó (đọc qua VPN) mới chạm tiếp. Không thấy thì tự chạm lại (TRIES lần): lần 2 chạm lại
đích, lần 3 làm lại từ đầu bằng đánh thường. Vẫn không được thì bỏ lượt này, lượt sau thử lại như thường.
Skill ngoài trang đầu: chạm nút "next" (qua trang) đủ số lần rồi chạm ô.

Vị trí nút: tap_layout.json, tỉ lệ 0..1 của màn hình (đo từ ảnh chụp). Chưa có file thì không chạm gì.
"""
from __future__ import annotations

import json
import os
import struct
import time

from .legend_smartai import ATTACK, skill, skill_name

LAYOUT = os.path.join(os.path.dirname(__file__), "tap_layout.json")
SLOTS = 8                       # bảng skill của game: 8 ô / trang (UISkillPick)
TRIES = 3                       # số lần chạm cho 1 đơn vị trước khi bỏ lượt
NEED = ["attack", "skill"] + ["slot%d" % i for i in range(1, SLOTS + 1)]


def layout():
    """{"attack": [x, y], "skill": …, "slot1".."slot8", "el1".."el8" (không có 6), "next" (nút qua trang
    skill, có thể thiếu), "u<cột>_<hàng>"} hoặc None."""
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
        self.shift = {}                 # (đơn vị, hệ) -> lệch ô skill đo được (game có skill bot không biết)

    def add(self, body):
        self.orders[tuple(body[0:2])] = (tuple(body[2:4]), struct.unpack_from("<H", body, 4)[0])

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

    def _steps(self, u, tgt, sid):
        """-> (danh sách điểm chạm trước khi chọn đích, khoá lệch, ô, danh sách) — không tới được skill thì đánh thường."""
        if sid != ATTACK:
            el, sks = self._list(u, sid)
            key = ("nv" if u.main else u.npc, el)
            if sid in sks:
                n = sks.index(sid) + self.shift.get(key, 0)
                page = n // SLOTS
                if n >= 0 and (not page or "next" in self.lay) and (not el or "el%d" % el in self.lay):
                    return (["skill"] + (["el%d" % el] if el else []) + ["next"] * page
                            + ["slot%d" % (n % SLOTS + 1)]), key, n, sks
            self._say("👆 không biết ô của %s trên bảng skill: đánh thường" % skill_name(sid))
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

    def _touch(self, tid, names, last, done):
        """Chạm lần lượt; lệnh đã tới server (``done``) thì ngưng ngay để không chạm nhầm sang đơn vị kế."""
        for name in names:
            if done():
                return True
            if not self._ok(tid) or not self.press(*self.lay[name]):
                return False
            if name != last and self._wait(tid, 0.45, done) is False:
                return False
        return True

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
            steps, key, n, sks = self._steps(u, tpos, sid)
            done = lambda: pos in self.t.acted
            for k in range(TRIES):
                if k == 1:                       # hay gặp nhất: cú chạm đích bị hụt
                    names = [tgt]
                elif k:                          # làm lại từ đầu, chắc ăn: đánh thường
                    names, key = ["attack", tgt], None
                else:
                    names = steps + [tgt]
                if not self._touch(tid, names, tgt, done):
                    return False
                if self._wait(tid, 2.5 if k == 0 else 1.5, done):
                    break
                if not self._ok(tid):
                    return False
                if k + 1 < TRIES:
                    self._say("👆 game chưa nhận lệnh ô %s: chạm lại lần %d" % (pos, k + 2))
            else:
                self._say("👆 chạm %d lần mà game chưa nhận lệnh ô %s: bỏ lượt này, lượt sau thử lại" % (TRIES, pos))
                return False
            got = self.t.cmds.get(pos, (None, None))[1]
            if key and got != sid and got in sks:
                self.shift[key] = n - sks.index(got)
                self._say("👆 chạm trúng %s thay vì %s: đã chỉnh lại ô cho lượt sau" % (skill_name(got), skill_name(sid)))
        return True
