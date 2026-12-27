"""Cầu nối app cho 2K TS Legend (realm/legend_tower2k.py), dùng chung kết nối TS Legend của tab.

    ltk_tabs()                                   -> {"tabs": [{"tab", "name", "busy"}]}  tab TS Legend đang đăng nhập
    ltk_start(leader_tab, user, pw, member_tabs_json, opts_json) -> {"ok"}
        opts: {names: [tên người ngoài ≤ 4], invite_order: "names_first"|"bots_first", auto_start: bool,
               pet_mode: "use"|"cart", max_fails: n, smart: bool (AUTO thông minh, mặc định bật)}
    ltk_go(tab)                                  -> đang tập trung: chạy luôn với người đã vào đội
    ltk_stop(tab)                                -> dừng (cả các tab thành viên của đội trưởng này)
    ltk_status(tab, since)                       -> {"running", "role", "next", "lines", "tower2k": {...}}
"""
from __future__ import annotations

import json
import threading
import time

from . import legend_session as sess
from . import legend_tower2k as LT
from .legend_smartai import fight_label

_RUNS = {}
_LOCK = threading.Lock()
MAX_LINES = 400


class _Run:
    def __init__(self, tab, role):
        self.tab, self.role = str(tab), role
        self.lines, self.base = [], 0
        self.running = True
        self.stop = threading.Event()
        self.go = threading.Event()
        self.done = threading.Event()
        self.st = {"phase": "gather", "state": "Đang chuẩn bị", "history": [], "members": [], "at": time.time()}
        self.tower = None
        self.members = []          # _Run của các tab thành viên (đội trưởng)
        self.error = ""

    def add(self, msg):
        line = time.strftime("%H:%M:%S ") + str(msg)
        from . import legend_log
        legend_log.write("2K", line)
        with _LOCK:
            self.lines.append(line)
            if len(self.lines) > MAX_LINES:
                drop = len(self.lines) - MAX_LINES
                del self.lines[:drop]
                self.base += drop


def _j(o):
    return json.dumps(o, ensure_ascii=False)


def _busy_other(tab):
    """Tab đang chạy Lật ô / Hồn / PB trên cùng kết nối -> tên việc đó, không thì None."""
    tab = str(tab)
    try:
        from . import pb_api
        r = pb_api._RUNS.get(tab)
        if r is not None and r.running:
            return "Phó bản"
    except Exception:
        pass
    try:
        from . import lohk_api
        r = lohk_api._RUNS.get(tab)
        if r is not None and r.running:
            return "Lật ô"
    except Exception:
        pass
    try:
        from . import soul_api
        r = soul_api._RUNS.get(tab)
        if r is not None and (r.running or r.loading):
            return "Hồn"
    except Exception:
        pass
    try:
        from . import boss_api
        if boss_api.busy(tab):
            return "Boss / Ải truyền thuyết"
    except Exception:
        pass
    try:
        from . import party_api
        if party_api.busy(tab):
            return "Tổ đội"
    except Exception:
        pass
    try:
        from . import week_api
        if week_api.busy(tab):
            return "PB tuần"
    except Exception:
        pass
    return None


def busy(tab):
    r = _RUNS.get(str(tab))
    return r is not None and r.running


def ltk_tabs():
    out = []
    for tab, c in list(sess._SESS.items()):
        if c is None or not c.alive:
            continue
        out.append({"tab": tab, "name": getattr(c, "char_name", None) or getattr(c, "user", "") or tab,
                    "busy": busy(tab) or bool(_busy_other(tab))})
    return _j({"tabs": out})


def _tap_start(tab, opts):
    from . import tap_daily
    if sess.alive(tab) is None:
        return {"ok": False, "error": "chưa thấy game nối server"}
    r = _Run(tab, "leader")
    r.st.update(phase="run", state="Bắt đầu leo")
    fails = str(opts.get("max_fails") or "").strip()
    out = tap_daily.start_for(r, {}, ["2k"], status=r.st, max_fails=int(fails) if fails.isdigit() else 0,
                              go=r.go, names=[str(n).strip() for n in opts.get("names") or [] if str(n or "").strip()],
                              auto=opts.get("auto_start", True) is not False)
    if out["ok"]:
        _RUNS[tab] = r
    return out


def ltk_start(leader_tab, user="", pw="", member_tabs_json="[]", opts_json="{}"):
    leader_tab = str(leader_tab)
    try:
        opts = json.loads(opts_json or "{}")
    except ValueError:
        opts = {}
    if sess.locked(leader_tab):                                 # game 2.7: bot bấm trong game
        return _j(_tap_start(leader_tab, opts))
    try:
        mem_tabs = [str(t) for t in json.loads(member_tabs_json or "[]") if str(t) != leader_tab]
    except ValueError:
        mem_tabs = []
    for t in [leader_tab] + mem_tabs:
        if busy(t):
            return _j({"ok": False, "error": "tab %s đang chạy 2K" % t})
        other = _busy_other(t)
        if other:
            return _j({"ok": False, "error": "tab %s đang chạy %s — dừng trước" % (t, other)})
    names = [n for n in (opts.get("names") or []) if str(n or "").strip()]
    if len(mem_tabs) + len(names) > 4:
        return _j({"ok": False, "error": "party tối đa 5 người: bớt tab hoặc tên (đang %d + %d)"
                   % (len(mem_tabs), len(names))})
    for t in mem_tabs:
        if sess.alive(t) is None:
            return _j({"ok": False, "error": "tab %s chưa đăng nhập TS Legend" % t})
    if sess.alive(leader_tab) is None and not (user and pw):
        return _j({"ok": False, "error": "nhập tài khoản + mật khẩu TS Legend"})
    smart = opts.get("smart", True) is not False
    lead = _Run(leader_tab, "leader")
    mems = [_Run(t, "member") for t in mem_tabs]
    lead.members = mems
    for r in [lead] + mems:
        _RUNS[r.tab] = r

    def member_work(r, ltower):
        t = None
        try:
            c = sess.alive(r.tab)
            t = r.tower = LT.LegendTower(c, label=getattr(c, "char_name", None) or getattr(c, "user", r.tab),
                                         smart=smart, member=True, log=r.add)
            LT.run_member(t, ltower, r.stop, lead.done, r.st, opts, say=r.add)
        except Exception as e:
            r.error = str(e)
            r.add("Lỗi: %s" % e)
        finally:
            if t is not None:
                t.detach()
            r.running = False

    def work():
        t = None
        try:
            c = sess.alive(leader_tab)
            if c is None:
                c = sess.connect(leader_tab, user, pw, log=lead.add)
            t = lead.tower = LT.LegendTower(c, label=getattr(c, "char_name", None) or getattr(c, "user", leader_tab),
                                            smart=smart, log=lead.add)
            bots = []
            for r in mems:
                mc = sess.alive(r.tab)
                if mc is None:
                    r.running = False
                    continue
                threading.Thread(target=member_work, args=(r, t), daemon=True, name="ltk-%s" % r.tab).start()
                for _ in range(50):
                    if r.tower is not None:
                        break
                    time.sleep(0.1)
                if r.tower is not None:
                    bots.append(r.tower)
            lead.add("2K TS Legend: %s, %s%s%s" % (
                fight_label(c, smart),
                "cất võ tướng vào xe ngựa" if opts.get("pet_mode") == "cart" else "dùng võ tướng",
                (" · tab bot: " + ", ".join(b._label for b in bots)) if bots else "",
                (" · người ngoài: " + ", ".join(names)) if names else ""))
            from .vpn_tap import guard
            with guard(c, [0x0D04], lead.add, "chặn lệnh rời phó bản của game trong lúc bot chạy 2K — đừng tự đi "
                                              "lại trong game, nhân vật do bot dẫn"):
                done, why = LT.run_leader(t, lead.stop, lead.st, lead.go, opts, bots=bots, say=lead.add)
            lead.add("Kết thúc: %s" % ("xong 2K" if done else why))
        except Exception as e:
            lead.error = str(e)
            lead.add("Lỗi: %s" % e)
            lead.st.update(phase="stopped", state="Lỗi: %s" % e)
        finally:
            lead.done.set()
            for r in mems:
                r.stop.set()
            if t is not None:
                t.detach()
            lead.running = False

    threading.Thread(target=work, daemon=True, name="ltk-%s" % leader_tab).start()
    return _j({"ok": True})


def ltk_go(tab):
    r = _RUNS.get(str(tab))
    if r is None or not r.running or r.role != "leader":
        return _j({"ok": False, "error": "chưa bấm Tập trung 2K"})
    r.go.set()
    return _j({"ok": True})


def ltk_stop(tab):
    r = _RUNS.get(str(tab))
    if r is not None:
        r.stop.set()
        for m in r.members:
            m.stop.set()
        r.add("Đang dừng 2K…")
    return _j({"ok": True})


def ltk_status(tab, since=0):
    tab = str(tab)
    r = _RUNS.get(tab)
    c = sess.get(tab)
    alive = c is not None and c.alive
    if r is None:
        return _j({"running": False, "next": 0, "lines": [], "connected": alive, "tower2k": None,
                   "scene": getattr(c, "scene", None) if alive else None})
    since = int(since or 0)
    with _LOCK:
        lines = r.lines[max(0, since - r.base):]
        nxt = r.base + len(r.lines)
    st = dict(r.st)
    t = r.tower
    if t is not None:
        st["party_size"] = len(t.party_members) or 1
        st["smart"] = t.fighter.smart
        st["battles"] = t.fighter.battles
        st["in_battle"] = bool(t.fighter.battle)
        st["ai"] = list(t.fighter.lines[-6:])
        st.setdefault("scene", t.current_map)
    return _j({"running": r.running, "role": r.role, "next": nxt, "lines": lines, "error": r.error,
               "connected": alive, "tower2k": st})
