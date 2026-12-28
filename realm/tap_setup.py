"""⚙ Tự cài phím: gán skill còn thiếu vào ô trống trên hàng phím tắt của game bằng Trợ năng (game 2.7 khoá gói tin).

Chọn skill theo rule nhân vật (skill đã tick trước, còn ô thì bot tự chọn), bỏ skill đã có phím, KHÔNG ghi đè phím đang
có. Mỗi skill: mở bảng Đặc Kỹ -> tab hệ -> chạm skill -> chạm ô phím -> game gửi C:40-02 [loại][trang][phím][mã], bot đọc
gói đó để biết gán đúng chưa.

Client Lua (UISkillTree): skill đầu của tab được chọn sẵn khi mở tab, chạm lại skill ĐANG chọn = cộng điểm tạm
(AddSkillLv). Nên không bao giờ chạm 1 skill 2 lần: skill đầu tab thì khỏi chạm, làm lại thì qua tab khác rồi về (tab vẽ
lại, chọn về skill đầu). Không chạm Đồng Ý / Hủy / + / -.

Vị trí đo trên màn 2400x1080 ngày 25/12; node skill lấy từ UISkillTree.skillInfos.
"""
from __future__ import annotations

import threading
import time

from . import tap_eye as EYE
from . import tap_place as PL
from .legend_smartai import _care_kinds, skill, skill_name

# giây chờ sau mỗi cú chạm (nhanh, chậm). Chạy nhanh trước: game chưa kịp thì C:40-02 ra sai mã, làm lại với bộ chậm
WAIT = {"tab": (1.0, 1.6), "skill": (0.5, 2.0), "swipe": (0.8, 1.2)}   # vuốt mất 0,35 giây
SCALE = 1.449                   # px / đơn vị toạ độ client, bảng Đặc Kỹ
CX = 1309
EARTH, WATER, FIRE, WIND, TURN1, LIGHT = 1, 2, 3, 4, 6, 8
TAB_Y = {EARTH: 242, WATER: 376, FIRE: 508, WIND: 640, TURN1: 904,      # danh sách tab đang ở đầu
         LIGHT: 668}                                                    # danh sách đã vuốt tới cuối (đủ 10 tab)
CY = {EARTH: 587, WATER: 587, FIRE: 587, WIND: 587, TURN1: 565}         # tâm bảng: tab chuyển sinh cao hơn 22 px

# tab -> "skill,x,y …"; skill đầu là skill game chọn sẵn khi mở tab
_NODES = {
    EARTH: "10001,-3,137 10003,-82,56 10005,-156,15.5 10008,-190,-66 10013,-273,-28.5 10012,-273,-105.5 10007,-118,-66 "
           "10011,-44,-109 10002,74,56 10004,146,15 10006,221,-24.5 10010,180,-106 10015,97,-146 10014,97,-69 "
           "10009,259,-106",
    WATER: "11001,-38,140 11003,-118,59 11005,-195,59 11008,-270,19 11011,-197,-26 11015,-233,-107 11014,-157,-107 "
           "11002,39,59 11004,117,59 11007,79,-22 11010,42,-104 11013,118,-104 11006,157,-22 11009,240,14 11012,240,-62",
    FIRE: "12001,-52,139 12003,-132,56.5 12006,-210,56.5 12009,-210,-20.5 12012,-210,-100 12015,-287,-100 12002,24,56.5 "
          "12005,106.5,17 12008,180,-23.5 12011,180,-101 12014,102,-101 12004,106.5,93 12007,185,93 12010,258,54 "
          "12013,258,-23.5",
    WIND: "13001,6,147 13003,-73,65 13005,-150,65 13008,-229,65 13012,-267,-18.5 13011,-191,-18.5 13014,-228,-100 "
          "13002,83,65 13004,156,23 13007,112,-58 13010,33,-58 13013,-45,-58 13006,187,-58 13009,263,-58",
    TURN1: "10020,-238,119 10022,-276,36.5 10024,-276,-41.5 10023,-276,-118 10021,-199.5,36.5 10025,-199.5,-41.5 "
           "10026,-199.5,-118 11020,-80,119 11021,-116.5,36.5 11022,-116.5,-41.5 11023,-116.5,-118 11024,-41,36.5 "
           "11025,-41,-41.5 11026,-41,-118 12020,80,119 12023,42,36.5 12026,42,-41.5 12025,42,-118 12021,118,36.5 "
           "12024,118,-41.5 12022,118,-118 13019,240,119 13022,202.5,36.5 13024,202.5,-41.5 13023,202.5,-118 "
           "13021,278,36.5 13020,278,-41.5 13025,278,-118",
}
NODE = {}                       # skill -> (tab, x px, y px)
FIRST = {}                      # tab -> skill chọn sẵn
for _t, _v in _NODES.items():
    for _i, _r in enumerate(_v.split()):
        _s, _x, _y = _r.split(",")
        NODE[int(_s)] = (_t, CX + SCALE * float(_x), CY[_t] - SCALE * float(_y))
        if not _i:
            FIRST[_t] = int(_s)
FIRST[LIGHT] = 22001
for _y, _row in ((484, (22001, 22002, 22003, 22004, 22007, 22010, 22015, 22016, 22011)),
                 (742, (23001, 23002, 23003, 23004, 23009, 23010, 23015, 23016, 23011))):
    for _i, _s in enumerate(_row):
        NODE[_s] = (LIGHT, 756 + 123.5 * _i, _y)


def key_px(i):
    """Ô phím ``i`` (1..10) trong bảng: 1-6 thấy khi hàng phím ở đầu, 7-10 khi vuốt tới cuối."""
    return (1334 + 109 * (i - 1), 240) if i <= 6 else (1372 + 109 * (i - 5), 240)


def wanted(learned, keys, rule):
    """Skill cần thêm phím, theo thứ tự ưu tiên: skill đã tick trong rule, rồi việc đội còn thiếu (hồi máu, hồi sinh, hồi
    SP, giải), khiên / buff, khống chế, skill dame mạnh nhất. ``learned`` {mã: cấp}."""
    from . import legend_rules as R
    rule = rule or {}
    have = [k for k in keys if k]
    out = []

    def add(s):
        if s and s not in out and s not in have:
            out.append(s)

    pool = [s for s, lv in learned.items() if lv and (skill(s) or {}).get("sp") and R.category(s) != "other"]
    order = list(rule.get("skills") or [])
    for m in ("smart", "power", "effect", "support", "pick"):
        order += (rule.get("sel") or {}).get(m) or []
    for s in order:
        if learned.get(s) and skill(s):
            add(s)
    if rule.get("mode") == "pick" and out:
        return out

    def best(cands, key):
        cands = [s for s in cands if s not in have and s not in out]
        if cands:
            add(max(cands, key=key))

    size = lambda s: (skill(s).get("n", 1), learned[s])
    for kind in ("hp", "revive", "sp"):
        if not any(kind in _care_kinds(s) and (kind != "hp" or skill(s).get("n", 1) >= 3) for s in have + out):
            best([s for s in pool if kind in _care_kinds(s)], size)
    for role in ("cleanse", "shield", "buff", "cc"):
        if not any(R.role(s) == role for s in have + out):
            best([s for s in pool if R.role(s) == role], size)
    dmg = sorted((s for s in pool if R.category(s) == "power"),
                 key=lambda s: -R.power(s) * min(5, skill(s).get("n", 1)) * learned[s])
    for s in dmg[:3]:
        add(s)
    return out


SILENT, LOADING = 12, 30                    # giây game không gửi gói nào thì coi là đứng hình: lúc thường, lúc vừa sang map
LOST = "Trợ năng của TS Realm đang tắt nên bot không bấm được: vào Cài đặt > Trợ năng bật lại, bot tự làm tiếp"
FROZEN = "game đang đứng hình, chạm vào màn hình game 1 cái cho nó chạy lại"


def away(why):
    """Lý do không chạm được khi không thấy game ở phía trước: Trợ năng bị tắt thì nói thẳng, không thì ``why``."""
    from .legend_walk import tap_ready
    return why if tap_ready() else LOST


class Setup:
    """1 lần chạy ⚙. ``tap`` = vpn_tap.Tap."""

    def __init__(self, tap, press=None, swipe=None, front=None, ratio=None, sleep=time.sleep):
        from . import tap_fight as TF
        from .legend_walk import _tap_at
        self.t, self.taps = tap, tap.taps
        self.press, self.swipe_to = press or _tap_at, swipe or _swipe
        self.front = front or TF.game_front
        self.ratio = ratio
        self.sleep = sleep
        self.running, self.stop = False, False
        self.state = ""

    def say(self, m):
        self.state = m
        self.t._line("⚙ " + m)

    # ---- chạm
    def _at(self, x, y, where=None):
        return PL.place(x, y, self.ratio, where or PL.point(x, y))

    def _ok(self):
        """Còn an toàn để chạm: game ở phía trước, ngoài trận, nhân vật không bước (bước = bảng chưa mở, chạm vào đất)."""
        why = ""
        if self.stop:
            why = "đã dừng"
        elif not self.t.c.alive:
            why = "game mất kết nối"
        elif self.frozen():
            why = FROZEN
        elif not self.front():
            from .tap_fight import front_name
            why = away("game không ở phía trước màn hình (đang thấy: %s)" % front_name())
        elif self.t.fighter is not None and self.t.fighter.battle:
            why = "đang vào trận"
        elif any(at > self.began for at, _p in list(self.t.c.walk_log)[-3:]):
            why = "nhân vật đang đi, bảng trong game chưa mở"
        if why:
            self.why = why
        return not why

    def drag(self, x1, y1, x2, y2, ms):
        """Nhấn giữ rồi kéo thẳng trong ``ms`` mili giây (tỉ lệ màn hình), không đợi kéo xong."""
        return self._ok() and _drag(x1, y1, x2, y2, ms)

    def frozen(self):
        """Game còn mở mà đứng hình (Android tạm dừng nó): im cả nhịp C:0a-00 thường gửi mỗi 5 giây. Chạm lúc này không ăn."""
        beat, moved, now = getattr(self.t.c, "beat", 0), getattr(self.t.c, "moved", 0), time.time()
        return bool(beat) and now - beat > (LOADING if now - moved < 2 * LOADING else SILENT)

    def _w(self, k):
        return WAIT[k][self.slow]

    def _tap(self, x, y, wait, where=None):
        if not self._ok() or not self.press(*self._at(x, y, where)):
            return False
        self.sleep(wait)
        return True

    def _swipe(self, x1, y1, x2, y2):
        """Vuốt 1 lần là tới mép; lượt chậm vuốt 2 lần cho chắc (tới mép thì dừng, vị trí luôn như nhau)."""
        for _ in range(1 + self.slow):
            if not self._ok() or not self.swipe_to(*(self._at(x1, y1) + self._at(x2, y2))):
                return False
            self.sleep(self._w("swipe"))
        return True

    def _row(self, i):
        """Đưa hàng phím về đầu (ô 1-6) / cuối (ô 5-10)."""
        end = i > 6
        if self.row == end:
            return True
        a, b = (1870, 1350) if end else (1350, 1870)
        ok = self._swipe(a, 245, b, 245)
        if ok:
            self.row = end
        return ok

    def _open_tab(self, tab):
        end = tab == LIGHT
        if self.end != end:
            a, b = (850, 350) if end else (350, 850)
            if not self._swipe(530, a, 530, b):
                return False
            self.end = end
        if not self._tap(530, TAB_Y[tab], self._w("tab")):
            return False
        self.tab, self.sel = tab, FIRST[tab]
        return True

    def _assign(self, i, sid):
        """Gán ``sid`` vào ô ``i``. -> mã game đã gửi (None = game không gửi)."""
        tab, x, y = NODE[sid]
        if self.tab != tab and not self._open_tab(tab):
            return None
        if self.sel != sid:
            if not self._tap(x, y, self._w("skill")):
                return None
            self.sel = sid
        n = len(self.taps.edits)
        if not self._row(i) or not self._tap(*key_px(i), 0.1):
            return None
        for _ in range(25):
            got = self.taps.edits[n:]
            if got:
                self.last = got[-1]
                return got[-1][3]
            self.sleep(0.1)
        return None

    def run(self):
        self.running = True
        try:
            self._run()
        except Exception as e:
            self.say("❌ lỗi: %s" % e)
        finally:
            self.running = False

    def _run(self):
        from . import tap_fight as TF
        f, keys = self.t.fighter, self.taps.keys["hk"][:10]
        self.began, self.why, self.slow = time.time(), "", 0
        self.row = self.end = self.tab = self.sel = self.last = None
        if self.ratio is None:
            try:
                self.ratio = float(TF._java("ratio"))
            except Exception:
                self.ratio = PL.RATIO
        if not keys or not f or not f.my_skills:
            return self.say("chưa đọc được phím tắt / skill: bật VPN trước rồi đăng nhập lại game")
        free = [i + 1 for i, k in enumerate(keys) if not k]
        want = wanted(f.my_skills, keys, (getattr(self.t.c, "rules", None) or {}).get("nv"))
        hand = [s for s in want if s not in NODE]
        want = [s for s in want if s in NODE]
        more = "\n✋ gắn tay: " + ", ".join(skill_name(s) for s in hand[:4]) if hand else ""
        dead = [i + 1 for i, k in enumerate(keys) if k and not f.my_skills.get(k)]
        if dead:
            more += "\n✋ phím %s là skill chưa học, nên thay" % ", ".join(map(str, dead))
        for kind, nm in (("hp", "HP"), ("sp", "SP")):
            got = None if f.potion(kind, 1) else f.potion(kind, 10 ** 6, any_key=True)
            if got:
                more += "\n✋ thuốc %s chưa có phím: gắn %s" % (nm, got[1])
        if not want:
            return self.say("✅ phím tắt đã đủ skill" + more)
        if not free:
            return self.say("10 phím đã đầy. Xoá bớt 1 phím trong game nếu muốn thêm: " +
                            ", ".join(skill_name(s) for s in want[:3]))
        if not self._ok():
            return self.say("chưa chạy được: " + self.why)
        todo = sorted(want[:len(free)], key=lambda s: NODE[s][0])      # gom theo tab, đỡ đổi tab / vuốt qua lại
        plan = list(zip(free, todo))
        self.say("sẽ gán %d skill, đừng chạm màn hình" % len(plan))
        done, bad = 0, ""
        if not self.press(*self._at(2192, 1005)):               # nút Đặc Kỹ
            return self.say("không chạm được: kiểm tra Trợ năng")
        self.sleep(1.5)
        try:
            high = int(TF._java("high"))
            if EYE.odd(self.ratio, high):
                EYE.settle((1955, 101), self.ratio, high)       # cả bảng nằm lệch thì mọi chỗ bấm dời theo
        except Exception:
            pass
        for i, sid in plan:
            self.last = None
            got = self._assign(i, sid)
            if got != sid and (got is None or self.last[:3] == (1, 1, i)) and self._ok():
                # làm lại 1 lần, qua 2 tab khác (hệ khắc thì tab không mở) để skill chọn về skill đầu, không chạm trùng
                self.row = self.end = None
                self.slow = 1
                if all(self._open_tab(t) for t in (WATER, TURN1, FIRE) if t != NODE[sid][0]):
                    got = self._assign(i, sid)
            if got != sid:
                if got is not None:
                    bad = "phím %d ra %s thay vì %s" % (self.last[2], skill_name(got) if got else "trống", skill_name(sid))
                else:
                    bad = self.why or "game không nhận %s" % skill_name(sid)
                break
            done += 1
            self.say("phím %d: %s" % (i, skill_name(sid)))
        if self._ok():
            self._tap(1955, 100, 0.5)                                  # đóng bảng
        self.say(("✅ đã gán %d skill" % done if done else "chưa gán được skill nào") +
                 (" · ngưng: " + bad if bad else "") + more)


def _swipe(x1, y1, x2, y2):
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").swipe(float(x1), float(y1), float(x2), float(y2)))
    except Exception:
        return False


def _drag(x1, y1, x2, y2, ms):
    try:
        from java import jclass
        return bool(jclass("com.fen.tsrealm.TapService").drag(float(x1), float(y1), float(x2), float(y2), int(ms)))
    except Exception:
        return False


_RUN = None


def running():
    return _RUN is not None and _RUN.running


def toggle(tap):
    """Bấm ⚙: chạy; đang chạy thì dừng. -> (ok, câu báo)."""
    global _RUN
    from . import tap_fight as TF
    from . import vpn_tap as V
    if running():
        _RUN.stop = True
        return True, "đang dừng"
    from . import tap_daily
    if tap_daily.running():
        return False, "đang làm Daily, đợi xong đã"
    if tap is None or not tap.c.alive:
        return False, "chưa thấy game nối server (bật VPN trước khi đăng nhập game)"
    if not tap.c.signed:
        return False, "bản game này không cần cài phím"
    if not TF.ready():
        return False, "bật Trợ năng cho TS Realm trước"
    if V.AUTO["on"] and tap.fighter is not None and tap.fighter.battle:
        return False, "đang trong trận, đánh xong hãy bấm"
    _RUN = Setup(tap)
    _RUN.running = True
    threading.Thread(target=_RUN.run, daemon=True, name="tap-setup").start()
    return True, "bắt đầu"
