"""Cầu nối app cho Boss / Ải truyền thuyết TS Legend (realm/legend_boss.py), dùng chung kết nối TS Legend của tab.

    boss_start(tab, user, pw, opts) -> {"ok"}  opts.chain = [{mode, title, start, end}] -> ⏩ chạy lần lượt (run_chain); opts: {mode: "boss"|"legend"|"tower"|"world"|"bcdb"|"loidai"|"tamgioi"|"thiengioi"|"dianguc"|"thienduong"|"vucsau", max_losses: n (0 = không giới hạn),
                                                     smart: bool (AUTO thông minh, mặc định bật)}
    boss_stop(tab)                  -> {"ok"}
    boss_status(tab, since)         -> {"running", "next", "lines", "boss": {mode, title, state, fights, wins, losses,
                                        max_losses, left, stages: [...], items: [...], ai, in_battle}}
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_boss as B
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
        self.chain = None                     # ⏩ chạy lần lượt: {"i", "n", "items": [{mode, title, result, state}]}
        self.error = ""

    def add(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        from . import legend_log
        legend_log.write("Boss", line)
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


# Sự kiện (realm/legend_events.py, Địa Ngục: realm/legend_hell.py, Thiên Đường: realm/legend_heaven.py): mode -> (icon, tên, hàm chạy, gói game chặn khi VPN, chữ báo)
EVENTS = {
    "bcdb": ("📅", "Bách Chiến Đặc Biệt", "run_bachchien", [0x0202], "chat"),
    "loidai": ("🥊", "Lôi Đài 40 tầng", "run_loidai", [0x2002, 0x1401, 0x0202], "bấm NPC và chat"),
    "tamgioi": ("⛩", "Vượt Tam Giới", "run_tamgioi", [0x0202], "chat"),
    "thiengioi": ("🌌", "40 ải đặc biệt (Đường Địa Ngục / Thiên Giới)", "run_thiengioi", [0x2002, 0x1401, 0x0202], "bấm NPC và chat"),
    "dianguc": ("🔥", "18 Tầng Địa Ngục", "run_dianguc", [0x2002, 0x1401, 0x0202], "bấm NPC và chat"),
    "thienduong": ("☁️", "18 Tầng Thiên Đường", "run_thienduong", [0x2002, 0x1401, 0x0202], "bấm NPC và chat"),
}


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def busy(tab):
    r = _RUNS.get(str(tab))
    return r is not None and r.running


def _busy_other(tab):
    try:
        from . import ltk_api
        if ltk_api.busy(tab):
            return "2K"
        return ltk_api._busy_other(tab)
    except Exception:
        return None


# ---------- ⏩ Chạy lần lượt nhiều event trong một lượt (một luồng, không bao giờ 2 event chồng nhau) ----------
# Chế độ chạy được trong chuỗi: các event của 🎪 Hoạt động (Boss thế giới / Boss đặc biệt ở 📋 Daily, 2K ở 🗼 2K thì không).
CHAIN_MODES = ("tower", "vucsau") + tuple(EVENTS)
VN = 7 * 3600                                   # giờ Việt Nam (lịch wiki ghi giờ VN)
WAIT_STEP = 20                                  # giây giữa 2 lần xem "tới giờ chưa" khi chờ event mở


def _title(mode):
    return ({"tower": "Tháp Luân Hồi", "world": "Boss thế giới", "vucsau": "Vực Sâu Địa Tầng"}.get(mode)
            or (EVENTS[mode][1] if mode in EVENTS else B.MODES.get(mode, {}).get("name", mode)))


def _new_state(mode, max_losses):
    return {"mode": mode, "title": _title(mode), "state": "Đang kết nối", "fights": 0, "wins": 0, "losses": 0,
            "max_losses": max_losses, "stages": {}, "items": []}


def _hm(t):
    try:
        h, m = str(t).split(":")
        return int(h) * 60 + int(m)
    except (TypeError, ValueError):
        return None


def _vn(now):
    return time.gmtime(now + VN)


def _vn_min(now):
    t = _vn(now)
    return t.tm_hour * 60 + t.tm_min


def _phase(it, now):
    """'open' | 'wait' (chưa tới giờ hôm nay) | 'closed' (hết giờ hôm nay). start/end trống = cả ngày, end < start = qua đêm."""
    a, b, m = _hm(it.get("start")), _hm(it.get("end")), _vn_min(now)
    if a is None or b is None:
        return "open"
    if a <= b:
        return "open" if a <= m < b else "wait" if m < a else "closed"
    return "open" if m >= a or m < b else "wait"


def _chain_items(raw):
    """Danh sách từ app -> [{mode, title, start, end}] chỉ giữ chế độ chạy được, mỗi chế độ 1 lần, giữ thứ tự."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    out, seen = [], set()
    for it in raw if isinstance(raw, list) else []:
        if isinstance(it, str):
            it = {"mode": it}
        if not isinstance(it, dict):
            continue
        m = str(it.get("mode") or "")
        if m not in CHAIN_MODES or m in seen:
            continue
        seen.add(m)
        out.append({"mode": m, "title": str(it.get("title") or _title(m)), "start": str(it.get("start") or ""),
                    "end": str(it.get("end") or ""), "path": str(it.get("path") or "")})
    return out


def _kind(state):
    """Kết quả cuối của một event -> done | stopped | disconnect | fail."""
    s = str(state or "").strip()
    if s.startswith("XONG"):
        return "done"
    if s == "dừng theo yêu cầu":
        return "stopped"
    if "mất kết nối" in s:
        return "disconnect"
    return "fail"


def _done_path():
    import os
    return os.path.join(os.environ.get("HOME") or ".", "event_done.json")


def done_today(who, now=None):
    """{mode: "HH:MM"} các event tài khoản này đã XONG hôm nay (giờ VN) — chuỗi bỏ qua, app bỏ tick sẵn."""
    now = time.time() if now is None else now
    try:
        with open(_done_path(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    if d.get("date") != time.strftime("%Y-%m-%d", _vn(now)):
        return {}
    return dict((d.get("users") or {}).get(str(who or ""), {}))


def mark_done(who, mode, now=None):
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d", _vn(now))
    try:
        with open(_done_path(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    if d.get("date") != day:
        d = {"date": day, "users": {}}
    d.setdefault("users", {}).setdefault(str(who or ""), {})[mode] = time.strftime("%H:%M", _vn(now))
    try:
        with open(_done_path(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except OSError:
        pass


def boss_done_today(user=""):
    """App: event nào tài khoản đã xong hôm nay -> {"done": {mode: "HH:MM"}}."""
    return _j({"done": done_today(str(user or "").strip().lower())})


_ICON = {"done": "✅", "fail": "⚠️", "disconnect": "🔌", "timeout": "⏰", "stopped": "⏹", "skip": "⏭"}


def run_chain(r, items, run_item, reconnect, alive=lambda: True, done=dict, mark=lambda m: None, now=time.time,
              sleep=None):
    """Chạy lần lượt items trên một luồng. run_item(item, should_stop) -> trạng thái cuối (chuỗi "XONG …" / "dừng: …").

    * Bấm Dừng: dừng event đang chạy (đánh xong trận) và dừng cả chuỗi.
    * Event xong hôm nay rồi / hết giờ: bỏ qua. Chưa tới giờ: chờ tới giờ mở (Dừng vẫn được).
    * Tới giờ đóng giữa chừng: dừng event đó, sang event kế.
    * Event dừng vì thua đủ giới hạn / lỗi: ghi lại, sang event kế.
    * Mất kết nối: đăng nhập lại 1 lần rồi chạy tiếp đúng event đó; không đăng nhập lại được thì dừng cả chuỗi.
    """
    sleep = sleep or r.stop.wait                    # chờ giờ mở: bấm Dừng là thôi chờ ngay
    n = len(items)
    res = [{"mode": it["mode"], "title": it["title"], "result": "", "state": ""} for it in items]
    r.chain = {"i": 0, "n": n, "items": res}
    r.add("⏩ Chạy lần lượt %d event: %s" % (n, " → ".join(it["title"] for it in items)))
    aborted = ""
    for i, it in enumerate(items):
        if r.stop.is_set():
            break
        r.chain["i"] = i + 1
        tag = "⏩ %d/%d %s" % (i + 1, n, it["title"])
        out = res[i]
        at = (done() or {}).get(it["mode"])
        if at:
            out.update(result="skip", state="đã xong hôm nay lúc %s" % at)
            r.add("%s: ⏭ đã xong hôm nay lúc %s — bỏ qua" % (tag, at))
            continue
        ph = _phase(it, now())
        if ph == "closed":
            out.update(result="skip", state="đã hết giờ (%s–%s)" % (it["start"], it["end"]))
            r.add("%s: ⏭ đã hết giờ hôm nay (%s–%s) — bỏ qua" % (tag, it["start"], it["end"]))
            continue
        if ph == "wait":
            r.st = _new_state(it["mode"], r.st.get("max_losses", 0))
            r.st["state"] = "⏳ Chờ tới %s mở %s" % (it["start"], it["title"])
            r.add("%s: ⏳ chưa tới giờ — chờ tới %s" % (tag, it["start"]))
            while not r.stop.is_set() and _phase(it, now()) == "wait":
                sleep(WAIT_STEP)
            if r.stop.is_set():
                break
            if _phase(it, now()) == "closed":       # máy ngủ lâu quá giờ đóng
                out.update(result="skip", state="đã hết giờ")
                r.add("%s: ⏭ đã hết giờ — bỏ qua" % tag)
                continue
        if not alive():
            r.add("%s: 🔌 chưa có kết nối — đăng nhập lại" % tag)
            if not reconnect():
                aborted = "không đăng nhập lại được"
                break

        def should_stop(it=it):
            return r.stop.is_set() or _phase(it, now()) == "closed"

        r.add("%s: ▶ bắt đầu" % tag)
        retried = False
        while True:
            try:
                state = run_item(it, should_stop)
            except Exception as e:                  # lỗi một event không làm hỏng cả chuỗi
                state = "lỗi: %s" % e
                r.add("%s: lỗi %s" % (tag, e))
            kind = _kind(state)
            if r.stop.is_set() and kind != "done":
                kind = "stopped"
            elif kind != "done" and _phase(it, now()) == "closed":
                kind = "timeout"
            elif kind == "fail" and not alive():
                kind = "disconnect"
            if kind == "disconnect" and not retried and not r.stop.is_set():
                retried = True
                r.add("%s: 🔌 mất kết nối — đăng nhập lại rồi đi tiếp" % tag)
                if reconnect():
                    continue
                aborted = "mất kết nối, không đăng nhập lại được"
            break
        out.update(result=kind, state=str(state or ""))
        if kind == "done":
            mark(it["mode"])
        r.add("%s: %s %s" % (tag, _ICON.get(kind, "•"), {"done": "xong", "timeout": "tới giờ đóng — sang event kế",
                                                        "stopped": "đã dừng"}.get(kind, state or kind)))
        if kind == "stopped" or aborted:
            break
    for k in range(n):                              # event chưa tới lượt vì dừng giữa chừng
        if not res[k]["result"]:
            res[k]["result"] = "stopped" if r.stop.is_set() or aborted else "skip"
            res[k]["state"] = "chưa chạy"
    ok = sum(1 for x in res if x["result"] == "done")
    why = "đã dừng theo yêu cầu" if r.stop.is_set() else ("dừng: " + aborted) if aborted else "hết danh sách"
    r.add("===== ⏩ CHUỖI EVENT: %s — xong %d/%d · %s =====" % (why, ok, n, " · ".join(
        "%s %s" % (_ICON.get(x["result"], "•"), x["title"]) for x in res)))
    r.chain["i"] = n
    r.chain["end"] = why
    r.st["state"] = ("XONG — chuỗi %d/%d event" % (ok, n)) if not aborted and not r.stop.is_set() else why
    return res



def _run_mode(r, c, mode, o, max_losses, smart, should_stop):
    """Chạy một chế độ trên kết nối c (game thật qua VPN: chặn gói của game trong lúc chạy). Kết quả ở r.st["state"]."""
    if mode == "thiengioi":                     # chạy liên tục: thua thì đánh lại ngay tới khi qua 40 / sự kiện đóng
        max_losses = 0
    r.st["max_losses"] = max_losses
    if mode in EVENTS:
        r.add("%s %s · %s · thua tối đa %s" % (EVENTS[mode][0], EVENTS[mode][1],
                                              fight_label(c, smart),
                                              max_losses or "∞"))
    elif mode not in ("tower", "world", "vucsau"):
        r.add("%s %s · %s · thua tối đa %s" % (B.MODES[mode]["icon"], B.MODES[mode]["name"],
                                              fight_label(c, smart),
                                              max_losses or "∞"))
    if getattr(c, "vpn", False):            # game thật: nút thoát / nhận quà trên bảng cũ của game không
        from . import vpn_tap                # được kéo nhân vật ra khỏi ải bot đang đánh
        if mode in EVENTS:
            vpn_tap.block(EVENTS[mode][3])
            r.add("📡 Game thật: trong lúc bot chạy %s, %s của game bị chặn (để không vào trận 2 lần) — "
                  "dừng bot là bình thường lại" % (EVENTS[mode][1], EVENTS[mode][4]))
        elif mode == "world":
            vpn_tap.block([0x2002, 0x1401, 0x0202])
            r.add("📡 Game thật: trong lúc bot đánh Boss thế giới, bấm NPC và chat của game bị chặn (để không "
                  "vào trận 2 lần) — đi lại bình thường")
        elif mode == "vucsau":                 # game tự đánh tầng kế (C:30-01 / lệnh chat): để bot làm
            vpn_tap.block([0x3001, 0x0202])
            r.add("📡 Game thật: trong lúc bot leo Vực Sâu, lệnh vào tầng và chat của game bị chặn "
                  "(để không vào trận 2 lần) — dừng bot là chat lại bình thường")
        elif mode == "tower":                  # game tự leo tầng sau / mở lại tháp: để bot làm, khỏi đánh 2 lần
            vpn_tap.block([0x3001, 0x0202, 0x2002, 0x1401])
            r.add("📡 Game thật: trong lúc bot leo tháp, lệnh leo / mở tháp và chat của game bị chặn "
                  "(để không vào trận 2 lần) — dừng bot là chat lại bình thường")
        else:
            vpn_tap.block([0x0D04])
            r.add("📡 Game thật: chặn lệnh rời phó bản của game trong lúc bot đánh — bảng kết quả trong game "
                  "cứ đóng, không cần bấm nhận quà (bot nhận rồi)")
    try:
        if mode in EVENTS:
            if mode == "dianguc":
                from . import legend_hell as E
            elif mode == "thienduong":
                from . import legend_heaven as E
            else:
                from . import legend_events as E
            kw = {"path": str(o.get("path") or "")} if mode == "thiengioi" else {}   # hell / heaven / "" tự chọn
            getattr(E, EVENTS[mode][2])(c, max_losses=max_losses, smart=smart, log=r.add,
                                        should_stop=should_stop, state=r.st, **kw)
        elif mode == "world":
            from . import legend_worldboss as WB
            wr = o.get("wb_rules") or {}
            if isinstance(wr, str):
                try:
                    wr = json.loads(wr)
                except ValueError:
                    wr = {}
            try:
                pet = int(o.get("pet") or 0)
            except ValueError:
                pet = 0
            try:
                goal = max(0, int(str(o.get("wb_goal") or 0).replace(".", "").replace(",", "").strip() or 0))
            except ValueError:
                goal = 0
            if goal:
                r.add("🎯 Dừng khi tổng dame hôm nay ≥ %s" % "{:,}".format(goal))
            WB.run(c, pet=pet, rules=wr, goal=goal, smart=smart, log=r.add, should_stop=should_stop,
                   state=r.st)
        elif mode == "tower":
            from . import legend_luanhoi as LH
            try:
                el = int(o.get("element") or 0)
            except ValueError:
                el = 0
            try:
                top = int(o.get("to_floor") or LH.TOP)
            except ValueError:
                top = LH.TOP
            LH.run(c, element=el, max_losses=max_losses, smart=smart, log=r.add, should_stop=should_stop,
                   state=r.st, to_floor=top)
        elif mode == "vucsau":
            from . import legend_eternal as VS
            try:
                top = int(o.get("to_floor") or VS.TOP)
            except ValueError:
                top = VS.TOP
            VS.run(c, max_losses=max_losses, smart=smart, log=r.add, should_stop=should_stop,
                   state=r.st, to_floor=top)
        else:
            B.run(c, mode=mode, max_losses=max_losses, smart=smart, log=r.add, should_stop=should_stop,
                  state=r.st)
    finally:
        if getattr(c, "vpn", False):
            from . import vpn_tap
            vpn_tap.block([])
    return r.st


TAPS = {"boss": "boss", "legend": "legend", "world": "world", "loidai": "loidai", "vucsau": "vucsau",
        "tower": "tower", "tamgioi": "tamgioi", "dianguc": "dianguc", "thienduong": "thienduong", "thiengioi": "thiengioi"}           # chế độ bot biết đường bấm trong game 2.7 -> mục của tap_daily


def _tap_start(tab, opts_json):
    from . import tap_daily
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    mode = str(o.get("mode"))
    items = _chain_items(o["chain"]) if o.get("chain") is not None else [{"mode": mode, "title": _title(mode)}]
    can = [it["mode"] for it in items if it["mode"] in TAPS]
    no = ", ".join(it["title"] for it in items if it["mode"] not in TAPS)
    if not can:
        return _j({"ok": False, "error": "%s: bot chưa biết đường bấm ở game 2.7" % (no or "chưa chọn event nào")})
    r = _Run()
    r.st = _new_state(can[0], o.get("max_losses", 3))
    if no:                                                      # ⏩ chuỗi: chạy cái bấm được, bỏ qua cái chưa đo nút
        r.add("⏭ Bỏ qua %s: bot chưa biết đường bấm ở game 2.7" % no)
    out = tap_daily.start_for(r, o, [TAPS[m] for m in can])
    if out["ok"]:
        r.st["state"] = "Đang chạy"
        _RUNS[tab] = r
    return _j(out)


def boss_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
    if sess.locked(tab):                                        # game 2.7: bot bấm trong game
        return _tap_start(tab, opts_json)
    if busy(tab):
        return _j({"ok": False, "error": "đang chạy rồi"})
    other = _busy_other(tab)
    if other:
        return _j({"ok": False, "error": "tab đang chạy %s — dừng trước" % other})
    if sess.alive(tab) is None and not (user and pw):
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    try:
        o = json.loads(opts_json or "{}")
    except ValueError:
        o = {}
    mode = str(o.get("mode"))
    mode = mode if mode in ("legend", "tower", "world", "vucsau") + tuple(EVENTS) else "boss"
    try:
        max_losses = max(0, int(str(o.get("max_losses", 3)).strip() or 0))
    except ValueError:
        max_losses = 3
    smart = o.get("smart", True) is not False
    if mode == "thiengioi":                     # chạy liên tục: thua thì đánh lại ngay tới khi qua 40 / sự kiện đóng 23:00
        max_losses = 0
    chain = _chain_items(o.get("chain")) if o.get("chain") is not None else None
    if chain is not None and not chain:
        return _j({"ok": False, "error": "chưa chọn event nào bot chạy được"})
    r = _Run()
    r.running = True
    r.st = _new_state(chain[0]["mode"] if chain else mode, max_losses)
    _RUNS[tab] = r
    who = str(user or "").strip().lower()

    def client():
        c = sess.alive(tab)
        return c if c is not None else sess.connect(tab, user, pw, log=r.add)

    def work():
        try:
            if chain:
                vpn = [False]

                def run_item(it, should_stop):
                    c = client()
                    vpn[0] = bool(getattr(c, "vpn", False))
                    r.st = _new_state(it["mode"], max_losses)
                    _run_mode(r, c, it["mode"], dict(o, path=it.get("path", "")), max_losses, smart, should_stop)
                    return r.st.get("state", "")

                def reconnect():
                    if vpn[0] or not (user and pw):      # game thật qua VPN: đăng nhập lại sẽ đá game ra — để người dùng vào lại
                        return False
                    try:
                        sess.connect(tab, user, pw, log=r.add)
                        return True
                    except Exception as e:
                        r.add("🔌 Đăng nhập lại lỗi: %s" % e)
                        return False

                def alive():
                    return sess.alive(tab) is not None

                run_chain(r, chain, run_item, reconnect, alive=alive, done=lambda: done_today(who),
                          mark=lambda m: mark_done(who, m))
            else:
                _run_mode(r, client(), mode, o, max_losses, smart, r.stop.is_set)
                if _kind(r.st.get("state")) == "done":
                    mark_done(who, mode)
        except Exception as e:
            r.error = str(e)
            r.add("Lỗi: %s" % e)
            r.st["state"] = "Lỗi: %s" % e
        finally:
            r.running = False

    threading.Thread(target=work, name="boss-%s" % tab, daemon=True).start()
    return _j({"ok": True})


def boss_stop(tab):
    r = _RUNS.get(str(tab))
    if r:
        r.stop.set()
        r.add("Đang dừng (đang trong trận thì đánh xong trận rồi dừng)…")
    return _j({"ok": True})


def boss_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.get(tab)
    alive = c is not None and c.alive
    if r is None:
        return _j({"running": False, "next": 0, "lines": [], "connected": alive, "boss": None})
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    st = {k: v for k, v in dict(r.st).items() if not k.startswith("_")}
    stages = []
    for did, row in sorted((st.get("stages") or {}).items()):
        row = dict(row)
        row["id"] = did
        row["current"] = did == st.get("current")
        stages.append(row)
    st["stages"] = stages
    if r.chain is not None:
        st["chain"] = r.chain
    st["left"] = sum(1 for x in stages if x["done"] < x["max"] and not x.get("skip"))
    rn = r.st.get("_runner")
    f = getattr(rn, "fighter", None) if rn is not None else None
    if f is not None:
        st["ai"] = list(f.lines[-6:])
        st["in_battle"] = bool(f.battle)
    elif rn is not None:
        st["in_battle"] = bool(rn.d.battle)
    if alive:
        st["gold_now"] = getattr(c, "gold", None)
    return _j({"running": r.running, "next": nxt, "lines": lines, "error": r.error, "connected": alive, "boss": st})
