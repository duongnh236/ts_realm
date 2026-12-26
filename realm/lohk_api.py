"""Cầu nối app cho Lò Hoàng Kim TS Legend (legend_lohk), độc lập với phiên đăng nhập của tab.

    lohk_start(tab, user, pw, opts_json) -> {"ok": true}   opts: {target, gold, xu, per_board, want}
    lohk_stop(tab)                       -> {"ok": true}
    lohk_logout(tab)                     -> {"ok": true}  dừng + ngắt kết nối ngay
    lohk_status(tab, since)              -> {"running", "next", "lines", "summary", "got", "xu_now", "gold_now",
                                             "xu_bag", "connected", ...}  số dư có ngay khi đã đăng nhập
    lohk_topup(tab, count, source, max_price) -> {"ok"}  nạp xu đỏ: source bag / gold / auto (chạy nền)
    lohk_prizes()                        -> [{"id": "ff8b", "name", "tier"}]  quà từng ở hạng 4, cho dropdown quà đặc biệt

    opts["auto_topup"] / opts["topup_gold"]: hết xu đỏ thì tự nạp (túi trước, rồi mua tối đa topup_gold vàng).
    opts["prize"]: mã hex quà đặc biệt (vd "ff8b"), "any" = quà Hoàng Kim hạng 4 nào cũng được.
    Không có "prize" thì giữ kiểu cũ theo opts["want"].
"""
from __future__ import annotations

import json
import os
import threading
import time

from . import legend_lohk as L
from . import legend_session as sess

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 400


class _Run:
    def __init__(self):
        self.lines = []
        self.base = 0
        self.running = False
        self.stop = threading.Event()
        self.st = None
        self.client = None
        self.error = ""
        self.live = {}                 # trạng thái run() cập nhật trong lúc chạy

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


def _runtime_dir():
    try:
        from . import android_api
        return android_api._SETTINGS.get("runtime_dir") or "."
    except Exception:
        return "."


_PRIZES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lohk_prizes.json")
_SEEN_LOCK = threading.Lock()


def _seen_path():
    return os.path.join(_runtime_dir(), "lohk_seen.json")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _record_seen(board):
    """Ghi các món mới thấy trên bảng vào runtime/lohk_seen.json để dropdown có thêm lựa chọn."""
    with _SEEN_LOCK:
        known = {r.get("id"): r for r in _read_json(_PRIZES_FILE) + _read_json(_seen_path())}
        seen = _read_json(_seen_path())
        changed = False
        for e in board or []:
            k = "%04x" % e["item"]
            old = known.get(k)
            if old is None or e["tier"] > int(old.get("tier") or 0):
                row = {"id": k, "name": L.item_name(e["item"]), "tier": e["tier"]}
                seen = [r for r in seen if r.get("id") != k] + [row]
                known[k] = row
                changed = True
        if changed:
            try:
                with open(_seen_path(), "w", encoding="utf-8") as f:
                    json.dump(seen, f, ensure_ascii=False)
            except OSError:
                pass


def lohk_prizes():
    """Danh sách quà từng thấy trong Lò (file đi kèm + món app tự gặp), hạng cao trước rồi theo tên."""
    rows = {}
    for r in _read_json(_PRIZES_FILE) + _read_json(_seen_path()):
        k = str(r.get("id", "")).lower()
        if not k:
            continue
        if k not in rows or int(r.get("tier") or 0) > int(rows[k].get("tier") or 0):
            rows[k] = {"id": k, "name": r.get("name") or "0x" + k, "tier": int(r.get("tier") or 0)}
    for r in rows.values():                        # tên trong file có thể là mã hex nếu lúc tạo chưa có dữ liệu
        if r["name"].startswith("0x"):
            n = L.item_name(int(r["id"], 16))
            if not n.startswith("0x"):
                r["name"] = n
    # chỉ món từng nằm ở ô Hoàng Kim (hạng 4) mới chọn làm giải đặc biệt được
    return _j(sorted((r for r in rows.values() if r["tier"] >= L.TOP_TIER), key=lambda r: r["name"]))


def lohk_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    cur = _RUNS.get(tab)
    if cur and cur.running:
        return _j({"ok": False, "error": "đang chạy rồi"})
    if (not user or not pw) and sess.alive(tab) is None:   # chế độ Game thật (VPN): dùng kết nối của game
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    r = _Run()
    r.running = True
    _RUNS[tab] = r
    want_txt = str(o.get("want", "ff8b") or "")
    want = set() if want_txt.strip().lower() == "all" else L._ids(want_txt)
    per = _int(o.get("per_board")) or 3
    prize_txt = str(o.get("prize", "") or "").strip().lower()
    kw = {}
    if prize_txt in ("any", "all"):
        want, kw = set(), {"target_item": None}     # đặc biệt = quà Hoàng Kim hạng 4, mục tiêu đếm số lần trúng
    elif prize_txt:
        try:
            kw = {"prize": int(prize_txt, 16)}
        except ValueError:
            kw = {"prize": L.TICKET}
    name = L.item_name(kw["prize"]) if "prize" in kw else ("lần trúng quà Hoàng Kim" if kw else "vé")
    log_file = os.path.join(_runtime_dir(), "lohk_flips.jsonl")

    auto = bool(o.get("auto_topup"))
    buy_budget = _int(o.get("topup_gold")) or 0
    spent = {"gold": 0}

    tap = sess.locked(tab)                          # game 2.7: bot bấm trong bảng Lật Ô (tap_play)

    def auto_topup(cost):
        """Hết xu đỏ giữa chừng: nạp Xu Đỏ trong túi trước, rồi mua bằng vàng trong ngân sách."""
        c = r.client
        if c is None:
            return 0
        if c.xu_in_bag() > 0:
            res = c.topup(L.XU_MAX, "bag")
        else:
            left = buy_budget - spent["gold"]
            n = left // L.XU_PRICE
            if n < cost:
                r.add("Hết xu đỏ, không còn Xu Đỏ trong túi và hết ngân sách mua (%d/%d vàng)"
                      % (spent["gold"], buy_budget))
                return 0
            res = c.topup(min(n, cost - (c.counter or 0)) if tap else n, "gold", max_price=left)
            spent["gold"] += res.get("price", 0) if res["ok"] else 0
        if not res["ok"]:
            r.add("Tự nạp xu đỏ không được: %s" % res["error"])
            return 0
        if res["error"]:                           # bấm từng xu, dở chừng thì dừng
            r.add("Tự nạp xu đỏ dừng giữa chừng: %s" % res["error"])
        r.add("🪙 Tự nạp %d xu đỏ (%s) -> lò có %s xu"
              % (res["added"], "từ túi" if res["source"] == "bag" else "mua %s vàng" % res["price"], c.counter))
        return res["added"]

    def work(d=None):
        try:
            c = sess.alive(tab)
            if d is not None:
                from . import tap_play
                c = tap_play.Furnace(d, c)
                if not c.b.show():
                    raise RuntimeError(d.why or "không mở được bảng Lật Ô")
            if c is None:                          # chưa đăng nhập (hoặc rớt): đăng nhập lại, dùng chung với tab Hồn
                c = sess.connect(tab, user, pw, log=r.add)
            r.client = c
            r.add("Bắt đầu: quà đặc biệt = %s, mục tiêu %s %s, vàng tối đa %s, xu đỏ tối đa %s, lật %d ô/bảng%s"
                  % (L.item_name(kw["prize"]) if "prize" in kw else "quà Hoàng Kim (hạng 4)",
                     o.get("target") or "∞", name, o.get("gold") or "∞", o.get("xu") or "tới khi hết", per,
                     (", hết xu thì tự nạp (mua tối đa %d vàng)" % buy_budget) if auto else ""))
            r.st = L.run(user, pw, want, None, None, None, log=r.add, flips_per_board=per,
                         max_points=_int(o.get("xu")), log_file=log_file,
                         target_qty=_int(o.get("target")), max_gold=_int(o.get("gold")),
                         should_stop=r.stop.is_set, client=c,
                         state=r.live, quiet_refresh=True, on_board=_record_seen,
                         topup=auto_topup if auto else None, **kw)
            r.add("===== TỔNG KẾT =====\n" + L.summary(r.st))   # 1 khối, app hiện mới nhất ở trên
        except Exception as e:                     # sai mật khẩu, rớt mạng...
            r.error = str(e)
            r.add("Lỗi: %s" % e)
        finally:
            r.running = d is not None              # chạy trong Daily: đóng bảng xong start_for mới tắt

    if tap:
        return _j(_tap(r, work, "Lật ô"))
    threading.Thread(target=work, name="lohk-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def _tap(r, job, title):
    """Chạy ``job(d)`` trong Daily (bấm trên màn hình game)."""
    from . import tap_daily
    r.running = False
    return tap_daily.start_for(r, {}, ["play"], job=job, title=title)


def lohk_stop(tab):
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
        c = r.client
        if c is not None and not sess.locked(tab):     # đang chờ server thì cắt luôn
            threading.Timer(3.0, lambda: r.running and c.close()).start()
    return _j({"ok": True})


def lohk_logout(tab):
    """Nút Đăng xuất: dừng + cắt kết nối TS Legend ngay (không chờ lần lật đang dở)."""
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
        r.add("Đã đăng xuất tài khoản TS Legend")
    sess.close(tab)                                # đóng kết nối chung (cả tab Hồn)
    return _j({"ok": True})


def _money(tab):
    """Số dư hiện tại từ kết nối chung (đăng nhập xong là có, chưa cần bấm Bắt đầu)."""
    c = sess.get(tab)
    ok = c is not None and c.alive
    return {"connected": ok, "xu_now": getattr(c, "counter", None) if ok else None,
            "gold_now": getattr(c, "gold", None) if ok else None, "xu_bag": c.xu_in_bag() if ok else None,
            "xu_max": L.XU_MAX, "xu_price": L.XU_PRICE, "topup_busy": bool(_TOPUP.get(str(tab)))}


_TOPUP = {}


def lohk_topup(tab, count, source="auto", max_price=""):
    """Nút Nạp xu đỏ (khi không đang lật): ``source`` bag / gold / auto. Chạy nền, kết quả ghi vào log."""
    tab = str(tab)
    r = _RUNS.get(tab)
    if r is not None and r.running:
        return _j({"ok": False, "error": "đang lật — bật \"tự nạp khi hết xu\" hoặc dừng rồi nạp"})
    c = sess.alive(tab)
    if c is None:
        return _j({"ok": False, "error": "chưa kết nối TS Legend — đăng nhập lại"})
    if _TOPUP.get(tab):
        return _j({"ok": False, "error": "đang nạp"})
    n = _int(count) or (L.XU_MAX - (c.counter or 0))
    mp = _int(max_price)
    if r is None:
        r = _RUNS[tab] = _Run()
    _TOPUP[tab] = True

    def work(d=None):
        try:
            c = sess.alive(tab)
            if d is not None:
                from . import tap_play
                c = tap_play.Furnace(d, c)
                if not c.b.show():
                    raise RuntimeError(d.why or "không mở được bảng Lật Ô")
            res = c.topup(n, str(source or "auto"), max_price=mp)
            if res["ok"]:
                r.add("🪙 Đã nạp %d xu đỏ %s -> lò có %s xu, vàng còn %s, Xu Đỏ trong túi %d"
                      % (res["added"], "từ túi" if res["source"] == "bag" else "(mua %s vàng)" % res["price"],
                         c.counter, c.gold, c.xu_in_bag()))
            else:
                r.add("❌ Nạp xu đỏ không được: %s" % res["error"])
        except Exception as e:
            r.add("❌ Nạp xu đỏ lỗi: %s" % e)
        finally:
            _TOPUP[tab] = False

    if sess.locked(tab):
        out = _tap(r, work, "Nạp xu đỏ")
        _TOPUP[tab] = False                        # bận hay không đã có r.running
        return _j(dict(out, count=n))
    threading.Thread(target=work, name="topup-%s" % tab, daemon=True).start()
    return _j({"ok": True, "count": n})


def lohk_status(tab, since=0):
    r = _RUNS.get(str(tab))
    if r is None:
        return _j(dict({"running": False, "next": 0, "lines": [], "summary": ""}, **_money(tab)))
    since = int(since or 0)
    with _LOCK:
        start = max(0, since - r.base)
        lines = r.lines[start:]
        nxt = r.base + len(r.lines)
    st = r.st or {}
    c = r.client
    lv = r.live
    wins = [dict(w) for w in lv.get("wins") or []]
    m = _money(tab)
    return _j({"running": r.running, "next": nxt, "lines": lines, "error": r.error,
               "summary": L.summary(st) if st else "",
               "xu_now": getattr(c, "counter", None) if c is not None else m["xu_now"],
               "gold_now": getattr(c, "gold", None) if c is not None else m["gold_now"],
               "xu_bag": m["xu_bag"], "connected": m["connected"], "xu_max": L.XU_MAX, "xu_price": L.XU_PRICE,
               "topup_busy": m["topup_busy"],
               "wins": wins, "got": lv.get("got", 0), "count_name": lv.get("count_name", ""),
               "prize_name": lv.get("prize_name", ""), "refresh": lv.get("refresh", 0),
               "boards": lv.get("boards", 0), "flips": len(lv.get("flips") or [])})
