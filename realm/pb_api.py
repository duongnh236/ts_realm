"""Cầu nối app cho phó bản đơn TS Legend (legend_pb), dùng chung kết nối TS Legend của tab (Lật ô / Hồn).

    pb_list()                       -> [{"id", "name"}]  các PB đơn biết được (Dungeon_C.dat)
    pb_start(tab, user, pw, opts)   -> {"ok"}  opts: {kind: "solo"|"team"|"all", mode: "sweep"|"fight", buy: bool,
                                                     max_gold, max_buys, ids: [..] (ưu tiên hơn kind),
                                                     smart: bool (AUTO thông minh thay đánh thường)}
    pb_stop(tab)                    -> {"ok"}
    pb_status(tab, since)           -> {"running", "next", "lines", "summary", "runs", "bought", "gold", "gold_now"}
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_pb as P
from . import legend_session as sess
from .legend_smartai import fight_label

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 400


class _Run:
    def __init__(self):
        self.lines, self.base = [], 0
        self.running = False
        self.stop = threading.Event()
        self.st = {}
        self.client = None
        self.error = ""

    def add(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        from . import legend_log
        legend_log.write("PB", line)
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def _int(v):
    try:
        v = int(str(v).strip())
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def pb_list():
    return _j({"list": [{"id": k, "name": P.dname(k)} for k in sorted(P.DUNGEONS)]})


def _tap_start(tab, opts_json):
    from . import tap_daily
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    steps = {"solo": ["pb_solo"], "team": ["pb_team"], "chain": ["pb_khan"]}.get(str(o.get("kind")), ["pb_solo", "pb_team"])
    r = _Run()
    out = tap_daily.start_for(r, dict(o, pb_buy=o.get("buy", True)), steps, fight=str(o.get("mode")) == "fight")
    if out["ok"]:
        _RUNS[tab] = r
    return _j(out)


def pb_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    if sess.locked(tab):                                        # game 2.7: bot bấm trong game
        return _tap_start(tab, opts_json)
    cur = _RUNS.get(tab)
    if cur and cur.running:
        return _j({"ok": False, "error": "đang chạy rồi"})
    if not user or not pw:
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    ids = o.get("ids")
    kind = str(o.get("kind", "all"))
    ids = [int(x) for x in ids] if isinstance(ids, list) and ids else P.ids_for(kind)
    mode = "fight" if str(o.get("mode", "sweep")) == "fight" else "sweep"
    buy = bool(o.get("buy", True))
    max_gold, max_buys = _int(o.get("max_gold")), _int(o.get("max_buys"))
    smart = bool(o.get("smart", False))
    r = _Run()
    r.running = True
    _RUNS[tab] = r

    def work():
        try:
            c = sess.alive(tab)
            if c is None:
                c = sess.connect(tab, user, pw, log=r.add)
            r.client = c
            r.add("Bắt đầu phó bản %s: %s, %s, vàng tối đa %s%s" % (
                {"solo": "đơn", "team": "đội", "chain": "Bình Định Khăn Vàng"}.get(kind, "đơn + đội"),
                "quét (chưa quét được thì đánh)" if mode == "sweep" and kind != "chain" else "luôn vào đánh",
                "tối đa %d lượt hôm nay" % (_int(o.get("khan_runs")) or 1) if kind == "chain" else "mua thêm lượt tới khi hết lượt mua" if buy else "không mua thêm lượt",
                max_gold or "∞", (", mua tối đa %d lượt/PB" % max_buys) if max_buys else "")
                  + " · " + fight_label(c, smart))
            from .vpn_tap import guard
            with guard(c, [0x0D04], r.add, "chặn lệnh rời phó bản của game trong lúc bot chạy (bảng kết quả cứ đóng)"):
                P.run(c, ids=ids, mode=mode, buy=buy, max_gold=max_gold, max_buys=max_buys, log=r.add,
                      should_stop=r.stop.is_set, state=r.st, smart=smart, chain_runs=_int(o.get("khan_runs")) or 1)
        except Exception as e:
            r.error = str(e)
            r.add("Lỗi: %s" % e)
        finally:
            r.running = False

    threading.Thread(target=work, name="pb-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def pb_stop(tab):
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
        r.add("Đang dừng (xong lượt đang chạy rồi dừng)…")
    return _j({"ok": True})


def pb_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.get(tab)
    gold = getattr(c, "gold", None) if c is not None and c.alive else None
    if r is None:
        return _j({"running": False, "next": 0, "lines": [], "summary": "", "gold_now": gold,
                   "connected": c is not None and c.alive})
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    st = r.st or {}
    return _j({"running": r.running, "next": nxt, "lines": lines, "error": r.error,
               "summary": P.summary(st) if st.get("dungeons") else "", "runs": st.get("runs", 0),
               "bought": st.get("bought", 0), "gold": st.get("gold", 0), "gold_now": gold,
               "connected": c is not None and c.alive})
