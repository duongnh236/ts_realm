"""📅 PB tuần đặc biệt (Bách Chiến Đặc Biệt) bằng Trợ năng. Đo từ file VPN 28/12, Dương đi tay trọn 40 ải:

Ph.Bản -> tab Tuần -> Ải đặc biệt (C:02-02 ``BC_INFO``, server trả ``\\x01N<ải kế>\\x1f40\\x1f…\\x1f<đã qua>``) -> nút vào đánh
(``BC_START <ải>``) -> trận. Từ đó server tự làm hết: thắng thì gửi ``\\x01N`` mới, đếm ngược 5 giây rồi tự mở ải kế, tới ``\\x01N41``.
Lúc đếm ngược có nút Đánh tiếp ngay và Tạm dừng: bot không bấm gì cả.

Nút vào đánh là "Bắt đầu (đ…" ở góc phải dưới bảng (ảnh 28/12). Bấm trúng hay không thì biết qua gói ``BC_START``. Dò không ra thì nhờ người
chơi bấm nút đó 1 lần, bot làm tiếp phần còn lại.
"""
from __future__ import annotations

import time

from . import legend_events as E
from . import tap_eye as EYE
from .legend_luanhoi import chat_cmd

TAB, SPECIAL = (1186, 172), (815, 787)      # tab Tuần của bảng Phó bản, nút Ải đặc biệt
GO = (1876, 940)                            # nút Bắt đầu
# 20 ải trên bản đồ, đo trên ảnh 28/12 (trang 2 là ải 21-40, cùng chỗ); mũi tên qua trang 1 / trang 2 cạnh tên bản đồ
STAGE = ((800, 292), (712, 396), (722, 517), (912, 500), (1078, 490), (1089, 634), (1139, 748), (1323, 718), (1446, 619), (1283, 517),
         (1192, 414), (1243, 294), (1446, 358), (1639, 396), (1837, 373), (1687, 492), (1697, 596), (1914, 562), (1823, 682), (1686, 777))
PAGE = ((1575, 277), (1945, 277))
PASSED = ("~Đã vượt tuần này",), 929, 975   # dòng chữ của ải đang chọn khi đã qua rồi (đánh lại không có quà)
GO_WORDS = (("Bắt đầu", "Khiêu chiến", "Vào đánh"), ("Bắt Đầu", "Khiêu Chiến", "Thách đấu"), ("Chiến đấu", "Đánh ngay", "Đánh ải"),
            ("~Bắt đầu", "~Khiêu chiến", "~Vào đánh"), ("Vào ải", "Vào trận", "Đánh"))
BY_HAND = 180                               # giây đợi người chơi bấm giúp nút vào đánh
NEXT = 40                                   # server đếm 5 giây rồi mở ải kế; quá chừng này mà không có trận là nó đã ngừng


def _news(r, since):
    """Bảng tiến độ mới nhất server gửi sau ``since``: (ải kế, tổng, {ải đã qua}) hoặc None."""
    for at, s in reversed(list(r.msgs)):
        if at >= since and s.startswith("\x01N"):
            return E.parse_bc(s)
    return None


def _show(r, inf, **more):
    """Tiến độ cho trang 📅 PB tuần của app."""
    st = r.opts.get("status")
    if st is None:
        return
    if inf:
        nxt, total, done = inf
        rows = st.setdefault("stages", {})
        for i in range(1, total + 1):
            rows.setdefault(i, {"done": 0})
            if i in done or i < nxt:
                rows[i]["done"] = 1
        st["current"] = nxt if nxt <= total else None
    st.update(more)


def _open(r):
    """Mở bảng Ải đặc biệt. -> (ải kế, tổng, đã qua), None = lỗi."""
    if not r.panel_open(TAB, "tab_week"):
        return None
    t0 = time.time()
    b = r.press_send(SPECIAL, "tab_week", 0x02, 0x02, ("Ải đặc biệt",), must=False)
    if b is None:
        return None
    if not bytes(b[1:]).startswith(chat_cmd(E.BC_INFO)[1:-2]):
        r.why = "PB tuần đặc biệt: bấm nhầm nút trong tab Tuần"
        return None
    r._until(lambda: _news(r, t0), 5.0)
    inf = _news(r, t0)
    if inf is None:
        r.why = r.why or "PB tuần đặc biệt: server không gửi bảng 40 ải"
    return inf


def _began(r, since, n0):
    f, want = r.t.fighter, chat_cmd(E.BC_START % 0)[1:-4]         # bỏ byte độ dài và số ải
    return f.battle or f.battles > n0 or any(at >= since and (o, s) == (2, 2) and bytes(b[1:]).startswith(want) for at, o, s, b in list(r.taps.out))


def _passed(r):
    """Ải đang chọn trong bảng là ải đã qua."""
    r.fresh()
    return EYE.ready() and bool(r.spot(*PASSED, None, (60, 30)))


def _pick(r, n):
    """Bảng đang chọn sẵn ải đã qua thì bấm chọn đúng ải ``n``. -> False = chưa chọn được."""
    if not _passed(r):
        return True
    r.say("chọn ải %d" % n)
    for _k in range(2):
        if not r._tap(*PAGE[n > len(STAGE)], 0.6) or not r._tap(*STAGE[(n - 1) % len(STAGE)], 0.5):
            return False
        if not _passed(r):
            return True
    return False


def _go(r, n):
    """Bấm nút vào đánh ải ``n``. -> True = đã vào trận."""
    f, t0, n0 = r.t.fighter, time.time(), r.t.fighter.battles
    r.sleep(0.5)
    if _pick(r, n) and EYE.ready():
        for near, words in ((True, ("Bắt đầu",)),) + tuple((False, w) for w in GO_WORDS):
            if not r._ok():
                return False
            at = r.spot(words, *GO) if near else r.spot(words, 1200, 640, None, (430, 230), 0.8)
            if at is None:
                continue
            r.say("🔎 bấm nút giống %s (%.2f)" % r.eyed)
            if not r.press(*at):
                return False
            if r._until(lambda: _began(r, t0, n0), 3.0):
                break
    if not _began(r, t0, n0):
        r.say("👉 chưa nhận ra nút vào đánh: fen bấm giúp nút đó 1 lần, bot làm tiếp")
        _show(r, None, state="Đang đợi fen bấm nút vào đánh")
        if not r._until(lambda: _began(r, t0, n0), BY_HAND):
            r.why = r.why or "PB tuần đặc biệt: chưa bấm được nút vào đánh"
            return False
    if r._until(lambda: f.battle or f.battles > n0, 15.0):
        return True
    why = r.heard(t0, lambda s: not s.startswith("\x01") and len(s) < 200)
    r.why = r.why or "PB tuần đặc biệt: ải %d không vào được trận%s" % (n, ": " + why[:100] if why else "")
    return False


def _ride(r, inf):
    """Server đang tự mở từng ải: theo dõi tới khi nó ngừng. -> bảng tiến độ cuối, None = phải dừng."""
    f, idle, since = r.t.fighter, time.time(), time.time()
    while time.time() - idle < NEXT:
        if not r._ok():
            return None
        if f.battle:
            idle = time.time()
        new = _news(r, since)
        if new and new[0] > inf[0]:
            r.say("✓ PB tuần đặc biệt qua ải %d/%d" % (new[0] - 1, new[1]))
            inf, idle = new, time.time()
            _show(r, inf, state="Đang đánh ải %d/%d" % (inf[0], inf[1]))
            if inf[0] > inf[1]:
                return inf
        elif not f.battle and f.result == "lost" and time.time() - idle > 8:
            return inf
        r.sleep(0.3)
    return inf


def special(r):
    """Đi PB tuần đặc biệt từ ải kế tới ải 40 với tổ đội đang có. -> True = xong hoặc thôi, False = lỗi (``r.why``)."""
    most, lost, idle = r.opts.get("max_losses", 3), 0, 0
    while True:
        inf = _open(r)
        if inf is None:
            return False
        nxt, total, _done = inf
        _show(r, inf, state="Ải kế %d/%d" % (min(nxt, total), total))
        if nxt > total:
            r.done.append("PB tuần đặc biệt đủ %d ải" % total)
            r.say("✓ PB tuần đặc biệt: tuần này đã qua đủ %d ải" % total)
            return _shut(r)
        if most and lost >= most or idle >= 3:
            r.skip.append("PB tuần đặc biệt: %s, đang ở ải %d" % ("thua %d lần nên thôi" % lost if most and lost >= most else
                                                                  "server không mở ải kế", nxt))
            return _shut(r)
        r.say("📅 PB tuần đặc biệt: vào ải %d/%d" % (nxt, total))
        r.inside, r.pb_open = True, False               # bảng tự đóng khi vào trận
        try:
            if not _go(r, nxt):
                return False
            end = _ride(r, inf)
        finally:
            r.inside, r.began = False, time.time()
        if end is None:
            r.say("server vẫn tự mở ải kế: muốn thôi hẳn thì bấm Tạm dừng trong game")
            return False
        idle = 0 if end[0] > nxt else idle + 1
        if end[0] <= end[1] and r.t.fighter.result == "lost":
            lost, idle = lost + 1, 0
            _show(r, end, losses=lost)
            r.say("✗ PB tuần đặc biệt thua ải %d, lần %d%s" % (end[0], lost, "/%d" % most if most else ""))
        r.sleep(1.5)
        r.clear()                                       # bảng tiến độ / bảng kết quả còn che thì đóng


def _shut(r):
    """Đóng bảng 40 ải (nếu có) rồi tới bảng Phó bản."""
    r.clear()
    r.pb_open = bool((r.see("pb") or {}).get("pb"))
    return r._ok()
