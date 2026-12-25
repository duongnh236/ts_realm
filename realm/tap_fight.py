"""Đánh trận bằng Trợ năng: game 2.7 không cho chèn gói nên bot chạm lên màn hình như người bấm, game tự gửi C:32-01.

Bộ chọn lệnh (legend_smartai.Fighter) giữ nguyên: VpnClient.send(0x32, 0x01) đưa lệnh vào đây thay vì chèn gói. Hết bộ
lệnh của lượt thì ``run`` chạm theo đúng thứ tự game hỏi (FightField.NextControlMan): nhân vật trước, rồi võ tướng theo ô
cột * 5 + hàng. Mỗi đơn vị: [Đánh] hoặc 1 phím tắt skill / đồ -> chạm đích. Hàng phím tắt skill đổi theo đơn vị đang ra
lệnh (Hotkey.UpdateRoleSkill): nhân vật = phím người chơi tự gán, võ tướng = skill của nó. Không mở bảng Đặc Kỹ
(trang của bảng dùng chung cho mọi đơn vị, dễ lạc). Skill không có trên phím thì bộ chọn lệnh không được chọn (``reach``).

Xong 1 đơn vị phải thấy game gửi lệnh của đúng ô đó (đọc qua VPN) mới chạm tiếp. Ra sai skill thì xếp lại hàng phím đoán của
con đó; sai 3 lần liền thì riêng con đó đánh thường tới khi bật lại AUTO, cả đội vẫn đánh tiếp. Vị trí nút tính sẵn (``layout``), đo từ màn hình thật 2400x1080 ngày 25/12.
"""
from __future__ import annotations

import struct
import time

from .legend_smartai import ATTACK, npc_info, skill, skill_name

GAP = 0.6                       # giây giữa 2 cú chạm: game kịp đổi màn
FAST = 0.45                     # nhịp nhanh nhất từng thấy game vẫn nhận (đo 25/12), dùng tới khi có cú chạm hụt hay ra sai skill thì đổi sang GAP
DELAY = 0.6                     # đợi đầu lượt (thay 1,2 giây của AUTO chèn gói): game hiện xong hàng nút
FIRST = 6                       # lượt đầu trận game còn diễn ra quân, 5-9 giây mới nhận chạm: bấm lại từng này lần
SMOOTH, MAX_SLOW = 6, 3         # chậm lại rồi mà trơn tru từng này lệnh thì nhanh lại; phải chậm quá 3 lần thì chậm luôn
MAX_WRONG = 3                   # 1 đơn vị ra sai skill liền từng này lần thì chỉ đánh thường
NPC_KEYS = 10                   # số phím 1 hàng (game 2.7: võ tướng cũng 10 phím, ảnh 25/12)


def _chip(col, row):
    """Toạ độ ô trên sân (FightField.SetChipPos): cột cách (67, 35), hàng cách (-67, 33), 2 phe cách thêm (226, 117)."""
    side = col > 1
    return col * 67 - row * 67 + (226 if side else 0), col * 35 + row * 33 + (117 if side else 0)


def layout(ratio=2400 / 1080.0):
    """Vị trí (tỉ lệ 0..1) theo rộng / cao màn hình. Giao diện game phóng theo chiều cao: sân neo giữa, nút neo phải."""
    def right(d, y):            # d = khoảng cách tới mép phải, tính bằng chiều cao màn hình
        return [1 - d / ratio, y]

    def mid(d, y):
        return [0.5 + d / ratio, y]

    out = {"attack": right(0.18, 0.931), "cancel": mid(0.0867, 0.532)}
    for i in range(10):
        out["hk%d" % (i + 1)] = right(1.0511 - 0.1009 * i, 0.057)
        if i < 8:
            out["it%d" % (i + 1)] = right(0.7489 - 0.1009 * i, 0.167)
    for c in range(4):
        for r in range(5):
            x, y = _chip(c, r)
            out["u%d_%d" % (c, r)] = mid(-0.1133 + 0.001674 * x, 0.2302 + 0.001674 * y)
    return out


def _java(name):
    from java import jclass
    return getattr(jclass("com.fen.tsrealm.TapService"), name)()


def screen_layout():
    try:
        return layout(float(_java("ratio")))
    except Exception:
        return layout()


def game_front():
    try:
        return bool(_java("gameFront"))
    except Exception:
        return False


def front_name():
    """Tên gói app Android báo đang ở phía trước (để xem nhật ký biết vì sao bot không chạm)."""
    try:
        return str(_java("frontPkg")) or "chưa rõ"
    except Exception:
        return "chưa rõ"


def ready():
    from .legend_walk import tap_ready
    return tap_ready()


class TapTurn:
    def __init__(self, tap, press=None, front=game_front, lay=None):
        from .legend_walk import _tap_at
        self.t = tap                    # vpn_tap.Tap
        self.press, self.front = press or _tap_at, front
        self.lay = lay
        self.orders = {}                # ô -> (ô đích, skill)
        self.keys = {"hk": [], "it": []}    # phím tắt của game: mã skill / mã đồ theo ô (S:40-01)
        self.per = {"hk": 0, "it": 0}   # số phím / trang
        self.wrong = {}                 # mã võ tướng (0 = nhân vật) -> số lần ra sai skill liên tiếp
        self.gap = FAST
        self.slowed = self.smooth = 0   # số lần phải chậm lại, số lệnh trơn tru từ lần đó
        self.told = False
        self.no_pick = set()            # đơn vị đã báo skill chọn không có trên phím
        self.out = []                   # (giờ, op, sub, thân) các gói game vừa gửi
        self.edits = []                 # các lần game đổi phím tắt: (loại, trang, phím, mã) (tap_setup đợi ở đây)
        self.npc_keys = {}              # mã võ tướng -> 10 mã skill phím riêng (S:40-03, game 2.7)
        self.fixed = {}                 # mã võ tướng -> hàng phím đã xếp lại theo skill game thật sự gửi

    def on_npc_keys(self, b):
        """S:40-03 phím skill riêng của võ tướng: [mã võ tướng u16][số trang][số phím] + mã skill u16 (pcap 25/12)."""
        o = 0
        while o + 4 <= len(b):
            npc, pages, n = struct.unpack_from("<HBB", b, o)
            o += 4
            if not pages * n or o + 2 * pages * n > len(b):
                return
            self.npc_keys[npc] = list(struct.unpack_from("<%dH" % n, b, o))
            o += 2 * pages * n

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
        if len(b) >= 5:
            self.edits.append((b[0], b[1], b[2], struct.unpack_from("<H", b, 3)[0]))
        ks = self.keys.get({1: "hk", 2: "it"}.get(b[0] if b else 0))
        if ks is not None and len(b) >= 5 and b[1] == 1 and 1 <= b[2] <= len(ks):
            ks[b[2] - 1] = struct.unpack_from("<H", b, 3)[0]

    def _hot(self, name, v):
        ks = self.keys[name]
        k = "%s%d" % (name, ks.index(v) + 1) if v in ks and ks.index(v) < self.per[name] else ""
        return k if k in self.lay else None

    # ---- skill nào nằm trên phím
    def _npc_keys(self, u):
        """Skill trên từng phím của võ tướng: server gửi (S:40-03), không có thì theo RoleController.GetElementSkill(0): 3
        skill thường (kể cả chưa học), cường hoá, vũ khí chuyên dụng, hồn. Đặc kỹ (42xxx) KHÔNG có trên hàng mặc định:
        nhật ký 25/12 10:57, Trụ Vương / Na Tra / Đát Kỷ đều lệch 1 phím vì đoán có nó."""
        if u.npc in self.fixed:
            return self.fixed[u.npc]
        f = self.t.fighter
        info = f.pets.get(u.npc) or {}
        base = list((npc_info(u.npc) or [0, 0, 0, []])[3])
        out = [s for s in base[:3] if s]
        ex = base[3:]
        if len(ex) > 1 and info.get("upgrade"):
            out.append(ex[1])
        out += [k for k in f.extras_of(u) if k not in out]
        return list(self.npc_keys.get(u.npc) or out)[:NPC_KEYS]

    def _realign(self, u, k, got):
        """Bấm phím thứ ``k`` (từ 0) của võ tướng mà game gửi ``got``: xếp lại hàng phím. ``got`` nằm sau trong hàng đoán =
        hàng đoán dư skill ngay trước skill muốn dùng; nằm trước = hàng đoán thiếu; không có = phím đó là ``got``."""
        ks = list(self._npc_keys(u))
        j = ks.index(got) if got in ks else -1
        if j > k and j - k <= k:
            del ks[2 * k - j:k]
        elif 0 <= j < k:
            ks[j:j] = [0] * (k - j)
        else:
            ks[k] = got
        self.fixed[u.npc] = ks[:NPC_KEYS]

    def _key(self, u, sid):
        """Tên điểm chạm để chọn ``sid`` cho đơn vị ``u``, hoặc None."""
        if sid == ATTACK:
            return "attack"
        if isinstance(sid, tuple):
            return self._hot("it", sid[1])
        if u.main:
            return self._hot("hk", sid)
        ks = self._npc_keys(u)
        return "hk%d" % (ks.index(sid) + 1) if sid in ks else None

    def reach(self, u, sks):
        """Chỉ giữ skill bấm được bằng phím tắt."""
        self.lay = self.lay or screen_layout()
        out = [s for s in sks if self._key(u, s)]
        if u.main and sks and not out and not self.told:
            self.told = True
            self._say("👆 chưa có skill nào ở trang 1 phím tắt: nhân vật chỉ đánh thường. Bấm ⚙ Tự cài phím")
        return out

    def rule(self, u, rule):
        """Rule "Skill chọn" mà không skill nào đã chọn nằm trên phím (vd chỉ chọn đặc kỹ): đánh kiểu Tự động bằng các
        skill bấm được, thay vì đánh thường cả trận."""
        ks = (rule or {}).get("skills") or []
        if (rule or {}).get("mode") != "pick" or not ks or any(self._key(u, k) for k in ks):
            return rule
        if u.npc not in self.no_pick:
            self.no_pick.add(u.npc)
            self._say("👆 %s: %s không có trên phím tắt, tạm đánh kiểu Tự động" % (
                self.t.fighter._who(u), ", ".join(skill_name(k) for k in ks)))
        return dict(rule, mode="smart")

    def has_item(self, iid):
        self.lay = self.lay or screen_layout()
        return self._hot("it", iid) is not None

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

    def _slow(self):
        if self.gap < GAP:
            self.slowed += 1
        self.gap, self.smooth = GAP, 0

    def _press_all(self, tid, pos, names):
        """Chạm lần lượt ``names`` rồi đợi game gửi lệnh của ô ``pos``. Lệnh tới muộn của lần bấm trước cũng tính."""
        for name in names:
            if pos in self.t.acted:
                return True
            if not self._ok(tid) or not self.press(*self.lay[name]):
                return False
            if name != names[-1] and self._wait(tid, self.gap, lambda: pos in self.t.acted):
                return True
        return bool(self._wait(tid, 1.2 if self.gap < GAP else 2.0, lambda: pos in self.t.acted))

    def run(self, tid):
        """Chạm hết lệnh của lượt ``tid``. False = dừng giữa chừng."""
        orders, self.orders = self.orders, {}
        if not orders:
            return False
        if not self.front():
            self._say("👆 game không ở phía trước màn hình (đang thấy: %s): bot không chạm" % front_name())
            return False
        self.lay = self.lay or screen_layout()
        units = self.t.fighter.units
        for pos in sorted(orders, key=lambda p: (not (units.get(p) and units[p].main), p[0] * 5 + p[1])):
            u, (tpos, sid) = units.get(pos), orders[pos]
            if u is None or pos in self.t.acted:
                continue
            tgt = "u%d_%d" % tpos
            foe = next(("u%d_%d" % v.pos for v in list(units.values()) if not v.ally and v.alive), None)
            who = 0 if u.main else u.npc
            key = self._key(u, sid) if self.wrong.get(who, 0) < MAX_WRONG else None
            if key is None:
                key, sid, tgt = "attack", ATTACK, foe or tgt
            tries = [[key, tgt], [tgt], ["cancel", key, tgt]]       # chạm hụt đích -> chạm lại đích -> làm lại từ đầu
            if key != "attack" and foe:             # skill buff đang nhắm phe mình: đánh thường phải nhắm địch
                tries.append(["cancel", "attack", foe])
            done, opening = False, 0
            if not self.t.acted and self.t.fighter.turns <= 1:
                opening = FIRST
                tries = [[key, tgt]] * FIRST + tries
            for i, names in enumerate(tries):
                if i > opening:
                    self._slow()
                    self._say("👆 game chưa nhận lệnh ô %s: bấm lại lần %d" % (pos, i - opening))
                done = self._press_all(tid, pos, names)
                if done or not self._ok(tid):
                    break
            if not done:
                if self.t.turn_open and tid == self.t.turn_id:
                    self._say("👆 bấm %d lần game vẫn chưa nhận: lượt sau bot tự bấm lại" % len(tries))
                return False
            got = self.t.cmds.get(pos, (None, None))[1]
            if isinstance(sid, tuple) or got == sid:
                self.wrong[who] = 0
                self.smooth += 1
                if self.gap > FAST and self.smooth >= SMOOTH and self.slowed <= MAX_SLOW:
                    self.gap = FAST
            elif got is not None and "attack" not in names:
                self._say("👆 muốn %s mà ra %s" % (skill_name(sid), skill_name(got)))
                if self.gap < GAP:
                    self._slow()                                    # có thể do chạm sớm quá: chậm lại, chưa tính là sai
                else:
                    self.gap = FAST                                 # chậm mà vẫn sai = đoán sai phím, không phải tại nhịp
                    self.wrong[who] = self.wrong.get(who, 0) + 1
                    if not u.main:
                        self._realign(u, int(key[2:]) - 1, got)
                    if self.wrong[who] >= MAX_WRONG:
                        self._say("👆 ra sai skill %d lần: con này chỉ đánh thường tới khi bật lại 🧠 AUTO" % MAX_WRONG)
            self._wait(tid, self.gap)                               # game chuyển sang đơn vị kế, đổi hàng phím skill
        return True
