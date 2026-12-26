"""Cầu nối app cho 🎡 Vòng Quay TS Legend (legend_spin), dùng chung kết nối với Lật ô / Hồn (bot hoặc Game thật).

    spin_prizes()                    -> {"list": [{"id": "e32f", "name"}]}  quà từng ở ô siêu cấp
    spin_open(tab)                   -> {"ok"}  mở bảng (để xem bảng + số xu)
    spin_start(tab, user, pw, opts)  -> {"ok"}  opts: {want: ["e32f", ...] (rỗng = bất kỳ), mode: x1|x2|x3,
                                                 target, max_gold, auto_buy, buy_gold}
    spin_stop(tab)                   -> {"ok"}
    spin_buy(tab, count, source)     -> {"ok"}  mua xu quay: source bag / gold / auto (chạy nền)
    spin_status(tab, since)          -> {running, next, lines, board, coins, gold, bag, wins, resets, spins, ...}
"""
from __future__ import annotations

import json
import os
import threading
import time

from . import legend_lohk as L
from . import legend_session as sess
from . import legend_spin as W

_RUNS = {}
_WHEELS = {}
_LOCK = threading.Lock()
MAX_LINES = 300
_PRIZES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spin_prizes.json")


class _Run:
    def __init__(self):
        self.lines = []
        self.base = 0
        self.running = False
        self.busy = ""
        self.stop = threading.Event()
        self.st = {}

    def add(self, msg):
        with _LOCK:
            self.lines.append(time.strftime("%H:%M:%S ") + str(msg))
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


def _run(tab):
    r = _RUNS.get(tab)
    if r is None:
        r = _RUNS[tab] = _Run()
    return r


def _wheel(tab):
    """Wheel gắn vào kết nối hiện tại của tab (tạo lại khi kết nối đổi)."""
    c = sess.alive(tab)
    if c is None:
        return None
    w = _WHEELS.get(tab)
    if w is None or w.c is not c:
        if w is not None:
            w.detach()
        w = _WHEELS[tab] = W.Wheel(c)
    return w


def _seen_path():
    try:
        from . import android_api
        d = android_api._SETTINGS.get("runtime_dir") or "."
    except Exception:
        d = "."
    return os.path.join(d, "spin_seen.json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


_SEEN_LOCK = threading.Lock()


def _record(board):
    t = W.top_cell(board)
    if t is None:
        return
    k = "%04x" % t["item"]
    with _SEEN_LOCK:
        seen = _read(_seen_path())
        if any(r.get("id") == k for r in _read(_PRIZES_FILE) + seen):
            return
        seen.append({"id": k, "name": L.item_name(t["item"])})
        try:
            with open(_seen_path(), "w", encoding="utf-8") as f:
                json.dump(seen, f, ensure_ascii=False)
        except OSError:
            pass


def spin_prizes():
    rows = {}
    for r in _read(_PRIZES_FILE) + _read(_seen_path()):
        k = str(r.get("id", "")).lower()
        if k and k not in rows:
            n = r.get("name") or ""
            if not n or n.startswith("0x"):
                n = L.item_name(int(k, 16))
            rows[k] = {"id": k, "name": n}
    return _j({"list": sorted(rows.values(), key=lambda r: r["name"])})


def _tap(tab, r, title, fn):
    """Game 2.7: chạy ``fn(bánh xe)`` trong Daily, bấm trên màn hình game (tap_play)."""
    from . import tap_daily, tap_play

    def job(d):
        c = sess.alive(tab)
        old = _WHEELS.get(tab)
        if old is not None:
            old.detach()
        w = _WHEELS[tab] = tap_play.Wheel(d, c)
        if old is not None and old.c is c:
            w.board, w.coins = old.board, old.coins
        fn(w)

    return tap_daily.start_for(r, {}, ["play"], job=job, title=title)


def _bg(tab, r, what, fn):
    if r.running or r.busy:
        return _j({"ok": False, "error": "đang %s" % (r.busy or "chạy")})
    if sess.locked(tab):
        return _j(_tap(tab, r, what, fn))
    r.busy = what

    def work():
        try:
            fn(_wheel(tab))
        except Exception as e:
            r.add("❌ %s lỗi: %s" % (what, e))
        finally:
            r.busy = ""

    threading.Thread(target=work, name="spin-%s-%s" % (what, tab), daemon=True).start()
    return _j({"ok": True})


def spin_open(tab):
    tab = str(tab)
    r = _run(tab)
    w = _wheel(tab)
    if w is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend — đăng nhập trước"})

    def fn(w):
        b = w.open()
        if b is None:
            r.add("❌ Không mở được bảng Vòng Quay")
            return
        _record(b)
        t = W.top_cell(b)
        r.add("🎡 Bảng Vòng Quay: siêu cấp %s · %s xu quay" % (W.describe(t) if t else "—", w.coins))

    return _bg(tab, r, "mở bảng", fn)


def spin_buy(tab, count, source="auto"):
    tab = str(tab)
    r = _run(tab)
    w = _wheel(tab)
    if w is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend — đăng nhập trước"})
    n = _int(count)
    src = str(source or "auto")
    if n is None:
        n = w.bag_coins() if src != "gold" else 0
    if not n:
        return _j({"ok": False, "error": "nhập số xu muốn mua"})

    def fn(w):
        if w.coins is None or hasattr(w, "b"):      # bấm trên màn hình: bảng phải đang mở
            w.open()
        res = w.buy(n, src)
        if res["ok"]:
            r.add("🪙 Đã mua %d xu quay (%s) -> có %s xu, vàng còn %s, Xu Vàng trong túi %d"
                  % (res["added"], "Xu Vàng trong túi" if res["source"] == "bag" else "%s vàng" % res["price"],
                     w.coins, w.gold, w.bag_coins()))
        else:
            r.add("❌ Mua xu không được: %s" % res["error"])

    return _bg(tab, r, "mua xu", fn)


def spin_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    r = _run(tab)
    if r.running or r.busy:
        return _j({"ok": False, "error": "đang %s" % (r.busy or "chạy")})
    if (not user or not pw) and sess.alive(tab) is None:
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    want = set()
    for k in o.get("want") or []:
        try:
            want.add(int(str(k), 16))
        except ValueError:
            pass
    mode = o.get("mode") if o.get("mode") in W.MODES else "x3"
    r.stop.clear()
    r.running = True
    r.st = {}

    def work(w=None):
        tap = w is not None
        try:
            c = sess.alive(tab) or sess.connect(tab, user, pw, log=r.add)
            w = w or _wheel(tab)
            names = ", ".join(L.item_name(i) for i in sorted(want)) if want else "bất kỳ"
            r.add("▶ Bắt đầu: siêu cấp cần = %s · %s · dừng khi trúng %s lần · vàng làm mới tối đa %s%s"
                  % (names, W.MODES[mode][2], _int(o.get("target")) or "∞", _int(o.get("max_gold")) or "∞",
                     (" · hết xu thì tự mua (túi trước, vàng tối đa %d)" % (_int(o.get("buy_gold")) or 0))
                     if o.get("auto_buy") else ""))
            W.run(c, want, mode, target=_int(o.get("target")) or 0, max_gold=_int(o.get("max_gold")),
                  auto_buy=bool(o.get("auto_buy")), buy_gold=_int(o.get("buy_gold")) or 0, log=r.add,
                  should_stop=r.stop.is_set, state=r.st, on_board=_record, wheel=w)
            st = r.st
            r.add("===== TỔNG KẾT ===== làm mới %d lần (%d miễn phí, %d vàng) · quay %d lần (%d xu) · mua %d xu (%d vàng)"
                  " · trúng siêu cấp %d lần%s" % (st["resets"], st["free"], st["gold_spent"], st["spins"],
                                                  st["coins_spent"], st["bought"], st["buy_gold"], len(st["wins"]),
                                                  (": " + ", ".join(x["name"] for x in st["wins"])) if st["wins"] else ""))
        except Exception as e:
            r.add("❌ Lỗi: %s" % e)
        finally:
            r.running = tap                         # chạy trong Daily: đóng bảng xong start_for mới tắt

    if sess.locked(tab):
        r.running = False
        return _j(_tap(tab, r, "Vòng Quay", work))
    threading.Thread(target=work, name="spin-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def spin_stop(tab):
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
    return _j({"ok": True})


def spin_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.alive(tab)
    w = _WHEELS.get(tab) if c is not None else None
    if w is not None and w.c is not c:
        w = None
    board = []
    for e in (w.board if w is not None else None) or []:
        board.append({"pos": e["pos"], "name": L.item_name(e["item"]), "qty": e["qty"], "tier": e["tier"],
                      "id": "%04x" % e["item"]})
    out = {"running": bool(r and r.running), "busy": r.busy if r else "", "connected": c is not None,
           "coins": w.coins if w is not None else None, "gold": getattr(c, "gold", None) if c is not None else None,
           "bag": w.bag_coins() if w is not None else (sum(q for i, q in (getattr(c, "items", {}) or {}).values()
                                                         if i == W.COIN_ITEM and q > 0) if c is not None else None),
           "board": board, "price": W.COIN_PRICE, "next": 0, "lines": []}
    if r is not None:
        since = int(since or 0)
        with _LOCK:
            start = max(0, since - r.base)
            out["lines"] = r.lines[start:]
            out["next"] = r.base + len(r.lines)
        st = r.st or {}
        out.update({"wins": st.get("wins", []), "resets": st.get("resets", 0), "spins": st.get("spins", 0),
                    "gold_spent": st.get("gold_spent", 0), "reason": st.get("reason", "")})
    return _j(out)
