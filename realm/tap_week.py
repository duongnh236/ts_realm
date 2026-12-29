"""📅 PB tuần đặc biệt (``special``) và PB tuần thường (``normal``, ghi chú ở đó) bằng Trợ năng.

PB tuần đặc biệt (Bách Chiến Đặc Biệt): đo từ file VPN 28/12, Dương đi tay trọn 40 ải:

Ph.Bản -> tab Tuần -> Ải đặc biệt (C:02-02 ``BC_INFO``, server trả ``\\x01N<ải kế>\\x1f40\\x1f…\\x1f<đã qua>``) -> nút vào đánh
(``BC_START <ải>``) -> trận. Từ đó server tự làm hết: thắng thì gửi ``\\x01N`` mới, đếm ngược 5 giây rồi tự mở ải kế, tới ``\\x01N41``.
Lúc đếm ngược có nút Đánh tiếp ngay và Tạm dừng: bot không bấm gì cả.

Bảng Ải đặc biệt (2 ảnh Dương gửi 28/12 22:24): 40 ải chia 2 trang, trang 1-20 có mũi tên ▶ bên phải tên bảng, trang 21-40 có ◀ bên trái.
Chạm ô ải thì dòng dưới ghi "★ Bách Chiến Đặc Biệt ải N", nút Bắt đầu ở góc phải dưới. Nút Ải đặc biệt đổi thành ◀ Bách Chiến thường.
"""
from __future__ import annotations

import time

from . import legend_events as E
from . import legend_pb as P
from . import legend_week as W
from . import tap_eye as EYE
from . import tap_place as PL
from .legend_luanhoi import chat_cmd

TAB, SPECIAL = (1186, 172), (815, 787)      # tab Tuần của bảng Phó bản, nút Ải đặc biệt
BACK = ("Bách Chiến th",)                   # chữ ở chỗ nút Ải đặc biệt khi bảng đặc biệt đang mở sẵn
GO, GO_WORD = (1876, 940), ("Bắt đầu",)     # "Bắt đầu (đ…": chữ dài bị cắt
PAGE = ((1574, 275), (1944, 275))           # ◀ về trang 1-20, ▶ tới trang 21-40; không có mũi tên thì chỗ đó chỉ là tên bảng, chạm không sao
NODE = ((801, 292), (712, 395), (720, 513), (911, 499), (1078, 490), (1090, 634), (1139, 748), (1324, 716), (1445, 618), (1284, 515),
        (1192, 413), (1243, 294), (1445, 357), (1638, 397), (1836, 373), (1685, 492), (1695, 597), (1914, 561), (1822, 686), (1685, 775))
TITLE = (1030, 901)                         # chữ "Đặc Biệt ải N" ở dòng ải đang chọn
BY_HAND = 180                               # giây đợi người chơi bấm giúp nút vào đánh
MAP = 62015                                 # map của PB tuần thường
FRIENDS = 15 * 60                           # giây đợi đủ người trong danh sách vào phòng và sẵn sàng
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
    if EYE.ready() and r.spot(BACK, *SPECIAL, None, (90, 30)):  # đang mở sẵn bảng đặc biệt: về bảng thường rồi vào lại để server gửi tiến độ
        if not r._tap(*SPECIAL, wait=0.5, word=BACK):
            return None
        r.fresh()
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


def _sent(r, since):
    """Số ải trong lệnh vào đánh game vừa gửi, 0 = chưa gửi."""
    want = chat_cmd(E.BC_START % 0)[1:-4]                       # bỏ byte độ dài và số ải
    for at, o, s, b in list(r.taps.out):
        b = bytes(b[1:])
        if at >= since and (o, s) == (2, 2) and b.startswith(want):
            num = "".join(chr(c) for c in b[len(want):len(want) + 4:2] if 48 <= c <= 57)
            return int(num or 0) or -1
    return 0


def _began(r, since, n0):
    f = r.t.fighter
    return f.battle or f.battles > n0 or _sent(r, since) != 0


def _score(r, n):
    """Dòng ải đang chọn giống "ải n" tới mức nào."""
    word = "~Đặc Biệt ải %d" % n
    r.spot((word,), *TITLE, None, (200, 40))
    return r.eyed[1] if r.eyed else 0.0


def _pick(r, n):
    """Tới đúng trang rồi chọn ô ải ``n``. -> False = phải dừng."""
    for _k in range(2):
        if not r._tap(*PAGE[n > 20], wait=0.5) or not r._tap(*NODE[(n - 1) % 20], wait=0.4):
            return False
        r.fresh()
        if not EYE.ready() or _score(r, n) >= _score(r, n - 20 if n > 20 else n + 20) - 0.01:
            return True
        r.say("chưa sang đúng trang có ải %d, chuyển lại" % n)
    return True


def _go(r, n):
    """Chọn ải ``n`` rồi bấm Bắt đầu. -> True = đã vào trận."""
    r.sleep(0.4)                                                # bảng 40 ải vừa vẽ ra
    f, t0, n0 = r.t.fighter, time.time(), r.t.fighter.battles
    if 1 <= n <= 40 and not _pick(r, n):
        return False
    for _k in range(2):
        if r._tap(*GO, wait=0.1, word=GO_WORD) and r._until(lambda: _began(r, t0, n0), 3.0):
            break
        if not r._ok():
            return False
        r.why = ""                                              # không thấy nút: còn nhờ người chơi được
        r.fresh()
    if not _began(r, t0, n0):
        r.say("👉 chưa bấm được nút Bắt đầu: fen bấm giúp nút đó 1 lần, bot làm tiếp")
        _show(r, None, state="Đang đợi fen bấm nút Bắt đầu")
        if not r._until(lambda: _began(r, t0, n0), BY_HAND):
            r.why = r.why or "PB tuần đặc biệt: chưa bấm được nút Bắt đầu"
            return False
    got = _sent(r, t0)
    if got > 0 and got != n:
        r.say("⚠️ game vào ải %d chứ không phải ải kế %d" % (got, n))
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


# ---- PB tuần thường
def _count(r, done, **more):
    """Tiến độ PB tuần thường cho trang 📅 PB tuần."""
    st = r.opts.get("normal_status")
    if st is not None:
        st["stages"] = {n: {"done": int(n in done)} for n in range(1, W.TOTAL + 1)}
        st.update(more)


def _make_at(r):
    """Chỗ nút Tạo phòng ở trang chi tiết của ải. Trang này có thêm nút Trở về, Tham gia nên nút có thể không nằm đúng chỗ của tab Đội."""
    from .tap_daily import MAKE, ROOM
    if not EYE.ready():
        return ROOM
    r.fresh()
    at = r.spot(MAKE, 1560, 940, None, (420, 60))
    return PL.back(*at, r.ratio) if at else ROOM


def _to_node(r, n):
    """Mở tab Tuần ở bảng thường rồi chọn ô ải ``n``: game sang trang chi tiết có nút Tạo phòng."""
    if not r.panel_open(TAB, "tab_week") or not r._tap(*TAB, wait=0.6, word=("Phó Bản T",), must=False):   # đang ở trang chi tiết thì về lại bản đồ
        return False
    r.fresh()
    if EYE.ready() and r.spot(BACK, *SPECIAL, None, (90, 30)) and not r._tap(*SPECIAL, wait=0.6, word=BACK):
        return False
    return r._tap(*PAGE[n > 20], wait=0.5) and r._tap(*NODE[(n - 1) % 20], wait=0.6)


def _room(r, room, n):
    """Tạo phòng ở ải ``n``. -> 0 = được, 4 = ải này tuần này đi rồi, 5 = đang có tổ đội, None = không được (``r.why``)."""
    for _k in range(2):
        r.why, r.code, room.create = "", None, None
        if _to_node(r, n) and (r.make_room(_make_at(r), "PB tuần thường ải %d" % n) or r.code == 0 and r._ok()):  # mã 0 = phòng có thật rồi
            r.why = ""
            got = W.stage_of(r.room_id)
            if got == n:
                return 0
            r.say("chọn nhầm %s, cần ải %d: rời phòng, chọn lại" % ("ải %d" % got if got else "phó bản khác", n))
            if not r.leave_room():
                return None
            r.why = "PB tuần thường: chọn không trúng ải %d" % n
            continue
        if r.code in (4, 5):
            if (r.see("taophong") or {}).get("taophong"):
                r.clear()
            return r.code
        if r.code is not None or not r._ok():
            return None
    r.say("👉 bot chưa tạo được phòng (%s): fen chọn ải %d rồi bấm Tạo phòng, Đồng Ý giúp, bot làm tiếp" % (r.why, n))
    r.why, room.create = "", None
    if r._until(lambda: room.create == 0, BY_HAND):
        return 0
    r.why = r.why or "PB tuần thường: chưa tạo được phòng ải %d" % n
    return None


def _gather(r, room, names, st):
    """Đợi đủ ``names`` trong phòng và sẵn sàng (trống = đi 1 mình) rồi bấm Bắt đầu. -> True = đã vào phó bản."""
    want, go = {W.norm(n) for n in names}, r.opts.get("go")
    end, told, s0 = time.time() + FRIENDS, set(), room.stages
    began = lambda: room.stages > s0 or r.t.c.scene == MAP
    if names:
        r.say("🚪 đã tạo phòng, đợi %s. Fen bấm + mời giúp, hoặc bạn tự vào phòng" % ", ".join(names))
    while not began():
        if not r._ok():
            return False
        if room.out is not None:
            r.why = "PB tuần thường: phòng bị đóng (%s)" % W.LEAVE.get(room.out, "mã %d" % room.out)
            return False
        inside = {W.norm(p["name"]): p for p in list(room.players.values())}
        st["room"] = W.room_view(room, names) if names else []
        odd = [p["name"] for k, p in inside.items() if k not in want]
        for m in odd:
            if m not in told:
                told.add(m)
                r.say("🚫 %s không có trong danh sách: fen chạm vào người đó rồi bấm kích ra giúp" % m)
        forced = go is not None and go.is_set()
        missing = [n for n in names if W.norm(n) not in inside]
        wait = [p["name"] for p in inside.values() if not p["ready"]]
        if not wait and (forced or not missing and not odd):
            if go is not None:
                go.clear()
            r.say("▶ bấm Bắt đầu")
            if not r.go_room():
                return False
            if r._until(lambda: began() or room.fail is not None or room.out is not None, W.START_WAIT) and began():
                return True
            if room.fail is not None:
                r.why = "PB tuần thường: server không cho bắt đầu (%s)" % (
                    "chưa cho võ tướng ra trận" if room.fail == 3 else "chưa đủ điều kiện, mã %d" % room.fail)
                return False
        st["state"] = "Chờ %s" % ", ".join(missing or wait or odd or ["phòng"])
        if time.time() > end:
            r.why = "PB tuần thường: đợi %d phút chưa đủ người" % (FRIENDS // 60)
            return False
        r.sleep(0.5)
    return True


def _climb(r, room, done, st):
    """Trong phó bản: server tự mở từng ải. Theo dõi tới khi có kết quả. -> True = qua ải 40, False = thua / bị đưa ra, None = phải dừng."""
    f, idle, now = r.t.fighter, time.time(), None
    while True:
        if not r._ok():
            return None
        new = set(room.passed) - done
        if new:
            done |= new
            idle = time.time()
            r.say("✓ PB tuần thường qua ải %d/%d" % (max(new), W.TOTAL))
            _count(r, done)
        if room.stage != now and room.stage:
            now, idle = room.stage, time.time()
            _count(r, done, current=now, state="Đang đánh ải %d/%d" % (now, W.TOTAL))
        if f.battle:
            idle = time.time()
        elif room.end is not None:
            r.sleep(0.5)                                # gói báo qua ải 40 có thể tới sau gói kết quả
            done |= room.passed
            return room.end["code"] == 0 and W.TOTAL in done
        elif room.out is not None or time.time() - idle > 5 and r.t.c.scene != MAP:
            return False
        elif time.time() - idle > W.IDLE_MAX:
            r.why = "PB tuần thường: đứng %d giây không có trận" % W.IDLE_MAX
            return None
        r.sleep(0.3)


def normal(r):
    """PB tuần thường (Bách Chiến Thiên Quan, 40 ải) từ ải chưa qua đầu tiên. -> True = xong hoặc thôi, False = lỗi (``r.why``).

    Client Lua UIDungeon: chạm ô ải ở tab Tuần thì mở trang chi tiết dùng chung với Phó Bản Đội (nút Tạo phòng, hộp Đồng Ý, phòng 5 chỗ, nút
    Bắt đầu đều là đồ cũ), nên dùng lại các bước của phó bản đội. Chạm trúng ải nào thì biết chắc nhờ mã trong C:2f-02 game gửi. Trang chi tiết của
    ải tuần chưa có ảnh thật nào: không thấy nút thì nhờ người chơi bấm. Vào rồi server tự mở từng ải (legend_week)."""
    c, st = r.t.c, r.opts.get("normal_status")
    st = {} if st is None else st
    room, names, most = W.Room(c), list(r.opts.get("names") or []), r.opts.get("max_losses", 3)
    done, lost, party = set(), 0, 0
    r.inside = True
    try:
        while True:
            if c.scene != MAP:                          # đang đứng sẵn trong phó bản thì theo dõi tiếp luôn
                done |= W.done_stages(c) or set()
                n = next((i for i in range(1, W.TOTAL + 1) if i not in done), None)
                _count(r, done, current=n, state="Ải kế %d/%d" % (n or W.TOTAL, W.TOTAL))
                if n is None:
                    r.done.append("PB tuần thường đủ %d ải" % W.TOTAL)
                    r.say("✓ PB tuần thường: tuần này đã qua đủ %d ải" % W.TOTAL)
                    return _shut(r)
                if most and lost >= most:
                    r.skip.append("PB tuần thường: thua %d lần nên thôi, đang ở ải %d" % (lost, n))
                    return _shut(r)
                r.say("📅 PB tuần thường: tạo phòng ải %d/%d" % (n, W.TOTAL))
                room.reset()
                code = _room(r, room, n)
                if code == 4:
                    done |= set(range(1, n + 1))
                    continue
                if code == 5 and party < 8:             # chưa đo nút Rời đội: nhờ người chơi
                    party += 1
                    if party == 1:
                        r.say("👉 đang có tổ đội nên game không cho tạo phòng: fen rời tổ đội giúp, bot thử lại mỗi 20 giây")
                    _shut(r)
                    r.why = ""
                    if r._until(lambda: False, 20.0) is None:
                        return False
                    continue
                if code != 0:
                    r.why = r.why or "PB tuần thường: %s" % P.RESULT.get(code, "không tạo được phòng")
                    return False
                if not _gather(r, room, names, st):
                    why = r.why
                    if r._ok():
                        r.leave_room()
                        if "chưa đủ người" in why:      # đừng để Daily.item làm lại, đợi thêm 15 phút nữa
                            r.skip.append(why)
                            return _shut(r)
                    r.why = why
                    return False
            st["room"], r.pb_open = [], False
            won = _climb(r, room, done, st)
            if won is None:
                return False
            if c.scene == MAP and not r.leave("PB tuần thường", MAP):
                return False
            r.fresh()
            if not won:
                lost += 1
                _count(r, done, losses=lost)
                r.say("✗ PB tuần thường dừng ở ải %d, lần %d%s" % (room.stage or max(done, default=0) + 1, lost, "/%d" % most if most else ""))
                r.sleep(2.0)
                r.clear()
    finally:
        room.detach()
        r.inside, r.began = False, time.time()
        st["room"] = []
