"""TS Legend: 🏯 Phó bản Bang Hội = "Boss quân đoàn" (mã phó bản 220) — tạo phòng 1 mình, đánh 1 trận, tối đa 3 lượt / ngày.

Capture VPN 19/12/2026 10:20 / 10:23 / 10:26 (legend_vpn_20261219_094854.pcap, đi 1 mình đủ 3 lượt):
  * C:2f-02 ``dc 00, 00`` -> S:2f-02 ``00``; C:02-02 "/ดันขุน" (bảng võ tướng của phòng); vài giây sau C:2f-0c -> S:2f-0b,
    5 giây sau vào thẳng trận S:0b-fa (không đổi map, không nói NPC), S:2f-14 ``dc 00``, S:2f-0a lý do 5 (phòng tự tan).
  * Server báo "Boss tổ đội bộ B (1 người): Boss HP 750,000 + 10 đệ tử · giới hạn 30 lượt" (bộ A / B đổi theo ngày).
  * Hết trận: S:0b-00 rồi thưởng gửi qua thư. KHÔNG có S:2f-0c, không cần C:0d-04.
  * Trận chỉ có nhân vật + 1 võ tướng dẫn đầu dù đội hình đủ 4. Muốn ra thêm: đầu lượt gửi C:13-01 ``u16 mã`` THAY cho lệnh
    của nhân vật, cuối lượt võ tướng vào sân (S:0b-05). Mỗi lượt gọi 1 con; nhân vật đã ra lệnh rồi thì server từ chối
    ("Lượt này đã ra lệnh cho nhân vật — gọi/đổi võ tướng ở lượt sau") -> Fighter.call_pets.
Chưa có trong capture: thua, lượt thứ 4, cờ đếm lượt của server -> bot tự nhớ số lượt trong ngày ($HOME/legend_guild.json).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import struct
import threading
import time

from . import legend_pb as P

BOSS = 220
MAX_RUNS = 3
_LOCK = threading.Lock()
_MEM = {}                                               # máy không ghi được file (hết chỗ…): nhớ tạm tới khi tắt app


def _path():
    return os.path.join(os.environ.get("HOME") or ".", "legend_guild.json")


def _today():
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=7)).strftime("%Y-%m-%d")


def _load():
    if _MEM:
        return dict(_MEM)
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def runs_today(client, kind=""):
    """Số lượt bot biết đã đi hôm nay (lượt đánh tay thì không biết, khi đó server tự chặn). ``kind``: loại Boss khác
    cũng không có cờ đếm lượt."""
    row = _load().get(kind + str(getattr(client, "player_id", None)))
    return int(row.get("n", 0)) if isinstance(row, dict) and row.get("day") == _today() else 0


def known(client, kind=""):
    """Hôm nay đã đọc / đếm được mục này lần nào chưa."""
    row = _load().get(kind + str(getattr(client, "player_id", None)))
    return isinstance(row, dict) and row.get("day") == _today()


def _remember(client, n, kind=""):
    with _LOCK:                                         # luồng VPN và luồng Daily cùng ghi
        d = {k: v for k, v in _load().items() if isinstance(v, dict) and v.get("day") == _today()}
        d[kind + str(getattr(client, "player_id", None))] = {"day": _today(), "n": n}
        try:
            with open(_path() + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(_path() + ".tmp", _path())
            _MEM.clear()
        except OSError:
            _MEM.update(d)


def server_runs(b):
    """S:02-0a chữ "\\x01r<đã vào>\\x1f<tối đa>\\x1f…" -> số lượt Boss quân đoàn đã vào hôm nay, None nếu không phải."""
    m = re.search(rb"\x01r(\d+)\x1f(\d+)\x1f", bytes(b))
    return int(m.group(1)) if m else None


def world_runs(b):
    """S:02-0a "ท้าทาย บอสโลก … ครั้งที่ 1/5" lúc vào trận -> lần thứ mấy hôm nay của Boss thế giới."""
    t = bytes(b).decode("utf-8", "replace")
    m = re.search(r"(\d+)/(\d+)", t) if "บอสโลก" in t and "ท้าทาย" in t else None
    return int(m.group(1)) if m else None


def run(client, smart=True, log=print, should_stop=lambda: False, state=None, sleep=time.sleep):
    """Đánh nốt số lượt còn lại hôm nay. -> state {"wins", "losses", "runs", "why", "error"}"""
    from . import legend_events as E
    from .legend_rules import fill_lineup
    st = state if state is not None else {}
    st.update(wins=0, losses=0, runs=runs_today(client), why="", error=False)
    ctx = E._Ctx(client, st, smart, log, should_stop, sleep)
    ctx.fighter.call_pets = True
    try:
        while client.alive and not should_stop():
            n = runs_today(client)
            st["runs"] = n
            if n >= MAX_RUNS:
                st["why"] = "đủ %d lượt hôm nay" % MAX_RUNS
                break
            fill_lineup(client, log=log, stop=should_stop)
            log("🏯 Boss quân đoàn: lượt %d/%d — tạo phòng 1 mình" % (n + 1, MAX_RUNS))
            t0 = time.time()
            ctx.d.ev.clear()
            client.send(0x2F, 0x02, struct.pack("<HB", BOSS, 0))
            r = ctx.d._take("2f02", 8)
            if r is None or r["code"] != 0:
                code = r["code"] if r else None
                if code == 4:
                    _remember(client, MAX_RUNS)
                    st["runs"] = MAX_RUNS
                    st["why"] = "server báo hết lượt hôm nay"
                else:
                    st["error"] = True
                    st["why"] = P.RESULT.get(code, "mã %s" % code) if r else "server không trả lời khi tạo phòng"
                    more = ctx.w.reply(t0)
                    st["why"] += (" — server: " + more[:120]) if more else ""
                break
            ctx.say("/ดันขุน")
            sleep(3.0)
            n0 = ctx.fighter.battles
            client.send(0x2F, 0x0C)
            if not ctx.wait_start(n0, timeout=20.0):
                more = ctx.w.reply(t0)
                client.send(0x2F, 0x0A)                 # rời phòng, khỏi kẹt cho việc sau
                st["error"] = True
                st["why"] = "bắt đầu phòng rồi mà không vào trận" + ((" — server: " + more[:120]) if more else "")
                break
            n += 1
            _remember(client, n)
            st["runs"] = n
            log("  ⚔ vào trận: Boss + đệ tử, giới hạn 30 lượt — mỗi lượt đầu gọi thêm 1 võ tướng")
            if not ctx.wait_end():
                st["error"] = True
                st["why"] = "mất kết nối / quá lâu chưa hết trận"
                break
            won = ctx.fighter.result == "won"
            st["wins" if won else "losses"] += 1
            log("  %s lượt %d/%d (%d lượt đánh), thưởng gửi qua thư" % ("✅ thắng" if won else "💀 thua", n, MAX_RUNS,
                                                                       ctx.fighter.turns))
            sleep(4.0)
        if not st["why"]:
            st["why"] = "đã dừng" if should_stop() else "mất kết nối"
        log("🏯 Boss quân đoàn: thắng %d, thua %d — %s" % (st["wins"], st["losses"], st["why"]))
        return st
    finally:
        ctx.detach()
