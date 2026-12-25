"""Đánh trận bằng Trợ năng: game 2.7 không cho chèn gói nên bot chạm lên màn hình như người bấm, game tự gửi C:32-01.

Bộ chọn lệnh (legend_smartai.Fighter) giữ nguyên: VpnClient.send(0x32, 0x01) đưa lệnh vào đây thay vì chèn gói. Hết bộ
lệnh của lượt thì ``run`` chạm theo đúng thứ tự game hỏi (FightField.NextControlMan): nhân vật trước, rồi võ tướng theo ô
cột * 5 + hàng. Mỗi đơn vị: [Tấn công] hoặc [Kỹ năng] -> (nhân vật: tab hệ) -> ô skill -> chạm đích. Xong 1 đơn vị phải
thấy game gửi C:32-01 của đúng ô đó (đọc qua VPN) mới chạm tiếp; không thấy thì huỷ chọn, bấm
lại (TRIES lần), vẫn không được thì thử đánh thường; lượt sau lại tự bấm từ đầu.

Vị trí nút: tap_layout.json trong bộ nhớ app, tỉ lệ 0..1 của màn hình, do người dùng chạm mẫu 1 lần (TapCalib.java, nút 📍
ở bot nổi). Chưa có file thì không chạm gì.
"""
from __future__ import annotations

import json
import os
import struct
import time

from .legend_smartai import ATTACK, skill, skill_name

LAYOUT = os.path.join(os.environ.get("HOME") or os.path.dirname(__file__), "tap_layout.json")
TRIES = 3                       # số lần bấm lại 1 lệnh game chưa nhận
SLOTS = 8                       # bảng skill của game: 8 ô / trang (UISkillPick)
NEED = ["attack", "skill", "slot1", "u0_0", "u3_4"]


def _chip(col, row):
    """Toạ độ ô trên sân (FightField.SetChipPos): cột cách (67, 35), hàng cách (-67, 33), 2 phe cách thêm (226, 117)."""
    side = col > 1
    return col * 67 - row * 67 + (226 if side else 0), col * 35 + row * 33 + (117 if side else 0)


def _cells(pts, w, h):
    """Từ 2 đơn vị đã chạm (tên "u<cột>_<hàng>") suy ra 20 ô: game phóng đều 2 chiều nên chỉ cần tỉ lệ + độ dời."""
    us = [(_chip(*map(int, k[1:].split("_"))), (v[0] * w, v[1] * h)) for k, v in pts.items() if k[0] == "u"]
    if len(us) < 2:
        return None
    (a, p), (b, q) = us[:2]
    dx, dy = b[0] - a[0], b[1] - a[1]
    s = ((q[0] - p[0]) * dx + (q[1] - p[1]) * dy) / float(dx * dx + dy * dy)
    if s <= 0:
        return None
    off = abs(p[0] + s * dx - q[0]) + abs(p[1] + s * dy - q[1])       # chạm lệch / nhầm con: 2 điểm không khớp sân
    if off > 60 * s:
        return None
    out = {}
    for c in range(4):
        for r in range(5):
            x, y = _chip(c, r)
            out["u%d_%d" % (c, r)] = [(p[0] + s * (x - a[0])) / w, (p[1] + s * (y - a[1])) / h]
    return out if all(0 < v < 1 for xy in out.values() for v in xy) else None


def calib_state():
    """Cho TapCalib.java: đang chờ lệnh không, số phím tắt / trang, 2 đơn vị cần chạm mẫu (xa nhau nhất, tên rõ)."""
    from . import vpn_tap as V
    t = V._TAP
    if t is None or t.fighter is None or not t.c.alive:
        return json.dumps({"ok": False, "error": "Bật VPN rồi vào game trước đã"}, ensure_ascii=False)
    f = t.fighter
    names = {}
    for u in list(f.units.values()):
        if u.alive:
            n = "nhân vật của fen" if u.main else "%s (%s)" % (V.unit_name(u), "phe mình" if u.ally else "địch")
            names.setdefault(n, []).append(u.pos)
    one = [(ps[0], n) for n, ps in names.items() if len(ps) == 1]       # trùng tên thì không biết con nào
    best = max(((a, b) for i, a in enumerate(one) for b in one[i + 1:]), default=None,
               key=lambda ab: sum((p - q) ** 2 for p, q in zip(_chip(*ab[0][0]), _chip(*ab[1][0]))))
    return json.dumps({"ok": True, "turn": bool(f.battle and t.turn_open), "hk": t.taps.per["hk"], "it": t.taps.per["it"],
                       "units": [["u%d_%d" % p, n] for p, n in best or ()], "done": layout() is not None},
                      ensure_ascii=False)


def calib_save(points, w, h):
    from . import vpn_tap as V
    pts, w, h = json.loads(str(points)), float(w), float(h)
    cells = _cells(pts, w, h)
    if cells is None:
        return json.dumps({"ok": False, "error": "2 con vừa chạm không khớp vị trí trên sân, làm lại 📍 giúp tui"},
                          ensure_ascii=False)
    lay = {k: v for k, v in pts.items() if k[0] != "u"}
    lay.update(cells)
    for name in ("hk", "it"):                          # 2 phím đã chỉ -> cả hàng (cách đều)
        a, ks = lay.get(name + "1"), [int(k[2:]) for k in lay if k.startswith(name)]
        n = max(ks) if ks else 0
        n2 = max(n, V._TAP.taps.per[name] if V._TAP is not None else 0)
        for i in range(2, n2 + 1 if a and n > 1 else 0):
            if i == n:
                continue
            z = lay["%s%d" % (name, n)]
            xy = [a[j] + (z[j] - a[j]) * (i - 1) / (n - 1.0) for j in (0, 1)]
            if all(0.01 < v < 0.99 for v in xy):           # phím khuất ngoài màn hình thì thôi
                lay["%s%d" % (name, i)] = xy
    miss = [k for k in NEED if k not in lay]
    if miss:
        return json.dumps({"ok": False, "error": "còn thiếu: " + ", ".join(miss)}, ensure_ascii=False)
    with open(LAYOUT, "w", encoding="utf-8") as f:
        json.dump(lay, f)
    if V._TAP is not None:
        V._TAP.taps.lay = None
    return json.dumps({"ok": True, "n": len(lay)}, ensure_ascii=False)


def layout():
    """{"attack": [x, y], "skill": …, "slot1".."slot8" (bắt buộc slot1), "el1".."el8" (không có 6), "u<cột>_<hàng>";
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
        from .legend_walk import _tap_at
        self.t = tap                    # vpn_tap.Tap
        self.press, self.front = press or _tap_at, front
        self.lay = lay
        self.orders = {}                # ô -> (ô đích, skill)
        self.keys = {"hk": [], "it": []}    # phím tắt của game: mã skill / mã đồ theo ô (S:40-01)
        self.per = {"hk": 0, "it": 0}   # số phím / trang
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
            self.per[name] = n if pages else 0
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
        k = "%s%d" % (name, ks.index(v) + 1) if v in ks and ks.index(v) < self.per[name] else ""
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
                if n >= 0 and "slot%d" % (n % SLOTS + 1) in self.lay and (not el or "el%d" % el in self.lay) and (not last or {"prev", "next"} <= set(self.lay)):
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
