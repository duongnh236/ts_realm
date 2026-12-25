"""🎪 Event bằng Trợ năng (game 2.7 khoá gói tin): bot bấm nút trong game, tiến độ đọc từ gói qua VPN như logic cũ
(legend_events). Đo trên máy thật 25/12, màn 2400x1080.

🥊 Lôi Đài 40 tầng (40 NPC): S.Kiện -> Vào (C:4d-03 ``04 00``, sang map 10991) -> chạm Chủ Đài Chiến -> Nói -> hộp thoại
S:02-0a ``\\x01M`` -> Tự đánh: server tự mở trận từng tầng, 5 giây một trận; thua thì server ngừng, mở lại NPC.

Hộp thoại ``\\x01M`` của game: nút xếp 2 cột từ trên xuống, hàng cuối luôn ở y 936 (đo hộp 3, 5 và 6 nút), nên chỗ bấm tính
từ danh sách nút server gửi chứ không ghi cứng.
"""
from __future__ import annotations

import re
import time

from . import legend_events as E
from .legend_luanhoi import chat_cmd

LEFT_Y, LEFT_X = (322, 414, 505, 597, 689), 1438     # cột "Theo giờ" của bảng Hoạt động: các dòng, nút Vào
ICON_X = (1172, 1226, 1280, 1334)                    # 4 icon quà của dòng: để biết dòng nào là event nào
LD_ICONS = ((139, 210, 118), (220, 183, 178), (127, 140, 130), (181, 182, 191))
SEE = {"loidai%d" % k: [(x, y, 36, 36, c) for x, c in zip(ICON_X, LD_ICONS)] for k, y in enumerate(LEFT_Y)}
LD_MASTER, LD_SAY = (1770, 335), (2158, 822)         # Chủ Đài Chiến lúc vừa được đưa tới, nút Nói (hàng 2 nút)
LD_WIN = re.compile("(?:ชนะชั้นที่|[Tt]hắng tầng|[Qq]ua tầng)\\s*(\\d+)")   # server đang dịch dần chữ Thái sang tiếng Việt
EVENTS, MENU = (2190, 630), (2330, 1010)
COLS, LAST, ROW = (974, 1670), 936, 91


def button_at(i, n):
    """Tâm nút thứ ``i`` (từ 0) trong hộp thoại ``n`` nút."""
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
        btns = [c for _lab, c in E.menu_buttons(text)[1]]
        if cmd not in btns:
            self.why = "hộp thoại không có nút cần bấm"
            return False
        xy, want = button_at(btns.index(cmd), len(btns)), chat_cmd(cmd)
        for _i in range(3):
            t0 = time.time()
            if not self._tap(*xy, wait=0.1):
                return False
            b = self.sent(0x02, 0x02, t0, 2.5)
            if b is not None:
                if bytes(b[:len(want) - 2]) == want[:-2]:
                    return True
                self.why = "bấm nhầm nút trong hộp thoại"
                return False
        self.why = self.why or "bấm nút trong hộp thoại mà game không gửi lệnh"
        return False

    # ---- 🥊 40 NPC
    def loidai(self):
        self.inside = True                                      # chạm hụt NPC là nhân vật bước đi: không tính là lỗi
        try:
            return self._loidai()
        finally:
            self.inside, self.began = False, time.time()

    def _loidai(self):
        f, most = self.t.fighter, self.opts.get("max_losses", 3)
        tries = 0
        while True:
            text = self.ask_loidai()
            if text is None:
                return False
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
                if not self._tap(*LD_MASTER, wait=0.9):
                    return None
                if self.t.c.pos == p0 and not self._tap(*LD_SAY, wait=0.1):
                    return None
                if self._until(lambda: self.heard(t0, is_ld), 4.0) is None:
                    return None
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
        if not self.menu() or not self.tap_see(EVENTS, "hoatdong"):
            return False
        got = self.see(*SEE)
        if got is None:
            return False
        k = next((k for k in range(len(LEFT_Y)) if got["loidai%d" % k]), None)
        if k is None:
            self.why = "bảng Hoạt động hôm nay không có 40 NPC"
            self.shut((2002, 66), "hoatdong")
            return False
        b = self.press_send((LEFT_X, LEFT_Y[k]), "hoatdong", 0x4D, 0x03)
        if b is None:
            self.why = "40 NPC chưa mở (mở thứ 2 và thứ 6, 08:00 tới 23:00)"
            self.shut((2002, 66), "hoatdong")
            return False
        if bytes(b[:2]) != b"\x04\x00":
            self.why = "bấm nhầm dòng trong bảng Hoạt động"
            return False
        if not self._until(lambda: self.t.c.scene == E.LD_SCENE, 20.0):
            self.why = self.why or "40 NPC: server không đưa tới Lôi Đài"
            return False
        self.sleep(2.5)                                         # đợi game vẽ map
        return self._ok()
