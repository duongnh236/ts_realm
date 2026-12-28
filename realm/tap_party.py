"""👥 Mời đội bằng Trợ năng (game 2.7): menu -> Đội -> tab Tìm Người -> Mời vào đội ở đúng dòng có tên cần mời.

Bảng Tìm Người liệt kê người chưa có đội đang đứng cùng map, thứ tự không đoán được, và game chỉ báo mã người (C:0d-07) sau khi đã
bấm. Nên bot phải đọc tên trước: vẽ tên cần mời bằng font giống game (NameArt.java), so hình với từng dòng, không chắc thì không
bấm. Đo trên 2 ảnh của Dương ngày 27/12."""
from __future__ import annotations

import math
import struct
import time

from . import tap_place as PL
from . import tower2k as tk

BUTTON = (1810, 1000)                       # nút Đội trong menu lớn (đo sẵn, bình thường dò theo icon)
TAB, SHUT = 528, (1955, 120)                # cột tab; nút X
TAB4, TAB3 = 660, 526                       # tab Tìm Người khi có / không có tab Xe ngựa
PRESSED, PLAIN, NONE = (198, 215, 245), (155, 154, 216), (64, 60, 144)    # mép trái của tab đang chọn / không chọn / không có tab
SEE = {"doingu": [(900, 120, 60, 10, (53, 153, 237)), (1500, 120, 60, 10, (53, 153, 237)), (520, 850, 60, 10, NONE)],
       "nguoi4": [(434, TAB4, 12, 60, PRESSED)], "nguoi3": [(434, TAB3, 12, 60, PRESSED)], "con4": [(434, TAB4, 12, 60, PLAIN)]}
INVITE, BAND, BLUE = 1793, 32, (180, 217, 249)      # nút Mời: cột, dải sáng cách tâm nút bấy nhiêu px phía trên, màu dải
TOP, BOTTOM = 225, 880                      # tâm dòng nằm ngoài khoảng này thì dòng bị cắt, chưa đọc
NAME = (772, 1068, 36)                      # vùng tên: từ x, tới x (huy hiệu bắt đầu ở 1076), nửa chiều cao quanh tâm dòng
CELL, GRID = 2, 12                          # ô đọc màu (px trên máy đo); chiều cao lưới so hình
SURE, FAINT, APART = 0.6, 0.5, 0.15                     # điểm chắc, điểm thấp nhất để xét; phải hơn tên khác đang có mặt chừng này (tên gần giống nhau: xem pick)
AGAIN, LOOK, ANSWER = 30, 8, 12             # giây: mời lại một người, mở bảng tìm lại, chờ trả lời
PAGES = 8


def ink(cells, wide):
    """Lưới màu [(r, g, b)…] rộng ``wide`` ô -> lưới độ đậm của chữ (0..1), đã cắt sát chữ. None = không có chữ."""
    lum = [0.3 * r + 0.59 * g + 0.11 * b for r, g, b in cells]
    back = sorted(lum)[len(lum) // 2]                   # chữ luôn ít hơn nền
    top = max(abs(v - back) for v in lum)
    if top < 40:
        return None
    return crop([[abs(v - back) / top for v in lum[i:i + wide]] for i in range(0, len(lum), wide)])


def crop(rows):
    ys = [y for y, r in enumerate(rows) if max(r) > 0.4]
    xs = [x for x in range(len(rows[0])) if max(r[x] for r in rows) > 0.4]
    if not ys or not xs:
        return None
    return [r[xs[0]:xs[-1] + 1] for r in rows[ys[0]:ys[-1] + 1]]


def fit(rows, wide):
    """Thu lưới về ``GRID`` hàng x ``wide`` cột, lấy trung bình theo diện tích."""
    def squeeze(v, n):
        out, k = [], len(v) / n
        for i in range(n):
            a, b, s = i * k, (i + 1) * k, 0.0
            for j in range(int(a), min(len(v), math.ceil(b - 1e-9))):
                s += v[j] * (min(b, j + 1) - max(a, j))
            out.append(s / k)
        return out
    cols = list(zip(*[squeeze(r, wide) for r in rows]))
    return [q for c in cols for q in squeeze(c, GRID)]


def alike(a, b, least=0.0):
    """Độ giống của 2 lưới chữ (0..1): tương quan nhân với độ khớp tỉ lệ rộng / cao. Chắc chắn không quá ``least`` thì trả 0 cho lẹ."""
    if not a or not b:
        return 0.0
    ra, rb = len(a[0]) / len(a), len(b[0]) / len(b)
    if min(ra, rb) / max(ra, rb) <= least:
        return 0.0
    wide = max(3, round(GRID * (ra + rb) / 2))
    x, y = fit(a, wide), fit(b, wide)
    mx, my = sum(x) / len(x), sum(y) / len(y)
    top = sum((p - mx) * (q - my) for p, q in zip(x, y))
    low = math.sqrt(sum((p - mx) ** 2 for p in x) * sum((q - my) ** 2 for q in y))
    return max(0.0, top / low) * min(ra, rb) / max(ra, rb) if low else 0.0


def _draw(text):
    try:
        from java import jclass
        v = jclass("com.fen.tsrealm.NameArt").draw(text)
        v = [int(q) for q in v]
    except Exception:
        return None
    w = v[0]
    return [[q / 255 for q in v[i:i + w]] for i in range(2, len(v), w)]


class Inviter:
    """``d``: Daily đang chạy, ``t``: tap_2k.TapTower (biết ai đang ở trong đội)."""

    def __init__(self, d, t, names, draw=_draw):
        self.d, self.t, self.draw = d, t, draw
        self.names = [n for n in dict.fromkeys(str(n or "").strip() for n in names) if n]
        self.ids, self.last, self.state = {}, {}, {}        # tên -> mã người đã mời / giờ mời / dòng hiện trên app
        self.off = set()                                    # tên đã lần ra người khác: không mời nữa
        self.art = {}

    # ---- đội
    def real(self, name):
        """Tên đúng như server gửi; None = game chưa báo có người đó, đừng bấm (dễ nhầm sang người tên gần giống)."""
        want = tk.norm(name)
        return next((n for n in list(self.t._realm_names.values()) if tk.norm(n) == want), None)

    def inside(self, name):
        team, who = set(self.t.party_members), self.ids.get(name)
        ents = {who} if who else {e for e, n in list(self.t._realm_names.items()) if tk.norm(n) == tk.norm(name)}
        return bool(ents & team)

    def left(self):
        return [n for n in self.names if not self.inside(n)]

    def members(self):
        order = list(self.t.party_members)
        return [{"name": n, "kind": "ngoài", "ok": self.inside(n), "pos": order.index(self.ids[n]) + 1 if self.ids.get(n) in order else None,
                 "state": "đã vào đội" if self.inside(n) else self.state.get(n, "chờ tới lượt mời")} for n in self.names]

    # ---- bảng
    def open(self):
        """Mở tab Tìm Người (đang mở thì bấm lại tab cho game làm mới danh sách)."""
        d = self.d
        got = d.see("doingu")
        if got is None:
            return False
        if not got["doingu"]:
            if not d.menu():
                return False
            if not d.tap_see(d.icon("doi", BUTTON), "doingu", where=PL.CORNER):
                return False
        got = d.see("nguoi4", "con4")
        if got is None:
            return False
        four = got["nguoi4"] or got["con4"]
        if d.tap_see((TAB, TAB4 if four else TAB3), "nguoi4" if four else "nguoi3", word=("Tìm Người",)):
            d.sleep(0.4)
            return True
        return False

    def shut(self):
        got = self.d.see("doingu")
        if got and got["doingu"]:
            self.d.shut(SHUT, "doingu")

    def _boxes(self, x0, y0, x1, y1, wide, tall):
        """Chia vùng (px máy đo) thành ``wide`` x ``tall`` ô cho TapService.colors."""
        d = self.d
        (ax, ay), (bx, by) = PL.place(x0, y0, d.ratio), PL.place(x1, y1, d.ratio)
        ax, bx, ay, by = ax * d.ratio * d.high, bx * d.ratio * d.high, ay * d.high, by * d.high
        w, h, out = (bx - ax) / wide, (by - ay) / tall, []
        for r in range(tall):
            for c in range(wide):
                out += [round(ax + (c + 0.5) * w), round(ay + (r + 0.5) * h), max(1, round(w)), max(1, round(h))]
        return out

    def look(self, boxes):
        v = self.d.look(boxes)
        return [tuple(v[i:i + 3]) for i in range(0, len(v), 3)] if v and len(v) == len(boxes) // 4 * 3 else None

    def rows(self):
        """[(y tâm dòng, lưới chữ của tên)] các dòng thấy trọn trong bảng; None = không nhìn được."""
        n = (BOTTOM + 60 - 180) // 4
        v = self.look(self._boxes(INVITE - 60, 180, INVITE + 60, 180 + 4 * n, 1, n))
        if v is None:
            return None
        ys, run = [], []
        for i, c in enumerate(v + [(0, 0, 0)]):
            if max(abs(p - q) for p, q in zip(c, BLUE)) <= 16:
                run.append(i)
            elif run:
                ys.append(180 + 4 * (run[0] + run[-1] + 1) / 2 + BAND)
                run = []
        near = []
        for y in ys:                                    # một nút chỉ có một dải; dải sát nhau là cùng một nút
            if TOP <= y <= BOTTOM and (not near or y - near[-1] > 90):
                near.append(y)
        x0, x1, half = NAME
        wide, tall, boxes = (x1 - x0) // CELL, 2 * half // CELL, []
        for y in near:
            boxes += self._boxes(x0, y - half, x1, y + half, wide, tall)
        v = self.look(boxes) if near else []
        if v is None:
            return None
        return [(y, ink(v[i * wide * tall:(i + 1) * wide * tall], wide)) for i, y in enumerate(near)]

    def pic(self, name):
        if name not in self.art:
            g = self.draw(name)
            self.art[name] = crop(g) if g else None
        return self.art[name]

    def pick(self, rows, name):
        """Dòng nào mang tên ``name``. -> (y hoặc None, điểm cao nhất)."""
        mine = self.pic(self.real(name))
        got = sorted(((alike(g, mine), y, g) for y, g in rows if g), key=lambda q: -q[0])
        if not got or not mine:
            return None, 0.0
        best, y, g = got[0]
        if best < FAINT:
            return None, best
        others = [self.pic(n) for n in {n for n in list(self.t._realm_names.values()) if tk.norm(n) != tk.norm(name)}]
        others = [p for p in others if p]
        for score, _y, seen in got[1:]:                 # dòng khác cũng giống: phải biết đó là tên người nào khác
            if best - score < APART and not any(alike(seen, p, score) > score for p in others):
                return None, best
        lead = APART if best >= SURE else 0.25          # chữ Thái, Hoa: font máy khác font game nên điểm thấp, phải hơn xa mới tin
        for p in others:                                # tên khác gần giống tên này thì chỉ cần hơn chút, vì hình chỉ khác 1, 2 chữ
            rival = alike(g, p, best - lead)
            if best - rival < (0.03 if rival > 0.5 and alike(p, mine) > 0.7 else lead):
                return None, best
        return y, best

    def invite(self, name, y):
        """Bấm Mời ở dòng ``y`` rồi xem game mời ai. -> True = đúng người."""
        d, t = self.d, self.t
        t0 = time.time()
        if not d._tap(INVITE, y, 0.1):
            return False
        b = d.sent(0x0D, 0x07, t0, 2.0) or (d.sent(0x0D, 0x03, t0, 0.1) or b"")[1:]      # người đó xin vào trước: game trả lời luôn
        if len(b) < 8:
            self.state[name] = "bấm Mời mà game không gửi lời mời (không phải đội trưởng, hoặc đội đủ người)"
            return False
        who = bytes(b[:8])
        said = t._realm_names.get(who)
        if said and tk.norm(said) != tk.norm(name):
            self.off.add(name)
            self.state[name] = "bot đọc nhầm sang %s, fen mời tay giúp" % said
            d.say("👥 mời %s mà trúng %s, bot không mời tên này nữa" % (name, said))
            return False
        self.ids[name], self.last[name], t._last_invited = who, time.time(), who
        self.state[name] = "đã mời, chờ đồng ý"
        d.say("👥 đã mời %s" % name)
        return True

    def round(self, go, stop):
        """Mở bảng, mời lần lượt theo thứ tự fen ghi (vào trước đứng trước) những người tới lượt. -> False = không mở được bảng."""
        for name in self.left():
            if name in self.off or time.time() - self.last.get(name, 0) < AGAIN:
                continue
            if go.is_set() or stop.is_set() or not self.d._ok():
                break
            if self.real(name) is None:
                self.state[name] = "game chưa thấy người này: chưa tới đây hoặc sai tên"
                continue
            if not self.find(name, go, stop):
                return False
        return True

    def find(self, name, go, stop):
        """Lật từng trang tìm ``name`` rồi mời. -> False = không mở / không nhìn được bảng."""
        d, t = self.d, self.t
        if not self.open():
            return False
        top, before = 0.0, None
        for _page in range(PAGES):
            rows = self.rows()
            if rows is None:
                return False
            if go.is_set() or stop.is_set() or not d._ok():
                return True
            y, score = self.pick(rows, name)
            top = max(top, score)
            if y is not None:
                if self.invite(name, y):
                    end = time.time() + ANSWER          # đợi người này vào rồi mới mời người kế, để đúng thứ tự trong đội
                    while time.time() < end and not self.inside(name) and not t.invite_note(self.ids[name]) and d._ok() \
                            and not stop.is_set():
                        d.sleep(0.3)
                    note = t.invite_note(self.ids[name])
                    if note and not self.inside(name):
                        self.state[name] = note
                return True
            last = rows[-1][1] if rows else None
            if len(rows) < 3 or before is not None and alike(last, before) > 0.95 or not d._swipe(1300, rows[-1][0], 1300, rows[0][0]):
                break
            before = last
            d.sleep(0.8)
        self.state[name] = "có tên gần giống nhau, bot không dám mời" if top >= FAINT else \
            "chưa thấy trong bảng Tìm Người (chưa tới đây hoặc đang có đội)"
        return True


def gather(d, t, names, go, stop, st, auto=True):
    """Mời tới khi đủ ``names``, hoặc bấm Chốt đội / Chạy luôn, hoặc Dừng. -> đủ đội?"""
    inv, tries = Inviter(d, t, names), 0
    if not inv.names:
        return True
    lead = t.teams.get(t.me)
    if lead is not None and lead != t.me:
        d.why = "đang ở trong đội của người khác: rời đội rồi bấm lại"
        return False
    d.say("👥 mời đội tại chỗ: " + ", ".join(inv.names))
    st.update(phase="gather", state="Đang mời đội")
    said, nxt = {}, 0.0
    try:
        while d._ok() and not stop.is_set() and not go.is_set():
            st.update(members=inv.members(), party_size=len(t.party_members) or 1)
            for m in st["members"]:                     # mỗi thay đổi ghi 1 dòng
                if said.get(m["name"]) != m["state"]:
                    said[m["name"]] = m["state"]
                    if m["state"] != "chờ tới lượt mời":
                        d.say("👥 %s: %s" % (m["name"], m["state"]))
            if not inv.left():
                if auto:
                    return True
            elif time.time() >= nxt:
                fine = inv.round(go, stop)
                inv.shut()
                tries = 0 if fine else tries + 1
                if tries >= 3:
                    d.say("👥 không mở được bảng Đội: %s. Fen mời tay giúp, đủ đội bot chạy tiếp" % d.why)
                nxt = time.time() + (LOOK if tries < 3 else 600)
                if d._ok():
                    d.why = ""
                continue
            d.sleep(0.5)
    finally:
        st.update(members=inv.members(), party_size=len(t.party_members) or 1)
    return not inv.left()


def party(d):
    """Mục "party" của Daily.plan: nút Lập đội ở trang 👥 Tổ đội. -> True = xong, False = ``d.why``."""
    import threading
    from .tap_2k import TapTower, _watch
    o, stop = d.opts, threading.Event()
    st = o["status"]
    d.why, d.inside, t = "", True, TapTower(d)
    threading.Thread(target=lambda: _watch(d, stop), daemon=True, name="tap-party").start()
    try:
        full = gather(d, t, o.get("names") or [], o["go"], stop, st)
        n = len(t.party_members) or 1
    finally:
        stop.set()
        t.detach()
        d.inside, d.began = False, time.time()
    why = d.why
    if d.stop or not d._ok():
        st.update(phase="stopped", state="Dừng: " + (d.why or "đã bấm dừng"))
        return False
    if why:
        st.update(phase="stopped", state="Dừng: " + why)
        d.skip.append("Tổ đội: " + why)
        return True
    st.update(phase="done", state="Đã lập đội %d người%s, chạy phó bản / sự kiện ở mục của nó" % (n, "" if full else " (chốt sớm)"))
    d.done.append("lập đội %d người" % n)
    return True
