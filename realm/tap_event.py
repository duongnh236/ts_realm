"""🎪 Event bằng Trợ năng (game 2.7 khoá gói tin): bot bấm nút trong game, tiến độ đọc từ gói qua VPN như logic cũ
(legend_events). Đo trên máy thật 25/12, màn 2400x1080.

🥊 Lôi Đài 40 tầng (40 NPC): S.Kiện -> Vào (C:4d-03 ``04 00``, sang map 10991) -> chạm Chủ Đài Chiến -> Nói -> hộp thoại
S:02-0a ``\\x01M`` -> Tự đánh: server tự mở trận từng tầng, 5 giây một trận; thua thì server ngừng, mở lại NPC.

🕳 Vực Sâu Địa Tầng: Vào (``0c 01``, không đổi map) -> bảng tháp -> Bắt đầu (C:30-01 tầng) -> hộp "Tầng n" -> Chiến đấu.
🗼 Tháp Luân Hồi: Vào (``0d 01``, sang map 60981, tải 10-20 giây) -> chạm Ma Vương Chuyển Sinh -> cùng bảng tháp đó.
Thắng thì không có bảng kết quả, 2-3 giây sau bảng tháp tự mở lại ở tầng kế. Số tầng đã qua tuần này = bộ đếm 0x02c3
(cũng là ``w`` trong ``\\x01oT``; ``b`` không phải: b50 mà bảng ghi "Tầng 1"). KHÔNG BAO GIỜ bấm quanh (120,514): hộp "Mở
khóa (350 TSL)" của game hiện ở mép trái lúc mở tháp.

Hộp thoại ``\\x01M`` của game: nút xếp 2 cột từ trên xuống, hàng cuối luôn ở y 936 (đo hộp 3, 5 và 6 nút), nên chỗ bấm tính
từ danh sách nút server gửi chứ không ghi cứng.
"""
from __future__ import annotations

import re
import struct
import time

from . import legend_events as E
from . import tap_eye as EYE
from . import tap_place as PL
from .legend_luanhoi import SCENE as LH_SCENE
from .legend_luanhoi import chat_cmd, floor_done

# event -> chữ tên dòng trong bảng (game có thể cắt đuôi tên dài; Đường 40 ải đổi tên theo ngày)
NAME = {"loidai": "~40 NPC", "dianguc": "~18 Tầng Địa Ngục", "thienduong": "~18 Tầng Thiên Đường", "thiengioi": ("~Đường Thiên Giới", "~Đường Địa Ngục"),
        "world": "~Boss TG", "tamgioi": "~Vượt Tam Giới 20 Cửa", "x10": "~Boss Đặc Biệt", "vucsau": "~Vực Sâu Địa Tầng", "tower": "~Tháp Luân Hồi"}
LEFT_Y, LEFT_X = (322, 414, 505, 597, 689), 1438     # cột "Theo giờ" của bảng Hoạt động: các dòng, nút Vào
RIGHT_Y, RIGHT_X = (328, 434, 542, 650, 758, 865), 1938     # cột "Vào cả ngày": dòng hết lượt bị game đẩy xuống cuối
# event -> màu các icon quà của dòng (ô 36x36): thứ tự dòng đổi theo ngày và theo lượt còn, nên phải nhận bằng icon
LEFT = {"loidai": ((1172, (140, 210, 118)), (1226, (221, 183, 178)), (1280, (128, 140, 130)), (1334, (181, 183, 191))),
        "dianguc": ((1172, (169, 149, 129)), (1226, (154, 101, 116)), (1280, (180, 178, 186)), (1334, (176, 162, 193))),
        "thienduong": ((1172, (169, 149, 129)), (1226, (233, 222, 195)), (1280, (180, 178, 186)), (1334, (176, 162, 193))),
        "thiengioi": ((1172, (169, 149, 130)), (1226, (193, 165, 117)), (1280, (182, 184, 191)), (1334, (221, 183, 178)))}
RIGHT = {"world": ((1618, (179, 177, 187)), (1669, (181, 185, 177))), "tamgioi": ((1618, (114, 135, 165)), (1669, (203, 191, 186))),
         "x10": ((1618, (89, 162, 157)), (1669, (202, 143, 90))), "vucsau": ((1618, (115, 149, 76)), (1669, (206, 187, 218))),
         "tower": ((1618, (217, 181, 116)), (1669, (236, 241, 248)))}
SEE = {"noi_ld": [(2158, 790, 30, 8, (251, 250, 252)), (2184, 822, 30, 8, (83, 83, 161))]}      # nút Nói, hàng 2 nút
SEE["bangthap"] = [(920, 866, 60, 6, (170, 210, 247)), (1300, 96, 60, 16, (133, 196, 247))]           # Bắt đầu, khung bảng
SEE["hoptang"] = [(1434, 852, 60, 6, (146, 196, 244)), (964, 852, 60, 6, (192, 195, 197)), (1300, 886, 30, 16, (61, 155, 238))]            # Chiến đấu, Hủy
SEE["hop350"] = [(300, 470, 60, 8, (178, 215, 248)), (300, 350, 40, 8, (234, 240, 247))]
AD_X = (354, 330)                                    # nút Mở khóa ở x 0-384, y 464-566: bot không bấm gì trong vùng đó
START, FIGHT, TOWER_X, LH_NPC = (920, 896), (1434, 886), (1852, 114), (1450, 510)
LH_HOME, FIGHT_NO = (760, 226), (964, 886)
# hộp "Tầng n" cao thấp theo chữ và quà bên trong nên hàng nút xê dịch dọc (tầng 20 không có thưởng, 27/12: cao hơn 48 px)
BOX_MOVES = sorted(range(-140, 101, 2), key=abs)
TOWERS = {"vucsau": ("Vực Sâu", b"\x0c\x01"), "tower": ("Luân Hồi", b"\x0d\x01")}
TOP = 100
KEYS = ("loidai", "vucsau", "tower", "tamgioi", "dianguc", "thienduong", "thiengioi")
OLD = KEYS[3:]                                       # chạy bằng logic cũ qua tap_old
ROWS = {}                                            # event -> [(tên vùng icon, tên vùng nút Vào sáng, tâm nút)]
for _side, _ys, _x, _dy, _top, _c in ((LEFT, LEFT_Y, LEFT_X, 0, 22, (184, 219, 249)), (RIGHT, RIGHT_Y, RIGHT_X, 25, 22, (182, 218, 249))):
    for _k, _y in enumerate(_ys):
        SEE["vao%d_%d" % (_x, _k)] = [(_x, _y - _top, 60, 6, _c)]
        for _n, _icons in _side.items():
            SEE["%s_%d" % (_n, _k)] = [(x, _y + _dy, 36, 36, c) for x, c in _icons]
            ROWS.setdefault(_n, []).append(("%s_%d" % (_n, _k), "vao%d_%d" % (_x, _k), (_x, _y)))
for _k, _y in enumerate(LEFT_Y):                     # dòng không có icon quà (Nhị Kiều)
    SEE["trong_%d" % _k] = [(x, _y, 36, 36, (236, 241, 248)) for x in (1172, 1226, 1280, 1334)]
LD_MASTER, LD_SAY = (1770, 335), (2158, 822)         # Chủ Đài Chiến lúc vừa được đưa tới, nút Nói (hàng 2 nút)
LD_WIN = re.compile("(?:ชนะชั้นที่|[Tt]hắng tầng|[Qq]ua tầng)\\s*(\\d+)")   # server đang dịch dần chữ Thái sang tiếng Việt
EVENTS, MENU = (2190, 630), (2330, 1010)
COLS, LAST, ROW = (974, 1670), 936, 91


def button_at(i, n):
    """Tâm nút thứ ``i`` (từ 0) trong hộp thoại ``n`` nút. Hơn 6 nút thì trang đầu chỉ có 5 nút + "Khác": nút sau -> None."""
    if n > 6:
        if i >= 5:
            return None
        n = 6
    return COLS[i % 2], LAST - ROW * ((n + 1) // 2 - 1 - i // 2)


class Events:
    """Phần event của tap_daily.Daily."""

    def hear(self, pkt):
        """Nhớ chữ server gửi (gọi với mọi gói S:02-0a): (giờ, chữ)."""
        r = E.parse_msg(pkt)
        if r:
            self.msgs.append((time.time(), r[1]))
            del self.msgs[:-60]

    def heard(self, since, cond):
        return next((s for at, s in self.msgs if at >= since and cond(s)), None)

    def click(self, text, cmd):
        """Bấm nút có lệnh ``cmd`` trong hộp thoại ``text``; hụt chạm thì bấm lại. Chỉ đúng khi game gửi đúng lệnh đó."""
        labs = E.menu_buttons(text)[1]
        btns = [c for _lab, c in labs]
        if cmd not in btns:
            self.why = "hộp thoại không có nút cần bấm"
            return False
        xy, want = button_at(btns.index(cmd), len(btns)), chat_cmd(cmd)
        if xy is None:
            self.why = "nút cần bấm nằm ở trang Khác của hộp thoại"
            return False
        lab = EYE.readable(labs[btns.index(cmd)][0])
        for _i in range(3):
            t0 = time.time()
            if not self._tap(*xy, wait=0.1, where=PL.LOW, word=("~" + lab,) if lab else None, must=False):
                return False
            b = self.sent(0x02, 0x02, t0, 2.5)
            if b is not None:
                if bytes(b[:len(want) - 2]) == want[:-2]:
                    return True
                self.why = "bấm nhầm nút trong hộp thoại"
                return False
        self.why = self.why or "bấm nút trong hộp thoại mà game không gửi lệnh"
        return False

    def named_row(self, name):
        """Tìm dòng bằng tên event rồi tìm chữ Vào ở cuối dòng đó. -> như ``find_row``, None = không thấy tên."""
        left = name in LEFT
        words = NAME[name] if isinstance(NAME[name], tuple) else (NAME[name],)
        at = self.spot(words, *((880, 505) if left else (1660, 590)), None, (170, 130) if left else (100, 175))
        if at is None:
            return None
        y = PL.back(*at, self.ratio)[1] + (15 if left else 20)
        go = self.spot(("Vào",), LEFT_X if left else RIGHT_X, y, None, (30, 15), 0.66)        # chỗ này chỉ có thể là Vào hoặc chữ xám "Hết lượt", "Còn 3 giờ"
        return PL.back(*go, self.ratio) if go else "tắt"

    def find_row(self, name):
        """Mở bảng Hoạt động, tìm dòng ``name``. -> tâm nút Vào, "tắt" = dòng không bấm được (hết lượt, chưa mở), None = lỗi."""
        if not self.menu() or not self.tap_see(self.icon("sukien", EVENTS), "hoatdong", 0.25, PL.CORNER):
            return None
        rows, self.row_missing = ROWS[name], False
        for _i in range(2):
            xy = self.named_row(name) if self.eye else None
            if xy is not None:
                return xy
            got = self.see(*[n for row in rows for n in row[:2]])
            if got is None:
                return None
            for icon, lit, xy in rows:
                if got[icon]:
                    return xy if got[lit] else "tắt"
            self.sleep(1.0)                                     # icon có lúc tải chậm hơn bảng
        self.why, self.row_missing = "không thấy dòng cần bấm trong bảng Hoạt động", True
        return None

    def find_blank(self):
        """Dòng Nhị Kiều: dòng duy nhất của cột trái không có icon quà mà nút Vào sáng (ảnh cả 7 ngày). Icon tải chậm thì dòng
        khác cũng trông trống, nên phải thấy đúng 1 dòng như vậy ở 2 lần nhìn cách nhau 2 giây. -> tâm nút hoặc None."""
        self.row_missing = False
        if not self.menu() or not self.tap_see(self.icon("sukien", EVENTS), "hoatdong", 0.25, PL.CORNER):
            return None
        last = None
        for _i in range(4):
            self.sleep(2.0)
            got = self.see(*["%s%d" % (n, k) for k in range(len(LEFT_Y)) for n in ("trong_", "vao%d_" % LEFT_X)])
            if got is None:
                return None
            rows = [k for k in range(len(LEFT_Y)) if got["trong_%d" % k] and got["vao%d_%d" % (LEFT_X, k)]]
            if len(rows) == 1 and rows == last:
                return LEFT_X, LEFT_Y[rows[0]]
            last = rows
        self.why, self.row_missing = "không thấy dòng Nhị Kiều đang mở trong bảng Hoạt động", True
        return None

    def old(self, mode):
        """Event còn lại: logic cũ, mỗi lệnh đổi thành cú bấm (tap_old)."""
        from . import tap_old
        return tap_old.run(self, mode, str(self.opts.get("path") or ""))

    # ---- 🥊 40 NPC
    def loidai(self):
        self.inside = True                                      # chạm hụt NPC là nhân vật bước đi: không tính là lỗi
        try:
            return self._loidai()
        finally:
            self.inside, self.began = False, time.time()

    def _loidai(self):
        f, most = self.t.fighter, self.opts.get("max_losses", 3)
        tries, self.closed = 0, False
        while True:
            text = self.ask_loidai()
            if text is None:
                if not self.closed:
                    return False
                self.skip.append("40 NPC chưa mở (mở thứ 2 và thứ 6, 08:00 tới 23:00)")
                return True
            m = E.parse_ld(text)
            if m["all"]:
                self.click(text, E.LD_CLOSE)
                self.why = ""
                self.done.append("40 NPC đủ 40 tầng")
                self.say("✓ 40 NPC đã qua đủ 40 tầng")
                return True
            if most and self.ld_lost >= most:
                self.click(text, E.LD_CLOSE)
                self.why = ""
                self.skip.append("40 NPC: thua %d lần nên thôi, đang ở tầng %s" % (self.ld_lost, m["next"] or "?"))
                return True
            self.say("🥊 40 NPC: tầng kế %s/%d" % (m["next"] or "?", m["total"]))
            t0, n0 = time.time(), f.battles
            if not self.click(text, E.LD_AUTO):
                return False
            if not self._until(lambda: f.battle or f.battles > n0, 12.0):
                self.why = self.why or "40 NPC: bấm Tự đánh mà không vào trận"
                return False
            won = self.climb(t0, m["next"] or 1)
            if won is None:
                self.say("server vẫn tự mở trận kế: muốn thôi hẳn thì rời đài trong game")
                return False
            if f.result == "lost":
                self.ld_lost, tries = self.ld_lost + 1, 0
                self.say("✗ 40 NPC thua, lần %d%s" % (self.ld_lost, "/%d" % most if most else ""))
            elif won:
                tries = 0
            else:
                tries += 1
                if tries >= 3:
                    self.why = "40 NPC: server không mở trận kế"
                    return False
            self.sleep(1.5)

    def climb(self, t0, floor):
        """Server đang tự mở trận: đợi tới khi nó ngừng (thua, xong 40 tầng). -> số tầng vừa qua, None = phải dừng."""
        f, n, idle, seen = self.t.fighter, 0, time.time(), t0
        while time.time() - idle < 15:
            if not self._ok():
                return None
            if f.battle:
                idle = time.time()
            for at, s in list(self.msgs):
                w = LD_WIN.search(s) if at > seen else None
                if w:
                    seen, idle, n, floor = at, time.time(), n + 1, int(w.group(1))
                    self.say("✓ 40 NPC qua tầng %d" % floor)
            if floor >= E.LD_TOTAL and n or self.heard(t0, lambda s: E._LD_ALL in s):
                self.sleep(1.5)
                break
            if not f.battle and f.result == "lost" and time.time() - idle > 3:
                break
            self.sleep(0.2)
        return n

    def ask_loidai(self):
        """Tới đài (nếu chưa ở đó), mở hộp thoại của Chủ Đài Chiến. -> chữ hộp thoại, None = lỗi."""
        for k in range(3):
            if (k or self.t.c.scene != E.LD_SCENE) and not self.go_loidai():        # hụt 1 lần: bay lại cho đúng chỗ đứng
                return None
            for _i in range(2):
                got = self.see("menu")
                if got is None:
                    return None
                if got["menu"] and not self._tap(*MENU, wait=0.6):  # menu đang mở che NPC
                    return None
                t0, p0 = time.time(), self.t.c.pos
                is_ld = lambda s: s.startswith("\x01M") and E.parse_ld(s)
                if not self._tap(*LD_MASTER, wait=0.5):
                    return None
                if self.wait_see("noi_ld", 2.0) and not self._tap(*LD_SAY, wait=0.1):
                    return None
                if not self._ok() or self._until(lambda: self.heard(t0, is_ld), 4.0) is None:
                    return None
                self.why = ""
                text = self.heard(t0, is_ld)
                if text:
                    self.sleep(0.8)                             # đợi hộp vẽ xong
                    return text
                if self.t.c.pos != p0:
                    break
        self.why = self.why or "40 NPC: không mở được hộp thoại Chủ Đài Chiến"
        return None

    def go_loidai(self):
        # đang đứng ở đài mà bấm Vào lần nữa thì server đưa về đúng chỗ đứng cạnh NPC (chưa thử thật)
        xy = self.find_row("loidai")
        if xy is None and not self.row_missing:
            return False
        if xy is None or xy == "tắt":
            self.closed, self.why = True, ""
            self.shut((2002, 66), "hoatdong")
            return False
        b = self.press_send(xy, "hoatdong", 0x4D, 0x03)
        if b is None:
            return False
        if bytes(b[:2]) != b"\x04\x00":
            self.why = "bấm nhầm dòng trong bảng Hoạt động"
            return False
        if not self._until(lambda: self.t.c.scene == E.LD_SCENE, 20.0):
            self.why = self.why or "40 NPC: server không đưa tới Lôi Đài"
            return False
        self.sleep(2.5)                                         # đợi game vẽ map
        return self._ok()

    # ---- 🕳 Vực Sâu, 🗼 Luân Hồi
    def tower(self, name):
        """Leo tháp từ tầng kế tới tầng fen đặt; thua đủ số lần fen cài thì thôi."""
        self.inside = True
        try:
            return self._tower(name)
        finally:
            self.inside, self.began = False, time.time()

    def _tower(self, name):
        f, title = self.t.fighter, TOWERS[name][0]
        most, top = self.opts.get("max_losses", 3), min(TOP, self.opts.get("to_floor") or TOP)
        n = 0
        if not self.open_tower(name):
            return False
        while True:
            fl = (floor_done(self.t.c) or 0) + 1
            end = "đã tới tầng %d" % (fl - 1) if fl > top else "thua %d lần nên thôi, đang ở tầng %d" % (self.tw_lost[name], fl) \
                if most and self.tw_lost[name] >= most else ""
            if end:
                (self.done if n else self.skip).append("%s: %s" % (title, end))
                self.say("%s: %s" % (title, end))
                if name == "tower" and self.press_send(LH_HOME, "bangthap", 0x02, 0x02) is not None:   # Rời thành
                    self.sleep(3.0)
                elif not self.shut(TOWER_X, "bangthap"):
                    return False
                if (self.see("hop350") or {}).get("hop350"):    # hộp "Mở khóa (350 TSL)" còn nằm lại: bấm X của nó
                    self._tap(*AD_X, wait=0.5)
                return self._ok()
            t0, n0, b0 = time.time(), len(self.got), f.battles
            b = self.press_send(START, "bangthap", 0x30, 0x01)
            if b is None:
                return False
            fl = struct.unpack_from("<I", b)[0] if len(b) >= 4 else fl      # tầng game thật sự mở
            if not self.fight_box("%s tầng %d" % (title, fl)):
                return False
            r = self.reply(0x30, 0x01, n0, 8.0)
            if r is None or r[:1] != b"\0":
                self.why = "%s tầng %d không vào được%s" % (title, fl, " (mã %d)" % r[0] if r else "")
                return False
            self.say("⚔ %s tầng %d" % (title, fl))
            res = lambda: next((x for o, s, x in self.got[n0:] if (o, s) == (0x30, 0x02) and len(x) >= 5), None)
            over = [0.0]

            def ended():                                        # hết trận 20 giây mà không có gói kết quả: mở lại bảng xem
                if f.battle or f.battles == b0:
                    over[0] = 0.0
                elif not over[0]:
                    over[0] = time.time()
                return res() or over[0] and time.time() - over[0] > 20
            if not self._until(ended, 900):
                self.why = self.why or "%s tầng %d: quá giờ" % (title, fl)
                return False
            r = res()
            won = bool(r[4]) if r else (floor_done(self.t.c) or 0) >= fl
            if won:
                n += 1
                self.say("✓ %s qua tầng %d, %d giây" % (title, fl, time.time() - t0))
            else:
                self.tw_lost[name] += 1
                self.say("✗ %s thua tầng %d, lần %d%s" % (title, fl, self.tw_lost[name], "/%d" % most if most else ""))
            # thắng thì bảng tự mở lại; chưa rõ lúc thua có tự mở không nên không thấy thì mở lại từ đầu
            if not self.wait_see("bangthap", 10.0 if won else 6.0):
                self.why = ""
                if not self._ok() or not self.open_tower(name):
                    return False
            self.sleep(0.5)

    def box_shift(self):
        """Hộp "Tầng n" đang mở: hàng nút Hủy / Chiến đấu lệch dọc mấy px so với chỗ đo. None = không thấy hộp."""
        if self.eye:
            at = self.spot(("Chiến đấu",), *FIGHT, None, (60, 90))
            if at:
                return round(PL.back(*at, self.ratio)[1] - FIGHT[1])
        cells, k = SEE["hoptang"], self.high / PL.H * PL.grow(self.ratio)
        boxes = []
        for dy in BOX_MOVES:
            for x, y, w, h, _c in cells:
                fx, fy = PL.place(x, y + dy, self.ratio, PL.seen("hoptang"))
                boxes += [int(fx * self.ratio * self.high), int(fy * self.high), max(2, int(w * k)), max(2, int(h * k))]
        v = self.look(boxes)
        if not v or len(v) != 9 * len(BOX_MOVES):
            return None
        far = [max(abs(p - q) for i, c in enumerate(cells) for p, q in zip(v[j + 3 * i:j + 3 * i + 3], c[4])) for j in range(0, len(v), 9)]
        best = min(far)
        return BOX_MOVES[far.index(best)] if best <= 20 else None

    def fight_box(self, title, secs=6.0):
        """Đợi hộp "Tầng n" rồi bấm Chiến đấu tới khi game gửi lệnh."""
        end = time.time() + secs
        while True:
            dy = self.box_shift()
            if dy is not None:
                self.sleep(0.3)
                dy = self.box_shift()                           # hộp vừa bung ra còn nhích
            if dy is not None:
                break
            if not self._ok():
                return False
            if time.time() > end:
                self.see("hoptang")
                self.why = "%s: không thấy hộp Chiến đấu %s" % (title, self.rgb.get("hoptang"))
                return False
            self.sleep(0.1)
        for _k in range(3):
            t0 = time.time()
            if not self._tap(FIGHT[0], FIGHT[1] + dy, wait=0.1):
                return False
            if self.sent(0x02, 0x02, t0, 3.0) is not None:
                return True
            dy = self.box_shift()
            if dy is None:
                break
        self.why = self.why or "%s: bấm Chiến đấu mà game không gửi lệnh" % title
        return False

    def open_tower(self, name):
        title, act = TOWERS[name]
        if name == "vucsau" or self.t.c.scene != LH_SCENE:
            xy = self.find_row(name)
            if xy is None:
                return False
            if xy == "tắt":
                self.why = "%s: nút Vào đang tắt" % title
                self.shut((2002, 66), "hoatdong")
                return False
            b = self.press_send(xy, "hoatdong", 0x4D, 0x03)
            if b is None:
                return False
            if bytes(b[:2]) != act:
                self.why = "bấm nhầm dòng trong bảng Hoạt động"
                return False
        if name == "tower":
            if not self._until(lambda: self.t.c.scene == LH_SCENE, 20.0):
                self.why = self.why or "Luân Hồi: server không đưa tới tháp"
                return False
            for _i in range(8):                                 # màn đen lúc tải map: chạm tới khi game thật sự nói chuyện NPC
                got = self.see("menu", "bangthap")
                if got is None:
                    return False
                if got["bangthap"]:
                    return True
                if got["menu"] and not self._tap(*MENU, wait=0.6):
                    return False
                t0 = time.time()
                if not self._tap(*LH_NPC, wait=0.2):
                    return False
                if self.sent(0x14, 0x01, t0, 3.5) is not None:
                    break
        if self.wait_see("bangthap", 12.0):
            self.sleep(0.5)
            return True
        self.why = self.why and "%s: bảng tháp không mở (%s)" % (title, self.why)
        return False
