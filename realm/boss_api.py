"""Cầu nối app cho Boss / Ải truyền thuyết TS Legend (realm/legend_boss.py), dùng chung kết nối TS Legend của tab.

    boss_start(tab, user, pw, opts) -> {"ok"}  opts: {mode: "boss"|"legend"|"tower"|"world"|"bcdb"|"loidai"|"tamgioi"|"thiengioi"|"dianguc"|"thienduong"|"vucsau", max_losses: n (0 = không giới hạn),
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

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 400


class _Run:
    def __init__(self):
        self.lines, self.base = [], 0
        self.running = False
        self.stop = threading.Event()
        self.st = {}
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
    "thiengioi": ("🌌", "Đường Thiên Giới 40 ải", "run_thiengioi", [0x2002, 0x1401, 0x0202], "bấm NPC và chat"),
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


def boss_start(tab, user, pw, opts_json="{}"):
    tab = str(tab)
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
    r = _Run()
    r.running = True
    r.st = {"mode": mode, "title": ({"tower": "Tháp Luân Hồi", "world": "Boss thế giới",
                                     "vucsau": "Vực Sâu Địa Tầng"}.get(mode)
                                    or (EVENTS[mode][1] if mode in EVENTS else B.MODES[mode]["name"])),
            "state": "Đang kết nối", "fights": 0, "wins": 0,
            "losses": 0, "max_losses": max_losses, "stages": {}, "items": []}
    _RUNS[tab] = r

    def work():
        try:
            c = sess.alive(tab)
            if c is None:
                c = sess.connect(tab, user, pw, log=r.add)
            if mode in EVENTS:
                r.add("%s %s · %s · thua tối đa %s" % (EVENTS[mode][0], EVENTS[mode][1],
                                                      "AUTO thông minh" if smart else "đánh thường",
                                                      max_losses or "∞"))
            elif mode not in ("tower", "world", "vucsau"):
                r.add("%s %s · %s · thua tối đa %s" % (B.MODES[mode]["icon"], B.MODES[mode]["name"],
                                                      "AUTO thông minh" if smart else "đánh thường",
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
                    getattr(E, EVENTS[mode][2])(c, max_losses=max_losses, smart=smart, log=r.add,
                                                should_stop=r.stop.is_set, state=r.st)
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
                    WB.run(c, pet=pet, rules=wr, goal=goal, smart=smart, log=r.add, should_stop=r.stop.is_set,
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
                    LH.run(c, element=el, max_losses=max_losses, smart=smart, log=r.add, should_stop=r.stop.is_set,
                           state=r.st, to_floor=top)
                elif mode == "vucsau":
                    from . import legend_eternal as VS
                    try:
                        top = int(o.get("to_floor") or VS.TOP)
                    except ValueError:
                        top = VS.TOP
                    VS.run(c, max_losses=max_losses, smart=smart, log=r.add, should_stop=r.stop.is_set,
                           state=r.st, to_floor=top)
                else:
                    B.run(c, mode=mode, max_losses=max_losses, smart=smart, log=r.add, should_stop=r.stop.is_set,
                          state=r.st)
            finally:
                if getattr(c, "vpn", False):
                    from . import vpn_tap
                    vpn_tap.block([])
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
