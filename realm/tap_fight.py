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

from .legend_smartai import ATTACK, npc_info, skill, skill_name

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
NPC_KEYS = 10                   # số phím 1 hàng (game 2.7: võ tướng cũng 10 phím, ảnh 25/12)

# Gọi thêm võ tướng giữa trận (Boss quân đoàn), đo 25/12: nút Võ Tướng -> bảng -> nút "Nghỉ" ở hàng của ô túi, không hỏi lại.
# Kế bên phải (x 1216) là nút "Thả" = mất luôn võ tướng: chỉ chạm khi vừa thấy đúng khung bảng VÀ đúng nút Nghỉ của hàng đó
PET_BTN, PET_X, PET_Y, PET_STEP, PET_CLOSE = (2330, 750), 1060, 365, 145, (1954, 118)
PET_SEE = [(700, 90, 40, 16, (154, 196, 237)), (1954, 96, 20, 8, (108, 159, 196)), (1620, 960, 60, 20, (213, 216, 228))]
PET_REST = (154, 210, 220)      # màu nút Nghỉ (viền trên)
PET_TOL = 14
RESULT_BTN = (1440, 764)        # nút Xác định ở bảng kết quả phó bản / Boss (đo 25/12), màu nút + nền bảng
RESULT_SEE = [(1440, 736, 60, 6, (156, 202, 245)), (800, 700, 60, 20, (247, 252, 248))]
FRAME = []                      # vùng màu của khung chọn đích (nút Hủy tâm 1294, 573), CHƯA đo: trống = không nhìn, bấm lại
                                # 1 lần không được thì đổi skill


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

    out = {"attack": right(0.18, 0.931), "cancel": mid(0.0867, 0.532), "ratio": ratio}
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


def base_layout():
    try:
        return layout(float(_java("ratio")))
    except Exception:
        return layout()


def screen_layout():
    """Vị trí nút của máy này: người dùng đã setup (📍) thì theo đó, chưa thì tính sẵn."""
    from . import tap_layout
    return tap_layout.load(base_layout())


def _colors(boxes):
    """Màu trung bình (đỏ, xanh lá, xanh dương nối nhau) của các vùng ``boxes`` trên màn hình, None khi không chụp được."""
    try:
        from java import jarray, jclass, jint
        svc = jclass("com.fen.tsrealm.TapService")
        for again in (True, False):
            v = svc.colors(jarray(jint)(boxes))
            if v is not None:
                return [int(x) for x in v]
            if again:
                time.sleep(0.8)             # chụp dày quá thì Android từ chối (có máy bắt cách nhau 1 giây)
    except Exception:
        pass
    return None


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
        self.gap, self.pressed = PACE[START], 0.0
        self.failed, self.smooth = {}, 0    # nhịp -> số lần bị hụt; số lệnh trơn tru từ lần đổi nhịp trước
        self.told = False
        self.paused = False             # đang mở 📍 setup nút: không chạm
        self.summon = None              # (ô nhân vật, mã võ tướng, ô túi) cần gọi lượt này
        self.look = None                # hàm đọc màu màn hình (_colors)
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
        if self._resting(u, sid):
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

    def _press_all(self, tid, pos, names):
        """Chạm lần lượt ``names`` rồi đợi game gửi lệnh của ô ``pos``. Lệnh tới muộn của lần bấm trước cũng tính."""
        for name in names:
            if pos in self.t.acted:
                return True
            if not self._ok(tid) or not self.press(*self.lay[name]):
                return False
            self.pressed = time.time()
            if name != names[-1] and self._wait(tid, self.gap, lambda: pos in self.t.acted):
                return True
        return bool(self._wait(tid, 1.2 if self.gap < GAP else 2.0, lambda: pos in self.t.acted))

    def call_pet(self, pos, npc, slot):
        self.summon = (tuple(pos), npc, slot)

    def _pet_panel(self, slot):
        """(bảng Võ Tướng đang mở?, thấy nút Nghỉ của hàng ``slot``?), None khi không chụp được màn hình."""
        ok = self._see(PET_SEE + [(PET_X, PET_Y + PET_STEP * (slot - 1) - 23, 80, 6, PET_REST)])
        return None if ok is None else (all(ok[:-1]), all(ok))

    def _see(self, areas):
        """Từng vùng (x, y, rộng, cao, màu) có đúng màu không, None khi không chụp được màn hình."""
        if self.look is None:
            self.look = _colors
        try:
            ratio, high = float(_java("ratio")), int(_java("high"))
        except Exception:
            ratio, high = 2400 / 1080.0, 1080
        k, boxes = high / 1080.0, []
        for x, y, w, h, _c in areas:                                # bảng neo giữa màn hình
            boxes += [int(ratio * high / 2 + (x - 1200) * k), int(y * k), max(2, int(w * k)), max(2, int(h * k))]
        v = self.look(boxes)
        if not v or len(v) != 3 * len(areas):
            return None
        return [all(abs(a - b) <= PET_TOL for a, b in zip(v[3 * i:3 * i + 3], areas[i][4])) for i in range(len(areas))]

    def close_result(self, secs=3.0):
        """Bot vừa xong 1 phó bản / Boss: bấm Xác định ở bảng kết quả, để nguyên là nó che nút đánh của trận sau. Game tự gửi
        lệnh rời phó bản. -> True khi thấy game đã gửi; False thì bot gửi lệnh rời như cũ."""
        from . import vpn_tap as V
        end = time.time() + secs
        while V.AUTO["on"] and ready() and self.front() and time.time() < end:
            ok = self._see(RESULT_SEE)
            if ok is None:
                return False
            if all(ok):
                t0 = time.time()
                if not self._pet_tap(*RESULT_BTN):
                    return False
                while time.time() - t0 < 2.0:
                    if any(a >= t0 and (o, s) == (0x0D, 0x04) for a, o, s, _b in list(self.out)):
                        return True
                    time.sleep(0.1)
                return False
            time.sleep(0.3)
        return False

    def _pet_tap(self, x, y, right=False):
        ratio = (self.lay or {}).get("ratio", 2400 / 1080.0)
        return self.press(1 - (2400 - x) / 1080.0 / ratio if right else 0.5 + (x - 1200) / 1080.0 / ratio, y / 1080.0)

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
                if got and (not self._ok(tid) or not self._pet_tap(*PET_CLOSE)):
                    return False
            if self._wait(tid, FAST) is False:
                return False
        return False

    def _summon(self, tid, pos, npc, slot):
        """Gọi 1 võ tướng thay lệnh của nhân vật. -> True = server đã nhận (S:13-04, vpn_tap ghi vào ``acted``), False =
        không gọi được, None = bảng có thể còn mở: thôi chạm lượt này."""
        done = lambda: pos in self.t.acted
        if self._pet_panel(slot) is None:                               # chưa mở bảng thì chưa có gì nguy hiểm
            self._say("👆 không nhìn được màn hình nên không gọi thêm tướng: tắt rồi bật lại Trợ năng")
            return False
        for _i in range(FIRST if self.t.fighter.turns <= 1 else 3):     # đầu trận game còn diễn ra quân, chưa nhận chạm
            if done():
                break
            if not self._ok(tid) or not self._pet_tap(*PET_BTN, right=True) or self._wait(tid, FAST) is False:
                return None
            got = self._pet_panel(slot)
            if got is None or got[0] and not got[1]:                    # không nhìn được, hoặc hàng đó không có nút Nghỉ
                break
            if got[1]:
                t0 = time.time()
                if not self._ok(tid) or not self._pet_tap(PET_X, PET_Y + PET_STEP * (slot - 1)):
                    return None
                self._wait(tid, 1.5, done)
                if any(a >= t0 and (o, s) == (0x13, 0x01) for a, o, s, _b in list(self.out)):
                    break                                               # server nhận, hoặc báo con đó đã ở trên sân
                if not self._pet_shut(tid, slot, 1):
                    return None
        if not self._pet_shut(tid, slot, 1 if done() else 2):
            if self.t.turn_open and tid == self.t.turn_id:
                self._say("👆 chưa chắc bảng Võ Tướng đã đóng: bot không chạm nữa lượt này")
            return None
        return done()

    def run(self, tid):
        """Chạm hết lệnh của lượt ``tid``. False = dừng giữa chừng."""
        orders, self.orders = self.orders, {}
        summon, self.summon = self.summon, None
        if self.paused or not orders and not summon:
            return False
        if not self.front():
            self._say("👆 game không ở phía trước màn hình (đang thấy: %s): bot không chạm" % front_name())
            return False
        self.lay = self.lay or screen_layout()
        units = self.t.fighter.units
        if summon and summon[0] not in self.t.acted:
            got = self._summon(tid, *summon)
            if got is None or not self._ok(tid):
                return False
            if not got:                                             # không gọi được thì nhân vật vẫn phải có lệnh
                foe = next((v.pos for v in list(units.values()) if not v.ally and v.alive), None)
                if foe is not None:
                    orders[summon[0]] = (foe, ATTACK)
        for pos in sorted(orders, key=lambda p: (not (units.get(p) and units[p].main), p[0] * 5 + p[1])):
            u, (tpos, sid) = units.get(pos), orders[pos]
            if u is None or pos in self.t.acted:
                continue
            got = self._command(tid, u, tpos, sid)
            if not got:
                return False
            self._wait(tid, self.gap - time.time() + self.pressed)  # game chuyển sang đơn vị kế, đổi hàng phím skill
        return True

    def _command(self, tid, u, tpos, sid):
        """Ra lệnh cho 1 đơn vị; game từ chối skill thì đổi skill khác. False = dừng lượt này."""
        pos, units, who = u.pos, self.t.fighter.units, 0 if u.main else u.npc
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
                done = self._press_all(tid, pos, names)
                if done or not self._ok(tid):
                    break
            if done:
                break
            if not self._ok(tid) or key == "attack":
                if self.t.turn_open and tid == self.t.turn_id:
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
