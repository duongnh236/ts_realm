"""Đánh trận bằng Trợ năng: game 2.7 không cho chèn gói nên bot chạm lên màn hình như người bấm, game tự gửi C:32-01.

Bộ chọn lệnh (legend_smartai.Fighter) giữ nguyên: VpnClient.send(0x32, 0x01) đưa lệnh vào đây thay vì chèn gói. Hết bộ
lệnh của lượt thì ``run`` chạm theo đúng thứ tự game hỏi (FightField.NextControlMan): nhân vật trước, rồi võ tướng theo ô
cột * 5 + hàng. Mỗi đơn vị: [Đánh] hoặc 1 phím tắt skill / đồ -> chạm đích. Hàng phím tắt skill đổi theo đơn vị đang ra
lệnh (Hotkey.UpdateRoleSkill): nhân vật = phím người chơi tự gán, võ tướng = skill của nó. Không mở bảng Đặc Kỹ
(trang của bảng dùng chung cho mọi đơn vị, dễ lạc). Skill không có trên phím thì bộ chọn lệnh không được chọn (``reach``).

Xong 1 đơn vị phải thấy game gửi lệnh của đúng ô đó (đọc qua VPN) mới chạm tiếp. Ra sai skill thì xếp lại hàng phím đoán của
con đó; sai 3 lần liền thì bỏ riêng skill đó tới hết trận. Game từ chối skill (bấm phím mà không hiện khung chọn đích,
Trụ Vương 25/12 16:53) thì chọn ngay skill khác cho con đó (``_other``) và tạm bỏ skill bị từ chối. Vị trí nút tính sẵn (``layout``), đo từ màn hình thật 2400x1080 ngày 25/12.
"""
from __future__ import annotations

import struct
import time

from . import tap_layout
from . import tap_eye as EYE
from . import tap_place as PL
from .legend_smartai import ATTACK, PEOPLE, controllable, npc_info, pet_skills, skill, skill_name

PACE = (0.2, 0.3, 0.45, 0.6)    # giây giữa 2 cú chạm, từ nhanh tới chậm. Đo 25/12: 0,2 ăn hết, 0,17 cũng ăn (1 lần thử)
START = 0                       # bắt đầu ở mức này; chạm hụt / ra sai skill thì chậm lại 1 mức, trơn tru thì nhanh lên 1 mức
FAST, GAP = 0.45, PACE[-1]      # FAST: nhịp cho bảng Võ Tướng
DELAY = 0.35                    # đợi đầu lượt (thay 1,2 giây của AUTO chèn gói): game hiện xong hàng nút
FIRST = 6                       # lượt đầu trận game còn diễn ra quân, 5-9 giây mới nhận chạm: bấm lại từng này lần
SMOOTH, MAX_SLOW = 8, 2         # trơn tru từng này lệnh thì thử nhanh hơn 1 mức; mức nào hụt từng này lần thì không thử lại
MAX_WRONG = 3                   # 1 đơn vị ra sai skill liền từng này lần thì bỏ skill đang định dùng tới hết trận
REST = 3                        # game từ chối skill lần đầu: nghỉ skill đó từng này lượt (có thể đang hồi); lần 2 thì tới hết trận;
                                # trận khác lại bị nữa thì bỏ tới khi bật lại AUTO (Bạch Hổ của Trụ Vương 25/12: 14 lần không lần nào được)
SWAPS = 3                       # 1 lượt đổi skill tối đa từng này lần cho 1 đơn vị, sau đó đánh thường
LEFT_WAIT = 2.0                 # ra lệnh hết rồi mà từng này giây server chưa đánh, lại có con bị bỏ qua: xem _leftover
NPC_KEYS = 10                   # số phím 1 hàng (game 2.7: võ tướng cũng 10 phím, ảnh 25/12)

# Gọi thêm võ tướng giữa trận (Boss quân đoàn), đo 25/12: nút Võ Tướng -> bảng -> nút "Nghỉ" ở hàng của ô túi, không hỏi lại.
# Kế bên phải (x 1216) là nút "Thả" = mất luôn võ tướng: chỉ chạm khi vừa thấy đúng khung bảng VÀ đúng nút Nghỉ của hàng đó
PET_BTN, PET_X, PET_Y, PET_STEP, PET_CLOSE = (2330, 750), 1060, 365, 145, (1954, 118)
PET_SEE = [(700, 90, 40, 16, (154, 196, 237)), (1954, 96, 20, 8, (108, 159, 196)), (1620, 960, 60, 20, (213, 216, 228))]
PET_REST = (154, 210, 220)      # màu nút Nghỉ (viền trên)
PET_TOL = 14
# Máy 1280x720, 01/01 09:43: cả trận 15 lượt không ra được lệnh nào. Chắc do ô màu mỏng ở trên rơi lệch (suy từ pcap, chưa có ảnh): bảng
# đã mở mà bot tưởng chưa, bấm đè lên bảng. Máy khác cỡ máy đo thì nhìn bằng hình: nút X của bảng và chữ trên nút ở hàng của ô túi
PET_WORD, PET_FAR = "Nghỉ", (45, 30)    # tìm quanh chỗ dự tính (đơn vị giao diện): hàng cách nhau 80, nút Thả cách 86
PET_LOOKS = 2                   # bấm Võ Tướng rồi nhìn từng này lần mới bấm lại (bảng có thể mở chậm)
FRAME = []                      # vùng màu của khung chọn đích (nút Hủy tâm 1294, 573), CHƯA đo: trống = không nhìn, bấm lại
                                # 1 lần không được thì đổi skill


def _chip(col, row):
    """Toạ độ ô trên sân (FightField.SetChipPos): cột cách (67, 35), hàng cách (-67, 33), 2 phe cách thêm (226, 117)."""
    side = col > 1
    return col * 67 - row * 67 + (226 if side else 0), col * 35 + row * 33 + (117 if side else 0)


def layout(ratio=PL.RATIO):
    """Vị trí nút trong trận (tỉ lệ 0..1) trên màn hình có rộng / cao = ``ratio``: nút theo tap_place, quân trên sân theo cảnh."""
    def at(x, y, where):
        return list(PL.place(x, y, ratio, where))

    out = {"attack": at(2205.6, 1005.5, PL.CORNER), "cancel": at(1293.6, 574.6, PL.MID), "ratio": ratio}
    for i in range(10):                                     # 2 hàng phím bắt đầu từ giữa màn hình, neo mép trên
        out["hk%d" % (i + 1)] = at(1264.8 + 108.97 * i, 61.6, PL.TOP)
        if i < 8:
            out["it%d" % (i + 1)] = at(1591.2 + 108.97 * i, 180.4, PL.TOP)
    for c in range(4):
        for r in range(5):
            x, y = _chip(c, r)
            out["u%d_%d" % (c, r)] = at(1077.6 + 1.808 * x, 248.6 + 1.808 * y, PL.GROUND)
    return out


def _java(name):
    from java import jclass
    return getattr(jclass("com.fen.tsrealm.TapService"), name)()


def base_layout():
    try:
        return layout(float(_java("ratio")))
    except Exception:
        return layout()


def screen_layout():
    """Vị trí nút của máy này: người dùng đã setup (📍) thì theo đó, chưa thì tính sẵn."""
    lay = tap_layout.load(base_layout())
    left, _y, wide, _h, _z = PL.frame(lay["ratio"])
    return {k: v for k, v in lay.items() if k == "ratio" or k[0] == "u" or v[0] < left + 0.99 * wide}     # màn hẹp: phím cuối hàng bị che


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
        self.checked = "", 0.0                  # (cách bày, giờ) lần tới mới dò lại vị trí nút
        self.lay, self.lay_key = lay, None      # vị trí nút, và cách bày cửa sổ game lúc tính nó
        self.orders = {}                # ô -> (ô đích, skill)
        self.keys = {"hk": [], "it": []}    # phím tắt của game: mã skill / mã đồ theo ô (S:40-01)
        self.per = {"hk": 0, "it": 0}   # số phím / trang
        self.wrong = {}                 # mã võ tướng (0 = nhân vật) -> số lần ra sai skill liên tiếp
        self.gap, self.pressed = PACE[START], 0.0
        self.failed, self.smooth = {}, 0    # nhịp -> số lần bị hụt; số lệnh trơn tru từ lần đổi nhịp trước
        self.told = False
        self.paused = False             # đang mở 📍 setup nút: không chạm
        self.summon = None              # (ô nhân vật, mã võ tướng, ô túi) cần gọi lượt này
        self.look = None                # hàm đọc màu màn hình (tap_daily._colors)
        self.gray = None                # hàm chụp ảnh xám khi thử (tap_eye.grab)
        self.pet_at = {}                # chỗ thật của nút X / nút Nghỉ vừa thấy bằng hình (tỉ lệ màn hình)
        self.pet_top = ""               # lần nhìn cuối giống tới đâu, để ghi nhật ký
        self.pet_left = None            # ô túi của lần gọi mà chưa chắc bảng Võ Tướng đã đóng: lượt sau đóng trước đã
        self.no_key = {}                # đơn vị -> các skill chọn đã báo là chưa có phím
        self.no_pick = set()            # đơn vị đã báo skill chọn không có trên phím
        self.out = []                   # (giờ, op, sub, thân) các gói game vừa gửi
        self.edits = []                 # các lần game đổi phím tắt: (loại, trang, phím, mã) (tap_setup đợi ở đây)
        self.npc_keys = {}              # mã võ tướng -> 10 mã skill phím riêng (S:40-03, game 2.7)
        self.refused = {}               # (mã võ tướng, skill) -> (số lần bị từ chối trận này, lượt được thử lại); xoá khi sang trận mới
        self.fight = None               # trận mà ``refused`` thuộc về
        self.fights = {}                # (mã võ tướng, skill) -> số trận liền bị từ chối; dùng được 1 lần thì xoá
        self.fixed = {}                 # mã võ tướng -> hàng phím đã xếp lại theo skill game thật sự gửi

    def on_npc_keys(self, b):
        """S:40-03 phím skill riêng của võ tướng: [1 byte] rồi từng con [mã võ tướng u16][số trang][số phím] + mã skill u16
        (pcap 25/12: 01 cf b1 01 0a … = Nhị Lang Thần). Trước 1.4.80 không bỏ byte đầu nên đọc trượt hết."""
        for start in (1, 0):
            o, got = start, {}
            while o + 4 <= len(b):
                npc, pages, n = struct.unpack_from("<HBB", b, o)
                o += 4
                if not pages * n or o + 2 * pages * n > len(b) or not npc_info(npc):
                    got = {}
                    break
                got[npc] = list(struct.unpack_from("<%dH" % n, b, o))
                o += 2 * pages * n
            if got and o == len(b):
                self.npc_keys.update(got)
                return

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
        if self._resting(u, sid) or not self.t.fighter.can_summon(u, sid):
            return None
        if u.main:
            return self._hot("hk", sid)
        ks = self._npc_keys(u)
        return "hk%d" % (ks.index(sid) + 1) if sid in ks else None

    # ---- skill game không cho dùng
    def _resting(self, u, sid):
        f = self.t.fighter
        if self.fight != f.battles:
            self.fight, self.refused = f.battles, {}
        k = (0 if u.main else u.npc, sid)
        return self.fights.get(k, 0) >= 2 or f.turns < self.refused.get(k, (0, 0))[1]

    def _refuse(self, u, sid, whole=False):
        """Bỏ ``sid`` của ``u``: lần đầu nghỉ ``REST`` lượt, lần 2 hoặc ``whole`` thì tới hết trận."""
        self._resting(u, sid)
        k = (0 if u.main else u.npc, sid)
        n = self.refused.get(k, (0, 0))[0] + 1
        if n == 1:
            self.fights[k] = self.fights.get(k, 0) + 1
        self.refused[k] = (n, 10 ** 6 if whole or n > 1 else self.t.fighter.turns + REST + 1)

    def _other(self, u, foe):
        """Lệnh khác cho ``u`` sau khi game từ chối skill: bộ chọn lệnh chọn lại trong các skill còn bấm được."""
        f, units = self.t.fighter, list(self.t.fighter.units.values())
        try:
            f.ai.extra = {k for k, t in f.extras_of(u).items() if t == "VK"}
            sid, tgt, _why = f.ai.decide(u, f.skills_of(u), units, rule=self.rule(u, f.rule_of(u)))
            if tgt is not None and not isinstance(sid, tuple) and self._key(u, sid):
                return tgt.pos, sid
        except Exception:
            pass
        return foe, ATTACK

    def _picking(self):
        """Khung chọn đích (có nút Hủy) đang hiện? None = không nhìn được."""
        if not FRAME:
            return None
        got = self._see(FRAME)
        return None if got is None else all(got)

    def _layout(self):
        """Vị trí nút; người dùng dời cửa sổ game thì tính lại."""
        if self.lay is None or self.lay_key not in (None, tap_layout.size()):
            self.lay, self.lay_key = screen_layout(), tap_layout.size()

    def _check(self):
        """👁 Máy khác cỡ máy đo: dò 3 nút luôn hiện lúc ra lệnh, lệch thì đo lại khung game rồi tính lại mọi phím. Đúng rồi thì 10 phút
        sau, hoặc khi cửa sổ game dời chỗ, mới dò lại."""
        try:
            ratio, high = float(_java("ratio")), int(_java("high"))
            if self.checked[0] == tap_layout.size() and time.time() < self.checked[1] or not EYE.odd(ratio, high):
                return
            off = EYE.hud(ratio, high)
            self.checked = tap_layout.size(), time.time() + (20 if off is None else 1 if off > 6 else 600)
        except Exception:
            return
        if off is not None and off > 6:
            self._say("👁 nút trong trận lệch %d px, đã chỉnh lại" % off)
            self.lay = None

    def reach(self, u, sks):
        """Chỉ giữ skill bấm được bằng phím tắt."""
        self._layout()
        out = [s for s in sks if self._key(u, s)]
        if u.main and sks and not out and not self.told:
            self.told = True
            self._say("👆 chưa có skill nào ở trang 1 phím tắt: nhân vật chỉ đánh thường. Bấm ⚙ Tự cài phím")
        return out

    def rule(self, u, rule):
        """Rule "Skill chọn" mà không skill nào đã chọn nằm trên phím (vd chỉ chọn đặc kỹ): đánh kiểu Tự động bằng các
        skill bấm được, thay vì đánh thường cả trận."""
        ks = (rule or {}).get("skills") or []
        if (rule or {}).get("mode") == "pick" and ks:
            lost = [k for k in ks if k in self._learned(u) and not self._key(u, k) and not self._resting(u, k)
                    and self.t.fighter.can_summon(u, k)]
            if lost and self.no_key.get(u.npc) != lost:
                self.no_key[u.npc] = lost
                self._say("👆 %s đã chọn %s mà chưa có trên phím tắt nên không bấm được%s" % (
                    self.t.fighter._who(u), ", ".join(skill_name(k) for k in lost), ": bấm ⚙ Tự cài phím" if u.main else ""))
        if (rule or {}).get("mode") != "pick" or not ks or any(self._key(u, k) for k in ks):
            return rule
        if u.npc not in self.no_pick:
            self.no_pick.add(u.npc)
            self._say("👆 %s: %s không có trên phím tắt, tạm đánh kiểu Tự động" % (
                self.t.fighter._who(u), ", ".join(skill_name(k) for k in ks)))
        return dict(rule, mode="smart")

    def _learned(self, u):
        """Skill đơn vị đang có, kể cả skill chưa nằm trên phím."""
        f = self.t.fighter
        return f.my_skills if u.main else pet_skills(u.npc, f.pets.get(u.npc)) + list(f.extras_of(u))

    def has_item(self, iid):
        self._layout()
        return self._hot("it", iid) is not None

    def _say(self, m):
        self.t._line(m)

    def _ok(self, tid):
        from . import vpn_tap as V
        return (V.AUTO["on"] and not self.paused and self.t.c.alive and self.t.turn_open and tid == self.t.turn_id
                and self.t.fighter.battle and self.front())

    def _wait(self, tid, secs, done=lambda: False):
        end = time.time() + secs
        while time.time() < end:
            if done():
                return True
            if not self._ok(tid):
                return False
            time.sleep(0.02)
        return done() or None

    def _slow(self):
        """Vừa chạm hụt / ra sai skill: chậm lại 1 mức."""
        self.failed[self.gap] = self.failed.get(self.gap, 0) + 1
        self.gap, self.smooth = PACE[min(PACE.index(self.gap) + 1, len(PACE) - 1)], 0

    def _faster(self):
        """1 lệnh trơn tru; đủ ``SMOOTH`` lệnh thì nhanh lên 1 mức, trừ mức đã hụt ``MAX_SLOW`` lần."""
        self.smooth += 1
        i = PACE.index(self.gap)
        if self.smooth >= SMOOTH and i and self.failed.get(PACE[i - 1], 0) < MAX_SLOW:
            self.gap, self.smooth = PACE[i - 1], 0

    def _press_all(self, tid, pos, names, before=()):
        """Chạm lần lượt ``names`` rồi đợi game gửi lệnh của ô ``pos``. Lệnh tới muộn của lần bấm trước cũng tính.
        Ô khác ngoài ``before`` có lệnh = game đang hỏi con khác: thôi bấm, trả False."""
        came = lambda: bool(self.t.acted - set(before))
        for name in names:
            if came():
                return pos in self.t.acted
            if not self._ok(tid) or not self.press(*self.lay[name]):
                return False
            self.pressed = time.time()
            if name != names[-1] and self._wait(tid, self.gap, came):
                return pos in self.t.acted
        self._wait(tid, 1.2 if self.gap < GAP else 2.0, came)
        return pos in self.t.acted

    def call_pet(self, pos, npc, slot):
        self.summon = (tuple(pos), npc, slot)

    def _pet_panel(self, slot):
        """(bảng Võ Tướng đang mở?, thấy nút Nghỉ của hàng ``slot``?), None khi không chụp được màn hình."""
        try:
            ratio, high = float(_java("ratio")), int(_java("high"))
            odd = EYE.odd(ratio, high)
        except Exception:
            odd = False
        if odd:
            return self._pet_eye(slot, ratio, high)
        self.pet_at = {}
        ok = self._see(PET_SEE + [(PET_X, PET_Y + PET_STEP * (slot - 1) - 23, 80, 6, PET_REST)])
        return None if ok is None else (all(ok[:-1]), all(ok))

    def _pet_eye(self, slot, ratio, high):
        """Như ``_pet_panel`` nhưng tìm bằng hình: nút X của bảng, rồi chữ "Nghỉ" ở đúng hàng. Nhớ chỗ thật vào ``pet_at``."""
        self.pet_at = {}
        try:
            _java("forget")                                             # ảnh giữ nửa giây: 2 lần nhìn liền phải là 2 ảnh khác nhau
        except Exception:
            pass
        want = PL.place(*PET_CLOSE, ratio)
        x, top = EYE.seek((EYE.X,), *want, ratio, high, self.gray)
        if top is None:
            return None
        self.pet_top = "nút X giống %.2f" % top[1]
        if x is None:
            return False, False
        self.pet_at["x"] = x[1:3]
        row = PL.place(PET_X, PET_Y + PET_STEP * (slot - 1), ratio)
        row = row[0] + x[1] - want[0], row[1] + x[2] - want[1]          # bảng nằm lệch thì cả hàng lệch theo
        rest, top = EYE.seek((PET_WORD,), *row, ratio, high, self.gray, PET_FAR)
        if top is None:
            return None
        self.pet_top += ", chữ %s hàng %d giống %.2f" % (PET_WORD, slot, top[1])
        if rest is not None:
            self.pet_at["rest"] = rest[1:3]
        return True, rest is not None

    def _pet_cross(self):
        """Bấm Võ Tướng rồi mà không nhận ra bảng: có nút X ở bất cứ đâu trên màn hình thì bấm, kẻo bảng che cả trận."""
        try:
            ratio, high = float(_java("ratio")), int(_java("high"))
            at = EYE.cross(ratio, high, self.gray) if EYE.odd(ratio, high) else None
        except Exception:
            return
        if at and self.press(*at):
            self._say("👆 có bảng đang che trận: bấm nút X")

    def _see(self, areas):
        """Từng vùng (x, y, rộng, cao, màu) có đúng màu không, None khi không chụp được màn hình."""
        if self.look is None:
            from .tap_daily import _colors
            self.look = _colors
        try:
            ratio, high = float(_java("ratio")), int(_java("high"))
        except Exception:
            ratio, high = PL.RATIO, 1080
        k, boxes = high / 1080.0 * PL.grow(ratio), []
        for x, y, w, h, _c in areas:
            fx, fy = PL.place(x, y, ratio)
            boxes += [int(fx * ratio * high), int(fy * high), max(2, int(w * k)), max(2, int(h * k))]
        v = self.look(boxes)
        if not v or len(v) != 3 * len(areas):
            return None
        return [all(abs(a - b) <= PET_TOL for a, b in zip(v[3 * i:3 * i + 3], areas[i][4])) for i in range(len(areas))]

    def _pet_tap(self, x, y, seen=None):
        if seen in self.pet_at:                                         # đã thấy bằng hình: bấm đúng chỗ thấy
            return self.press(*self.pet_at[seen])
        return self.press(*PL.place(x, y, (self.lay or {}).get("ratio", PL.RATIO), PL.point(x, y)))

    def _pet_shut(self, tid, slot, looks):
        """Bảng Võ Tướng chắc chắn đã đóng (``looks`` lần nhìn liền không thấy)? Ô quân trên sân nằm ngay dưới nút Thả nên
        chưa chắc thì không được chạm gì nữa."""
        clear = 0
        for _i in range(8):
            got = self._pet_panel(slot)
            if got is not None and not got[0]:
                clear += 1
                if clear >= looks:
                    return True
            else:
                clear = 0
                if got and (not self._ok(tid) or not self._pet_tap(*PET_CLOSE, seen="x")):
                    return False
            if self._wait(tid, FAST) is False:
                return False
        return False

    def _summon(self, tid, pos, npc, slot):
        """Gọi 1 võ tướng thay lệnh của nhân vật. -> True = server đã nhận (S:13-04, vpn_tap ghi vào ``acted``), False =
        không gọi được, None = bảng có thể còn mở: thôi chạm lượt này."""
        done = lambda: pos in self.t.acted
        got = self._pet_panel(slot)
        if got is None:                                                 # chưa mở bảng thì chưa có gì nguy hiểm
            self._say("👆 không nhìn được màn hình nên không gọi thêm tướng: tắt rồi bật lại Trợ năng")
            return False
        opened, self.pet_left = got[0], slot
        for _i in range(FIRST if self.t.fighter.turns <= 1 else 3):     # đầu trận game còn diễn ra quân, chưa nhận chạm
            if done():
                break
            if not got[0]:
                if not self._ok(tid) or not self._pet_tap(*PET_BTN):
                    return None
                for _j in range(PET_LOOKS):
                    if self._wait(tid, FAST, done) is False:
                        return None
                    got = self._pet_panel(slot)
                    if got is None or got[1]:
                        break
                if done():
                    break
            if got is None or got[0] and not got[1]:                    # không nhìn được, hoặc hàng đó không có nút Nghỉ
                opened = opened or bool(got)
                break
            if got[1]:
                opened, t0 = True, time.time()
                if not self._ok(tid) or not self._pet_tap(PET_X, PET_Y + PET_STEP * (slot - 1), seen="rest"):
                    return None
                self._wait(tid, 1.5, done)
                if any(a >= t0 and (o, s) == (0x13, 0x01) for a, o, s, _b in list(self.out)):
                    break                                               # server nhận, hoặc báo con đó đã ở trên sân
                if not self._pet_shut(tid, slot, 1):
                    return None
                got = False, False
        if not done():
            self._say("👆 không gọi được võ tướng ô %d: %s%s" % (
                slot, "bảng mở rồi mà không thấy / không ăn nút Nghỉ" if opened else "bấm Võ Tướng mà không thấy bảng mở",
                " (%s)" % self.pet_top if self.pet_top else ""))
            if not opened:
                self._pet_cross()
        if not self._pet_shut(tid, slot, 1 if done() else 2):
            if self.t.turn_open and tid == self.t.turn_id:
                self._say("👆 chưa chắc bảng Võ Tướng đã đóng: bot không chạm nữa lượt này")
            return None
        self.pet_left = None
        return done()

    def run(self, tid):
        """Chạm hết lệnh của lượt ``tid``. False = dừng giữa chừng."""
        orders, self.orders = self.orders, {}
        summon, self.summon = self.summon, None
        if self.paused:
            return False
        if not orders and not summon:
            return self._leftover(tid)
        if not self.front():
            from .tap_setup import away
            self._say("👆 " + away("game không ở phía trước màn hình (đang thấy: %s): bot không chạm" % front_name()))
            return False
        self._check()
        self._layout()
        units = self.t.fighter.units
        if self.pet_left is not None and not summon:                # lượt trước bỏ dở lúc gọi tướng: bảng còn che thì không ra lệnh được
            if not self._pet_shut(tid, self.pet_left, 1):
                return False
            self.pet_left = None
        if summon and summon[0] not in self.t.acted:
            got = self._summon(tid, *summon)
            if got is None or not self._ok(tid):
                return False
            if not got:                                             # không gọi được thì nhân vật vẫn phải có lệnh
                foe = next((v.pos for v in list(units.values()) if not v.ally and v.alive), None)
                if foe is not None:
                    orders[summon[0]] = (foe, ATTACK)
        for pos in sorted(orders, key=self._turn_of):
            u, (tpos, sid) = units.get(pos), orders[pos]
            if u is None or pos in self.t.acted:
                continue
            got = self._command(tid, u, tpos, sid)
            if not got:
                return False
            self._wait(tid, self.gap - time.time() + self.pressed)  # game chuyển sang đơn vị kế, đổi hàng phím skill
        return self._leftover(tid)

    def _turn_of(self, p):
        """Thứ tự game hỏi lệnh: nhân vật trước, rồi theo ô."""
        u = self.t.fighter.units.get(p)
        return not (u and u.main), p[0] * 5 + p[1]

    def _leftover(self, tid):
        """Con bot tưởng đang bị khống chế mà thật ra đã hết thì game vẫn đợi lệnh (tới 30 giây): bấm Đánh cho nó 1 lần."""
        f = self.t.fighter
        units = list(f.units.values())
        left = [u.pos for u in units if u.mine and u.alive and not controllable(u) and u.pos not in self.t.acted]
        foe = next((u.pos for u in units if not u.ally and u.alive), None)
        if not left or foe is None or any(u.kind in PEOPLE and u.ally and not u.main for u in units):
            return True                                             # đi chung người khác thì lượt còn mở là đang đợi họ
        if self._wait(tid, LEFT_WAIT) is False:
            return True
        self._layout()
        if self.front():
            self._press_all(tid, min(left, key=self._turn_of), ["attack", "u%d_%d" % foe], set(self.t.acted))
        return True

    def _command(self, tid, u, tpos, sid):
        """Ra lệnh cho 1 đơn vị; game từ chối skill thì đổi skill khác. False = dừng lượt này. Game gửi lệnh của con đứng sau =
        nó không hỏi con này (đang bị khống chế mà bot chưa biết, 26/12: 102 lệnh sai skill): bỏ qua, không tính là từ chối."""
        pos, units, who = u.pos, self.t.fighter.units, 0 if u.main else u.npc
        before = set(self.t.acted)
        for swap in range(SWAPS + 1):
            foe = next((v.pos for v in list(units.values()) if not v.ally and v.alive), None)
            key = self._key(u, sid)
            if key is None or swap == SWAPS:
                key, sid, tpos = "attack", ATTACK, foe or tpos
            tgt, opening = "u%d_%d" % tpos, 0
            tries = [[key, tgt], [tgt], ["cancel", key, tgt]]       # chạm hụt đích -> chạm lại đích -> làm lại từ đầu
            if key.startswith("hk") and not FRAME:                  # không nhìn được khung: bấm lại 1 lần rồi đổi skill
                del tries[1]
            if not self.t.acted and self.t.fighter.turns <= 1:
                opening = FIRST
                tries = [[key, tgt]] * FIRST + tries
            done = False
            for i, names in enumerate(tries):
                if i > opening:
                    if key.startswith("hk"):
                        open_ = self._picking()
                        if pos in self.t.acted:
                            done = True
                            break
                        if open_ is False:                          # bấm phím mà khung chọn đích không hiện: bấm phím thêm 1 lần
                            if not self._ok(tid) or not self.press(*self.lay[key]):
                                break
                            self.pressed = time.time()
                            self._wait(tid, self.gap)
                            if self._picking() is False:            # vẫn không hiện: game từ chối skill này
                                done = pos in self.t.acted
                                break
                            names = [tgt]
                    self._slow()
                    self._say("👆 game chưa nhận lệnh ô %s: bấm lại lần %d" % (pos, i - opening))
                for _s in units.keys() | {pos}:
                    done = self._press_all(tid, pos, names, before)
                    stray = self.t.acted - before - {pos}
                    if done or not stray:
                        break
                    if any(self._turn_of(p) > self._turn_of(pos) for p in stray):
                        self._say("👆 game không hỏi lệnh %s lượt này: bỏ qua" % self.t.fighter._who(u))
                        return True
                    before |= stray                                 # game vừa hỏi con đứng trước (bot tưởng nó bị khống chế): giờ mới tới con này
                    names = [key, tgt]
                    self._wait(tid, self.gap)
                if done or not self._ok(tid):
                    break
            if done:
                break
            if not self._ok(tid) or key == "attack":
                if self.t.turn_open and tid == self.t.turn_id:
                    if not self.t.acted:
                        tap_layout.LOST += 1                        # hụt cả lượt: nút máy này lệch thì app hiện 📍 Setup nút
                    self._say("👆 bấm mãi game vẫn chưa nhận: lượt sau bot tự bấm lại")
                return False
            if not isinstance(sid, tuple):
                self._refuse(u, sid)
            old = "vật phẩm" if isinstance(sid, tuple) else skill_name(sid)
            tpos, sid = self._other(u, foe or tpos)
            self._say("👆 game không cho %s dùng %s: đổi sang %s" % (self.t.fighter._who(u), old, skill_name(sid)))
            if self._picking() is not False and (not self._ok(tid) or not self.press(*self.lay["cancel"])):
                return False
            self._wait(tid, self.gap)
        tap_layout.LOST = 0
        got = self.t.cmds.get(pos, (None, None))[1]
        if isinstance(sid, tuple) or got == sid:
            self.wrong[who] = 0
            self.fights.pop((who, sid), None)
            if i <= opening:
                self._faster()
        elif got is not None and key != "attack":
            self._say("👆 muốn %s mà ra %s" % (skill_name(sid), skill_name(got)))
            if self.gap < GAP:
                self._slow()                                        # có thể do chạm sớm quá: chậm lại, chưa tính là sai
            else:
                self.gap = FAST                                     # đã chậm mà vẫn sai = đoán sai phím, không phải tại nhịp
                self.wrong[who] = self.wrong.get(who, 0) + 1
                if not u.main:
                    self._realign(u, int(key[2:]) - 1, got)
                if self.wrong[who] >= MAX_WRONG:
                    self.wrong[who] = 0
                    self._refuse(u, sid, whole=True)
                    self._say("👆 ra sai %d lần: trận này không dùng %s nữa" % (MAX_WRONG, skill_name(sid)))
        return True
