"""TS Legend 2.7: đếm hôm nay mỗi mục Daily đã đi mấy lượt trên mấy, theo gói game gửi / nhận qua VPN (kể cả lượt fen tự
bấm trong game). Lưu chung chỗ với legend_guild (theo nhân vật, qua ngày thì bỏ). Lượt đi trước khi bật VPN thì chỉ biết
qua cờ ngày server gửi lúc đăng nhập (phó bản: đã đi ít nhất 1) và bảng Phó bản (Boss, Ải: đúng số)."""
from __future__ import annotations

import re
import struct

from . import legend_boss as B
from . import legend_guild as Q
from . import legend_pb as P

SOLO, TEAM, KHAN, GUILD = tuple(range(2, 14)), (1, 14, 15, 16, 17), 60, 220
WORLD_FLAG = 12207              # cờ ngày server đặt lúc vào Boss thế giới
BUYS = 3                        # số lượt mua tối đa từng thấy của mỗi phó bản / ngày
_STAGES = set(B.MODES["boss"]["ids"]) | set(B.MODES["legend"]["ids"])


def add(c, kind, n=1):
    Q._remember(c, Q.runs_today(c, kind) + n, kind)


def track(c, d, op, sub, b):
    """Gọi với mọi gói của game thật; ``b`` = thân gói."""
    st = c.__dict__.setdefault("_count", {"room": 0, "sweep": 0, "ask": 0})
    u16 = struct.unpack_from("<H", b)[0] if len(b) >= 2 else 0
    if d == "C":
        if (op, sub) == (0x2F, 0x02):
            st["room"] = u16
        elif (op, sub) == (0x2F, 0x05):
            st["sweep"] = u16
        elif (op, sub) == (0x54, 0x01) and len(b) >= 4:
            st["ask"] = struct.unpack_from("<H", b, 2)[0] if u16 == P.SELL_RESET else 0
        return
    if (op, sub) == (0x2F, 0x05) and b[:1] == b"\0" and st["sweep"]:
        add(c, "r%d:" % st["sweep"])
        st["sweep"] = 0
    elif (op, sub) == (0x2F, 0x02) and b[:1] == b"\0" and st["room"] in SOLO:       # phó bản đơn: vào luôn
        add(c, "r%d:" % st["room"])
        st["room"] = 0
    elif (op, sub) == (0x2F, 0x0B) and st["room"] in TEAM + (KHAN,):                # phòng: tính khi bấm Bắt đầu
        add(c, "r%d:" % st["room"])
        st["room"] = 0
    elif (op, sub) == (0x54, 0x02) and len(b) >= 3 and b[2] == 1 and st["ask"]:
        add(c, "b%d:" % st["ask"])
        st["ask"] = 0
    elif (op, sub) == (0x2F, 0x0C) and len(b) >= 3 and b[0] == 0 and struct.unpack_from("<H", b, 1)[0] in _STAGES:
        Q._remember(c, 1, "p%d:" % struct.unpack_from("<H", b, 1)[0])
    elif (op, sub) == (0x54, 0x01) and len(b) >= 4 and b[2] == 0 and b[3] == 11 and st["ask"] and st["ask"] != KHAN:
        Q._remember(c, 1, "x%d:" % st["ask"])                   # nút Mua chỉ hiện khi hết lượt, nên đây là hết hẳn hôm nay
        Q._remember(c, BUYS, "b%d:" % st["ask"])                # server: đã mua tối đa (có lượt mua trước khi bật VPN)
        st["ask"] = 0
    elif (op, sub) == (0x49, 0x03) and len(b) >= 5 and b[0] == 3:
        Q._remember(c, struct.unpack_from("<I", b, 1)[0], "wbd:")
    elif (op, sub) == (0x02, 0x0A):
        for i, (n, _m) in (B.parse_panel(b"\0" * 6 + bytes([op, sub, 0]) + b) or {}).items():
            if i in _STAGES:
                Q._remember(c, n, "p%d:" % i)
        g, w = Q.server_runs(b), Q.world_runs(b)
        s = re.search(rb"\x01mS\x1f\d+\x1f(\d+)\x1f(\d+)", b)      # Boss đặc biệt: gửi lúc đăng nhập và sau mỗi trận
        if s:
            Q._remember(c, int(s.group(1)), "x10:")
        if g is not None:
            Q._remember(c, g)
        if w is not None:
            Q._remember(c, w, "wb:")


def runs(c, did):
    """Số lượt phó bản ``did`` đã đi hôm nay (theo cờ server thì ít nhất 1)."""
    return max(Q.runs_today(c, "r%d:" % did), min(1, P.runs_done(c, did) or 0) + Q.runs_today(c, "b%d:" % did) * bool(
        P.runs_done(c, did)))


def view(c):
    """{khoá mục Daily (daily_api.STEPS): [(tên, đã đi hoặc None = chưa rõ, tối đa, ghi chú)]}."""
    out, jgg = {}, getattr(c, "jgg", None) or {}

    def got(kind, mission=0):                               # ô nhiệm vụ ngày xong rồi = đã đi ít nhất 1
        n = max(Q.runs_today(c, kind), int(bool(jgg.get(mission))))
        return n if n or Q.known(c, kind) else None

    for key, ids in (("pb_solo", SOLO), ("pb_team", TEAM)):
        rows, seen = [], set()
        for i in ids:
            if not P.fits_level(c, i) or P.DAILY_FLAG.get(i) in seen:
                continue
            seen.add(P.DAILY_FLAG.get(i))
            same = [j for j in ids if P.DAILY_FLAG.get(j) == P.DAILY_FLAG.get(i)]       # cùng phó bản, khác khung cấp
            n, bought = max(runs(c, j) for j in same), sum(Q.runs_today(c, "b%d:" % j) for j in same)
            if not n and P.runs_done(c, i) is None:
                n = None
            rows.append((P.DUNGEONS[i]["name"], n, 1 + BUYS, "miễn phí 1, mua %d/%d" % (bought, BUYS)))
        out[key] = rows
    n = runs(c, KHAN)                                           # server bán không giới hạn (26/12: 9 lượt, lượt nào cũng 100 vàng)
    out["pb_khan"] = [(P.DUNGEONS[KHAN]["name"], n or (None if P.runs_done(c, KHAN) is None else 0),
                       max(n, getattr(c, "khan_runs", 1)), "miễn phí 1, đã mua %d" % Q.runs_today(c, "b%d:" % KHAN))]
    out["guild"] = [("Boss quân đoàn", got(""), Q.MAX_RUNS, "")]
    for key in ("legend", "boss"):
        out[key] = [(B.stage_name(key, i), got("p%d:" % i), 1, "") for i in B.MODES[key]["ids"]]
    dmg = Q.runs_today(c, "wbd:")
    out["world"] = [("Boss thế giới", got("wb:", 48) or (1 if (getattr(c, "marks", None) or {}).get(WORLD_FLAG) else got("wb:")), 5,
                     "tổng dame {:,}".format(dmg) if dmg else "")]
    out["bossdb"] = [("Boss đặc biệt", got("x10:", 53), 3, "")]
    used, most = (getattr(c, "counters", None) or {}).get(8, (0, 0))
    out["escort"] = [("Phái vận tiêu miễn phí", used, most, "")] if most else []
    return out


SHORT = {"pb_solo": "PB đơn", "pb_team": "PB đội", "pb_khan": "Khăn Vàng", "guild": "Boss quân đoàn", "legend": "Ải",
         "boss": "Boss", "world": "Boss TG", "bossdb": "Boss đặc biệt", "escort": "Vận tiêu"}


def total(rows):
    """(đã đi, tối đa) của 1 mục; đã đi là "?" khi chưa đọc được gì."""
    ns = [min(r[1], r[2]) for r in rows if r[1] is not None]
    return (sum(ns) if ns else "?"), sum(r[2] for r in rows)


def summary(c):
    """1 dòng cho cửa sổ nổi / nhật ký: "PB đơn 4/12 · PB đội 5/20 · Boss 6/6 …"."""
    return " · ".join("%s %s/%d" % ((SHORT[k],) + total(rows)) for k, rows in view(c).items() if rows)
